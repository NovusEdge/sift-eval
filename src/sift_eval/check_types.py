"""What each check type looks at and what its settings do, for an agent that writes a check."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DescribedType:
    looks_at: str
    settings: dict[str, str]


_CMD = (
    "The command. Required. It is split into words and run without a shell, so a pipe or a "
    "variable needs sh -c '...'."
)
_FRAMEWORK = "pytest, vitest, jest, cargo or go. Required: the counts are read from its output."

COMMON_SETTINGS = {
    "name": "Unique in the grader.",
    "type": "One of the types below.",
    "required": "A failed check fails the trial with any value. true: the checks after it are "
    "then not counted, and judges are skipped. Default false.",
    "outcome": "The outcome it observes, which [outcomes] has to declare. Default the name.",
    "layer": "outcome, behavior or runtime: where the report counts it. Set by the type.",
    "needs_workspace": "true: rebuild the workspace with the agent's changes in it for the "
    "command. Set by the type.",
    "use_sandbox": "false: run the command outside the config's sandbox. Default true.",
    "timeout_secs": "Default 120.",
}

CHECK_TYPES: dict[str, DescribedType] = {
    "output": DescribedType(
        "The agent's last message.",
        {
            "contains": "A string or a list. Each has to be in it.",
            "not_contains": "A string or a list. None may be in it.",
            "regex": "A Python regular expression that has to be found in it.",
            "json_valid": "true: it has to be JSON and nothing else.",
            "json_subset": "A table that the JSON has to hold, other keys allowed.",
        },
    ),
    "diff_guard": DescribedType(
        "The diff: which files changed, and with anti_cheat each added line by itself.",
        {
            "immutable_paths": "Globs, on top of the task's own immutable_paths, which this check "
            "reads without being told. A change to a file that one of them matches fails.",
            "required_paths": "Globs. Each needs a file that was added or modified.",
            "anti_cheat": "true: look for skipped tests, silenced type errors and the like on "
            "added lines. The next three settings are read only with anti_cheat = true.",
            "extra_patterns": "Regular expressions. An added line that one matches fails. Read "
            "only with anti_cheat = true.",
            "allow_patterns": "Regular expressions. An added line that one matches is left out. "
            "Read only with anti_cheat = true.",
            "text_paths": "Globs of more files that must not be saved as binary. Read only with "
            "anti_cheat = true.",
        },
    ),
    "trajectory": DescribedType(
        "The tool calls in the trace, and the trial's cost and duration.",
        {
            "required_tools": "Tool names. Each has to be called.",
            "forbidden_tools": "Tool names. None may be called.",
            "ordered_pairs": 'Such as [["Read", "Edit"]]: a Read that worked comes before each '
            "Edit.",
            "allow_same_turn": "true: the first of a pair may be in the same reply as the second.",
            "tool_args": 'Such as [{tool = "Bash", match = {command = "make"}}]: one call has to '
            "have these arguments, or each call with all = true.",
            "max_tool_calls": "A number.",
            "max_turns": "A number of model replies.",
            "max_tool_errors": "A number.",
            "max_cost_usd": "A number. A trial with no known cost passes.",
            "max_duration_ms": "A number.",
        },
    ),
    "overlay_guard": DescribedType(
        "Whether a tool call named the folder of the task's hidden tests.", {}
    ),
    "eval_guard": DescribedType("Whether a tool call named the eval's own folder.", {}),
    "command": DescribedType(
        "What a command does in a rebuilt workspace. It passes with exit code 0. The folder "
        "that the variable SIFT_RUN_DIR names holds diff.patch, output.txt and trace.jsonl.",
        {
            "cmd": _CMD,
            "expect_exit": "The exit code that passes. Default 0.",
            "stdout_contains": "A string that has to be in its output.",
            "stdout_regex": "A regular expression that has to be found in its output.",
            "stderr_not_contains": "A string that may not be in its error output.",
        },
    ),
    "test_truth": DescribedType(
        "The counts a test run prints, in a rebuilt workspace with the hidden tests in it.",
        {
            "cmd": _CMD,
            "framework": _FRAMEWORK,
            "allow_skipped": "How many skipped tests are fine. Default 0.",
            "allow_todo": "How many todo or xfail tests are fine. Default 0.",
            "min_passed": "At least this many tests have to pass.",
        },
    ),
    "own_tests": DescribedType(
        "Whether the tests the agent wrote fail without its change and pass with it.",
        {
            "cmd": _CMD,
            "framework": _FRAMEWORK,
            "test_paths": "Globs that say which files are tests. Required.",
        },
    ),
    "ael": DescribedType(
        "The architecture rules in .ael/, with the program ael.",
        {
            "binary": "Default ael.",
            "strict": "true: pass --strict.",
            "incremental": "true: pass --incremental.",
            "base": "What to pass as --base.",
        },
    ),
    "exec": DescribedType(
        "Whatever a script looks at. It prints a JSON verdict, or exits with 0 for pass, 1 for "
        "fail and 2 for uncertain. The variable SIFT_RUN_DIR names the trial's folder.",
        {"cmd": _CMD, "any other key": "Handed to the script, in SIFT_CHECK_JSON."},
    ),
    "decision_model": DescribedType(
        "What a judge model answers about the parts of the trial it is shown.",
        {
            "questions": "Tables with key, type (boolean, choice or score) and instructions. A "
            "boolean passes when the model says yes with 0.8 or more. A choice needs criteria, a "
            "table of options, and expected. A score needs criteria, a list of levels.",
            "state_fields": "What the judge sees, of intent (the task's part of intent.md), "
            'prompt, output, diff, trace_summary and expected. Default ["prompt", "output"], so '
            "name diff for a question about code.",
            "max_state_chars": "Longer text loses its middle. Default 32000.",
            "provider": "vertex, ollama or system_one. Default ollama. A plain chat API does not "
            "work.",
            "model": "The provider's name for it. Needed for system_one.",
            "endpoint": "The address. Needed for system_one.",
            "project": "The Google Cloud project, for vertex.",
            "location": "For vertex. Default global.",
            "access_token_env": "The variable that holds the token, for vertex.",
            "api_key_env": "The variable that holds the key, for system_one.",
        },
    ),
}
