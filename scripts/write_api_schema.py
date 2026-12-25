"""Writes the schema of sift serve's API to ui/openapi.json, which the UI's types come from."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from sift_eval.serve_app import ServeState, build_app
from sift_eval.serve_http import ServedFolders

SCHEMA_FILE = Path(__file__).parent.parent / "ui" / "openapi.json"


def api_schema() -> dict[str, Any]:
    state = ServeState(
        folders=ServedFolders([]),
        single_eval_dir=None,
        grader=None,
        bound_to_loopback=True,
        accepts_writes=True,
        trial_figures_cache={},
    )
    schema = build_app(state).openapi()
    # The handlers read path parameters from the request themselves, since declaring
    # one would add a check that answers a bad name differently.
    for path, operations in schema["paths"].items():
        parameters = [
            {"name": name, "in": "path", "required": True, "schema": {"type": "string"}}
            for name in re.findall(r"\{(\w+)\}", path)
        ]
        if parameters:
            for operation in operations.values():
                operation["parameters"] = parameters
    # The version changes with every release and would make the file stale each time.
    schema["info"]["version"] = "0"
    return schema


def main() -> None:
    text = json.dumps(api_schema(), indent=2, sort_keys=True) + "\n"
    SCHEMA_FILE.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
