"""Write the version of this build into pyproject.toml and sift_eval/__init__.py."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

_PYPROJECT_VERSION = re.compile(
    r'(?m)^(\[project\]\r?\n(?:(?!\[).*\n)*?version = ")([^"\r\n]*)(")'
)
_INIT_VERSION = re.compile(r'(?m)^(__version__ = ")([^"\r\n]*)(")')


def dev_version(current: str, count: int, sha: str) -> str:
    # The update test stamps a tree a second time, so an earlier stamp is not part of the base.
    base = re.sub(r"\.dev\d+\+g[0-9a-f]+$", "", current)
    return f"{base}.dev{count}+g{sha[:7]}"


def tag_version(current: str, tag: str) -> str:
    version = tag.removeprefix("v")
    if version != current:
        raise ValueError(f"tag {tag} does not match the version {current} in pyproject.toml")
    return version


def read_version(pyproject: str) -> str:
    found = _PYPROJECT_VERSION.search(pyproject)
    if not found:
        raise ValueError("pyproject.toml has no version under [project]")
    return found.group(2)


def _replace_version(pattern: re.Pattern, text: str, version: str, name: str) -> str:
    rewritten, count = pattern.subn(lambda m: m.group(1) + version + m.group(3), text, count=1)
    if count != 1:
        raise ValueError(f"{name} has no version line to rewrite")
    return rewritten


def stamp(root: Path, version: str) -> None:
    targets = [
        (root / "pyproject.toml", _PYPROJECT_VERSION),
        (root / "src" / "sift_eval" / "__init__.py", _INIT_VERSION),
    ]
    rewritten = []
    for path, pattern in targets:
        # newline="" keeps the file's own line endings.
        with path.open(encoding="utf-8", newline="") as file:
            rewritten.append((path, _replace_version(pattern, file.read(), version, path.name)))
    for path, text in rewritten:
        with path.open("w", encoding="utf-8", newline="") as file:
            file.write(text)


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, encoding="utf-8"
    )
    return done.stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dev", action="store_true", help="<version>.dev<count>+g<sha7>")
    mode.add_argument("--tag", help="A vX.Y.Z tag; it must match pyproject.toml")
    parser.add_argument("--count", type=int, help="Default: the number of commits at HEAD")
    parser.add_argument("--sha", help="Default: the commit at HEAD")
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parent.parent
    try:
        current = read_version((root / "pyproject.toml").read_text(encoding="utf-8"))
        if args.tag:
            version = tag_version(current, args.tag)
        else:
            count = args.count
            if count is None:
                count = int(_git(root, "rev-list", "--count", "HEAD"))
            version = dev_version(current, count, args.sha or _git(root, "rev-parse", "HEAD"))
        stamp(root, version)
    except ValueError as exc:
        print(f"stamp_version.py: {exc}", file=sys.stderr)
        return 1
    print(version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
