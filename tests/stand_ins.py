"""Stand-ins for the programs a runner or a sandbox wrapper starts from PATH."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def add_program(folder: Path, name: str, source: str) -> None:
    """Put a program `name` in `folder` that runs the Python `source`.

    On Windows it is a .cmd file, as npm installs an agent's CLI. It cannot be given an
    argument of several lines there.
    """
    folder.mkdir(exist_ok=True)
    if os.name == "nt":
        (folder / f"{name}.py").write_text(source, encoding="utf-8")
        (folder / f"{name}.cmd").write_text(f'@"{sys.executable}" "%~dp0{name}.py" %*\n')
        return
    program = folder / name
    program.write_text(f"#!{sys.executable}\n{source}", encoding="utf-8")
    program.chmod(0o755)


def add_agent_program(folder: Path, name: str, source: str = "") -> None:
    """An agent's CLI: it answers --version, then reads its prompt and runs `source`."""
    add_program(
        folder,
        name,
        "import json, os, pathlib, sys, time\n"
        "if sys.argv[1:2] == ['--version']:\n"
        f"    print('{name} 9.9.9')\n"
        "    print('second line')\n"
        "    sys.exit()\n"
        "prompt = sys.stdin.buffer.read()\n"
        f"{source}\n",
    )


# What `opencode debug paths` prints, for a stand-in opencode.
OPENCODE_PATHS = (
    "if sys.argv[1:3] == ['debug', 'paths']:\n"
    "    print('home      ', os.environ.get('OPENCODE_TEST_HOME') or pathlib.Path.home())\n"
    "    for folder in ('data', 'config', 'state'):\n"
    "        base = os.environ.get(f'XDG_{folder.upper()}_HOME', '')\n"
    "        print(f'{folder:<10} {base}/opencode')\n"
    "    sys.exit()\n"
)
