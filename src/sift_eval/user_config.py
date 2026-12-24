"""Where sift keeps what belongs to the person and not to an eval."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def user_config_dir() -> Path:
    """sift's folder under the platform's configuration folder. Creates nothing.

    Raises RuntimeError when the folder depends on a home folder and there is none.
    """
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        # The XDG specification says to ignore a relative path.
        configured = os.environ.get("XDG_CONFIG_HOME", "")
        base = Path(configured) if os.path.isabs(configured) else Path.home() / ".config"
    return base / "sift"
