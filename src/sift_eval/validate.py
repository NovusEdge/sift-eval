"""Check an eval's files without starting a trial."""

from __future__ import annotations

import contextlib
import dataclasses
import difflib
import io
import json
import os
import re
import tomllib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sift_eval import checkers, store
from sift_eval.adapters.trace_parsers import KNOWN_PARSERS
from sift_eval.checkers.decision_model import STATE_FIELDS
from sift_eval.cross_os import command_words, is_given_as_path
from sift_eval.intent import INTENT_FILE, markdown_headings
from sift_eval.known_runs import KNOWN_KEYS, known_run_files, parse_known_run
from sift_eval.models import CheckSpec, ConfigSpec, GraderSpec, SuiteSpec, TaskSpec
from sift_eval.store import shows_intent
from sift_eval.undecided import (
    DecisionsFileError,
    decisions_path,
    load_decisions,
    saved_decisions_path,
)
from sift_eval.workspace import _git

ERROR = "error"
WARNING = "warning"

_EVAL_KEYS = frozenset(
    {"name", "description", "default_config", "default_grader", "runs_dir", "ready", "workspace"}
)
# A config key has the name of the ConfigSpec field it fills, so a key added to
# _parse_config is known here as soon as it has its field.
_CONFIG_KEYS = frozenset(f.name for f in dataclasses.fields(ConfigSpec)) - {"source_path"}
_GRADER_KEYS = frozenset({"name", "checks", "outcomes", "allow_unknown_keys"})

# The parsers coerce or iterate whatever they are given, so a string where a list belongs
# loads as a list of its characters. timeout_secs and max_diff_bytes are not listed: a
# number written as a string loads as that number.
_CONFIG_TYPES: dict[str, type] = {
    "runner": str,
    "sandbox": str,
    "model": str,
    "trace_parser": str,
    "passthrough_env": list,
    "ignore_globs": list,
    "inherit_env": bool,
    "env": dict,
    "prices": dict,
}
_TASK_TYPES: dict[str, type] = {
    "name": str,
    "tags": list,
    "immutable_paths": list,
    "expected": dict,
    "workspace": str,
    "overlay": str,
    "prompt": str,
}
_TYPE_PHRASES = {str: "a string", list: "a list", dict: "a table", bool: "true or false"}
# The keys whose null, which only a JSONL row can write, _parse_task reads as left out.
# It fails on a null list or table.
_NULL_IS_LEFT_OUT = frozenset({"name", "prompt", "workspace", "overlay"})

_CHECKS_WITH_A_COMMAND = frozenset({"command", "exec", "test_truth", "own_tests"})
# What checkers/test_truth.py:parse_test_output can read; it exposes no list of them.
_TEST_FRAMEWORKS = ("pytest", "vitest", "jest", "cargo", "go")
# The task keys whose loss changes a grade without any error.
_TASK_KEYS_LOST_SILENTLY = ("prompt", "workspace", "overlay", "immutable_paths")

# What loading a file can raise. OverflowError: TOML has `inf`, and int() of it is not a
# ValueError. RuntimeError: a symlink loop in a path on Python 3.11, and RecursionError.
_UNLOADABLE = (ValueError, TypeError, AttributeError, OverflowError, OSError, RuntimeError)


@dataclass(frozen=True)
class Problem:
    severity: str
    file: str
    message: str


@dataclass
class _Findings:
    root: Path
    problems: list[Problem] = field(default_factory=list)
    # Leads every message while one row of a JSONL file is being checked.
    row_prefix: str = ""

    def add(self, severity: str, path: Path, message: str) -> None:
        inside = path.is_relative_to(self.root)
        shown = path.relative_to(self.root).as_posix() if inside else str(path)
        self.problems.append(Problem(severity, shown, self.row_prefix + message))

    @contextlib.contextmanager
    def in_row(self, line_no: int | None) -> Iterator[None]:
        self.row_prefix = f"line {line_no}: " if line_no else ""
        try:
            yield
        finally:
            self.row_prefix = ""

    def read(self, path: Path) -> dict[str, Any] | None:
        """A TOML file's table, or None after reporting why it cannot be read."""
        try:
            return store._load_toml(path)
        except (ValueError, OSError, RecursionError) as exc:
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
        except _UNLOADABLE as exc:
            self.add(ERROR, path, str(exc))
            return None

    def wrong_types(
        self, table: dict[str, Any], expected: dict[str, type], path: Path, of: str = ""
    ) -> set[str]:
        """Report each value that is not of its key's type, and return those keys."""
        wrong = set()
        for key, kind in expected.items():
            if key not in table or isinstance(table[key], kind):
                continue
            if table[key] is None and key in _NULL_IS_LEFT_OUT:
                continue
            self.add(ERROR, path, f"{of}'{key}' must be {_TYPE_PHRASES[kind]}")
            wrong.add(key)
        return wrong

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
    the whole eval (the default config and grader, decisions, the warnings about hidden
    tests and workspaces) is checked whenever the eval loads, whatever else is reported.
    No check's command is run and no saved trial is read.
    """
    root = suite_dir.resolve()
    eval_toml = root / "eval.toml"
    if not os.path.isfile(eval_toml):
        raise FileNotFoundError(f"Missing eval.toml in {root}")
    found = _Findings(root)

    meta = found.read(eval_toml)
    if meta is not None:
        found.unknown_keys(meta, _EVAL_KEYS, eval_toml)
        found.parsed(eval_toml, meta, lambda raw, _path: store._suite_name(raw, root))

    _check_task_files(root, eval_toml, meta, found)

    config_files: dict[str, Path] = {}
    for path in sorted((root / "configs").glob("*.toml")):
        raw = found.read(path)
        if raw is None:
            continue
        found.unknown_keys(raw, _CONFIG_KEYS, path)
        wrong = found.wrong_types(raw, _CONFIG_TYPES, path)
        usable = {key: value for key, value in raw.items() if key not in wrong}
        cfg = found.parsed(path, usable, store._parse_config)
        if cfg is not None:
            found.named_once("config", cfg.name, path, config_files)
            _check_config(cfg, path, found)

    grader_files: dict[str, Path] = {}
    for path in sorted((root / "graders").glob("*.toml")):
        raw = found.read(path)
        if raw is None:
            continue
        grader = _check_grader_table(raw, path, found)
        if grader is not None:
            found.named_once("grader", grader.name, path, grader_files)

    try:
        suite = store.load_suite(root)
    except _UNLOADABLE as exc:
        # The file that stopped it has its own report above, unless the fault is one
        # that only loading the files together shows.
        if not any(problem.severity == ERROR for problem in found.problems):
            found.add(ERROR, eval_toml, str(exc))
    else:
        _check_whole_eval(suite, eval_toml, found)
    return sorted(found.problems, key=lambda problem: problem.severity != ERROR)


def _check_task_files(
    root: Path, eval_toml: Path, meta: dict[str, Any] | None, found: _Findings
) -> None:
    reported_before = len(found.problems)
    task_files: dict[str, Path] = {}
    any_task = False
    for path, line_no, raw in _task_tables(root, found):
        any_task = True
        with found.in_row(line_no):
            wrong = found.wrong_types(raw, _TASK_TYPES, path)
            if raw.get("name") is None:
                found.add(ERROR, path, "'name' is missing")
                continue
            if "name" in wrong:
                continue
            usable = {key: value for key, value in raw.items() if key not in wrong}
            task = found.parsed(path, usable, store._parse_task)
            if task is None:
                continue
            found.named_once("task", task.name, path, task_files)
            _check_task_paths(task, path, found)
            _check_task_key_spelling(task, raw, path, found)
    # A tasks folder or file that could not be read has said why there is no task.
    if not any_task and len(found.problems) == reported_before:
        if meta and meta.get("workspace"):
            found.add(
                WARNING,
                eval_toml,
                "the eval has no task yet: an agent proposes the first on its workspace",
            )
        else:
            found.add(ERROR, eval_toml, "the eval has no task, so there is nothing to run")


def _task_tables(
    root: Path, found: _Findings
) -> Iterator[tuple[Path, int | None, dict[str, Any]]]:
    """Each task's table with its file and, for a JSONL row, its line number."""
    tasks_dir = root / "tasks"
    try:
        names = sorted(os.listdir(tasks_dir))
    except FileNotFoundError:
        return
    except NotADirectoryError:
        found.add(ERROR, tasks_dir, "is not a folder, so it holds no task")
        return
    except OSError as exc:
        found.add(ERROR, tasks_dir, f"cannot be listed: {exc.strerror}")
        return
    for path in (tasks_dir / name for name in names):
        if path.suffix == ".toml":
            raw = found.read(path)
            if raw is not None:
                yield path, None, raw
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
                # ValueError also covers an integer with more digits than Python converts.
                except (ValueError, RecursionError) as exc:
                    found.add(ERROR, path, f"line {line_no}: not JSON: {exc}")
                    continue
                if isinstance(row, dict):
                    yield path, line_no, row
                else:
                    found.add(ERROR, path, f"line {line_no}: not a JSON object")


def _is_a_tree_in(repo: Path, ref: str) -> bool:
    try:
        # ls-tree takes `commit:folder` as `git archive` does; `<ref>^{tree}` does not.
        listed = _git(["ls-tree", "-d", ref], cwd=repo, check=False)
    except ValueError:
        return False
    except OSError:
        # No git to ask. The run will say so, and it is no fault of the eval's files.
        return True
    return listed.returncode == 0


def _ref_holds_the_eval(repo: Path, ref: str, eval_dir: Path) -> bool:
    """Whether a copy of `repo` at `ref` has any of the eval's files."""
    # The paths in the tree of `commit:folder` start at that folder.
    top = repo / ref.partition(":")[2]
    if not eval_dir.is_relative_to(top):
        return False
    try:
        listed = _git(
            ["ls-tree", ref, "--", eval_dir.relative_to(top).as_posix()], cwd=repo, check=False
        )
    except (ValueError, OSError):
        return False
    return bool(listed.stdout.strip())


def _check_task_paths(task: TaskSpec, path: Path, found: _Findings) -> None:
    if task.overlay is not None and not os.path.isdir(task.overlay):
        found.add(ERROR, path, f"overlay folder {task.overlay} is not there")
    if task.workspace is None:
        return
    source, ref = Path(task.workspace), None
    if not os.path.isdir(source) and "@" in task.workspace:
        repo, ref = task.workspace.rsplit("@", 1)
        source = Path(repo)
    if not os.path.isdir(source):
        found.add(ERROR, path, f"workspace folder {source} is not there")
        return
    if ref is not None and not _is_a_tree_in(source, ref):
        found.add(ERROR, path, f"workspace ref {ref!r} is not in the repository {source}")
        return
    if source != found.root and source not in found.root.parents:
        return
    if ref is None or _ref_holds_the_eval(source, ref, found.root):
        found.add(
            WARNING,
            path,
            f"the eval folder lies inside this task's workspace {source}, so every copy of "
            "the workspace holds the eval's files",
        )


def task_path_errors(root: Path, task: TaskSpec, path: Path) -> list[str]:
    """What `validate_suite` would refuse about the folders a task names."""
    found = _Findings(root)
    _check_task_paths(task, path, found)
    return [problem.message for problem in found.problems if problem.severity == ERROR]


def _check_task_key_spelling(
    task: TaskSpec, raw: dict[str, Any], path: Path, found: _Findings
) -> None:
    # Any other key sift does not read is the runner's own.
    unset = [key for key in _TASK_KEYS_LOST_SILENTLY if key not in raw]
    for key in sorted(task.extra):
        close = difflib.get_close_matches(key, unset, n=1, cutoff=0.8)
        if close:
            found.add(
                WARNING,
                path,
                f"key {key!r} is not one sift reads, and the task sets no {close[0]!r}: "
                "is it misspelt?",
            )


def _program_problem(program: Path, what: str) -> str | None:
    if not os.path.exists(program):
        return f"{what} {program} is not there"
    if not os.path.isfile(program):
        return f"{what} {program} is not a file"
    if not os.access(program, os.X_OK):
        return f"{what} {program} is not executable"
    return None


def _command_problem(command: str, what: str) -> str | None:
    """Why the program a command line starts with cannot be run, or None.

    A bare name is looked up on PATH when the command runs, perhaps inside a sandbox, so
    only a program given as a path is checked.
    """
    try:
        tokens = command_words(command)
    except ValueError as exc:
        return f"{what} {command!r} is not a command line: {exc}"
    if not tokens or not is_given_as_path(tokens[0]):
        return None
    return _program_problem(Path(tokens[0]), what)


def _check_config(cfg: ConfigSpec, path: Path, found: _Findings) -> None:
    messages = (
        _command_problem(cfg.runner, "runner") if cfg.runner else None,
        _program_problem(cfg.sandbox, "sandbox") if cfg.sandbox else None,
    )
    for message in messages:
        if message:
            found.add(ERROR, path, message)
    # "auto" and "none" are compared as written, the parser names without case.
    parser = cfg.trace_parser
    if parser not in ("auto", "none") and parser.lower().strip() not in KNOWN_PARSERS:
        accepted = ", ".join(("auto", "none", *KNOWN_PARSERS))
        found.add(ERROR, path, f"'trace_parser' {parser!r} is not one of: {accepted}")


def _check_grader_table(raw: dict[str, Any], path: Path, found: _Findings) -> GraderSpec | None:
    if raw.get("allow_unknown_keys") is not True:
        found.unknown_keys(raw, _GRADER_KEYS, path)
    # The parser would report this again, or a grader with no checks once it is dropped.
    if found.wrong_types(raw, {"checks": list}, path):
        return None
    _check_raw_check_types(raw, path, found)
    grader = found.parsed(path, raw, store._parse_grader)
    if grader is not None:
        _check_checks(grader, path, found)
    return grader


def grader_from_text(text: str, path: Path) -> tuple[GraderSpec | None, list[Problem]]:
    """The grader that `path` would hold with this text, and what is wrong with it.

    `path` is only named and resolved against. It is neither read nor written.
    """
    found = _Findings(path.parent.parent)
    try:
        raw = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError) as exc:
        found.add(ERROR, path, f"does not parse as TOML: {exc}")
        return None, found.problems
    return _check_grader_table(raw, path, found), found.problems


def intent_problems(text: str, suite: SuiteSpec) -> list[Problem]:
    """What is wrong with the headings of an intent.md that holds `text`."""
    found = _Findings(suite.root_dir)
    _check_intent_headings(text, sorted(suite.tasks), suite.root_dir / INTENT_FILE, found)
    return found.problems


def _check_raw_check_types(raw: dict[str, Any], path: Path, found: _Findings) -> None:
    for entry in raw.get("checks", []):
        # An exec script or a registered checker reads its own options, under any type.
        if isinstance(entry, dict) and entry.get("type") == "diff_guard":
            label = entry.get("name") or entry.get("type")
            keys = ("immutable_paths", "required_paths", "extra_patterns", "allow_patterns")
            lists = dict.fromkeys(keys, list)
            found.wrong_types(entry, lists, path, of=f"check {label!r}: ")


def _check_checks(grader: GraderSpec, path: Path, found: _Findings) -> None:
    if not grader.checks:
        found.add(ERROR, path, "has no checks, so no trial graded with it can pass")
    for check in grader.checks:
        if check.type in store._DEFAULT_LAYERS:
            _check_command_and_options(check, path, found)
            continue
        # Registered by the caller's code in this process; its options are its own.
        if is_known_check_type(check.type):
            continue
        close = difflib.get_close_matches(check.type, list(store._DEFAULT_LAYERS), n=1)
        hint = f" (did you mean {close[0]!r}?)" if close else ""
        found.add(
            ERROR,
            path,
            f"check {check.name!r} has type {check.type!r}, which sift does not have{hint}",
        )


def is_known_check_type(check_type: str) -> bool:
    return check_type in store._DEFAULT_LAYERS or check_type in checkers._REGISTRY


def _check_command_and_options(check: CheckSpec, path: Path, found: _Findings) -> None:
    named = f"check {check.name!r}"
    if check.type in _CHECKS_WITH_A_COMMAND:
        cmd = check.config.get("cmd")
        if not isinstance(cmd, str) or not cmd.strip():
            found.add(ERROR, path, f"{named} needs 'cmd' as a non-empty string")
        elif check.type == "exec":
            message = _command_problem(cmd, f"the script of {named},")
            if message:
                found.add(ERROR, path, message)
    if check.type == "own_tests":
        test_paths = check.config.get("test_paths")
        if not isinstance(test_paths, list) or not test_paths:
            found.add(ERROR, path, f"{named} needs 'test_paths' as a list of globs")
    if check.type in ("test_truth", "own_tests"):
        framework = check.config.get("framework")
        if not isinstance(framework, str) or framework.strip().lower() not in _TEST_FRAMEWORKS:
            accepted = ", ".join(_TEST_FRAMEWORKS)
            found.add(ERROR, path, f"{named} needs 'framework' as one of: {accepted}")
    # An exec check's options belong to its script, which may not read them as Python
    # regular expressions.
    if check.type == "exec":
        return
    if check.type == "output":
        for key in ("contains", "not_contains"):
            if not isinstance(check.config.get(key, ""), (str, list)):
                found.add(ERROR, path, f"{named}: {key!r} must be a string or a list of strings")
    if check.type == "decision_model":
        shown = check.config.get("state_fields", [])
        if not isinstance(shown, list):
            found.add(ERROR, path, f"{named}: 'state_fields' must be a list")
        elif unknown := [str(name) for name in shown if name not in STATE_FIELDS]:
            found.add(
                ERROR,
                path,
                f"{named}: 'state_fields' names {', '.join(unknown)}, which no judge is "
                f"shown. There are: {', '.join(STATE_FIELDS)}",
            )
    if check.type == "diff_guard" and "anti_cheat" not in check.config:
        unread = [
            key
            for key in ("extra_patterns", "allow_patterns", "text_paths")
            if check.config.get(key)
        ]
        if unread:
            found.add(
                ERROR, path, f"{named} reads {', '.join(unread)} only with anti_cheat = true"
            )
    for key, value in check.config.items():
        patterns: list[Any] = []
        if key.endswith("regex"):
            patterns = [value]
        elif check.type == "diff_guard" and key in ("extra_patterns", "allow_patterns"):
            patterns = value if isinstance(value, list) else []
        for pattern in patterns:
            try:
                re.compile(str(pattern))
            except (re.error, OverflowError, RecursionError) as exc:
                found.add(ERROR, path, f"{named}: {key!r} does not compile: {exc}")


def _check_whole_eval(suite: SuiteSpec, eval_toml: Path, found: _Findings) -> None:
    for key, name, have, kind in (
        ("default_config", suite.default_config, suite.configs, "config"),
        ("default_grader", suite.default_grader, suite.graders, "grader"),
    ):
        if name not in have:
            there = ", ".join(sorted(have)) or "none"
            found.add(ERROR, eval_toml, f"{key} {name!r} names no {kind}; the eval has: {there}")

    _check_decisions(suite, found)
    _check_intent(suite, found)
    _check_known_runs(suite, found)

    grader = suite.graders.get(suite.default_grader)
    if grader is None:
        return
    _check_workspaces_for_checks(suite, grader, eval_toml, found)

    hidden = sorted(task.name for task in suite.tasks.values() if task.overlay is not None)
    unsandboxed = sorted(cfg.name for cfg in suite.configs.values() if cfg.sandbox is None)
    if not hidden or not unsandboxed:
        return
    overlays = [task.overlay for task in suite.tasks.values() if task.overlay is not None]
    if not grader.guards_overlays(suite.root_dir, overlays):
        found.add(
            WARNING,
            grader.source_path or eval_toml,
            f"hidden tests of {', '.join(hidden)} can be opened by an agent run under "
            f"{', '.join(unsandboxed)}, which has no sandbox, and this grader has no "
            "overlay_guard check, so such a trial can still pass",
        )


def _check_decisions(suite: SuiteSpec, found: _Findings) -> None:
    decisions_dir = suite.root_dir / "decisions"
    # load_decisions skips what is not a file, and never looks for a grader that is not there.
    for path in sorted(decisions_dir.glob("*")):
        if path.suffix not in (".toml", ".json"):
            continue
        if path.stem not in suite.graders:
            found.add(
                WARNING, path, f"there is no grader {path.stem!r}, so sift never reads this"
            )
        elif not os.path.isfile(path):
            found.add(WARNING, path, "is not a file, so sift never reads it")

    for grader_name in sorted(suite.graders):
        try:
            _, stale = load_decisions(suite, grader_name)
        except (DecisionsFileError, OSError, RecursionError) as exc:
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


def _check_known_runs(suite: SuiteSpec, found: _Findings) -> None:
    for path in known_run_files(suite.root_dir):
        raw = found.read(path)
        if raw is None:
            continue
        found.unknown_keys(raw, KNOWN_KEYS, path)
        known = found.parsed(path, raw, parse_known_run)
        if known is None:
            continue
        if known.task not in suite.tasks:
            found.add(ERROR, path, f"the eval has no task {known.task!r}")
        if not os.path.isfile(known.folder / "run.json"):
            found.add(ERROR, path, "there is no run.json beside it, so there is no trial to grade")
        grader = suite.graders.get(known.grader or suite.default_grader)
        if grader is None:
            if known.grader:
                found.add(ERROR, path, f"the eval has no grader {known.grader!r}")
            continue
        for name in sorted(known.checks.keys() - {check.name for check in grader.checks}):
            found.add(ERROR, path, f"grader {grader.name!r} has no check {name!r}")


def _check_intent(suite: SuiteSpec, found: _Findings) -> None:
    """Warn about an intent.md whose sections would not reach the tasks they are meant for.

    An error only for a judge that is to be shown the intent of a task that has none.
    """
    for grader in suite.graders.values():
        for check in grader.checks:
            without = sorted(task.name for task in suite.tasks.values() if not task.intent)
            if without and shows_intent(check):
                found.add(
                    ERROR,
                    grader.source_path or suite.root_dir / INTENT_FILE,
                    f"check {check.name!r} shows the judge the intent, and {INTENT_FILE} has "
                    f"no text for {', '.join(without)}, so it ends in an error there",
                )
    # The names as listed: on macOS and Windows, opening "intent.md" also finds "Intent.md".
    names = [name for name in os.listdir(suite.root_dir) if name.lower() == INTENT_FILE]
    if INTENT_FILE not in names:
        for name in names:
            found.add(
                WARNING,
                suite.root_dir / name,
                f"the file for an eval's intent is named {INTENT_FILE}, and Linux does not "
                "find it under this name",
            )
        return
    path = suite.root_dir / INTENT_FILE
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        found.add(WARNING, path, f"cannot be read as UTF-8 text: {exc}")
        return
    _check_intent_headings(text, sorted(suite.tasks), path, found)


def _check_intent_headings(text: str, tasks: list[str], path: Path, found: _Findings) -> None:
    headings, open_fence_line = markdown_headings(text)
    section_lines: dict[str, int] = {}
    for line_no, marker, name in headings:
        problem = None
        if marker != "##":
            if name in tasks:
                problem = f"this heading does not start a section for the task; write '## {name}'"
        elif name not in tasks:
            close = difflib.get_close_matches(name, tasks, n=1)
            hint = f" (did you mean {close[0]!r}?)" if close else ""
            problem = (
                f"the heading {name!r} names no task{hint}, so its text applies to no task; "
                "a heading that is not a task's name takes ### or more"
            )
        elif name in section_lines:
            problem = f"task {name!r} has a section at line {section_lines[name]} too; both apply"
        else:
            section_lines[name] = line_no
        if problem:
            with found.in_row(line_no):
                found.add(WARNING, path, problem)
    if open_fence_line:
        with found.in_row(open_fence_line):
            found.add(
                WARNING, path, "this code block is never closed, so no heading after it counts"
            )


def _check_workspaces_for_checks(
    suite: SuiteSpec, grader: GraderSpec, eval_toml: Path, found: _Findings
) -> None:
    tasks = sorted(task.name for task in suite.tasks.values() if task.workspace is None)
    checks = [
        check.name
        for check in grader.checks
        if check.needs_workspace or check.type == "own_tests"
    ]
    if tasks and checks:
        found.add(
            WARNING,
            grader.source_path or eval_toml,
            f"no 'workspace' in task {', '.join(tasks)}, and check {', '.join(checks)} needs "
            "one, so such a trial ends in an error at grading",
        )
