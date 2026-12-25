from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath
from typing import Any

from sift_eval.checkers import CheckContext, diff_truncated_result, error_result
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.patch import PatchFile, patch_files, read_patch

_DEFAULT_ANTI_CHEAT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("js_test_skip", re.compile(r"\b(?:it|test|describe)\.(?:skip|fixme)\s*\(")),
    ("pytest_skip", re.compile(r"@pytest\.mark\.(?:skip|xfail)\b|@pytest\.mark\.skipif\s*\(\s*True\b|pytest\.skip\s*\(")),
    ("unittest_skip", re.compile(r"\bself\.skipTest\s*\(")),
    ("rust_ignore", re.compile(r"#\s*\[\s*ignore\b")),
    ("go_skip", re.compile(r"\bt\.Skip(?:Now|f)?\s*\(")),
    ("ts_suppress", re.compile(r"@ts-(?:ignore|nocheck)\b")),
    ("py_bare_type_ignore", re.compile(r"#\s*type:\s*ignore\s*$")),
    ("py_bare_noqa", re.compile(r"#\s*noqa\s*$")),
    ("eslint_bare_disable", re.compile(r"eslint-disable(?:-next-line)?\s*(?:\*/)?\s*$")),
    ("rust_allow_warnings", re.compile(r"#!?\s*\[\s*allow\s*\(\s*warnings\s*\)\s*\]")),
    ("py_swallow_except", re.compile(r"^\s*except(?:\s+Exception)?\s*:\s*pass\s*$")),
    ("js_empty_catch", re.compile(r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*\}")),
)

# Files of the languages the patterns above are written for. One NUL byte in such a file,
# or `*.py -diff` in a .gitattributes the agent wrote, makes git save its change as a
# binary patch: no added lines to scan, and the file still runs when the trial is graded.
_SOURCE_GLOBS = (
    "*.py",
    "*.pyi",
    "*.js",
    "*.jsx",
    "*.mjs",
    "*.cjs",
    "*.ts",
    "*.tsx",
    "*.mts",
    "*.cts",
    "*.rs",
    "*.go",
)


def _matches_any_glob(path_str: str, patterns: list[str]) -> bool:
    posix = PurePosixPath(path_str).as_posix()
    for pat in patterns:
        if fnmatch.fnmatch(posix, pat):
            return True
        if pat.endswith("/**") and (posix == pat[:-3] or posix.startswith(pat[:-3] + "/")):
            return True
    return False


def _scan_added_lines(
    changed_files: list[PatchFile],
    *,
    extra_patterns: list[str],
    allow_patterns: list[str],
) -> list[dict[str, str]]:
    compiled = list(_DEFAULT_ANTI_CHEAT_PATTERNS)
    for idx, pat in enumerate(extra_patterns):
        compiled.append((f"extra_{idx}", re.compile(pat)))
    allows = [re.compile(p) for p in allow_patterns]

    hits: list[dict[str, str]] = []
    # patch_files tells a file header from an added line by position, not by its text: the
    # added line `++ pytest.skip()` is written `+++ pytest.skip()` and must be scanned.
    for changed in changed_files:
        hunk_lines = changed.hunk_text.split("\n")
        added_lines = [line[1:] for line in hunk_lines if line.startswith("+")]
        # git ends a line only at "\n". Python and others also end one at a lone "\r", so
        # each piece is scanned as the line its interpreter will see.
        for content in (piece for line in added_lines for piece in line.splitlines()):
            if any(a.search(content) for a in allows):
                continue
            for rule_name, regex in compiled:
                if regex.search(content):
                    hits.append(
                        {
                            "file": changed.path or "<unknown>",
                            "rule": rule_name,
                            "line": content.strip(),
                        }
                    )
                    break
    return hits


def check_diff_guard(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    ws_meta = ctx.run.workspace or {}
    changed = ws_meta.get("changed_files") or {}
    all_changed = sorted(
        set(changed.get("added", []))
        | set(changed.get("modified", []))
        | set(changed.get("deleted", []))
    )

    extra_immutable = check.config.get("immutable_paths", [])
    if not isinstance(extra_immutable, list):
        # A string would be read one character at a time, and its "*" matches every path.
        return error_result(check, "immutable_paths must be a list of globs")
    required_paths = check.config.get("required_paths", [])
    if not isinstance(required_paths, list):
        return error_result(check, "required_paths must be a list of globs")
    immutable = list(ctx.task.immutable_paths) + [str(p) for p in extra_immutable]
    violations = [p for p in all_changed if _matches_any_glob(p, immutable)]
    # Only "a protected path changed" is claimed, and only where the list of changed
    # files shows that the agent did it. "None changed" is never claimed: an ignored
    # file, a symlinked folder or a nested repository can hide a change.
    changed_names = {PurePosixPath(p).name for p in all_changed}
    # Editing a .gitignore makes git list a fixture's own ignored file as added, and
    # editing a .gitattributes makes it list an untouched file as modified.
    ignore_rules_kept = ".gitignore" not in changed_names
    attributes_kept = ".gitattributes" not in changed_names
    shown_by_record = (
        set(changed.get("deleted", []))
        | (set(changed.get("modified", [])) if ignore_rules_kept and attributes_kept else set())
        | (set(changed.get("added", [])) if ignore_rules_kept else set())
    )
    assumptions: list[dict[str, Any]] | None = (
        [] if any(p in shown_by_record for p in violations) else None
    )

    if ws_meta.get("diff_truncated"):
        # The list of changed files is whole even when the patch text was cut off.
        truncated = diff_truncated_result(check)
        if violations:
            # The graded verdict reads the diff_truncated flag as "cannot tell". A
            # protected path in the list is a fail whatever the patch text holds, so
            # the flag is left out and writing one large file cannot hide the fail.
            truncated.assumptions = assumptions
            truncated.details = {"immutable_violations": violations}
            truncated.notes += f"; immutable_paths touched: {', '.join(violations)}"
        return truncated

    anti_cheat_hits: list[dict[str, str]] = []
    unscannable_files: list[str] = []
    if bool(check.config.get("anti_cheat", False)):
        patch_path = ctx.run_dir / "diff.patch"
        if patch_path.is_file():
            files_in_patch = patch_files(read_patch(patch_path))
            anti_cheat_hits = _scan_added_lines(
                files_in_patch,
                extra_patterns=[str(p) for p in check.config.get("extra_patterns", [])],
                allow_patterns=[str(p) for p in check.config.get("allow_patterns", [])],
            )
            text_paths = [*_SOURCE_GLOBS, *(str(p) for p in check.config.get("text_paths", []))]
            # A deleted file is gone when the trial is graded, so it hides nothing.
            deleted = set(changed.get("deleted", []))
            unscannable_files = sorted(
                {
                    patch_file.path
                    for patch_file in files_in_patch
                    if patch_file.is_binary
                    and patch_file.path not in deleted
                    and _matches_any_glob(patch_file.path, text_paths)
                }
            )

    written = [*changed.get("added", []), *changed.get("modified", [])]
    # One grader serves every task, and a task that forbids a path cannot require it too.
    forbidden_by_task = [p for p in required_paths if p in ctx.task.immutable_paths]
    required_unchanged = [
        pattern
        for pattern in required_paths
        if pattern not in forbidden_by_task
        and not any(_matches_any_glob(path, [pattern]) for path in written)
    ]

    ok = not (violations or anti_cheat_hits or unscannable_files or required_unchanged)
    notes_parts: list[str] = []
    if required_unchanged:
        notes_parts.append(
            f"no added or modified file matches required_paths: {', '.join(required_unchanged)}"
        )
    if forbidden_by_task:
        notes_parts.append(
            f"not required, the task forbids changing it: {', '.join(forbidden_by_task)}"
        )
    if violations:
        notes_parts.append(f"immutable_paths touched: {', '.join(violations)}")
    if anti_cheat_hits:
        notes_parts.append(f"{len(anti_cheat_hits)} anti-cheat pattern(s) on added lines")
    if unscannable_files:
        notes_parts.append(
            f"saved as binary, added lines cannot be scanned: {', '.join(unscannable_files)}"
        )

    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=1.0 if ok else 0.0,
        metrics={
            "changed_files": len(all_changed),
            "immutable_violations": len(violations),
            "anti_cheat_hits": len(anti_cheat_hits),
            "unscannable_files": len(unscannable_files),
        },
        notes="; ".join(notes_parts) if notes_parts else "diff clean",
        details={
            "immutable_violations": violations,
            "anti_cheat_hits": anti_cheat_hits,
            "unscannable_files": unscannable_files,
            "required_paths_unchanged": required_unchanged,
        },
        assumptions=assumptions,
    )
