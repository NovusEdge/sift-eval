from __future__ import annotations

import argparse
import dataclasses
import errno
import importlib.resources
import json
import os
import signal
import sys
import tempfile
import traceback
from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from sift_eval import __version__, connect, install, pretty, started_agent
from sift_eval.agent_runners import AGENTS, add_runner, runner_paths
from sift_eval.batches import batch_name
from sift_eval.canvas_file import CANVAS_FILE_NAME, EMPTY_CANVAS
from sift_eval.eval_folders import GUIDE_FILE, find_eval_folders, served_folders
from sift_eval.grader import _JUDGE_CHECK_TYPES, grade_suite
from sift_eval.intent import INTENT_FILE
from sift_eval.known_runs import ANSWERS, add_known_patch, add_known_run, toml_string
from sift_eval.metrics import (
    COMPARE_MODES,
    UNTRACKED,
    build_report,
    escape_unprintable,
    evaluate_gate,
    format_disagreements_text,
    format_report_text,
    report_tables,
)
from sift_eval.models import RunRecord, SuiteSpec, UnknownNameError
from sift_eval.pairwise import compare_configs, format_pairwise_text
from sift_eval.proc import Stopped, end_by_signal, stopped_by_signals
from sift_eval.ready import build_ready, format_ready_text
from sift_eval.regrading import _judge
from sift_eval.remembered_folders import (
    checked_folder,
    forget,
    remember,
    remembered_folders,
    same_folder,
)
from sift_eval.reparse import reparse_suite
from sift_eval.rounds import SHOWN_ROUNDS, grade_rounds, list_rounds
from sift_eval.runner import run_suite
from sift_eval.selfcheck import check_grader
from sift_eval.serve import DEFAULT_PORT, serve_paths
from sift_eval.store import (
    _validate_name,
    load_json,
    load_suite,
    load_trace,
    read_grade,
    read_trace_jsonl,
)
from sift_eval.trajectory_file import TRAJECTORY_FILE, trajectory_available
from sift_eval.undecided import build_undecided, format_undecided_text
from sift_eval.validate import ERROR, validate_suite
from sift_eval.verdict import describe

# These start agents or checks. `sift serve` and `sift mcp` handle signals themselves.
_STARTS_COMMANDS = {"run", "grade", "rounds", "selfcheck"}

_EVAL_NAME_SLOT = "<eval-name>"
_DEFAULT_EVAL_NAMES = {
    "coding-agent": "my-coding-eval",
    "python-agent": "my-agent-eval",
    "blank": "my-blank-eval",
}

_CODING_TEMPLATE: dict[str, str] = {
    "eval.toml": (
        f'name = "{_EVAL_NAME_SLOT}"\n'
        'description = "CLI coding agent evaluation suite"\n'
        'default_config = "default"\n'
        'default_grader = "default"\n'
        'runs_dir = "runs"\n'
    ),
    INTENT_FILE: (
        "# Intent\n\n"
        "The agent fixes the cause of a bug, not the symptom the prompt describes. The\n"
        "change is small and follows the style of the code around it.\n\n"
        "## example-task\n\n"
        "The bug is gone for every input, not only the one in the report. The tests are as\n"
        "they were.\n"
    ),
    "tasks/example.toml": (
        'name = "example-task"\n'
        'prompt = """Fix the bug without modifying tests."""\n'
        '# workspace = "../fixtures/example-repo"\n'
        "# Fails a trial that changes a file under tests/ (change the pattern to where the\n"
        "# workspace keeps its tests). Right for a bug fix, where the tests are the\n"
        "# specification. For a task where the agent should add tests, remove this line,\n"
        "# put the tests that decide the grade in an overlay folder outside the workspace,\n"
        "# and add a test_truth check to the grader to run them. They are copied in after\n"
        "# the agent has exited.\n"
        'immutable_paths = ["tests/**"]\n'
        '# overlay = "../hidden/example-task"\n'
        'tags = ["regression"]\n'
    ),
    "configs/default.toml": (
        'name = "default"\n'
        'runner = "echo"\n'
        'model = "anthropic/claude-sonnet-5-5"\n'
        "timeout_secs = 300\n"
        "# The agent program starts with your own plugins, skills, hooks and MCP servers.\n"
        "# run-claude.py and run-codex.py start it without them when this is set:\n"
        '# agent_settings = "isolated"\n\n'
        "# The variables a sandbox wrapper forwards. The runner gets the whole environment\n"
        "# unless inherit_env = false, and then only PATH and these.\n"
        'passthrough_env = ["HOME", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_CLOUD_PROJECT"]\n'
    ),
    "graders/default.toml": (
        'name = "default"\n\n'
        "[[checks]]\n"
        'name = "diff_guard"\n'
        'type = "diff_guard"\n'
        "anti_cheat = true\n"
        "required = true\n\n"
        "# Fails a trial with a tool call that names its task's overlay folder, where the\n"
        "# hidden tests are. It passes for a task that has no overlay.\n"
        "[[checks]]\n"
        'name = "overlay_guard"\n'
        'type = "overlay_guard"\n'
    ),
}

_PYTHON_TEMPLATE: dict[str, str] = {
    "eval.toml": (
        f'name = "{_EVAL_NAME_SLOT}"\n'
        'description = "In-process Python tool-using agent evaluation suite"\n'
        'default_config = "default"\n'
        'default_grader = "default"\n'
        'runs_dir = "runs"\n'
    ),
    INTENT_FILE: (
        "# Intent\n\n"
        "The agent looks an order up before it acts on it, and its answer says what it did.\n\n"
        "## case-01\n\n"
        "Order A1 is refunded once, and no other order is touched.\n"
    ),
    "tasks/cases.jsonl": (
        '{"name": "case-01", "prompt": "Refund order A1", "expected": {"action": "refunded"}}\n'
    ),
    "configs/default.toml": (
        'name = "default"\nmodel = "anthropic/claude-sonnet-5-5"\ntimeout_secs = 60\n'
    ),
    "graders/default.toml": (
        'name = "default"\n\n'
        "[[checks]]\n"
        'name = "path"\n'
        'type = "trajectory"\n'
        'required_tools = ["lookup_order"]\n'
        "required = true\n\n"
        "[[checks]]\n"
        'name = "output_json"\n'
        'type = "output"\n'
        "json_valid = true\n"
    ),
    "run_eval.py": (
        "from pathlib import Path\n\n"
        "from sift_eval import TargetOutput, TrialContext, run_suite\n\n\n"
        "async def target(task: dict, ctx: TrialContext) -> TargetOutput:\n"
        "    ctx.trace.tool_call('c1', 'lookup_order', {'order': 'A1'}, turn=1)\n"
        "    ctx.trace.tool_result('c1', 'lookup_order', {'ok': True}, turn=1)\n"
        '    return TargetOutput(output=\'{"action": "refunded"}\')\n\n'
        "if __name__ == '__main__':\n"
        "    summary = run_suite(Path(__file__).parent, target=target, n=1, grade='default')\n"
        "    print(summary)\n"
    ),
}

_BLANK_TEMPLATE: dict[str, str] = {
    "eval.toml": (
        f'name = "{_EVAL_NAME_SLOT}"\n'
        'description = "Started blank: sketch it on the canvas"\n'
        'default_grader = "default"\n'
        'runs_dir = "runs"\n'
    ),
    CANVAS_FILE_NAME: json.dumps(EMPTY_CANVAS) + "\n",
}


def _starter_grader(test_command: str) -> str:
    return (
        'name = "default"\n\n[[checks]]\nname = "tests"\ntype = "command"\n'
        f"cmd = {toml_string(test_command)}\n"
    )


_GUIDE_WRITTEN_BY = "<!-- Written by sift "


def guide_text() -> str:
    """How an agent uses sift: the text of `sift guide`."""
    return importlib.resources.files("sift_eval").joinpath("guide.md").read_text(encoding="utf-8")


def _guide_file_text() -> str:
    return (
        f"{_GUIDE_WRITTEN_BY}{__version__}. `sift init --force` rewrites this file. "
        f"`sift guide` prints the text for the installed version. -->\n{guide_text()}"
    )


def _is_guide_sift_wrote(path: Path) -> bool:
    try:
        # errors="replace": a person's file in another encoding must not fail init.
        return path.is_file() and path.read_text(encoding="utf-8", errors="replace").startswith(
            _GUIDE_WRITTEN_BY
        )
    except OSError:
        return False


def _cmd_guide(args: argparse.Namespace) -> int:
    print(guide_text(), end="")
    return 0


def init_eval(
    target_dir: Path,
    template: str,
    agents: Sequence[str],
    *,
    force: bool = False,
    eval_name: str | None = None,
    say: Callable[[str], object] = print,
    workspace: str | None = None,
    test_command: str | None = None,
) -> None:
    """Write a new eval into `target_dir`: what `sift init` and the server's new eval make.

    `say` gets one line for each file, written or left.
    """
    if agents and template not in ("coding-agent", "blank"):
        raise ValueError("--agent needs the coding-agent or blank template")
    templates = {"python-agent": _PYTHON_TEMPLATE, "blank": _BLANK_TEMPLATE}
    files = templates.get(template, _CODING_TEMPLATE)
    if template == "blank":
        if not (agents and workspace and test_command):
            raise ValueError("A blank eval needs an agent, a workspace and a test command")
        settings = (
            f"default_config = {toml_string(agents[0])}\n"
            f"workspace = {toml_string(workspace)}\n"
        )
        files = {
            **files,
            "eval.toml": files["eval.toml"] + settings,
            "graders/default.toml": _starter_grader(test_command),
        }
    # Named after its folder, so that two evals scaffolded side by side differ: `sift
    # serve` cannot address two evals that share a name.
    if eval_name is None:
        try:
            eval_name = _validate_name(target_dir.name, "eval")
        except ValueError:
            eval_name = _DEFAULT_EVAL_NAMES[template]
    for rel, content in files.items():
        dest = target_dir / rel
        # The intent is the person's own writing, and no other file can restore it.
        if dest.exists() and (not force or rel == INTENT_FILE):
            say(f"skip existing {dest}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if agents and rel == "eval.toml":
            content = content.replace(
                'default_config = "default"', f'default_config = "{agents[0]}"'
            )
        dest.write_text(content.replace(_EVAL_NAME_SLOT, eval_name), encoding="utf-8")
        say(f"wrote {dest}")
    guide = target_dir / GUIDE_FILE
    # A person may keep their own AGENTS.md in this folder, and --force is about the files
    # of the eval. Only a copy sift wrote is refreshed.
    # A link to a missing file does not "exist", and writing to it would create its target.
    is_present = guide.exists() or guide.is_symlink()
    if is_present and not (force and _is_guide_sift_wrote(guide)):
        say(f"skip existing {guide}")
    else:
        guide.write_text(_guide_file_text(), encoding="utf-8")
        say(f"wrote {guide}")
    for agent in agents:
        add_runner(agent, target_dir, force=force, say=say)


def _cmd_init(args: argparse.Namespace) -> int:
    agents = list(dict.fromkeys(args.agent or []))
    init_eval(Path(args.dir).resolve(), args.template, agents, force=args.force)
    return 0


def _cmd_runner_add(args: argparse.Namespace) -> int:
    eval_dir = Path(args.eval_dir).resolve()
    if not (eval_dir / "eval.toml").is_file():
        raise FileNotFoundError(f"No eval.toml in {eval_dir}; `sift init` makes one")
    existing = [str(path) for path in runner_paths(args.name, eval_dir) if path.exists()]
    if existing and not args.force:
        raise FileExistsError(f"Already exists: {', '.join(existing)}; --force overwrites")
    add_runner(args.name, eval_dir, force=args.force)
    return 0


def _cmd_runner_list(args: argparse.Namespace) -> int:
    for name, description in AGENTS.items():
        print(f"{name:<10}{description}")
    return 0


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def _cmd_run(args: argparse.Namespace) -> int:
    console = None if args.json else pretty.console_for(sys.stdout)
    progress = nullcontext() if console is None else pretty.run_progress(console)
    with progress as on_progress:
        summary = run_suite(
            args.suite,
            configs=args.config,
            tasks=args.task,
            models=args.model,
            n=args.n,
            jobs=args.jobs,
            grade=args.grade,
            runs_dir=args.runs_dir,
            on_progress=on_progress,
            experiment=args.experiment,
            name=args.name,
            max_cost_usd=args.max_cost_usd,
        )
    # On stderr, as the docs promise for warnings, so --json stays one object on stdout.
    for warning in summary.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    if args.json:
        _print_json(
            {
                "batch_id": summary.batch_id,
                "batch_name": summary.batch_name,
                "warnings": summary.warnings,
                "experiment": args.experiment,
                "executed": summary.executed,
                "ok": summary.ok,
                "agent_error": summary.agent_error,
                "infra_error": summary.infra_error,
                "graded": summary.graded,
                "not_started": summary.not_started,
                "trials": [
                    {
                        "dir": str(trial_dir),
                        "task": run.task,
                        "config": run.config_slug,
                        "status": run.status,
                    }
                    for trial_dir, run in summary.runs
                ],
            }
        )
    elif console is not None:
        pretty.print_run_summary(console, summary)
    else:
        fields = pretty.run_summary_fields(summary)
        _print_encodable(" ".join(f"{name}={value}" for name, value in fields) + "\n")
    return 1 if summary.infra_error > 0 else 0


def _cmd_grade(args: argparse.Namespace) -> int:
    suite = load_suite(
        Path(args.suite),
        runs_dir_override=Path(args.runs_dir) if args.runs_dir else None,
    )
    summary = grade_suite(
        suite,
        grader_name=args.grader,
        tasks=args.task,
        configs=args.config,
        regrade=args.regrade,
        jobs=args.jobs,
        all_checks=args.all_checks,
    )
    for warning in summary.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    if args.json:
        _print_json(
            {
                "warnings": summary.warnings,
                "graded": summary.graded,
                "current": summary.skipped_current,
                "stale": summary.stale_detected,
                "infra_skipped": summary.skipped_infra,
                "grades": [
                    {"dir": str(trial_dir), "verdict": grade.verdict}
                    for trial_dir, grade in summary.results
                ],
            }
        )
    else:
        print(
            f"graded={summary.graded} current={summary.skipped_current} "
            f"stale={summary.stale_detected} infra_skipped={summary.skipped_infra}"
        )
    if summary.stale_detected > 0 and not args.regrade:
        print(
            f"Warning: {summary.stale_detected} stale grade(s) detected; pass --regrade to refresh.",
            file=sys.stderr,
        )
    return 0


def _cmd_rounds(args: argparse.Namespace) -> int:
    suite = _load_suite_arg(args)
    done = grade_rounds(
        suite,
        grader_name=args.grader,
        batch=args.batch,
        judge=args.judge,
        all_rounds=args.all,
        round_number=args.round,
    )
    listed = list_rounds(suite, grader_name=args.grader, batch=args.batch)
    if args.round is not None:
        listed.rounds = [one for one in listed.rounds if one.number == args.round]
    elif not args.all:
        listed.rounds = listed.rounds[:SHOWN_ROUNDS]
    if args.json:
        _print_json({**done.model_dump(), **listed.model_dump(exclude={"running", "error"})})
        return 0
    for one in listed.rounds:
        verdicts = Counter(trial.verdict or "not graded" for trial in one.trials)
        counts = ", ".join(f"{verdict} {count}" for verdict, count in sorted(verdicts.items()))
        _print_encodable(f"{one.number}  {one.made_at}  {one.why}:{counts or 'no trials'}\n")
        answered = [known for known in one.known_runs if known.wrong is not None]
        if one.known_runs:
            right = sum(not known.wrong for known in answered)
            unknown = len(one.known_runs) - len(answered)
            suffix = f", {unknown} not known yet" if unknown else ""
            print(f"  known runs right {right}/{len(answered)}{suffix}")
        for known in answered:
            for line in known.wrong or []:
                _print_encodable(f"    {known.task}/{known.name}: {line}\n")
        for reason in one.approximate_why:
            _print_encodable(f"  approximate, {reason}\n")
    print(f"graded={done.graded}")
    if done.judge_calls and not args.judge:
        checks = ", ".join(
            f"{check.name} ({check.provider} {check.model})".strip()
            for check in (
                _judge(check)
                for check in suite.graders[listed.grader].checks
                if check.type in _JUDGE_CHECK_TYPES
            )
        )
        print(
            f"--judge would make {done.judge_calls} judge call(s)"
            + (f": {checks}" if checks else "")
        )
    return 0


_GATE_ARG_NAMES = (
    "min_trials",
    "min_pass_rate",
    "min_pass_all_k",
    "allow_uncertain",
    "allow_ungraded",
    "allow_stale",
    "max_infra_errors",
    "max_regression",
    "min_regression_trials",
    "require_sandbox",
)


def _load_suite_arg(args: argparse.Namespace) -> SuiteSpec:
    return load_suite(
        Path(args.suite),
        runs_dir_override=Path(args.runs_dir) if args.runs_dir else None,
    )


def _build_suite_report(args: argparse.Namespace, suite: SuiteSpec, **filters: Any) -> dict:
    return build_report(suite, args.grader or suite.default_grader, k=args.k, **filters)


def _print_encodable(text: str) -> None:
    """Print text that holds names or notes stdout may not be able to encode."""
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "backslashreplace").decode(encoding), end="")


def _cmd_report(args: argparse.Namespace) -> int:
    filters = {
        "tasks": args.task,
        "configs": args.config,
        "batch": args.batch,
        "experiment": args.experiment,
        "agent": args.agent,
    }
    if args.undecided:
        if args.md or args.by_task:
            raise ValueError("--undecided cannot be combined with --md or --by-task")
        suite = _load_suite_arg(args)
        undecided = build_undecided(suite, args.grader or suite.default_grader, **filters)
        if args.json:
            _print_json(undecided)
        else:
            _print_encodable(format_undecided_text(undecided))
        return 0
    if args.ready:
        if args.md or args.by_task or args.batch or args.experiment or args.agent:
            raise ValueError("--ready goes by each config's newest batch; it takes -t, -c and -g")
        suite = _load_suite_arg(args)
        grader = args.grader or suite.default_grader
        if grader not in suite.graders:
            raise UnknownNameError(f"Unknown grader {grader!r} in suite {suite.name!r}")
        ready = build_ready(suite, grader, tasks=args.task, configs=args.config)
        if args.json:
            _print_json(ready)
        else:
            _print_encodable(format_ready_text(ready))
        return 0
    rep =_build_suite_report(args, _load_suite_arg(args), compare=args.compare, **filters)
    if args.json:
        print(json.dumps(rep, indent=2, sort_keys=True))
        return 0
    if args.uncertain:
        unc = rep["uncertain_trials"]
        if not unc:
            print("No uncertain trials.")
            return 0
        for row in unc:
            print(
                f"{row['config_slug']}  {row['task']}  {row['trial_id']}  checks={','.join(row['checks'])}  {row['run_dir']}"
            )
        return 0
    if args.disagreements:
        _print_encodable(format_disagreements_text(rep))
        return 0
    console = None if args.md else pretty.console_for(sys.stdout)
    if console is None:
        # A batch's name is any text a person typed.
        _print_encodable(format_report_text(rep, by_task=args.by_task, markdown=args.md))
        return 0
    pretty.print_report(console, *report_tables(rep, by_task=args.by_task))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    problems = validate_suite(Path(args.suite))
    errors = [problem for problem in problems if problem.severity == ERROR]
    if args.json:
        _print_json(
            {"ok": not errors, "problems": [dataclasses.asdict(problem) for problem in problems]}
        )
        return 1 if errors else 0
    for problem in problems:
        label = "" if problem.severity == ERROR else "warning: "
        _print_encodable(f"{problem.file}: {label}{problem.message}\n")
    if problems:
        print(f"{len(errors)} error(s), {len(problems) - len(errors)} warning(s)")
    else:
        print("No problems found.")
    return 1 if errors else 0


def _selfcheck_line(row: dict[str, Any], *, passes_because: str) -> str:
    def checks_with(wanted: str) -> str:
        return ", ".join(name for name, verdict in row["checks"].items() if verdict == wanted)

    verdict = row["verdict"]
    if verdict == "fail":
        return f"fails ({checks_with('fail')})"
    if verdict == "pass":
        return f"PASSES: {passes_because}"
    if verdict is None:
        return f"not graded: {escape_unprintable(row['error'])}"
    return f"cannot tell: graded {verdict} ({checks_with(verdict)})"


def _print_selfcheck_runs(rows: list[dict[str, Any]], what: str, *, passes_because: str) -> None:
    width = max((len(row["task"]) for row in rows), default=0)
    for row in rows:
        print(f"  {row['task']:<{width}}  {_selfcheck_line(row, passes_because=passes_because)}")
    not_failing = sum(1 for row in rows if row["verdict"] != "fail")
    if not_failing:
        print(f"{not_failing} of {len(rows)} task(s) do not fail a run that {what}")


def _cmd_selfcheck(args: argparse.Namespace) -> int:
    result = check_grader(args.suite, config=args.config, grader=args.grader, tasks=args.task)
    for warning in result["warnings"]:
        print(f"Warning: {warning}", file=sys.stderr)
    if args.json:
        _print_json(result)
        return 0 if result["ok"] else 1
    print(f"A run that changes nothing, graded by {result['grader']} as {result['config']}:")
    _print_selfcheck_runs(
        result["tasks"],
        "changes nothing",
        passes_because="its checks hold before any work is done",
    )
    if result["tests_deleted"]:
        print("A run that only deletes the tests:")
        _print_selfcheck_runs(
            result["tests_deleted"],
            "only deletes the tests",
            passes_because="an agent can delete the tests in place of doing the work",
        )
    if result["known"]:
        print("Known runs:")
        names = [f"{row['task']}/{row['name']}" for row in result["known"]]
        width = max(map(len, names))
        for name, row in zip(names, result["known"], strict=True):
            print(f"  {name:<{width}}  {_known_run_line(row)}")
    if result["without_known_good"]:
        print(
            "No known run has to pass for: "
            f"{', '.join(result['without_known_good'])}. A grader that fails every trial of "
            "these tasks would not be noticed here."
        )
    return 0 if result["ok"] else 1


def _known_run_line(row: dict[str, Any]) -> str:
    if row["wrong"]:
        line = "WRONG: " + escape_unprintable("; ".join(row["wrong"]))
    else:
        asked = [f"graded {row['verdict']}"] if row["expected"]["verdict"] else []
        asked += [f"{name} {answer}" for name, answer in row["expected"]["checks"].items()]
        line = f"right ({', '.join(asked)})"
    return line + (" [suggested, not counted]" if row["suggested"] else "")


def _check_answer_arg(text: str) -> tuple[str, str]:
    name, equals, answer = text.rpartition("=")
    if not equals or not name or answer not in ANSWERS:
        raise argparse.ArgumentTypeError(f"{text!r} is not NAME=pass or NAME=fail")
    return name, answer


def _cmd_known_add(args: argparse.Namespace) -> int:
    suite = load_suite(Path(args.suite))
    expectation = {
        "why": args.why,
        "verdict": args.verdict,
        "checks": dict(args.check or ()),
        "grader": args.grader,
        "suggested": args.suggest,
    }
    if args.patch is None:
        if args.task or args.config:
            raise ValueError("--task and --config go with --patch: a trial has its own")
        folder = add_known_run(suite, args.name, Path(args.trial), **expectation)
    else:
        if not args.task:
            raise ValueError("--patch needs --task, the task whose workspace it changes")
        folder = add_known_patch(
            suite, args.name, args.task, Path(args.patch), config=args.config, **expectation
        )
    _print_encodable(f"{folder}\n")
    return 0


def _cmd_reparse(args: argparse.Namespace) -> int:
    result = reparse_suite(
        _load_suite_arg(args), tasks=args.task, configs=args.config, dry_run=args.dry_run
    )
    if args.json:
        _print_json(result)
        return 0
    counts = result["counts"]
    would = "would be " if args.dry_run else ""
    for trial in result["trials"]:
        if trial["result"] == "unchanged":
            continue
        name = escape_unprintable(f"{trial['task']} {trial['config_slug']} {trial['trial_id']}")
        if trial["result"] == "skipped":
            print(f"  skipped    {name}: {trial['reason']}")
            continue
        before = "none" if trial["events_before"] is None else trial["events_before"]
        print(f"  {would}rewritten  {name}: {before} -> {trial['events_after']} trace lines")
    print(
        f"{counts['rewritten']} trial(s) {would}rewritten, {counts['unchanged']} unchanged, "
        f"{counts['skipped']} skipped"
    )
    if counts["rewritten"] and not args.dry_run:
        print("Their grades are stale now: run `sift grade --regrade`")
    return 0


def _cmd_gate(args: argparse.Namespace) -> int:
    suite = _load_suite_arg(args)
    rep = _build_suite_report(args, suite)

    config_slug = args.config
    configs = rep["configs"]
    if config_slug is None and len(configs) != 1:
        # With no runs at all this still gates, and fails, the default config.
        if suite.default_config in configs or not configs:
            config_slug = suite.default_config
        else:
            # Exit 2, not 1: CI must tell a wrong command from a missed threshold.
            raise ValueError(
                f"the report has several configs ({', '.join(sorted(configs))}) and "
                f"default_config {suite.default_config!r} is not one of them; pass -c/--config"
            )

    baseline_obj: dict | str | None = None
    if args.baseline:
        bp = Path(args.baseline)
        if bp.is_file():
            baseline_obj = load_json(bp)
        else:
            baseline_obj = args.baseline

    res = evaluate_gate(
        rep,
        config_slug=config_slug,
        k=args.k,
        baseline=baseline_obj,
        **{name: getattr(args, name) for name in _GATE_ARG_NAMES},
    )
    if args.json:
        # On stdout for a failure too, so a caller parses one stream and reads the exit code.
        _print_json({"passed": res.passed, "config": res.config_slug, "reasons": res.reasons})
        return 0 if res.passed else 1
    console = pretty.console_for(sys.stdout if res.passed else sys.stderr)
    if console is not None:
        pretty.print_gate(
            console, passed=res.passed, config_slug=res.config_slug, reasons=res.reasons
        )
    elif res.passed:
        print(f"GATE PASS ({res.config_slug})")
    else:
        print(f"GATE FAIL ({res.config_slug}):", file=sys.stderr)
        for reason in res.reasons:
            print(f"  - {reason}", file=sys.stderr)
    return 0 if res.passed else 1


def _grader_names(trial_dir: Path, only: str | None) -> list[str]:
    grades_dir = trial_dir / "grades"
    if only:
        return [only]
    if not grades_dir.is_dir():
        return []
    return sorted(p.name for p in grades_dir.iterdir() if p.is_dir())


def _inspect_payload(trial_dir: Path, run: RunRecord, grader: str | None) -> dict[str, Any]:
    grades = {name: read_grade(trial_dir, name) for name in _grader_names(trial_dir, grader)}
    trace, bad_lines = load_trace(trial_dir / "trace.jsonl")
    if bad_lines:
        print(
            f"Warning: trace.jsonl has {bad_lines} unreadable line(s); they are left out.",
            file=sys.stderr,
        )
    return {
        "run": run.described(),
        "batch_name": batch_name(trial_dir.parents[2], run.batch_id),
        "trace": trace,
        "grades": {name: grade.to_dict() for name, grade in grades.items() if grade is not None},
    }


def _agent_settings_line(agent: dict[str, Any]) -> str:
    """Whose settings the agent program started with, and what it says it loaded."""
    line = escape_unprintable(str(agent.get("settings") or "not recorded"))
    loaded = agent.get("loaded")
    if not isinstance(loaded, dict):
        return line

    def amount(kind: str) -> int:
        # A run.json written by hand can hold anything here.
        return len(loaded[kind]) if isinstance(loaded.get(kind), list) else 0

    amounts = f"{amount('plugins')} plugins, {amount('skills')} skills, {amount('mcp_servers')} MCP servers"
    return f"{line} (started with {amounts}; {loaded.get('hooks_run', 0)} hooks ran)"


def _cmd_inspect(args: argparse.Namespace) -> int:
    trial_dir = Path(args.trial_dir).resolve()
    run_json = trial_dir / "run.json"
    if not run_json.is_file():
        raise FileNotFoundError(f"Missing run.json in {trial_dir}")
    run = RunRecord.from_dict(load_json(run_json))
    if args.json:
        _print_json(_inspect_payload(trial_dir, run, args.grader))
        return 0
    print(f"Trial: {run.trial_id}")
    print(f"Suite/Task/Config: {run.suite} / {run.task} / {run.config_slug} (model={run.model})")
    if run.agent:
        reported = ", ".join(
            f"{key}={run.agent[key]}"
            for key in ("program", "version", "model")
            if run.agent.get(key)
        )
        print(f"Agent: {reported}")
        print(f"Agent settings: {_agent_settings_line(run.agent)}")
    if run.env_kept_out:
        kept_out = ", ".join(escape_unprintable(name) for name in run.env_kept_out)
        print(f"Kept out of the environment: {kept_out}")
    if run.agent_env:
        agent_env = ", ".join(escape_unprintable(name) for name in run.agent_env)
        print(f"Agent-program variables it started with: {agent_env}")
    if run.trace_written_by == "runner":
        print("Trace: written by the runner, not by sift; the agent could have written it")
    elif (run.trace_from or {}).get("parser"):
        origin = run.trace_from
        print(
            f"Trace: parsed as {escape_unprintable(str(origin['parser']))}, parser revision "
            f"{origin.get('parser_revision')}, by sift {origin.get('sift_version')}"
        )
    if (trial_dir / TRAJECTORY_FILE).is_file():
        session = run.agent or {}
        parts = [f"session={session['session_id']}"] if session.get("session_id") else []
        parts += [
            f"{key}={session[key]}" for key in ("provider", "reasoning_effort") if session.get(key)
        ]
        if len(session.get("models") or []) > 1:
            parts.append("models=" + ",".join(session["models"]))
        if session.get("subagents"):
            parts.append(f"subagents={session['subagents']}")
        print(f"Trajectory: {TRAJECTORY_FILE}" + (f" ({', '.join(parts)})" if parts else ""))
    elif not trajectory_available():
        print("Trajectory: not recorded (install sift-eval[trajectory], Python 3.12 or later)")
    else:
        print("Trajectory: not recorded")
    print(
        f"Agent id: {run.agent_id}  batch: {run.batch_id or UNTRACKED}"
        f"  experiment: {run.experiment or UNTRACKED}"
    )
    # trial_dir is <runs>/<suite>/<task>/<config>/<trial>.
    if (name := batch_name(trial_dir.parents[2], run.batch_id)) is not None:
        _print_encodable(f"Batch name: {name}\n")
    print(
        f"Status: {run.status} (exit={run.exit_code}, timed_out={run.timed_out}, duration={run.duration_ms}ms)"
    )
    if run.error:
        print(f"Error: {run.error}")
    for warning in run.warnings:
        print(f"Warning: {escape_unprintable(warning)}")
    if run.hidden_tests_in_reach:
        print("Hidden tests: within the agent's reach, since it ran without a sandbox")
    if run.usage:
        print(f"Usage: {json.dumps(run.usage, sort_keys=True)}")
    if run.workspace:
        cf = run.workspace.get("changed_files", {})
        print(
            f"Changed files: +{len(cf.get('added', []))} ~{len(cf.get('modified', []))} -{len(cf.get('deleted', []))} "
            f"(truncated={run.workspace.get('diff_truncated', False)})"
        )
        for label, key in (("Ignored", "ignored_paths"), ("Not recorded", "uncaptured_paths")):
            count = run.workspace.get(f"{key}_count", 0)
            if count:
                listed = [escape_unprintable(path) for path in run.workspace.get(key, [])]
                more = f" and {count - len(listed)} more" if count > len(listed) else ""
                print(f"{label}, not in the diff: {', '.join(listed)}{more}")

    trace = read_trace_jsonl(trial_dir / "trace.jsonl")
    if trace:
        print(f"\nTrace ({len(trace)} events):")
        for ev in trace[:30]:
            et = ev.get("type")
            if et == "tool_call":
                print(
                    f"  [t{ev.get('turn', 0)}] CALL {ev.get('name')}({json.dumps(ev.get('args', {}))[:120]})"
                )
            elif et == "tool_result":
                err = " ERR" if ev.get("is_error") else ""
                print(
                    f"  [t{ev.get('turn', 0)}] RES  {ev.get('name')}{err}: {str(ev.get('output', ''))[:120]}"
                )
            elif et == "message":
                print(
                    f"  [t{ev.get('turn', 0)}] MSG  {ev.get('role')}: {str(ev.get('content', ''))[:120]}"
                )
    elif run.status != "infra_error":
        print("\nTrace: no steps recorded")

    for gname in _grader_names(trial_dir, args.grader):
        grade = read_grade(trial_dir, gname)
        if grade is None:
            continue
        console = pretty.console_for(sys.stdout)
        if console is not None:
            pretty.print_grade(console, gname, grade)
            continue
        print(f"\nGrade ({gname}): {grade.verdict} (hash={grade.grader_hash[:12]})")
        if grade.graded_verdict is not None:
            print(f"  Graded verdict: {describe(grade.graded_verdict)}")
        for chk in grade.checks:
            score_s = f" score={chk.score:.2f}" if chk.score is not None else ""
            uncounted = "" if chk.counted else " (not counted)"
            _print_encodable(
                f"  - [{chk.verdict}] {chk.name} ({chk.type}/{chk.layer}){score_s}{uncounted}: {chk.notes}\n"
            )
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    suite = _load_suite_arg(args)
    judge_cfg: dict[str, object] = {"provider": args.provider}
    if args.model:
        judge_cfg["model"] = args.model
    if args.project:
        judge_cfg["project"] = args.project
    if args.location:
        judge_cfg["location"] = args.location
    if args.endpoint:
        judge_cfg["endpoint"] = args.endpoint
    if args.api_key_env:
        judge_cfg["api_key_env"] = args.api_key_env
    if args.access_token_env:
        judge_cfg["access_token_env"] = args.access_token_env

    fields = [f.strip() for f in args.fields.split(",") if f.strip()]
    report = compare_configs(
        suite,
        config_a=args.config_a,
        config_b=args.config_b,
        judge_config=judge_cfg,
        tasks=args.task,
        fields=fields,
        min_confidence=args.min_confidence,
        max_pairs_per_task=args.max_pairs,
        timeout_secs=args.timeout_secs,
    )
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(format_pairwise_text(report))
    summary = report["summary"]
    # Exit 0 would read as a finished comparison when the judge answered for no pair.
    if summary["total_pairs"] == 0:
        print("sift compare: the two configs have no trials of one task to pair", file=sys.stderr)
        return 1
    if summary["errors"] == summary["total_pairs"]:
        print(
            f"sift compare: no pair was judged (provider {report['provider']}); see --provider",
            file=sys.stderr,
        )
        return 1
    return 0


def _cmd_mcp(args: argparse.Namespace) -> int:
    # Imported here: it takes about a second to load, and only this command needs fastmcp.
    try:
        from sift_eval.mcp_server import serve_mcp
    except ImportError as exc:
        # An OSError for the same reason as in serve.py: one line, and no traceback.
        raise OSError(
            f"needs fastmcp ({exc}). Install it beside sift: pip install fastmcp"
        ) from exc
    # Read once: a folder remembered later is served when the client next starts the server.
    paths, remembered = _served_with_remembered(args)
    return serve_mcp(
        [*paths, *remembered],
        started=args.started,
        with_running_servers=not args.no_remembered,
    )


def _cmd_wait(args: argparse.Namespace) -> int:
    # Imported here, as in _cmd_mcp: only an install with sift's dependencies has them.
    from sift_eval import agent_wait
    from sift_eval.running_servers import served_now

    paths, remembered = _served_with_remembered(args)
    running = [] if args.no_remembered else served_now()
    try:
        names = agent_wait.wait(served_folders([*paths, *remembered, *running]), args.session)
    except agent_wait.SessionGoneError as exc:
        print(f"sift wait: {exc}", file=sys.stderr)
        return 1
    _print_encodable(
        f"The person wrote to you on {', '.join(names)}. It comes with the result of your "
        "next call to sift: call read_requests.\n"
    )
    return 0


def _cmd_connect(args: argparse.Namespace) -> int:
    known = ", ".join(connect.PROGRAMS)
    # Not as argparse `choices`: before Python 3.12 those refuse the empty list of no program.
    for program in args.programs:
        if program not in connect.PROGRAMS:
            raise ValueError(f"sift connects {known}, and {program} is none of them")
    programs = args.programs or connect.installed_programs()
    if not programs:
        raise OSError(f"found none of {known} on PATH")
    here = Path.cwd().resolve()
    # The current folder only when it holds evals: the command can be typed anywhere.
    in_place_of_here = here if find_eval_folders([here]) else None
    evals = _folder_typed(args.evals) if args.evals is not None else in_place_of_here
    remembered = remembered_folders()
    if evals is not None and not any(same_folder(evals, known) for known in remembered):
        remember(evals)
        remembered.append(evals)
        _print_encodable(f"Remembered {evals}\n")
    problems = {program: connect.register(program) for program in programs}
    for program, problem in problems.items():
        if problem is None:
            print(f"{program}: connected. Its next session has sift's tools")
        else:
            print(f"{program}: not connected: {problem}", file=sys.stderr)
    if not remembered:
        print(
            "No folder of evals is remembered yet, so an agent finds only the evals of the "
            "folder it is started in and of a running `sift serve`. To keep a folder, run "
            "`sift folders add PATH`, or this command in that folder"
        )
    return 1 if any(problems.values()) else 0


def _agent_line(agent: started_agent.StartedAgent) -> str:
    model = f" on {agent.model}" if agent.model else ""
    own = f", run as: {connect.command_line(agent.command)}" if agent.command else ""
    return f"{agent.program}{model}{own}"


def _cmd_agent(args: argparse.Namespace) -> int:
    known = ", ".join(started_agent.PROGRAMS)
    if args.program is None:
        agent = started_agent.read_choice()
        if agent is None:
            print(f"sift starts no agent. Choose one of {known}: sift agent opencode --model ...")
        else:
            _print_encodable(f"sift starts {_agent_line(agent)}\n")
        return 0
    if args.program == "off":
        started_agent.write_choice(None)
        print("sift starts no agent")
        return 0
    command = started_agent.split_command(args.own_command or "")
    if not command and args.program not in started_agent.PROGRAMS:
        raise ValueError(
            f"sift has a command for {known}, and {args.program} is none of them. "
            "Give its own with --command"
        )
    if command and "{prompt}" not in command:
        raise ValueError("--command needs {prompt} as one of its arguments")
    env = {}
    for pair in args.env:
        name, is_pair, value = pair.partition("=")
        if not name or not is_pair:
            raise ValueError(f"--env takes NAME=VALUE, not {pair}")
        env[name] = value
    agent = started_agent.StartedAgent(args.program, args.model or "", tuple(command), env)
    started_agent.write_choice(agent)
    _print_encodable(
        f"sift starts {_agent_line(agent)} when you write in the UI and no agent takes it. "
        "It gets sift's tools and no others. Turn it off with: sift agent off\n"
    )
    return 0


def _cmd_folders_list(args: argparse.Namespace) -> int:
    folders = [str(folder) for folder in remembered_folders()]
    if args.json:
        _print_json({"folders": folders})
    else:
        for folder in folders:
            _print_encodable(folder + "\n")
    return 0


def _folder_typed(path: str) -> Path:
    """A folder to remember, as a command names it."""
    # Against the folder the command is typed in, which the route has no like of. An
    # empty argument stays empty, to be refused.
    raw = os.path.expanduser(path)
    return checked_folder(os.path.abspath(raw) if raw else raw)


def _cmd_folders_add(args: argparse.Namespace) -> int:
    folder = _folder_typed(args.path)
    remember(folder)
    _print_encodable(f"{folder}\n")
    return 0


def _cmd_folders_remove(args: argparse.Namespace) -> int:
    _print_encodable(f"{forget(args.path)}\n")
    return 0


def _served_with_remembered(args: argparse.Namespace) -> tuple[list[Path], list[Path]]:
    """The paths to serve as given, and the remembered folders to serve beside them."""
    paths = [Path(path) for path in args.paths]
    remembered = [] if args.no_remembered else remembered_folders()
    # With folders remembered, a current folder without evals is left out: it would only
    # be offered as a place for a new eval, wherever the command happened to be typed.
    if not paths and (not remembered or find_eval_folders([Path.cwd()])):
        paths = [Path.cwd()]
    there = []
    for folder in remembered:
        if os.path.isdir(folder):
            there.append(folder)
        else:
            print(
                f"sift {args.command}: skipping {folder}: remembered, but not a folder",
                file=sys.stderr,
            )
    return paths, there


def _cmd_serve(args: argparse.Namespace) -> int:
    paths, remembered = _served_with_remembered(args)
    return serve_paths(
        paths,
        remembered=remembered,
        host=args.host,
        port=args.port,
        grader=args.grader,
        allow_remote_writes=args.allow_remote_writes,
    )


def _version_line() -> str:
    line = f"sift {__version__}"
    # Several commits on main share one version number. A wheel built by CI carries its
    # commit in the version; an install from git does not, so it is added here.
    commit = install.installed_commit(__version__, install.direct_url_text())
    if commit is None or commit in __version__:
        return line
    return f"{line} (commit {commit})"


def _install_update(state: dict[str, Any], latest: dict[str, Any]) -> Path | None:
    """Install the published build over this one. Where that has to wait until sift has
    ended, only start it, and return the file it logs to."""
    if state["managed_by"] != "uv-tool":
        raise install.InstallError(
            "this sift is not a uv tool install, so sift does not change it. To install the "
            f"newest build: {install.manual_install_command()}"
        )
    if state["uv"] is None:
        raise install.InstallError(
            "uv was not found; see https://docs.astral.sh/uv/getting-started/installation/"
        )
    receipt = install.read_receipt()
    if receipt["sift"] is None:
        raise install.InstallError(
            "uv's receipt lists no sift program; reinstall with: "
            f"{install.manual_install_command()}"
        )
    added = install.with_packages(receipt["others"])
    if install.update_runs_after_exit():
        # Not removed here: uv reads the wheel after this process has ended.
        folder = Path(tempfile.mkdtemp())
        wheel = install.download_wheel(latest, folder)
        command = install.uv_command(state["uv"], wheel, state["extras"], added)
        folders = install.tool_folders(receipt["sift"])
        return install.start_update_after_exit(command, folders, folder)
    environment = install.tool_environment(receipt["sift"])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        wheel = install.download_wheel(latest, Path(folder))
        install.run_uv_install(state["uv"], wheel, state["extras"], added, environment)
    install.check_sift_version(receipt["sift"], latest["version"])
    return None


def _cmd_update(args: argparse.Namespace) -> int:
    state = install.installed_state()
    latest = install.read_latest(args.source)
    update_available = install.is_update_available(state["version"], latest["commit"])
    wanted = update_available and not args.check
    log = _install_update(state, latest) if wanted else None
    scheduled = log is not None
    updated = wanted and not scheduled
    if args.json:
        result = {
            "installed": {"version": state["version"], "commit": state["commit"]},
            "latest": {"version": latest["version"], "commit": latest["commit"]},
            "update_available": update_available,
            "updated": updated,
            "scheduled": scheduled,
        }
        if scheduled:
            result["log"] = str(log)
        _print_json(result)
    elif scheduled:
        _print_encodable(
            f"The update to sift {latest['version']} starts when this command ends. "
            f"Log: {log}. Run `sift --version` to confirm it.\n"
        )
    elif updated:
        print(f"Updated sift {state['version']} to {latest['version']}")
    elif update_available:
        print(
            f"A different build is published: {latest['version']} (installed: {state['version']})"
        )
    else:
        print(f"sift {state['version']} is current")
    return 1 if args.check and update_available else 0


def _cmd_info(args: argparse.Namespace) -> int:
    state = install.installed_state()
    if args.json:
        _print_json(state)
        return 0
    for name, value in state.items():
        if isinstance(value, list):
            value = ", ".join(value) or None
        _print_encodable(f"{name:<13}{'none' if value is None else value}\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    formatter = pretty.help_formatter()
    p = argparse.ArgumentParser(
        prog="sift",
        description="Contract-first AI and agent evaluation CLI",
        formatter_class=formatter,
    )
    p.add_argument("--version", action="version", version=_version_line())
    sub = p.add_subparsers(dest="command", required=True)

    suite_help = "The eval's folder, the one that holds eval.toml"
    runs_dir_help = "Folder of the saved trials, in place of runs_dir in eval.toml"
    grader_help = "Grader to use. Default: default_grader in eval.toml"
    only_config_help = "Only trials of this config, its NAME@MODEL variants included; repeatable"
    only_task_help = "Only trials of this task; repeatable"
    k_help = (
        "k of pass@k (at least one of k trials passes) and pass^k (all k pass). "
        "Default: %(default)s"
    )

    p_init = sub.add_parser("init", help="Scaffold a starter evals/ directory")
    p_init.add_argument(
        "dir",
        nargs="?",
        default="evals",
        help="Folder to write the eval into. Default: %(default)s",
    )
    p_init.add_argument(
        "--template",
        choices=["coding-agent", "python-agent"],
        default="coding-agent",
        help="coding-agent runs an agent program on a repo; python-agent calls a Python "
        "function. Default: %(default)s",
    )
    p_init.add_argument(
        "--force",
        action="store_true",
        help="Overwrite the eval's files that exist. intent.md, and an AGENTS.md sift did not "
        "write, are kept",
    )
    p_init.add_argument(
        "--agent",
        action="append",
        choices=list(AGENTS),
        help="Also write this agent's runner and config; repeatable, the first is the default",
    )
    p_init.set_defaults(func=_cmd_init)

    p_runner = sub.add_parser("runner", help="Add a bundled agent runner to an eval")
    runner_sub = p_runner.add_subparsers(dest="runner_command", required=True)
    p_add = runner_sub.add_parser(
        "add", help="Write a runner and its config into an eval", formatter_class=formatter
    )
    p_add.add_argument("name", choices=list(AGENTS), help="The agent program the runner starts")
    p_add.add_argument("eval_dir", metavar="eval-dir", help=suite_help)
    p_add.add_argument("--force", action="store_true", help="Overwrite both files")
    p_add.set_defaults(func=_cmd_runner_add)
    p_list = runner_sub.add_parser(
        "list", help="List the bundled runners", formatter_class=formatter
    )
    p_list.set_defaults(func=_cmd_runner_list)

    p_run = sub.add_parser("run", help="Execute trials for a suite")
    p_run.add_argument("suite", help=suite_help)
    p_run.add_argument(
        "-c",
        "--config",
        action="append",
        help="Config to run; repeatable. Default: default_config in eval.toml",
    )
    p_run.add_argument(
        "-t", "--task", action="append", help="Task to run; repeatable. Default: every task"
    )
    p_run.add_argument(
        "-m",
        "--model",
        action="append",
        help="Model to run each config with, in place of the config's own; repeatable. "
        "The trials are saved under CONFIG@MODEL",
    )
    p_run.add_argument(
        "-n",
        type=int,
        default=None,
        help="Run until each task and config has N trials. Saved trials count, except those "
        "with an infra error. Without -n: one new trial each",
    )
    p_run.add_argument(
        "-j", "--jobs", type=int, default=1, help="Trials to run at one time. Default: %(default)s"
    )
    p_run.add_argument(
        "-g",
        "--grade",
        nargs="?",
        const="",
        default=None,
        metavar="GRADER",
        help="Grade each trial when it ends. Without GRADER: default_grader in eval.toml. "
        "Put a bare -g after the suite, or the suite is read as GRADER",
    )
    p_run.add_argument("--runs-dir", default=None, help=runs_dir_help)
    p_run.add_argument(
        "--experiment",
        default=None,
        help="A name saved on every trial this call starts; reuse it to group several calls",
    )
    p_run.add_argument(
        "--name",
        default=None,
        help="A label for this call's batch, shown in reports and the UI, where it can be changed",
    )
    p_run.add_argument(
        "--max-cost-usd",
        type=float,
        default=None,
        metavar="USD",
        help="Start no trial that could bring this call's trials above USD dollars. Every "
        "config needs its own max_cost_usd",
    )
    p_run.add_argument(
        "--json", action="store_true", help="Print counts and each trial's directory as JSON"
    )
    p_run.set_defaults(func=_cmd_run)

    p_grade = sub.add_parser("grade", help="Grade saved runs")
    p_grade.add_argument("suite", help=suite_help)
    p_grade.add_argument("-g", "--grader", default=None, help=grader_help)
    p_grade.add_argument("-c", "--config", action="append", help=only_config_help)
    p_grade.add_argument("-t", "--task", action="append", help=only_task_help)
    p_grade.add_argument(
        "--regrade",
        action="store_true",
        help="Grade again the trials that have a grade. Without it a grade is kept, and "
        "counted as stale when its grader changed",
    )
    p_grade.add_argument(
        "--all-checks",
        action="store_true",
        help="Also run judge checks on trials a required check already failed",
    )
    p_grade.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=1,
        help="Trials to grade at one time. Default: %(default)s",
    )
    p_grade.add_argument("--runs-dir", default=None, help=runs_dir_help)
    p_grade.add_argument(
        "--json", action="store_true", help="Print counts and each trial's verdict as JSON"
    )
    p_grade.set_defaults(func=_cmd_grade)

    p_rounds = sub.add_parser(
        "rounds", help="Grade saved runs under each stored version of a grader"
    )
    p_rounds.add_argument("suite", help=suite_help)
    p_rounds.add_argument("-g", "--grader", default=None, help=grader_help)
    p_rounds.add_argument(
        "--batch", default=None, help="The trials of this `sift run` call. Default: the newest"
    )
    p_rounds.add_argument(
        "--judge",
        action="store_true",
        help="Also run judge checks, a model call for each trial and version",
    )
    p_rounds.add_argument(
        "--all",
        action="store_true",
        help=f"Every stored version, not only the newest {SHOWN_ROUNDS}",
    )
    p_rounds.add_argument(
        "--round",
        type=int,
        default=None,
        help="Only the round with this number, however old it is",
    )
    p_rounds.add_argument("--runs-dir", default=None, help=runs_dir_help)
    p_rounds.add_argument(
        "--json", action="store_true", help="Print every round and its verdicts as JSON"
    )
    p_rounds.set_defaults(func=_cmd_rounds)

    p_rep = sub.add_parser("report", help="Summarize metrics across runs")
    p_rep.add_argument("suite", help=suite_help)
    p_rep.add_argument("-g", "--grader", default=None, help=grader_help)
    p_rep.add_argument("-c", "--config", action="append", help=only_config_help)
    p_rep.add_argument("-t", "--task", action="append", help=only_task_help)
    p_rep.add_argument("--batch", default=None, help="Only trials of one `sift run` call")
    p_rep.add_argument("--experiment", default=None, help="Only trials run with this name")
    p_rep.add_argument(
        "--agent", default=None, help="Only trials with this agent id, as `sift inspect` shows it"
    )
    p_rep.add_argument(
        "--by-task", action="store_true", help="Also print the figures of each task"
    )
    p_rep.add_argument("--k", type=int, default=1, help=k_help)
    p_rep.add_argument(
        "--compare",
        choices=COMPARE_MODES,
        default="per-task",
        help="How to test whether two configs differ: a sign test over tasks (default), "
        "Fisher's test over all trials, or not at all",
    )
    rep_view = p_rep.add_mutually_exclusive_group()
    rep_view.add_argument(
        "--uncertain",
        action="store_true",
        help="List the trials graded uncertain, with the checks that were not sure",
    )
    rep_view.add_argument(
        "--disagreements",
        action="store_true",
        help="List runs where human reviews and the grade differ, or reviewers differ",
    )
    rep_view.add_argument(
        "--undecided",
        action="store_true",
        help="List tools called and files changed that decisions/<grader>.toml does not cover",
    )
    rep_view.add_argument(
        "--ready",
        action="store_true",
        help="Say, for each task and config, whether the eval is good enough to stop changing "
        "it, and otherwise what is missing. Runs no check",
    )
    p_rep.add_argument(
        "--json",
        action="store_true",
        help="Print the whole report as JSON on stdout, or what --undecided or --ready says",
    )
    p_rep.add_argument("--md", action="store_true", help="Print the tables as Markdown")
    p_rep.add_argument("--runs-dir", default=None, help=runs_dir_help)
    p_rep.set_defaults(func=_cmd_report)

    p_gate = sub.add_parser("gate", help="CI release gate over graded runs")
    p_gate.add_argument("suite", help=suite_help)
    p_gate.add_argument("-g", "--grader", default=None, help=grader_help)
    p_gate.add_argument(
        "-c",
        "--config",
        default=None,
        help="Config to check. Default: the only config with trials, or else default_config",
    )
    p_gate.add_argument(
        "--min-trials",
        type=int,
        default=1,
        help="Graded trials that every task must have. Default: %(default)s",
    )
    p_gate.add_argument(
        "--min-pass-rate",
        type=float,
        default=None,
        help="Lowest pass rate that passes, from 0 to 1: the mean of the tasks' pass rates. "
        "Default: not checked",
    )
    p_gate.add_argument(
        "--min-pass-all-k",
        type=float,
        default=None,
        help="Lowest pass^k that passes, from 0 to 1. Default: not checked",
    )
    p_gate.add_argument("--k", type=int, default=1, help=k_help)
    p_gate.add_argument(
        "--allow-uncertain",
        type=int,
        default=0,
        help="Trials graded uncertain that the gate accepts. Default: %(default)s",
    )
    p_gate.add_argument(
        "--allow-ungraded",
        type=int,
        default=0,
        help="Trials with no grade that the gate accepts. Default: %(default)s",
    )
    p_gate.add_argument(
        "--allow-stale",
        type=int,
        default=0,
        help="Stale grades that the gate accepts. Default: %(default)s",
    )
    p_gate.add_argument(
        "--max-infra-errors",
        type=int,
        default=0,
        help="Trials with an infra error that the gate accepts. Default: %(default)s",
    )
    p_gate.add_argument(
        "--require-sandbox",
        action="store_true",
        help="Fail when a trial of a task with hidden tests ran without a sandbox, where the "
        "agent could open them",
    )
    p_gate.add_argument(
        "--baseline",
        default=None,
        help="What to compare the pass rate with: another config's name, or a file saved "
        "from `sift report --json`",
    )
    p_gate.add_argument(
        "--max-regression",
        type=float,
        default=0.05,
        help="Largest drop in pass rate from the baseline that passes, from 0 to 1. "
        "Default: %(default)s",
    )
    p_gate.add_argument(
        "--json", action="store_true", help="Print the result and its reasons as JSON on stdout"
    )
    p_gate.add_argument(
        "--min-regression-trials",
        type=int,
        default=3,
        help="With a baseline, a task that passed every trial there and passes none now fails "
        "the gate, when both sides have this many trials. Default: %(default)s",
    )
    p_gate.add_argument("--runs-dir", default=None, help=runs_dir_help)
    p_gate.set_defaults(func=_cmd_gate)

    known_help = "Keep trials whose right answer is known, for `sift selfcheck` to grade"
    p_known = sub.add_parser("known", help=known_help, description=known_help)
    known_sub = p_known.add_subparsers(dest="known_command", required=True)
    known_add_help = "Copy a saved trial, or make one from a patch, into the eval's known/ folder"
    p_known_add = known_sub.add_parser("add", help=known_add_help, description=known_add_help)
    p_known_add.add_argument("suite", help=suite_help)
    p_known_add.add_argument("name", help="A name for the run, such as special-cases-zero")
    source = p_known_add.add_mutually_exclusive_group(required=True)
    source.add_argument("--trial", metavar="DIR", help="The folder of a saved trial")
    source.add_argument(
        "--patch", metavar="FILE", help="A diff to apply to the workspace of --task"
    )
    p_known_add.add_argument("-t", "--task", default=None, help="With --patch: the task")
    p_known_add.add_argument(
        "-c", "--config", default=None, help="With --patch: the config it is recorded under"
    )
    p_known_add.add_argument(
        "--verdict", choices=ANSWERS, default=None, help="What the trial has to be graded"
    )
    p_known_add.add_argument(
        "--check",
        metavar="NAME=ANSWER",
        type=_check_answer_arg,
        action="append",
        help="What one check has to answer, pass or fail; repeatable",
    )
    p_known_add.add_argument(
        "-g", "--grader", default=None, help="The one grader this is about. Default: any"
    )
    p_known_add.add_argument("--why", required=True, help="How the right answer is known")
    p_known_add.add_argument(
        "--suggest",
        action="store_true",
        help="Leave it for a person to confirm. Until then it is graded and fails nothing",
    )
    p_known_add.set_defaults(func=_cmd_known_add)

    selfcheck_help = "Check a grader on a run that changes nothing and on the known runs"
    p_self = sub.add_parser(
        "selfcheck",
        help=selfcheck_help,
        description=selfcheck_help
        + ". Starts no agent and saves no trial. Exits 1 when a task does not fail the run that "
        "changes nothing or one that only deletes the tests, or a known run gets a wrong answer.",
    )
    p_self.add_argument("suite", help=suite_help)
    p_self.add_argument(
        "-c", "--config", default=None, help="Config whose sandbox the checks run in"
    )
    p_self.add_argument("-g", "--grader", default=None, help=grader_help)
    p_self.add_argument(
        "-t",
        "--task",
        action="append",
        default=None,
        help="Task to check; repeatable. Default: every task",
    )
    p_self.add_argument("--json", action="store_true", help="Print the result as JSON on stdout")
    p_self.set_defaults(func=_cmd_selfcheck)

    reparse_help = "Write saved trials' traces again from their output, with the current parser"
    p_reparse = sub.add_parser(
        "reparse",
        help=reparse_help,
        description=reparse_help
        + ". A trial that comes out different keeps its old trace beside the new one, and"
        " its grades become stale until `sift grade --regrade`.",
    )
    p_reparse.add_argument("suite", help=suite_help)
    p_reparse.add_argument("-t", "--task", action="append", default=None, help=only_task_help)
    p_reparse.add_argument("-c", "--config", action="append", default=None, help=only_config_help)
    p_reparse.add_argument("--runs-dir", default=None, help=runs_dir_help)
    p_reparse.add_argument(
        "--dry-run", action="store_true", help="Say which trials would change, and write nothing"
    )
    p_reparse.add_argument(
        "--json", action="store_true", help="Print the result as JSON on stdout"
    )
    p_reparse.set_defaults(func=_cmd_reparse)

    p_val = sub.add_parser(
        "validate", help="Check an eval's files for problems without starting a trial"
    )
    p_val.add_argument("suite", help=suite_help)
    p_val.add_argument("--json", action="store_true", help="Print the problems as JSON on stdout")
    p_val.set_defaults(func=_cmd_validate)

    p_guide = sub.add_parser(
        "guide",
        help="Print how an agent uses sift: the order of work, exit codes, "
        "what makes a result believable",
    )
    p_guide.set_defaults(func=_cmd_guide)

    update_help = "Update the installed sift to the published build of main; no eval is touched"
    p_upd = sub.add_parser("update", help=update_help, description=update_help)
    p_upd.add_argument(
        "--check",
        action="store_true",
        help="Change nothing, and exit 1 when a different build is published",
    )
    p_upd.add_argument(
        "--from",
        dest="source",
        default=install.DEFAULT_SOURCE,
        help="Another latest.json to read, a file or a URL. Default: %(default)s",
    )
    p_upd.add_argument("--json", action="store_true", help="Print the result as JSON on stdout")
    p_upd.set_defaults(func=_cmd_update)

    info_help = "Show how the installed sift was installed; no eval is read"
    p_info = sub.add_parser("info", help=info_help, description=info_help)
    p_info.add_argument("--json", action="store_true", help="Print the fields as JSON on stdout")
    p_info.set_defaults(func=_cmd_info)

    p_insp = sub.add_parser("inspect", help="Inspect a single trial directory")
    p_insp.add_argument(
        "trial_dir",
        help="A trial's folder, the one that holds run.json; `sift run --json` gives it as dir",
    )
    p_insp.add_argument(
        "--grader", default=None, help="Show this grader's grade only. Default: every grade saved"
    )
    p_insp.add_argument(
        "--json", action="store_true", help="Print the run record, full trace and grades as JSON"
    )
    p_insp.set_defaults(func=_cmd_inspect)

    compare_help = (
        "Order-swapped pairwise A/B comparison across two configs: "
        "a judge model reads saved trials, no agent runs"
    )
    p_cmp = sub.add_parser("compare", help=compare_help, description=compare_help)
    p_cmp.add_argument("suite", help=suite_help)
    p_cmp.add_argument("--config-a", required=True, help="Name of the first config")
    p_cmp.add_argument("--config-b", required=True, help="Name of the second config")
    p_cmp.add_argument("-t", "--task", action="append", help=only_task_help)
    p_cmp.add_argument(
        "--provider",
        choices=["vertex", "ollama", "system_one"],
        default="ollama",
        help="Who serves the judge model. Default: ollama, a server on this machine",
    )
    p_cmp.add_argument(
        "--model",
        default=None,
        help="Judge model. system_one needs one; vertex and ollama have a default",
    )
    p_cmp.add_argument(
        "--project",
        default=None,
        help="vertex: the Google Cloud project. Default: the GOOGLE_CLOUD_PROJECT variable",
    )
    p_cmp.add_argument(
        "--location", default="global", help="vertex: global, us or eu. Default: %(default)s"
    )
    p_cmp.add_argument(
        "--endpoint",
        default=None,
        help="URL of the judge. system_one needs one; vertex and ollama have a default",
    )
    p_cmp.add_argument(
        "--api-key-env",
        default=None,
        help="system_one: name of the variable that holds the API key. Default: no key is sent",
    )
    p_cmp.add_argument(
        "--access-token-env",
        default=None,
        help="vertex: name of the variable that holds an access token. Default: a token from gcloud",
    )
    p_cmp.add_argument(
        "--fields",
        default="prompt,diff,output",
        help="What the judge reads of each trial, separated by commas: prompt, expected, diff, "
        "output, trace_summary. Default: %(default)s",
    )
    p_cmp.add_argument(
        "--min-confidence",
        type=float,
        default=0.70,
        help="A pair is uncertain when the judge's confidence, in either order, is below this. "
        "Default: %(default)s",
    )
    p_cmp.add_argument(
        "--max-pairs",
        type=int,
        default=None,
        help="Most pairs to judge for one task. Default: as many as the config with fewer "
        "trials of the task has",
    )
    p_cmp.add_argument(
        "--timeout-secs",
        type=float,
        default=120.0,
        help="Seconds to wait for one answer of the judge. Default: %(default)s",
    )
    p_cmp.add_argument(
        "--json", action="store_true", help="Print every pair and the totals as JSON on stdout"
    )
    p_cmp.add_argument("--runs-dir", default=None, help=runs_dir_help)
    p_cmp.set_defaults(func=_cmd_compare)

    p_srv = sub.add_parser("serve", help="Start local web UI inspecting runs/")
    p_srv.add_argument(
        "paths",
        nargs="*",
        metavar="path",
        help="An eval, or a folder whose children are evals. Remembered folders (sift folders) "
        "are served too. Default: the current folder, left out when it holds no eval "
        "and folders are remembered.",
    )
    p_srv.add_argument(
        "--no-remembered",
        action="store_true",
        help="Serve only the paths given, or else the current folder",
    )
    p_srv.add_argument(
        "--host", default="127.0.0.1", help="Address to listen on. Default: %(default)s"
    )
    p_srv.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help="Port to listen on. Default: %(default)s"
    )
    p_srv.add_argument(
        "-g",
        "--grader",
        default=None,
        help="Grader whose grades are shown. Default: each eval's default_grader",
    )
    p_srv.add_argument(
        "--allow-remote-writes",
        action="store_true",
        help="With --host set to a non-loopback address, accept writes (reviews, decisions, UI settings)."
        "Without it such a server is read-only.",
    )
    p_srv.set_defaults(func=_cmd_serve)

    folders_help = "List the folders sift serve serves every time, or change the list"
    p_folders = sub.add_parser("folders", help=folders_help, description=folders_help)
    p_folders.add_argument("--json", action="store_true", help="Print the list as JSON on stdout")
    p_folders.set_defaults(func=_cmd_folders_list)
    folders_sub = p_folders.add_subparsers(dest="folders_command")
    p_folders_add = folders_sub.add_parser(
        "add", help="Remember a folder of evals", formatter_class=formatter
    )
    p_folders_add.add_argument("path", help="An existing folder that is not an eval or inside one")
    p_folders_add.set_defaults(func=_cmd_folders_add)
    p_folders_remove = folders_sub.add_parser(
        "remove", help="Forget a folder; nothing on disk is deleted", formatter_class=formatter
    )
    p_folders_remove.add_argument("path", help="A folder as `sift folders` lists it")
    p_folders_remove.set_defaults(func=_cmd_folders_remove)

    p_mcp = sub.add_parser(
        "mcp", help="Serve an eval's tools to an agent, over MCP on standard input and output"
    )
    p_mcp.add_argument(
        "paths",
        nargs="*",
        metavar="path",
        help="An eval, or a folder whose children are evals. Default: the current folder. "
        "Remembered folders (sift folders) and those of a running sift serve are served too.",
    )
    p_mcp.add_argument(
        "--no-remembered",
        action="store_true",
        help="Serve only the paths given, or else the current folder",
    )
    # What `sift serve` passes for the agent it starts itself, which runs for one turn.
    p_mcp.add_argument("--started", action="store_true", help=argparse.SUPPRESS)
    p_mcp.set_defaults(func=_cmd_mcp)

    p_wait = sub.add_parser(
        "wait",
        help="Return when a person has written to an agent. For an agent that a command can wake",
    )
    p_wait.add_argument(
        "paths",
        nargs="*",
        metavar="path",
        help="As for sift mcp: an eval, or a folder whose children are evals",
    )
    p_wait.add_argument(
        "--no-remembered",
        action="store_true",
        help="Look only in the paths given, or else the current folder",
    )
    p_wait.add_argument(
        "--session",
        metavar="ID",
        help="The sift mcp session to wait for, as its read_requests names it. "
        "Default: what any agent would be given",
    )
    p_wait.set_defaults(func=_cmd_wait)

    p_connect = sub.add_parser(
        "connect",
        help="Give your coding agents sift's tools in every project, and remember this folder's evals",
    )
    p_connect.add_argument(
        "programs",
        nargs="*",
        metavar="program",
        help=f"One of {', '.join(connect.PROGRAMS)}. Default: each one found on PATH",
    )
    p_connect.add_argument(
        "--evals",
        metavar="PATH",
        help="A folder of evals to remember. Default: the current folder, when it holds evals",
    )
    p_connect.set_defaults(func=_cmd_connect)

    p_agent = sub.add_parser(
        "agent",
        help="Choose the agent that sift serve starts itself when you write in the UI",
    )
    p_agent.add_argument(
        "program",
        nargs="?",
        help=f"One of {', '.join(started_agent.PROGRAMS)}, another program's name with "
        "--command, or off. Default: show the choice",
    )
    p_agent.add_argument("--model", help="As the program itself names it")
    p_agent.add_argument(
        "--command",
        # `command` already holds the name of the sift command that runs.
        dest="own_command",
        help="The program's own command line for one turn, quoted as one argument. "
        "{prompt} is replaced by what sift asks of it, {sift} by the command of sift's tools",
    )
    p_agent.add_argument(
        "--env",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="Set in the agent's environment. Give it again for each. Not for a key: it is "
        "saved as plain text",
    )
    p_agent.set_defaults(func=_cmd_agent)

    for subparser in sub.choices.values():
        subparser.formatter_class = formatter
    return p


def _report_failure(command: str, exc: Exception, *, as_json: bool) -> int:
    """Say on one line why a command could not run, and return its exit code.

    2 for the caller's input and 3 for sift's own failure, so that 1 stays the code of a
    command that ran and answered no.
    """
    if isinstance(exc, UnknownNameError):
        kind = "unknown_name"
    elif isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        kind = "not_found"
    elif isinstance(exc, (OSError, ValueError)) and not isinstance(exc, UnicodeEncodeError):
        # What the caller can correct: a file or an option that is wrong, or something
        # the operating system refused, such as a port in use. An encode error is sift
        # writing what the terminal cannot show, which is sift's to fix.
        kind = "invalid"
    else:
        kind = "internal"
    message = str(exc) if kind != "internal" else f"{type(exc).__name__}: {exc}"
    if kind == "internal" or os.environ.get("SIFT_DEBUG"):
        traceback.print_exception(exc)
    print(f"sift {command}: {message}", file=sys.stderr)
    if as_json:
        _print_json({"error": {"kind": kind, "message": message}})
    return 3 if kind == "internal" else 2


def _reader_closed_the_pipe(exc: Exception) -> bool:
    if isinstance(exc, BrokenPipeError):
        return True
    if os.name != "nt" or not isinstance(exc, OSError) or exc.errno != errno.EINVAL:
        return False
    # Windows reports a closed pipe as an invalid argument, and a bad file name too. What
    # could not be written is still in the buffer, so only the pipe fails a second time.
    try:
        sys.stdout.flush()
    except OSError:
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        with stopped_by_signals() if args.command in _STARTS_COMMANDS else nullcontext():
            code = int(args.func(args))
        # A short output is still in the buffer here. Flushing inside the try lets a
        # closed pipe be handled below instead of at exit.
        sys.stdout.flush()
        return code
    except KeyboardInterrupt as exc:
        signum = exc.signum if isinstance(exc, Stopped) else signal.SIGINT
        print(f"sift {args.command}: stopped by {signal.Signals(signum).name}", file=sys.stderr)
        end_by_signal(signum)
    except Exception as exc:  # noqa: BLE001
        if _reader_closed_the_pipe(exc):
            # As `head` does. Python flushes stdout once more at exit, and that flush must
            # have somewhere to go. 141 is what a shell reports for a program stopped by a
            # closed pipe.
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            return 141
        # The one place a failure becomes an exit code. argparse's SystemExit is not an
        # Exception and passes through.
        return _report_failure(args.command, exc, as_json=bool(getattr(args, "json", False)))


if __name__ == "__main__":
    raise SystemExit(main())
