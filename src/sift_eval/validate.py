"""Check an eval's files without starting a trial."""

from __future__ import annotations

import contextlib
import dataclasses
import difflib
import io
import json
import os
import shlex
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sift_eval import store
from sift_eval.models import ConfigSpec, GraderSpec, SuiteSpec, TaskSpec
from sift_eval.undecided import (
    DecisionsFileError,
    decisions_path,
    load_decisions,
    saved_decisions_path,
)
from sift_eval.workspace import _git

ERROR = "error"
WARNING = "warning"

_EVAL_KEYS = frozenset({"name", "description", "default_config", "default_grader", "runs_dir"})
# A config key has the name of the ConfigSpec field it fills, so a key added to
# _parse_config is known here as soon as it has its field.
_CONFIG_KEYS = frozenset(f.name for f in dataclasses.fields(ConfigSpec)) - {"source_path"}


@dataclass(frozen=True)
class Problem:
    severity: str
    file: str
    message: str


@dataclass
class _Findings:
    root: Path
    problems: list[Problem] = field(default_factory=list)

    def add(self, severity: str, path: Path, message: str) -> None:
        shown = path.relative_to(self.root) if path.is_relative_to(self.root) else path
        self.problems.append(Problem(severity, str(shown), message))

    def read(self, path: Path) -> dict[str, Any] | None:
        """A TOML file's table, or None after reporting why it cannot be read."""
        try:
            return store._load_toml(path)
        except (ValueError, OSError) as exc:
            self.add(ERROR, path, str(exc))
            return None

    def parsed(
        self, path: Path, raw: dict[str, Any], parse: Callable[[dict[str, Any], Path], Any]
    ) -> Any:
        """What `parse` makes of one file's table, or None after reporting why it cannot."""
        try:
            # _parse_grader prints a warning for a key it was told to accept. load_suite
            # prints it again when the whole eval is loaded below.
            with contextlib.redirect_stderr(io.StringIO()):
                return parse(raw, path)
        # OverflowError: TOML has `inf`, and int() of it is not a ValueError.
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            self.add(ERROR, path, str(exc))
            return None

    def unknown_keys(self, raw: dict[str, Any], known: frozenset[str], path: Path) -> None:
        for key in sorted(set(raw) - known):
            close = difflib.get_close_matches(key, sorted(known), n=1)
            hint = f" (did you mean {close[0]!r}?)" if close else ""
            self.add(ERROR, path, f"key {key!r} is not one sift reads{hint}")

    def named_once(self, kind: str, name: str, path: Path, files: dict[str, Path]) -> None:
        if name in files:
            self.add(ERROR, path, f"{kind} name {name!r} is also used in {files[name].name}")
        else:
            files[name] = path


def validate_suite(suite_dir: Path) -> list[Problem]:
    """Every problem in an eval's files, errors first.

    Each file is loaded on its own, so one bad file does not hide the next. What needs
    the whole eval (the default config and grader, decisions, hidden tests left
    unguarded) is checked only when every file loads. No check's command is run and no
    saved trial is read.
    """
    root = suite_dir.resolve()
    eval_toml = root / "eval.toml"
    if not eval_toml.is_file():
        raise FileNotFoundError(f"Missing eval.toml in {root}")
    found = _Findings(root)

    meta = found.read(eval_toml)
    if meta is not None:
        found.unknown_keys(meta, _EVAL_KEYS, eval_toml)
        found.parsed(eval_toml, meta, lambda raw, _path: store._suite_name(raw, root))

    task_files: dict[str, Path] = {}
    for path, raw in _task_tables(root, found):
        task = found.parsed(path, raw, store._parse_task)
        if task is not None:
            found.named_once("task", task.name, path, task_files)
            _check_task_paths(task, path, found)

    config_files: dict[str, Path] = {}
    for path in sorted((root / "configs").glob("*.toml")):
        raw = found.read(path)
        if raw is None:
            continue
        found.unknown_keys(raw, _CONFIG_KEYS, path)
        cfg = found.parsed(path, raw, store._parse_config)
        if cfg is not None:
            found.named_once("config", cfg.name, path, config_files)
            _check_config_paths(cfg, path, found)

    grader_files: dict[str, Path] = {}
    for path in sorted((root / "graders").glob("*.toml")):
        raw = found.read(path)
        grader = found.parsed(path, raw, store._parse_grader) if raw is not None else None
        if grader is not None:
            found.named_once("grader", grader.name, path, grader_files)
            _check_exec_scripts(grader, path, found)

    if not any(problem.severity == ERROR for problem in found.problems):
        _check_whole_eval(store.load_suite(root), eval_toml, found)
    return sorted(found.problems, key=lambda problem: problem.severity != ERROR)


def _task_tables(root: Path, found: _Findings) -> Iterator[tuple[Path, dict[str, Any]]]:
    """Each task's table with the file it is in: one per TOML file, one per JSONL line."""
    for path in sorted((root / "tasks").glob("*")):
        if path.suffix == ".toml":
            raw = found.read(path)
            if raw is not None:
                yield path, raw
        elif path.suffix == ".jsonl":
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except (UnicodeDecodeError, OSError) as exc:
                found.add(ERROR, path, f"cannot be read: {exc}")
                continue
            for line_no, line in enumerate(lines, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    found.add(ERROR, path, f"line {line_no} is not JSON: {exc}")
                    continue
                if isinstance(row, dict):
                    yield path, row
                else:
                    found.add(ERROR, path, f"line {line_no} is not a JSON object")


def _is_a_tree_in(repo: Path, ref: str) -> bool:
    try:
        resolved = _git(
            ["rev-parse", "--verify", "--quiet", f"{ref}^{{tree}}"], cwd=repo, check=False
        )
    except OSError:
        # No git to ask. The run will say so, and it is no fault of the eval's files.
        return True
    return resolved.returncode == 0


def _check_task_paths(task: TaskSpec, path: Path, found: _Findings) -> None:
    if task.overlay is not None and not task.overlay.is_dir():
        found.add(ERROR, path, f"overlay folder {task.overlay} is not there")
    if task.workspace is None:
        return
    source, ref = Path(task.workspace), None
    if not source.is_dir() and "@" in task.workspace:
        repo, ref = task.workspace.rsplit("@", 1)
        source = Path(repo)
    if not source.is_dir():
        found.add(ERROR, path, f"workspace folder {source} is not there")
        return
    if ref is not None and not _is_a_tree_in(source, ref):
        found.add(ERROR, path, f"workspace ref {ref!r} is not in the repository {source}")
    if source == found.root or source in found.root.parents:
        found.add(
            WARNING,
            path,
            f"the eval folder lies inside this task's workspace {source}, so every copy of "
            "the workspace holds the eval's files, hidden tests included",
        )


def _program_problem(program: Path, what: str) -> str | None:
    if not program.exists():
        return f"{what} {program} is not there"
    if not os.access(program, os.X_OK):
        return f"{what} {program} is not executable"
    return None


def _command_problem(command: str, what: str) -> str | None:
    """Why the program a command line starts with cannot be run, or None.

    A bare name is looked up on PATH when the command runs, perhaps inside a sandbox, so
    only a program given as a path is checked.
    """
    try:
        tokens = shlex.split(command)
    except ValueError as exc:
        return f"{what} {command!r} is not a command line: {exc}"
    if not tokens or "/" not in tokens[0]:
        return None
    return _program_problem(Path(tokens[0]), what)


def _check_config_paths(cfg: ConfigSpec, path: Path, found: _Findings) -> None:
    messages = (
        _command_problem(cfg.runner, "runner") if cfg.runner else None,
        _program_problem(cfg.sandbox, "sandbox") if cfg.sandbox else None,
    )
    for message in messages:
        if message:
            found.add(ERROR, path, message)


def _check_exec_scripts(grader: GraderSpec, path: Path, found: _Findings) -> None:
    for check in grader.checks:
        cmd = check.config.get("cmd")
        if check.type != "exec" or not isinstance(cmd, str):
            continue
        message = _command_problem(cmd, f"the script of check {check.name!r},")
        if message:
            found.add(ERROR, path, message)


def _check_whole_eval(suite: SuiteSpec, eval_toml: Path, found: _Findings) -> None:
    for key, name, have, kind in (
        ("default_config", suite.default_config, suite.configs, "config"),
        ("default_grader", suite.default_grader, suite.graders, "grader"),
    ):
        if name not in have:
            there = ", ".join(sorted(have)) or "none"
            found.add(ERROR, eval_toml, f"{key} {name!r} names no {kind}; the eval has: {there}")

    for grader_name in sorted(suite.graders):
        try:
            _, stale = load_decisions(suite, grader_name)
        except DecisionsFileError as exc:
            found.add(ERROR, decisions_path(suite, grader_name).parent, str(exc))
            continue
        for decision in stale:
            in_file = saved_decisions_path if decision.saved_by_sift else decisions_path
            found.add(
                WARNING,
                in_file(suite, grader_name),
                f"the decision for {decision.behaviour!r} (check {decision.check!r}) names a "
                "check or task the eval does not have, so it decides nothing",
            )

    grader = suite.graders.get(suite.default_grader)
    hidden = sorted(task.name for task in suite.tasks.values() if task.overlay is not None)
    unsandboxed = sorted(cfg.name for cfg in suite.configs.values() if cfg.sandbox is None)
    if grader is None or not hidden or not unsandboxed:
        return
    if not any(check.type == "overlay_guard" for check in grader.checks):
        found.add(
            WARNING,
            grader.source_path or eval_toml,
            f"hidden tests of {', '.join(hidden)} can be opened by an agent run under "
            f"{', '.join(unsandboxed)}, which has no sandbox, and this grader has no "
            "overlay_guard check, so such a trial can still pass",
        )
