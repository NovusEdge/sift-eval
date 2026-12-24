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
# Windows process creation flags, which `subprocess` names only on Windows.
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_CREATE_NO_WINDOW = 0x08000000


class InstallError(ValueError):
    pass


def manual_install_command() -> str:
    if os.name == "nt":
        return f"irm {_SCRIPT_URL} | python -I -"
    # -I keeps a `json.py` in the current folder from being imported by the piped script.
    return f"curl -LsSf {_SCRIPT_URL} | python3 -I -"


def _is_url(source: str) -> bool:
    return source.startswith(("http://", "https://"))


def _read_bytes(source: str) -> bytes:
    if not _is_url(source):
        return Path(source).read_bytes()
    request = urllib.request.Request(source, headers={"User-Agent": "sift-install"})
    try:
        with urllib.request.urlopen(request, timeout=_NETWORK_TIMEOUT_SECS) as response:
            return response.read()
    except UnicodeError as exc:
        raise InstallError(f"{source}: this URL cannot be encoded") from exc
    except OSError as exc:
        raise InstallError(f"{source}: {exc}") from exc
    # A response cut short raises IncompleteRead, which is neither OSError nor ValueError.
    except http.client.HTTPException as exc:
        raise InstallError(f"{source}: the download broke off ({type(exc).__name__})") from exc


def read_latest(source: str) -> dict:
    """Read a latest.json, with `url` made absolute against where the file came from."""
    reinstall = f"reinstall with install.py: {manual_install_command()}"
    content = _read_bytes(source)
    try:
        latest = json.loads(content)
    except ValueError as exc:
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
        # A downloaded file must not be able to point sift at a file on this machine.
        if not _is_url(url):
            raise InstallError(f"{source} names a wheel that is not an http(s) URL")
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


def uv_command(
    uv: str, wheel: Path, extras: list[str], with_packages: list[str] | None = None
) -> list[str]:
    spec = f"sift-eval[{','.join(extras)}] @ {wheel}" if extras else str(wheel)
    # The trajectory extra's package needs 3.12; on 3.11 it installs nothing, without an error.
    python = ">=3.12" if "trajectory" in extras else ">=3.11"
    added = [arg for package in with_packages or [] for arg in ("--with", package)]
    return [uv, "tool", "install", "--force", "--python", python, *added, spec]


def _capture(
    command: list[str], name: str, env: dict | None = None
) -> subprocess.CompletedProcess:
    done = subprocess.run(
        command, capture_output=True, encoding="utf-8", errors="replace", env=env
    )
    if done.returncode != 0:
        said = " ".join(done.stderr.split())
        raise InstallError(f"{name} failed (exit {done.returncode}): {said}")
    return done


def run_uv_install(
    uv: str,
    wheel: Path,
    extras: list[str],
    with_packages: list[str] | None = None,
    env: dict | None = None,
) -> None:
    done = _capture(uv_command(uv, wheel, extras, with_packages), "uv", env)
    # Stdout is left to the caller's result.
    sys.stderr.write(done.stderr)


def check_sift_version(sift: str, version: str) -> None:
    said = _capture([sift, "--version"], "sift --version").stdout.strip()
    if version not in said:
        raise InstallError(f"uv succeeded, but {sift} still says {said!r}, not {version}")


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


def _stamped_commit(version: str) -> str | None:
    stamped = re.search(r"\+g([0-9a-f]+)", version)
    return stamped.group(1) if stamped else None


def installed_commit(version: str, direct_url: str | None) -> str | None:
    """The commit a build was made from: a wheel has it in its version, and a git install
    records it in direct_url.json (PEP 610)."""
    stamped = _stamped_commit(version)
    if stamped:
        return stamped
    recorded = _direct_url_field(direct_url, "vcs_info", "commit_id")
    return recorded if isinstance(recorded, str) else None


def _receipt_path() -> Path:
    return Path(sys.prefix) / "uv-receipt.toml"


def read_receipt() -> dict:
    """What uv recorded about this tool: the `extras` of sift, the `others` requirements
    added beside it, and the path of its `sift` program (None when it lists none)."""
    # Only an installed sift gets here, so it is on 3.11 or later.
    import tomllib

    tool = tomllib.loads(_receipt_path().read_text(encoding="utf-8"))["tool"]
    extras, others = [], []
    for requirement in tool["requirements"]:
        if isinstance(requirement, dict) and requirement.get("name") == "sift-eval":
            extras = list(requirement.get("extras", []))
        else:
            others.append(requirement)
    sift = None
    for entrypoint in tool.get("entrypoints", []):
        if entrypoint.get("name") in ("sift", "sift.exe"):
            sift = entrypoint.get("install-path")
    return {"extras": extras, "others": others, "sift": sift}


def with_packages(others: list) -> list[str]:
    """The `--with` arguments that put the receipt's added requirements back."""
    packages = []
    for requirement in others:
        is_plain = isinstance(requirement, dict) and set(requirement) <= {"name", "specifier"}
        if not is_plain:
            raise InstallError(
                f"this install also holds {requirement}, which sift update cannot carry "
                f"over. Reinstalling drops it, so add it again afterwards as you first did: "
                f"{manual_install_command()}"
            )
        packages.append(requirement["name"] + requirement.get("specifier", ""))
    return packages


def tool_folders(sift: str) -> dict:
    """The variables that make uv install over this tool, wherever it was put."""
    return {
        "UV_TOOL_DIR": str(Path(sys.prefix).parent),
        "UV_TOOL_BIN_DIR": str(Path(sift).parent),
    }


def tool_environment(sift: str) -> dict:
    return {**os.environ, **tool_folders(sift)}


def update_runs_after_exit() -> bool:
    # On Windows uv cannot remove a tool's folder while its sift.exe and python.exe run,
    # and a failed attempt leaves the install partly removed.
    return os.name == "nt"


def _powershell_string(value: object) -> str:
    # PowerShell also ends a single-quoted string at a typographic quote, U+2018 to U+201B.
    # Escapes keep this file ASCII: PowerShell 5.1 pipes it into Python as README shows.
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", str(value)) + "'"


def update_script(pids: list[int], command: list[str], environment: dict, folder: Path) -> str:
    """PowerShell that runs `command` once the processes `pids` have ended."""
    log = _powershell_string(folder / "update.log")
    append = f"Out-File -LiteralPath {log} -Append -Encoding utf8"
    run = " ".join(_powershell_string(argument) for argument in command)
    lines = [f"'Waiting for sift to end' | Out-File -LiteralPath {log} -Encoding utf8"]
    # One call each, so that a process already gone does not end the wait for the other.
    # The timeout covers a process id that Windows has given to another program.
    lines += [f"Wait-Process -Id {pid} -Timeout 60 -ErrorAction SilentlyContinue" for pid in pids]
    lines += [f"$env:{name} = {_powershell_string(value)}" for name, value in environment.items()]
    lines += [
        # The sift.exe launcher can outlive both processes for a moment.
        "foreach ($attempt in 1..5) {",
        # "$_" keeps PowerShell 5.1 from logging uv's stderr lines as PowerShell errors.
        f'    & {run} 2>&1 | ForEach-Object {{ "$_" }} | {append}',
        "    $code = $LASTEXITCODE",
        "    if ($code -eq 0) { break }",
        "    Start-Sleep -Seconds 2",
        "}",
        f'"uv exit code: $code" | {append}',
        "if ($code -eq 0) {",
        f"    Get-ChildItem -LiteralPath {_powershell_string(folder)} -Filter *.whl | Remove-Item",
        "}",
    ]
    return "\n".join(lines) + "\n"


def start_update_after_exit(command: list[str], environment: dict, folder: Path) -> Path:
    """Start a process that runs `command` after this sift has ended; return its log file."""
    script = folder / "update.ps1"
    # The parent is the launcher that started this Python.
    pids = [os.getpid(), os.getppid()]
    # PowerShell 5.1 reads a file without a BOM in the ANSI code page.
    script.write_text(update_script(pids, command, environment, folder), encoding="utf-8-sig")
    command_line = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    # PowerShell exits at once when it has no console at all (DETACHED_PROCESS), so it gets
    # a hidden one. Leaving the launcher's job keeps the script alive when sift.exe ends.
    flags = _CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP
    for creationflags in (flags | _CREATE_BREAKAWAY_FROM_JOB, flags):
        try:
            subprocess.Popen(
                command_line,
                creationflags=creationflags,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
        except PermissionError:
            # A job that forbids leaving it refuses the first set of flags.
            continue
        break
    else:
        raise InstallError("Windows refused to start the process that finishes the update")
    return folder / "update.log"


def installed_state() -> dict:
    from sift_eval import __version__

    direct_url = direct_url_text()
    # `uv tool install -e` writes a receipt too, so editable is asked first.
    if _direct_url_field(direct_url, "dir_info", "editable") is True:
        managed_by, extras = "editable", []
    elif _receipt_path().is_file():
        managed_by, extras = "uv-tool", read_receipt()["extras"]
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


def is_update_available(version: str, latest_commit: str) -> bool:
    # Only CI stamps the commit into a version, and only CI's wheels carry the UI. Any other
    # install moves to the published wheel, even one built from the same commit.
    installed = _stamped_commit(version)
    if installed is None:
        return True
    # One side may be abbreviated to 7 characters.
    return not (latest_commit.startswith(installed) or installed.startswith(latest_commit))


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
        # Not TemporaryDirectory: on Windows a virus scanner can still hold the wheel, and
        # its clean-up would then fail a finished install (ignore_cleanup_errors is 3.10).
        folder = tempfile.mkdtemp()
        try:
            step = "download the wheel"
            _progress(f"Downloading {latest['wheel']}")
            wheel = download_wheel(latest, Path(folder))
            step = "install sift"
            _progress("Installing sift")
            run_uv_install(uv, wheel, ["trajectory"] if args.trajectory else [])
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        step = "find the installed sift"
        bin_dir = _capture([uv, "tool", "dir", "--bin"], "uv tool dir").stdout.strip()
        sift = str((Path(bin_dir) / ("sift.exe" if os.name == "nt" else "sift")).absolute())
        step = "run sift --version"
        version_line = _capture([sift, "--version"], "sift --version").stdout.strip()
    except Exception as exc:  # noqa: BLE001
        # Whatever went wrong, the caller gets one line and exit 1, never a traceback.
        print(f"install.py: could not {step}: {' '.join(str(exc).split())}", file=sys.stderr)
        return 1
    # A piped stdout on Windows may not encode the user's folder name, and sift is already
    # installed by now.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        reconfigure(errors="backslashreplace")
    if args.json:
        print(json.dumps({"version": latest["version"], "commit": latest["commit"], "path": sift}))
    else:
        print(version_line)
        print(sift)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
