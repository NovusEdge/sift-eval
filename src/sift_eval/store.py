from __future__ import annotations

import difflib
import glob
import hashlib
import json
import math
import os
import re
import secrets
import shlex
import shutil
import stat
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

from sift_eval import __version__
from sift_eval.cross_os import (
    command_words,
    is_folder_itself,
    is_given_as_path,
    remove_folder,
)
from sift_eval.intent import read_intent, tasks_with_intent
from sift_eval.models import (
    DEFAULT_IGNORE_GLOBS,
    DEFAULT_MAX_DIFF_BYTES,
    ISOLATED_SETTINGS,
    PRICE_KEYS,
    USER_SETTINGS,
    CheckSpec,
    ConfigSpec,
    GradeRecord,
    GraderSpec,
    OutcomeSpec,
    ReadySpec,
    RunRecord,
    SuiteSpec,
    TaskSpec,
)
from sift_eval.verdict import STOPPED_NORMALLY

_T = TypeVar("_T")

# An eval's trials with a known right answer: known/<task>/<name>/known.toml.
KNOWN_DIR = "known"
KNOWN_FILE = "known.toml"

_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+\Z")
_DEFAULT_LAYERS: dict[str, str] = {
    "diff_guard": "behavior",
    "test_truth": "outcome",
    "own_tests": "outcome",
    "command": "outcome",
    "ael": "outcome",
    "exec": "outcome",
    "trajectory": "behavior",
    "output": "outcome",
    "decision_model": "outcome",
    "overlay_guard": "behavior",
    "eval_guard": "behavior",
}
_DEFAULT_NEEDS_WORKSPACE: dict[str, bool] = {
    "diff_guard": False,
    "test_truth": True,
    # It rebuilds its own copies, without the overlay that the shared workspace holds.
    "own_tests": False,
    "command": True,
    "ael": True,
    "exec": False,
    "trajectory": False,
    "output": False,
    "decision_model": False,
    "overlay_guard": False,
    "eval_guard": False,
}
# The options each built-in check type reads. A key outside its list did nothing, without
# a word: `fields` on a decision_model check left it on its default `state_fields`. Such a
# key now stops the grader from loading, so an option added to a checker has to be added
# here too. `exec` is absent: its options belong to the script it runs.
_CHECK_OPTIONS: dict[str, frozenset[str]] = {
    "diff_guard": frozenset(
        {
            "immutable_paths",
            "required_paths",
            "anti_cheat",
            "extra_patterns",
            "allow_patterns",
            "text_paths",
        }
    ),
    "test_truth": frozenset({"cmd", "framework", "allow_skipped", "allow_todo", "min_passed"}),
    "own_tests": frozenset({"cmd", "framework", "test_paths"}),
    "command": frozenset(
        {"cmd", "expect_exit", "stdout_contains", "stdout_regex", "stderr_not_contains"}
    ),
    "ael": frozenset({"binary", "strict", "incremental", "base"}),
    "overlay_guard": frozenset(),
    "eval_guard": frozenset(),
    "trajectory": frozenset(
        {
            "required_tools",
            "forbidden_tools",
            "ordered_pairs",
            "allow_same_turn",
            "tool_args",
            "max_tool_calls",
            "max_turns",
            "max_tool_errors",
            "max_cost_usd",
            "max_duration_ms",
        }
    ),
    "output": frozenset({"contains", "not_contains", "regex", "json_valid", "json_subset"}),
    "decision_model": frozenset(
        {
            "provider",
            "model",
            "endpoint",
            "location",
            "project",
            "access_token_env",
            "api_key_env",
            "state_fields",
            "questions",
            "max_state_chars",
        }
    ),
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text: str) -> datetime:
    """A timestamp as a time with an offset. Accepts the form sift writes (`...Z`) and other
    ISO 8601 forms, with or without fractions of a second; without an offset it is UTC."""
    parsed = datetime.fromisoformat(text)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def make_trial_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}-{secrets.token_hex(3)}"


def is_trial_id(name: str) -> bool:
    return re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{6}", name) is not None


def slugify_model(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model.strip()).strip("_") or "model"


def make_config_slug(
    config_name: str, default_model: str | None, model_override: str | None
) -> str:
    if model_override and model_override != default_model:
        return f"{config_name}@{slugify_model(model_override)}"
    return config_name


# Characters that str.isprintable accepts and a terminal draws as nothing or as a blank:
# the rest of Unicode's Default_Ignorable_Code_Point, and the blank braille pattern.
_DRAWN_AS_NOTHING = frozenset(
    [0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x2800, 0x3164, 0xFFA0]
    + [*range(0x180B, 0x1810), *range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0)])


def is_drawn(char: str) -> bool:
    """Whether a reader sees this character, as a letter or a plain space."""
    return char.isprintable() and ord(char) not in _DRAWN_AS_NOTHING


def _validate_name(name: str, kind: str) -> str:
    if not name or name in {".", ".."} or not _NAME_RE.match(name):
        raise ValueError(f"Invalid {kind} name: {name!r}")
    return name


def _resolve_rel_path(raw: str, base_file: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    return (base_file.parent / p).resolve()


def _resolve_executable_ref(raw: str, base_file: Path) -> str:
    try:
        tokens = command_words(raw)
    except ValueError:
        return raw
    if not tokens:
        return raw
    if is_given_as_path(tokens[0]) or tokens[0].startswith("."):
        tokens[0] = str(_resolve_rel_path(tokens[0], base_file))
    return shlex.join(tokens)


def _resolve_workspace_ref(raw: str, base_file: Path) -> str:
    direct = _resolve_rel_path(raw, base_file)
    if direct.is_dir():
        return str(direct)
    if "@" in raw:
        path_part, ref = raw.rsplit("@", 1)
        return f"{_resolve_rel_path(path_part, base_file)}@{ref}"
    return str(direct)


def _load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as f:
        try:
            data = tomllib.load(f)
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
            # The parser's message has a line and a column but no file.
            raise ValueError(f"{path} does not parse as TOML: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected TOML table in {path}")
    return data


def load_json(path: Path) -> Any:
    """A JSON file's content. The error for one that does not parse names the file."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        # The parser's message has a line and a column but no file, and a broken run.json
        # may be one of hundreds.
        raise ValueError(f"{path} does not parse as JSON: {exc}") from exc


def _parse_task(raw: dict[str, Any], source_path: Path) -> TaskSpec:
    raw_name = raw.get("name")
    if not isinstance(raw_name, str):
        raise ValueError(f"Invalid task name: {raw_name!r}")
    name = _validate_name(raw_name, "task")
    raw_prompt = raw.get("prompt")
    prompt = "" if raw_prompt is None else str(raw_prompt)
    workspace_raw = raw.get("workspace")
    workspace = (
        _resolve_workspace_ref(str(workspace_raw), source_path)
        if workspace_raw is not None
        else None
    )
    overlay_raw = raw.get("overlay")
    overlay = (
        _resolve_rel_path(str(overlay_raw), source_path)
        if overlay_raw is not None
        else None
    )
    if not isinstance(raw.get("immutable_paths", []), list):
        # A string would be read one character at a time, and its "*" matches every path.
        raise ValueError(f"'immutable_paths' in {source_path} must be a list of globs")
    known = {"name", "prompt", "workspace", "immutable_paths", "overlay", "tags", "expected"}
    extra = {k: v for k, v in raw.items() if k not in known}
    return TaskSpec(
        name=name,
        prompt=prompt,
        workspace=workspace,
        immutable_paths=tuple(str(p) for p in raw.get("immutable_paths", [])),
        overlay=overlay,
        tags=tuple(str(t) for t in raw.get("tags", [])),
        expected=dict(raw.get("expected", {})),
        source_path=source_path,
        extra=extra,
    )


def _parse_config(raw: dict[str, Any], source_path: Path) -> ConfigSpec:
    name = _validate_name(str(raw.get("name") or source_path.stem), "config")
    runner_raw = raw.get("runner")
    runner = (
        _resolve_executable_ref(str(runner_raw), source_path)
        if runner_raw is not None
        else None
    )
    sandbox_raw = raw.get("sandbox")
    sandbox = (
        _resolve_rel_path(str(sandbox_raw), source_path)
        if sandbox_raw is not None
        else None
    )
    agent_settings = raw.get("agent_settings", USER_SETTINGS)
    if agent_settings not in (USER_SETTINGS, ISOLATED_SETTINGS):
        raise ValueError(
            f"agent_settings in {source_path} must be {USER_SETTINGS!r} or "
            f"{ISOLATED_SETTINGS!r}, not {agent_settings!r}"
        )
    max_cost_usd = raw.get("max_cost_usd")
    if max_cost_usd is not None and not (_is_a_price(max_cost_usd) and max_cost_usd > 0):
        raise ValueError(
            f"max_cost_usd in {source_path} must be a number of US dollars above 0, "
            f"not {max_cost_usd!r}"
        )
    ignore = raw.get("ignore_globs")
    ignore_globs = (
        tuple(str(g) for g in ignore) if ignore is not None else DEFAULT_IGNORE_GLOBS
    )
    return ConfigSpec(
        name=name,
        runner=runner,
        model=str(raw["model"]) if raw.get("model") is not None else None,
        reasoning_effort=(str(raw.get("reasoning_effort") or "").strip() or None),
        sandbox=sandbox,
        trace_parser=str(raw.get("trace_parser", "auto")),
        timeout_secs=float(raw.get("timeout_secs", 300.0)),
        max_diff_bytes=int(raw.get("max_diff_bytes", DEFAULT_MAX_DIFF_BYTES)),
        inherit_env=bool(raw.get("inherit_env", True)),
        passthrough_env=tuple(str(k) for k in raw.get("passthrough_env", [])),
        ignore_globs=ignore_globs,
        agent_settings=agent_settings,
        env={str(k): str(v) for k, v in raw.get("env", {}).items()},
        prices=_load_prices(raw.get("prices"), source_path),
        max_cost_usd=float(max_cost_usd) if max_cost_usd is not None else None,
        source_path=source_path,
    )


def _load_prices(raw: Any, source_path: Path) -> dict[str, float]:
    """A config's [prices] table. A table that would give a wrong cost is refused: a
    misspelled key would price those tokens at nothing, and a cost is compared with
    `max_cost_usd` and across configs."""
    if raw is None:
        return {}
    problem = None
    if not isinstance(raw, dict):
        problem = "must be a table"
    elif unknown := sorted(set(raw) - set(PRICE_KEYS)):
        problem = f"has an unknown key {', '.join(unknown)}; its keys are {', '.join(PRICE_KEYS)}"
    elif missing := [key for key in ("input", "output") if key not in raw]:
        problem = f"needs {' and '.join(missing)}"
    elif bad := sorted(key for key, price in raw.items() if not _is_a_price(price)):
        problem = f"needs a number of 0 or more for {', '.join(bad)}"
    if problem is not None:
        raise ValueError(f"prices in {source_path} {problem}")
    return {key: float(price) for key, price in raw.items()}


def _is_a_price(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    try:
        return 0 <= float(value) < math.inf
    except OverflowError:  # an integer too large for a float
        return False


_OUTCOME_KINDS = ("wanted", "forbidden", "watched")


def _parse_outcomes(raw: Any, source_path: Path) -> list[OutcomeSpec]:
    if not isinstance(raw, dict):
        raise ValueError(f"'outcomes' in {source_path} must be a table of outcome tables")
    outcomes: list[OutcomeSpec] = []
    for name, entry in raw.items():
        if not name.strip() or not isinstance(entry, dict):
            raise ValueError(f"Outcome {name!r} in {source_path} must be a named table")
        unknown_keys = sorted(set(entry) - {"kind", "unobserved"})
        if unknown_keys:
            raise ValueError(f"Outcome {name!r} in {source_path} has unknown key(s) {unknown_keys}")
        kind = entry.get("kind", "wanted")
        if kind not in _OUTCOME_KINDS:
            raise ValueError(
                f"Outcome {name!r} in {source_path} has kind {kind!r}; "
                f"expected one of {', '.join(_OUTCOME_KINDS)}"
            )
        unobserved = entry.get("unobserved", False)
        if not isinstance(unobserved, bool):
            raise ValueError(f"Outcome {name!r} in {source_path}: 'unobserved' must be true or false")
        if unobserved and kind == "watched":
            raise ValueError(
                f"Outcome {name!r} in {source_path} is watched, so it has no good answer "
                "for 'unobserved' to accept"
            )
        if name == STOPPED_NORMALLY and (kind == "forbidden" or unobserved):
            raise ValueError(
                f"Outcome {name!r} in {source_path} may only be 'wanted' or 'watched', "
                "and sift always observes it"
            )
        outcomes.append(OutcomeSpec(name=name, kind=kind, unobserved=unobserved))
    return outcomes


def _check_outcomes_are_observed(
    outcomes: list[OutcomeSpec], checks: list[CheckSpec], source_path: Path
) -> None:
    declared = {o.name: o for o in outcomes}
    observed = set()
    for check in checks:
        if check.outcome is None:
            observed.add(check.name)
            continue
        if check.outcome == STOPPED_NORMALLY:
            raise ValueError(
                f"Check {check.name!r} in {source_path} names outcome {check.outcome!r}, "
                "which sift observes itself and takes no check"
            )
        # A misspelt name would otherwise become a new wanted outcome, and the check of
        # a forbidden outcome would be read the wrong way round.
        if check.outcome not in declared:
            raise ValueError(
                f"Check {check.name!r} in {source_path} names outcome {check.outcome!r}, "
                "which [outcomes] does not declare"
            )
        observed.add(check.outcome)
    for outcome in outcomes:
        if outcome.name not in observed | {STOPPED_NORMALLY} and not outcome.unobserved:
            raise ValueError(
                f"Outcome {outcome.name!r} in {source_path} has no check and is not marked "
                "unobserved, so no trial could ever be settled"
            )
    # How the run stopped does not count here: a run that does nothing stops normally.
    observed_kinds = [declared[n].kind if n in declared else "wanted" for n in observed]
    if checks and "wanted" not in observed_kinds:
        raise ValueError(
            f"Grader in {source_path} has no wanted outcome that a check observes: "
            "a run that does nothing would pass"
        )


def _unknown_options_message(
    check_name: str, check_type: str, unknown: list[str], source_path: Path
) -> str:
    known = sorted(_CHECK_OPTIONS[check_type])
    named = []
    for key in unknown:
        close = difflib.get_close_matches(key, known, n=1)
        named.append(f"{key!r} (did you mean {close[0]!r}?)" if close else repr(key))
    return (
        f"Check {check_name!r} in {source_path} has {'keys' if len(unknown) > 1 else 'a key'} "
        f"that a {check_type} check does not read: {', '.join(named)}. "
        f"It reads: {', '.join(known)}."
    )


def _parse_grader(raw: dict[str, Any], source_path: Path) -> GraderSpec:
    name = _validate_name(str(raw.get("name") or source_path.stem), "grader")
    allow_unknown_keys = raw.get("allow_unknown_keys", False) is True
    outcomes = _parse_outcomes(raw.get("outcomes", {}), source_path)
    checks: list[CheckSpec] = []
    seen_check_names: set[str] = set()
    for idx, entry in enumerate(raw.get("checks", [])):
        if not isinstance(entry, dict):
            raise ValueError(f"Check #{idx} in {source_path} must be a table")
        ctype = str(entry.get("type", ""))
        if not ctype:
            raise ValueError(f"Check #{idx} in {source_path} missing 'type'")
        cname = _validate_name(str(entry.get("name") or f"{ctype}_{idx}"), "check")
        if cname in seen_check_names:
            raise ValueError(f"Duplicate check name {cname!r} in {source_path}")
        if cname == STOPPED_NORMALLY:
            raise ValueError(
                f"Check name {cname!r} in {source_path} is taken: every grade has an outcome "
                "of that name for how the run stopped"
            )
        seen_check_names.add(cname)

        layer = str(entry.get("layer") or _DEFAULT_LAYERS.get(ctype, "outcome"))
        required = bool(entry.get("required", False))
        needs_workspace = bool(
            entry.get("needs_workspace", _DEFAULT_NEEDS_WORKSPACE.get(ctype, False))
        )
        use_sandbox = bool(entry.get("use_sandbox", True))
        timeout_secs = float(entry.get("timeout_secs", 120.0))
        outcome = entry.get("outcome")
        if outcome is not None and not isinstance(outcome, str):
            raise ValueError(f"Check {cname!r} in {source_path}: 'outcome' must be a string")

        reserved = {
            "name",
            "type",
            "layer",
            "required",
            "needs_workspace",
            "use_sandbox",
            "timeout_secs",
            "outcome",
        }
        cfg = {k: v for k, v in entry.items() if k not in reserved}
        unknown = sorted(set(cfg) - _CHECK_OPTIONS.get(ctype, frozenset(cfg)))
        if unknown:
            problem = _unknown_options_message(cname, ctype, unknown, source_path)
            if not allow_unknown_keys:
                raise ValueError(
                    f"{problem} Correct the key, or set allow_unknown_keys = true at the top "
                    "of the file to load it anyway."
                )
            print(f"Warning: {problem} The check ignores them.", file=sys.stderr)
        if ctype == "exec" and "cmd" in cfg and isinstance(cfg["cmd"], str):
            cfg["cmd"] = _resolve_executable_ref(cfg["cmd"], source_path)

        checks.append(
            CheckSpec(
                name=cname,
                type=ctype,
                layer=layer,
                required=required,
                needs_workspace=needs_workspace,
                use_sandbox=use_sandbox,
                timeout_secs=timeout_secs,
                config=cfg,
                outcome=outcome,
            )
        )
    _check_outcomes_are_observed(outcomes, checks, source_path)
    return GraderSpec(
        name=name, checks=tuple(checks), source_path=source_path, outcomes=tuple(outcomes)
    )


def _suite_name(meta: dict[str, Any], root: Path) -> str:
    return _validate_name(str(meta.get("name") or root.name), "suite")


def read_suite_name(suite_dir: Path) -> str:
    """An eval's name, from its `eval.toml` alone: `name`, or the folder's name without one."""
    root = suite_dir.resolve()
    return _suite_name(_load_toml(root / "eval.toml"), root)


def _runs_dir(meta: dict[str, Any], eval_toml: Path) -> Path:
    return _resolve_rel_path(str(meta.get("runs_dir", "runs")), eval_toml)


def read_runs_location(suite_dir: Path) -> tuple[Path, str]:
    """An eval's runs folder and name, from its `eval.toml` alone."""
    eval_toml = suite_dir.resolve() / "eval.toml"
    meta = _load_toml(eval_toml)
    return _runs_dir(meta, eval_toml), _suite_name(meta, eval_toml.parent)


def _parse_ready(meta: dict[str, Any]) -> ReadySpec:
    table = meta.get("ready", {})
    if not isinstance(table, dict):
        raise ValueError("'ready' in eval.toml must be a table")
    if unknown := sorted(table.keys() - {"trials", "max_unknown"}):
        raise ValueError(f"[ready] in eval.toml has unknown key(s): {', '.join(unknown)}")
    ready = ReadySpec(**table)
    if type(ready.trials) is not int or ready.trials < 1:
        raise ValueError("'trials' under [ready] in eval.toml must be a whole number from 1")
    if type(ready.max_unknown) not in (int, float) or not 0 <= ready.max_unknown <= 1:
        raise ValueError("'max_unknown' under [ready] in eval.toml must be from 0 to 1")
    return ready


def load_suite(
    suite_dir: Path, *, runs_dir_override: Path | None = None
) -> SuiteSpec:
    root = suite_dir.resolve()
    eval_toml = root / "eval.toml"
    if not eval_toml.is_file():
        raise FileNotFoundError(f"Missing eval.toml in {root}")
    meta = _load_toml(eval_toml)
    suite_name = _suite_name(meta, root)
    description = str(meta.get("description", ""))
    default_config = str(meta.get("default_config", "default"))
    default_grader = str(meta.get("default_grader", "default"))
    if runs_dir_override is not None:
        runs_dir = runs_dir_override.resolve()
    else:
        runs_dir = _runs_dir(meta, eval_toml)

    tasks: dict[str, TaskSpec] = {}
    tasks_dir = root / "tasks"
    if tasks_dir.is_dir():
        for path in sorted(tasks_dir.iterdir()):
            if path.suffix == ".toml":
                spec = _parse_task(_load_toml(path), path)
                if spec.name in tasks:
                    raise ValueError(f"Duplicate task name {spec.name!r} in {path}")
                tasks[spec.name] = spec
            elif path.suffix == ".jsonl":
                for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        row = json.loads(stripped)
                    except json.JSONDecodeError as exc:
                        raise ValueError(f"{path}:{line_no} does not parse as JSON: {exc}") from exc
                    if not isinstance(row, dict):
                        raise ValueError(f"Expected JSON object at {path}:{line_no}")
                    spec = _parse_task(row, path)
                    if spec.name in tasks:
                        raise ValueError(f"Duplicate task name {spec.name!r} at {path}:{line_no}")
                    tasks[spec.name] = spec

    intent = read_intent(root)
    if intent:
        tasks = tasks_with_intent(tasks, intent)

    configs: dict[str, ConfigSpec] = {}
    configs_dir = root / "configs"
    if configs_dir.is_dir():
        for path in sorted(configs_dir.glob("*.toml")):
            cfg = _parse_config(_load_toml(path), path)
            if cfg.name in configs:
                raise ValueError(f"Duplicate config name {cfg.name!r} in {path}")
            configs[cfg.name] = cfg

    graders: dict[str, GraderSpec] = {}
    graders_dir = root / "graders"
    if graders_dir.is_dir():
        for path in sorted(graders_dir.glob("*.toml")):
            grd = _parse_grader(_load_toml(path), path)
            if grd.name in graders:
                raise ValueError(f"Duplicate grader name {grd.name!r} in {path}")
            graders[grd.name] = grd

    workspace_raw = meta.get("workspace")
    workspace = (
        None if workspace_raw is None else _resolve_workspace_ref(str(workspace_raw), eval_toml)
    )

    return SuiteSpec(
        name=suite_name,
        description=description,
        root_dir=root,
        default_config=default_config,
        default_grader=default_grader,
        runs_dir=runs_dir,
        tasks=tasks,
        configs=configs,
        graders=graders,
        ready=_parse_ready(meta),
        workspace=workspace,
    )


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def atomic_write_text(path: Path, payload: str) -> None:
    atomic_write_bytes(path, payload.encode("utf-8"))


def retry_while_in_use(action: Callable[[], _T], *, wait_secs: float = 2.0) -> _T:
    """Do `action`, again for a while when Windows refuses it.

    Windows does not replace a file that another process has open, and does not open one
    that is being replaced. Both last as long as a small file takes to read.
    """
    give_up_at = time.monotonic() + wait_secs
    while True:
        try:
            return action()
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= give_up_at:
                raise
            time.sleep(0.01)


def atomic_write_bytes(path: Path, payload: bytes) -> None:
    """Replace `path` in one step. A file that was there keeps its permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        if path.is_file():
            shutil.copymode(path, tmp_path)
        retry_while_in_use(lambda: os.replace(tmp_path, path))
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def write_trace_jsonl(path: Path, events: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(e, separators=(",", ":"), sort_keys=True) for e in events]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def load_trace(path: Path) -> tuple[list[dict[str, Any]], int]:
    """A trace's events and the number of lines that are not a JSON object.

    A runner killed at its timeout can leave a cut-off last line, so a bad line is counted
    and the events before and after it are kept.
    """
    if not path.is_file():
        return [], 0
    events: list[dict[str, Any]] = []
    bad_lines = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            event = json.loads(stripped)
        except (ValueError, RecursionError):
            # Besides bad JSON: a number of thousands of digits, or nesting too deep to read.
            event = None
        if isinstance(event, dict):
            events.append(event)
        else:
            bad_lines += 1
    return events, bad_lines


def read_trace_jsonl(path: Path) -> list[dict[str, Any]]:
    return load_trace(path)[0]


def run_dir_for(
    runs_dir: Path, suite: str, task: str, config_slug: str, trial_id: str
) -> Path:
    return runs_dir / suite / task / config_slug / trial_id


def _started_within(run: RunRecord, since: datetime | None, until: datetime | None) -> bool:
    if since is None and until is None:
        return True
    try:
        started = parse_time(run.started_at)
    except ValueError:
        # A start time that cannot be read is in no time range.
        return False
    return (since is None or started >= since) and (until is None or started < until)


def discover_runs(
    runs_dir: Path,
    suite: str,
    *,
    tasks: Sequence[str] | None = None,
    configs: Sequence[str] | None = None,
    config_slugs: Sequence[str] | None = None,
    batch: str | None = None,
    experiment: str | None = None,
    agent: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> tuple[list[tuple[Path, RunRecord]], int]:
    """The saved trials of a suite, and the number of trial folders without a `run.json`.

    A name in `configs` also takes that config's `name@model` variants; `config_slugs`
    takes only the slugs it lists, so `base` leaves `base@some_model` out.
    `since` and `until` keep the trials started at or after `since` and before `until`.
    """
    suite_root = runs_dir / suite
    if not suite_root.is_dir():
        return [], 0
    task_filter = set(tasks) if tasks is not None else None
    config_filter = set(configs) if configs is not None else None
    slug_filter = set(config_slugs) if config_slugs is not None else None

    found: list[tuple[Path, RunRecord]] = []
    incomplete = 0
    for task_dir in sorted(suite_root.iterdir()):
        if not task_dir.is_dir():
            continue
        if task_filter is not None and task_dir.name not in task_filter:
            continue
        for cfg_dir in sorted(task_dir.iterdir()):
            if not cfg_dir.is_dir():
                continue
            if slug_filter is not None and cfg_dir.name not in slug_filter:
                continue
            if config_filter is not None and cfg_dir.name not in config_filter:
                # Also match base config name before '@'
                base_name = cfg_dir.name.split("@", 1)[0]
                if base_name not in config_filter:
                    continue
            for trial_dir in sorted(cfg_dir.iterdir()):
                if not trial_dir.is_dir():
                    continue
                run_json = trial_dir / "run.json"
                if not run_json.is_file():
                    incomplete += 1
                    continue
                run = RunRecord.from_dict(load_json(run_json))
                if batch is not None and run.batch_id != batch:
                    continue
                if experiment is not None and run.experiment != experiment:
                    continue
                if agent is not None and run.agent_id != agent:
                    continue
                if not _started_within(run, since, until):
                    continue
                found.append((trial_dir, run))
    return found, incomplete


def _grader_names_in(trial_dir: str) -> list[str]:
    try:
        return os.listdir(os.path.join(trial_dir, "grades"))
    except OSError:
        return []


def saved_trials_fingerprint(
    runs_dir: Path, suite: str, grader_name: str | None
) -> tuple[int, ...]:
    """A value that changes when a trial of the suite, or its grade by this grader, is
    added, removed or rewritten. With None, a grade by any grader counts.

    It is read from each file's size, time and inode alone, so it costs no parsing and
    tells a caller whether figures it worked out earlier still hold. The inode counts
    because a grade rewritten within one tick of a coarse clock can keep its size and time.
    """
    trial_dirs = files = sizes = times = inodes = 0
    # Plain strings and os.stat: on 5,000 trials pathlib took about three times as long.
    for trial_dir in glob.iglob(os.path.join(glob.escape(str(runs_dir / suite)), "*", "*", "*")):
        trial_dirs += 1
        graders = [grader_name] if grader_name is not None else _grader_names_in(trial_dir)
        for saved in ("run.json", *(os.path.join("grades", g, "grade.json") for g in graders)):
            try:
                status = os.stat(os.path.join(trial_dir, saved))
            except OSError:
                continue
            files += 1
            sizes += status.st_size
            times += status.st_mtime_ns
            inodes += status.st_ino
    return trial_dirs, files, sizes, times, inodes


def remove_whatever_is_at(path: Path) -> None:
    """Remove a file, a link or a folder with what is in it. A link is never followed."""
    try:
        is_folder = is_folder_itself(os.lstat(path))
    except FileNotFoundError:
        return
    if is_folder:
        remove_folder(path)
    else:
        path.unlink(missing_ok=True)


def set_aside(found: Path) -> Path:
    """Rename `found` to a free name beside it, NAME.found or NAME.found.N, and return it.

    Nothing is deleted to make room: whoever left `found` can leave a NAME.found too,
    and make it one that cannot be removed.
    """
    kept_as = found.with_name(f"{found.name}.found")
    taken = 1
    while os.path.lexists(kept_as):
        taken += 1
        kept_as = found.with_name(f"{found.name}.found.{taken}")
    found.rename(kept_as)
    return kept_as


if sys.platform == "win32":
    import msvcrt

    def _lock_whole_file(fd: int, *, wait: bool) -> None:
        # LK_LOCK gives up after ten tries a second apart, so waiting is a loop here.
        while True:
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return
            except OSError as exc:
                if not wait:
                    raise BlockingIOError(str(exc)) from exc
                time.sleep(0.1)

else:
    import fcntl

    def _lock_whole_file(fd: int, *, wait: bool) -> None:
        # flock, not lockf: a lockf lock belongs to the process, so a second thread gets
        # it too, and it is dropped when any other descriptor of the file is closed.
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))


def _lock_until(fd: int, give_up_at: float | None) -> None:
    if give_up_at is None:
        _lock_whole_file(fd, wait=True)
        return
    while True:
        try:
            _lock_whole_file(fd, wait=False)
            return
        except BlockingIOError:
            if time.monotonic() >= give_up_at:
                raise
            time.sleep(0.02)


@contextmanager
def file_lock(path: Path, *, wait_secs: float | None = None) -> Iterator[None]:
    """Held by one thread of one process at a time, through a lock file at `path`.

    Without `wait_secs` this waits for as long as another holder takes. With it, it
    raises BlockingIOError once the lock has been held by another for that long.
    """
    give_up_at = None if wait_secs is None else time.monotonic() + wait_secs
    while True:
        fd = _open_lock_file(path)
        try:
            _lock_until(fd, give_up_at)
            # The file may have been set aside or deleted while this waited for it, and
            # whoever opens the path now locks another one.
            if os.path.samestat(os.fstat(fd), os.lstat(path)):
                break
        except FileNotFoundError:
            pass
        except BaseException:
            os.close(fd)
            raise
        os.close(fd)
    try:
        yield
    finally:
        os.close(fd)


@contextmanager
def trial_grades_lock(run_dir: Path, *, wait_secs: float | None = None) -> Iterator[None]:
    """Held by whatever reads or writes a trial's `grades` folder as sift's own: a
    grading, or a saved review.

    While a grading holds it, a file that changes there was written by a check's command,
    so the grading can put the folder back without undoing a review or another grading.
    Without `wait_secs` this waits for as long as another holder takes. With it, it
    raises BlockingIOError once the lock has been held by another for that long.

    The lock file is beside `grades`, not in it: a grading replaces that folder when a
    command changed it, and a second writer would then lock a new file.
    """
    with file_lock(run_dir / ".grades.lock", wait_secs=wait_secs):
        yield


def _open_lock_file(path: Path) -> int:
    """A descriptor of the plain file at `path`, which is made when it is not there.

    A check's command can leave anything under this name: a FIFO held `open` for good,
    a link made the file where it pointed, and a file without permissions failed every
    later grading. What is not a plain file is set aside, not removed, since it can be
    a folder that cannot be emptied. An error that says nothing about the file, such as
    being out of descriptors, leaves it alone: a grading may hold its lock.
    """
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(mode):
            try:
                set_aside(path)
            except FileNotFoundError:
                # Another sift process set the same entry aside first.
                pass
        elif stat.S_IMODE(mode) & 0o600 != 0o600:
            os.chmod(path, stat.S_IMODE(mode) | 0o600)
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags, 0o666)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError(f"{path} is not a plain file")
    return fd


def read_grade(run_dir: Path, grader_name: str) -> GradeRecord | None:
    grades_root = run_dir / "grades"
    grade_json = grades_root / grader_name / "grade.json"
    # A new grade takes two renames to put in place, and between them the old one is
    # under this name and there is none under its own. A grading that was killed there
    # leaves it so, which is why the wait has an end.
    set_aside_prefix = f".{grader_name}.old-"
    give_up_at = time.monotonic() + 0.1
    may_be_in_between = True
    while True:
        if grade_json.is_file():
            try:
                return GradeRecord.from_dict(load_json(grade_json))
            except FileNotFoundError:
                pass
        if not may_be_in_between or time.monotonic() >= give_up_at:
            return None
        may_be_in_between = any(
            path.name.startswith(set_aside_prefix) for path in grades_root.glob(".*")
        )
        if may_be_in_between:
            time.sleep(0.001)


def read_human_annotations(run_dir: Path) -> dict[str, dict[str, Any]]:
    """Return the saved human reviews of a run, keyed by reviewer."""
    human_dir = run_dir / "grades" / "_human"
    if not human_dir.is_dir():
        return {}
    annotations: dict[str, dict[str, Any]] = {}
    for path in sorted(human_dir.glob("*.json")):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            key = str(data.get("reviewer") or path.stem)
            annotations[key] = data
    return annotations


def write_grade_to_dir(grade_dir: Path, grader_spec: GraderSpec, grade: GradeRecord) -> Path:
    grade_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(grade_dir / "grader.json", grader_spec.to_dict())
    grade_path = grade_dir / "grade.json"
    atomic_write_json(grade_path, grade.to_dict())
    return grade_path


def write_grade(run_dir: Path, grader_spec: GraderSpec, grade: GradeRecord) -> Path:
    return write_grade_to_dir(run_dir / "grades" / grader_spec.name, grader_spec, grade)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _task_fields_the_checks_read(grader: GraderSpec, task: TaskSpec) -> dict[str, Any]:
    """The parts of a task file that a check of this grader reads.

    A change to one of them changes what the check answers, so it has to make the grade
    stale. A grader whose checks read nothing from the task gets an empty dict, and its
    hash stays what it was before these fields were counted.
    """
    check_types = {check.type for check in grader.checks}
    if "exec" in check_types:
        # An exec checker gets the whole task in SIFT_TASK_JSON. The overlay is left out
        # here: its files are hashed by content, wherever the folder lies.
        fields = {key: value for key, value in task.to_dict().items() if key != "overlay"}
        if task.workspace is not None:
            # The folder's name and the git ref, as in `shop-api@main`, without the path.
            fields["workspace"] = Path(task.workspace).name
        return fields
    read: dict[str, Any] = {}
    if check_types & {"diff_guard", "own_tests"} and task.immutable_paths:
        read["immutable_paths"] = list(task.immutable_paths)
    if "decision_model" in check_types:
        read["prompt"] = task.prompt
        if task.expected:
            read["expected"] = task.expected
        if any(shows_intent(check) for check in grader.checks):
            read["intent"] = task.intent
    return read


def shows_intent(check: CheckSpec) -> bool:
    """Whether it is a judge that is shown the task's part of intent.md."""
    return check.type == "decision_model" and "intent" in check.config.get("state_fields", ())


def _exec_command(check: CheckSpec) -> list[str]:
    """The words of an exec check's command, the script first. Empty for any other check."""
    cmd = check.config.get("cmd") if check.type == "exec" else None
    if not isinstance(cmd, str):
        return []
    try:
        return command_words(cmd)
    except ValueError:
        return []


def settings_in_hash(grader: GraderSpec) -> dict[str, Any]:
    """The grader's settings as its hash has them, with a script's file name for its path.

    Loading an eval makes that path a full one. In the hash it made every grade of a
    moved, copied or cloned eval stale.
    """
    settings = grader.to_dict()
    for check, saved in zip(grader.checks, settings["checks"], strict=True):
        command = _exec_command(check)
        if command:
            command[0] = Path(command[0]).name
            saved["config"] = {**check.config, "cmd": shlex.join(command)}
    return settings


def compute_grader_hash(
    grader: GraderSpec,
    *,
    task: TaskSpec | None = None,
    task_overlay: Path | None = None,
    version: str | None = None,
) -> tuple[str, dict[str, Any]]:
    if task is not None and task_overlay is None:
        task_overlay = task.overlay
    # By check and not by file name, which scripts in two folders can share.
    exec_scripts: dict[str, str] = {}
    for check in grader.checks:
        command = _exec_command(check)
        if command and Path(command[0]).is_file():
            exec_scripts[check.name] = _sha256_file(Path(command[0]))

    overlay_files: dict[str, str] = {}
    if task_overlay is not None and task_overlay.is_dir():
        for fpath in sorted(task_overlay.rglob("*")):
            if fpath.is_file():
                rel = fpath.relative_to(task_overlay).as_posix()
                overlay_files[rel] = _sha256_file(fpath)

    hash_inputs: dict[str, Any] = {
        "grader": settings_in_hash(grader),
        "sift_version": version or __version__,
        "exec_scripts": exec_scripts,
        "overlay_files": overlay_files,
    }
    task_fields = _task_fields_the_checks_read(grader, task) if task is not None else {}
    if task_fields:
        hash_inputs["task"] = task_fields
    canonical = json.dumps(hash_inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    return digest, hash_inputs
