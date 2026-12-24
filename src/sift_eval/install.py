"""Install sift from the newest wheel built on main, and tell what is installed.

The README pipes this file into whatever `python3` a machine has, and `sift update` imports
it. So it uses the standard library only and parses on Python 3.8.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import importlib.metadata
import importlib.resources
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_SOURCE = "https://github.com/NovusEdge/sift-eval/releases/download/rolling/latest.json"
_SCRIPT_URL = "https://raw.githubusercontent.com/NovusEdge/sift-eval/main/src/sift_eval/install.py"
_NETWORK_TIMEOUT_SECS = 30


class InstallError(ValueError):
    pass


def manual_install_command() -> str:
    if os.name == "nt":
        return f"irm {_SCRIPT_URL} | python -"
    return f"curl -LsSf {_SCRIPT_URL} | python3 -"


def _is_url(source: str) -> bool:
    return source.startswith(("http://", "https://"))


def _read_bytes(source: str) -> bytes:
    if not _is_url(source):
        return Path(source).read_bytes()
    request = urllib.request.Request(source, headers={"User-Agent": "sift-install"})
    try:
        with urllib.request.urlopen(request, timeout=_NETWORK_TIMEOUT_SECS) as response:
            return response.read()
    # A response cut short raises IncompleteRead, which is neither OSError nor ValueError.
    except http.client.HTTPException as exc:
        raise InstallError(f"{source}: the download broke off ({type(exc).__name__})") from exc


def read_latest(source: str) -> dict:
    """Read a latest.json, with `url` made absolute against where the file came from."""
    reinstall = f"reinstall with install.py: {manual_install_command()}"
    try:
        latest = json.loads(_read_bytes(source))
    except json.JSONDecodeError as exc:
        raise InstallError(f"{source} is not JSON; {reinstall}") from exc
    if not isinstance(latest, dict) or latest.get("schema") != 1:
        raise InstallError(f"{source} has a schema this sift does not know; {reinstall}")
    for field in ("version", "commit", "wheel", "url", "sha256"):
        if not isinstance(latest.get(field), str) or not latest[field]:
            raise InstallError(f"{source} has no {field!r}; {reinstall}")
    # The wheel is saved under this name, so it must not point outside the folder.
    if Path(latest["wheel"]).name != latest["wheel"]:
        raise InstallError(f"{source} names a wheel that is not a plain file name")
    url = latest["url"]
    if _is_url(source):
        url = urllib.parse.urljoin(source, url)
    elif not _is_url(url):
        url = str(Path(source).parent / url)
    return {**latest, "url": url}


def download_wheel(latest: dict, folder: Path) -> Path:
    content = _read_bytes(latest["url"])
    # uv does not check a `#sha256=` on a wheel URL, so the check has to happen here.
    if hashlib.sha256(content).hexdigest() != latest["sha256"].lower():
        raise InstallError(f"{latest['wheel']}: the SHA-256 differs from the one in latest.json")
    wheel = Path(folder) / latest["wheel"]
    wheel.write_bytes(content)
    return wheel


def find_uv() -> str | None:
    on_path = shutil.which("uv")
    if on_path:
        return on_path
    # Where uv's installer puts it, which a shell started before the install does not search.
    default = Path.home() / ".local" / "bin" / ("uv.exe" if os.name == "nt" else "uv")
    return str(default) if default.is_file() else None


def uv_command(uv: str, wheel: Path, extras: list[str]) -> list[str]:
    spec = f"sift-eval[{','.join(extras)}] @ {wheel}" if extras else str(wheel)
    return [uv, "tool", "install", "--force", "--python", ">=3.11", spec]


def _capture(command: list[str], name: str) -> subprocess.CompletedProcess:
    done = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        said = " ".join(done.stderr.split())
        raise InstallError(f"{name} failed (exit {done.returncode}): {said}")
    return done


def run_uv_install(uv: str, wheel: Path, extras: list[str]) -> None:
    done = _capture(uv_command(uv, wheel, extras), "uv")
    # Stdout is left to the caller's result.
    sys.stderr.write(done.stderr)


def direct_url_text() -> str | None:
    try:
        return importlib.metadata.distribution("sift-eval").read_text("direct_url.json")
    except importlib.metadata.PackageNotFoundError:
        return None


def _direct_url_field(direct_url: str | None, table: str, key: str) -> object:
    # `sift --version` reads this on every start, so a file that is not as expected must
    # cost the value and nothing else.
    try:
        return json.loads(direct_url or "{}")[table][key]
    except (ValueError, KeyError, TypeError):
        return None


def installed_commit(version: str, direct_url: str | None) -> str | None:
    """The commit a build was made from: a wheel has it in its version, and a git install
    records it in direct_url.json (PEP 610)."""
    stamped = re.search(r"\+g([0-9a-f]+)", version)
    if stamped:
        return stamped.group(1)
    recorded = _direct_url_field(direct_url, "vcs_info", "commit_id")
    return recorded if isinstance(recorded, str) else None


def _receipt_extras(receipt: Path) -> list[str]:
    # Only an installed sift gets here, so it is on 3.11 or later.
    import tomllib

    requirements = tomllib.loads(receipt.read_text(encoding="utf-8"))["tool"]["requirements"]
    for requirement in requirements:
        if isinstance(requirement, dict) and requirement.get("name") == "sift-eval":
            return list(requirement.get("extras", []))
    return []


def installed_state() -> dict:
    from sift_eval import __version__

    direct_url = direct_url_text()
    receipt = Path(sys.prefix) / "uv-receipt.toml"
    if receipt.is_file():
        managed_by, extras = "uv-tool", _receipt_extras(receipt)
    elif _direct_url_field(direct_url, "dir_info", "editable") is True:
        managed_by, extras = "editable", []
    else:
        managed_by, extras = "other", []
    ui_page = importlib.resources.files("sift_eval").joinpath("ui").joinpath("index.html")
    return {
        "version": __version__,
        "commit": installed_commit(__version__, direct_url),
        "install_dir": sys.prefix,
        "managed_by": managed_by,
        "extras": extras,
        "has_ui": ui_page.is_file(),
        "uv": find_uv(),
    }


def is_update_available(installed: str | None, latest: str) -> bool:
    if not installed:
        return True
    # One side may be abbreviated to 7 characters.
    return not (latest.startswith(installed) or installed.startswith(latest))


def _install_uv() -> None:
    if os.name == "nt":
        command = ["powershell", "-ExecutionPolicy", "ByPass", "-NoProfile", "-Command"]
        command.append("irm https://astral.sh/uv/install.ps1 | iex")
        subprocess.run(command, stdout=sys.stderr, check=True)
        return
    script = _read_bytes("https://astral.sh/uv/install.sh")
    subprocess.run(["sh"], input=script, stdout=sys.stderr, check=True)


def _progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="install.py", description="Install sift as a uv tool")
    parser.add_argument("--trajectory", action="store_true", help="Install the trajectory extra too")
    parser.add_argument("--json", action="store_true", help="Print the result as one JSON object")
    parser.add_argument(
        "--from",
        dest="source",
        default=DEFAULT_SOURCE,
        help="Another latest.json to install from, a file or a URL",
    )
    args = parser.parse_args(argv)
    step = "find uv"
    try:
        uv = find_uv()
        if uv is None:
            step = "install uv"
            _progress("Installing uv")
            _install_uv()
            uv = find_uv()
            if uv is None:
                raise InstallError("uv's installer ran, but uv is not on PATH or in ~/.local/bin")
        step = "read latest.json"
        latest = read_latest(args.source)
        with tempfile.TemporaryDirectory() as folder:
            step = "download the wheel"
            _progress(f"Downloading {latest['wheel']}")
            wheel = download_wheel(latest, Path(folder))
            step = "install sift"
            _progress("Installing sift")
            run_uv_install(uv, wheel, ["trajectory"] if args.trajectory else [])
        step = "find the installed sift"
        bin_dir = _capture([uv, "tool", "dir", "--bin"], "uv tool dir").stdout.strip()
        sift = str((Path(bin_dir) / ("sift.exe" if os.name == "nt" else "sift")).absolute())
        step = "run sift --version"
        version_line = _capture([sift, "--version"], "sift --version").stdout.strip()
    except Exception as exc:  # noqa: BLE001
        # Whatever went wrong, the caller gets one line and exit 1, never a traceback.
        print(f"install.py: could not {step}: {' '.join(str(exc).split())}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"version": latest["version"], "commit": latest["commit"], "path": sift}))
    else:
        print(version_line)
        print(sift)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
