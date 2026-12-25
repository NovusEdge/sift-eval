"""Move the entries in changelog.d/ into CHANGELOG.md as the section of a release.

    python3 scripts/collect_changelog.py 0.3.0

Each file is named <slug>.<kind>.md and holds list items as they will read in the
changelog. Entries already under [Unreleased] are kept, ahead of the collected ones.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

KINDS = ("added", "changed", "deprecated", "removed", "fixed", "security")
_UNRELEASED = re.compile(r"(?ms)^## \[Unreleased\]\n(.*?)(?=^## \[|\Z)")


def entry_kinds(folder: Path) -> dict[Path, str]:
    """The kind of each entry file. Raises on a name or text that cannot be collected."""
    kinds = {}
    for path in sorted(folder.glob("*")):
        if path.name == "README.md":
            continue
        parts = path.name.split(".")
        if len(parts) != 3 or parts[1] not in KINDS or parts[2] != "md":
            raise ValueError(f"{path.name}: name it <slug>.<{'|'.join(KINDS)}>.md")
        if not path.read_text(encoding="utf-8").startswith("- "):
            raise ValueError(f"{path.name}: start each entry with '- '")
        kinds[path] = parts[1]
    return kinds


def release_section(changelog: str, entries: list[tuple[str, str]], heading: str) -> str:
    """The changelog with [Unreleased] and ``entries`` (kind, text) under ``heading``."""
    unreleased = _UNRELEASED.search(changelog)
    if not unreleased:
        raise ValueError("CHANGELOG.md has no [Unreleased] section")
    intro, *blocks = re.split(r"(?m)^### ", unreleased.group(1))
    by_kind = {}
    for block in blocks:
        title, _, body = block.partition("\n")
        by_kind.setdefault(title.strip().lower(), []).append(body.strip())
    for kind, text in entries:
        by_kind.setdefault(kind, []).append(text.strip())

    parts = [f"## [Unreleased]\n\n{heading}\n"]
    if intro.strip():
        parts.append(f"{intro.strip()}\n")
    # A heading outside KINDS was written by hand; it goes last and is not dropped.
    for kind in sorted(by_kind, key=lambda k: KINDS.index(k) if k in KINDS else len(KINDS)):
        body = "\n".join(text for text in by_kind[kind] if text)
        parts.append(f"### {kind.capitalize()}\n{body}\n")
    section = "\n".join(parts) + "\n"
    return changelog[: unreleased.start()] + section + changelog[unreleased.end() :]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version")
    version = parser.parse_args().version

    root = Path(__file__).parent.parent
    changelog = root / "CHANGELOG.md"
    try:
        kinds = entry_kinds(root / "changelog.d")
        entries = [(kind, path.read_text(encoding="utf-8")) for path, kind in kinds.items()]
        heading = f"## [{version}] - {date.today().isoformat()}"
        text = release_section(changelog.read_text(encoding="utf-8"), entries, heading)
    except ValueError as error:
        print(f"collect_changelog: {error}", file=sys.stderr)
        return 1
    changelog.write_text(text, encoding="utf-8")
    for path in kinds:
        path.unlink()
    print(f"{len(kinds)} entries moved to CHANGELOG.md under {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
