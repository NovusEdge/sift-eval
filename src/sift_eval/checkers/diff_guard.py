from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath

from sift_eval.checkers import CheckContext, diff_truncated_result
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.patch import patch_files, read_patch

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


def _matches_any_glob(path_str: str, patterns: list[str]) -> bool:
    posix = PurePosixPath(path_str).as_posix()
    for pat in patterns:
        if fnmatch.fnmatch(posix, pat):
            return True
        if pat.endswith("/**") and (posix == pat[:-3] or posix.startswith(pat[:-3] + "/")):
            return True
    return False


def _scan_added_lines(
    patch_text: str,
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
    for changed in patch_files(patch_text):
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
    if ws_meta.get("diff_truncated"):
        return diff_truncated_result(check)

    changed = ws_meta.get("changed_files") or {}
    all_changed = sorted(
        set(changed.get("added", []))
        | set(changed.get("modified", []))
        | set(changed.get("deleted", []))
    )

    immutable = list(ctx.task.immutable_paths) + [
        str(p) for p in check.config.get("immutable_paths", [])
    ]
    violations = [p for p in all_changed if _matches_any_glob(p, immutable)]

    anti_cheat_hits: list[dict[str, str]] = []
    if bool(check.config.get("anti_cheat", False)):
        patch_path = ctx.run_dir / "diff.patch"
        if patch_path.is_file():
            anti_cheat_hits = _scan_added_lines(
                read_patch(patch_path),
                extra_patterns=[str(p) for p in check.config.get("extra_patterns", [])],
                allow_patterns=[str(p) for p in check.config.get("allow_patterns", [])],
            )

    ok = not violations and not anti_cheat_hits
    notes_parts: list[str] = []
    if violations:
        notes_parts.append(f"immutable_paths touched: {', '.join(violations)}")
    if anti_cheat_hits:
        notes_parts.append(f"{len(anti_cheat_hits)} anti-cheat pattern(s) on added lines")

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
        },
        notes="; ".join(notes_parts) if notes_parts else "diff clean",
        details={
            "immutable_violations": violations,
            "anti_cheat_hits": anti_cheat_hits,
        },
    )
