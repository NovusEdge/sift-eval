"""Write the latest.json that names a wheel, beside the wheel."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def latest_fields(wheel: Path, commit: str, url: str, built_at: datetime) -> dict:
    # install.py reads a relative url as a path on disk and does not decode it.
    if url.startswith(("http://", "https://")):
        url = url.replace("+", "%2B")
    return {
        "schema": 1,
        # A wheel's file name is <name>-<version>-<tags>.whl, and a version has no "-".
        "version": wheel.name.split("-")[1],
        "commit": commit,
        "wheel": wheel.name,
        "url": url,
        "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        "built_at": built_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--commit", required=True, help="The full commit the wheel was built from")
    parser.add_argument("--url", required=True, help="Where the wheel will be")
    args = parser.parse_args(argv)

    fields = latest_fields(args.wheel, args.commit, args.url, datetime.now(timezone.utc))
    target = args.wheel.with_name("latest.json")
    target.write_text(json.dumps(fields, indent=2) + "\n", encoding="utf-8")
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
