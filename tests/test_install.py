"""install.py and the two commands that act on the installed sift."""

import ast
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import sift_eval
from sift_eval import cli, install
from sift_eval.cli import main

WHEEL = "sift_eval-0.1.3.dev412+g81f7c65-py3-none-any.whl"
NEW_VERSION = "0.1.3.dev412+g81f7c65"
OLD_VERSION = "0.1.3.dev400+g0000000"
COMMIT = "81f7c65c0f4e2b1d9a7c3e5f8b6d4a2c1e0f9a8b"


@pytest.fixture(autouse=True)
def _update_in_process(monkeypatch):
    # The suite also runs on Windows, where an update is handed to a PowerShell script.
    monkeypatch.setattr(install, "update_runs_after_exit", lambda: False)


def _latest(**changes) -> dict:
    content = b"not really a wheel"
    latest = {
        "schema": 1,
        "version": NEW_VERSION,
        "commit": COMMIT,
        "wheel": WHEEL,
        "url": f"wheels/{WHEEL}",
        "sha256": hashlib.sha256(content).hexdigest(),
        **changes,
    }
    return {key: value for key, value in latest.items() if value is not None}


def _latest_file(folder: Path, **changes) -> Path:
    (folder / "wheels").mkdir(exist_ok=True)
    (folder / "wheels" / WHEEL).write_bytes(b"not really a wheel")
    path = folder / "latest.json"
    path.write_text(json.dumps(_latest(**changes)), encoding="utf-8")
    return path


def _installed(**changes) -> dict:
    return {
        "version": OLD_VERSION,
        "commit": "0000000",
        "install_dir": "/tools/sift-eval",
        "managed_by": "uv-tool",
        "extras": [],
        "has_ui": True,
        "uv": "/bin/uv",
        **changes,
    }


def _uv_tool(folder: Path, monkeypatch, *requirements: str) -> Path:
    """Make sys.prefix a uv tool environment, and return the path of its sift program."""
    prefix = folder / "tools" / "sift-eval"
    prefix.mkdir(parents=True)
    sift = folder / "bin" / "sift"
    listed = ", ".join(requirements or ('{ name = "sift-eval" }',))
    (prefix / "uv-receipt.toml").write_text(
        f"[tool]\nrequirements = [{listed}]\n"
        f'entrypoints = [{{ name = "sift", install-path = "{sift.as_posix()}" }}]\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "prefix", str(prefix))
    return sift


def _fake_uv(monkeypatch, *, version_after: str = NEW_VERSION) -> list:
    """Stand in for uv and the installed sift; return the (command, kwargs) of each call."""
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        stdout = f"sift {version_after}\n" if command[1:] == ["--version"] else ""
        return subprocess.CompletedProcess(command, 0, stdout, "")

    monkeypatch.setattr(subprocess, "run", run)
    return calls


@pytest.mark.parametrize("changes", [{"schema": 2}, {"sha256": None}])
def test_a_latest_json_sift_cannot_read_says_to_reinstall(tmp_path: Path, changes):
    with pytest.raises(install.InstallError):
        install.read_latest(str(_latest_file(tmp_path, **changes)))


@pytest.mark.parametrize(
    "source",
    ["not-utf-8", "http://127.0.0.1:9/é/latest.json", "http://127.0.0.1:9/latest.json"],
)
def test_a_latest_json_that_cannot_be_fetched_or_decoded_is_named(
    tmp_path: Path, monkeypatch, source
):
    def refused(*args, **kwargs):
        raise urllib.error.URLError("Connection refused")

    if source.endswith("9/latest.json"):
        monkeypatch.setattr(urllib.request, "urlopen", refused)
    if source == "not-utf-8":
        source = str(tmp_path / "latest.json")
        Path(source).write_bytes(b"\xff\x00{")

    with pytest.raises(install.InstallError) as raised:
        install.read_latest(source)

    assert str(raised.value).startswith(source)


@pytest.mark.parametrize(
    ("url", "resolved"),
    [
        ("wheels/a.whl", "https://host.invalid/rolling/wheels/a.whl"),
        ("C:\\somewhere\\a.whl", None),
    ],
)
def test_a_remote_latest_json_names_only_http_wheels(monkeypatch, url, resolved):
    body = json.dumps(_latest(url=url)).encode("utf-8")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(body))
    source = "https://host.invalid/rolling/latest.json"

    if resolved is None:
        with pytest.raises(install.InstallError):
            install.read_latest(source)
    else:
        assert install.read_latest(source)["url"] == resolved


def test_a_wheel_beside_a_local_latest_json_is_downloaded(tmp_path: Path):
    latest = install.read_latest(str(_latest_file(tmp_path)))
    (tmp_path / "download").mkdir()

    wheel = install.download_wheel(latest, tmp_path / "download")

    assert wheel == tmp_path / "download" / WHEEL
    assert wheel.read_bytes() == b"not really a wheel"


def test_a_wheel_with_another_hash_is_refused(tmp_path: Path):
    latest = install.read_latest(str(_latest_file(tmp_path, sha256="0" * 64)))
    (tmp_path / "download").mkdir()

    with pytest.raises(install.InstallError, match="SHA-256"):
        install.download_wheel(latest, tmp_path / "download")

    assert list((tmp_path / "download").iterdir()) == []


def test_a_wheel_name_cannot_leave_the_download_folder(tmp_path: Path):
    with pytest.raises(install.InstallError):
        install.read_latest(str(_latest_file(tmp_path, wheel="../outside.whl")))


@pytest.mark.parametrize(
    ("version", "direct_url", "commit"),
    [
        (NEW_VERSION, None, "81f7c65"),
        ("0.1.3", json.dumps({"vcs_info": {"commit_id": COMMIT}}), COMMIT),
        ("0.1.3", None, None),
        ("0.1.3", json.dumps({"dir_info": {"editable": True}}), None),
    ],
)
def test_the_installed_commit(version, direct_url, commit):
    assert install.installed_commit(version, direct_url) == commit


@pytest.mark.parametrize(
    ("version", "latest_commit", "suffix"),
    [("0.1.3", COMMIT, f" (commit {COMMIT})"), (NEW_VERSION, COMMIT, "")],
)
def test_the_version_line(monkeypatch, capsys, version, latest_commit, suffix):
    recorded = json.dumps({"vcs_info": {"commit_id": latest_commit}})
    monkeypatch.setattr(install, "direct_url_text", lambda: recorded)
    monkeypatch.setattr(cli, "__version__", version)

    with pytest.raises(SystemExit):
        main(["--version"])

    assert capsys.readouterr().out == f"sift {version}{suffix}\n"


@pytest.mark.parametrize(
    ("version", "latest_commit", "is_available"),
    [
        (NEW_VERSION, COMMIT, False),
        ("0.1.3.dev412+g81f7c65c0f4e", "81f7c65", False),
        (OLD_VERSION, COMMIT, True),
        # A git install at the published commit has no UI until it moves to the wheel.
        ("0.1.3", COMMIT, True),
    ],
)
def test_when_an_update_is_available(version, latest_commit, is_available):
    assert install.is_update_available(version, latest_commit) is is_available


@pytest.mark.parametrize(
    ("extras", "python", "spec"),
    [
        ([], ">=3.11", "w.whl"),
        (["trajectory"], ">=3.12", "sift-eval[trajectory] @ w.whl"),
    ],
)
def test_the_uv_command(extras, python, spec):
    assert install.uv_command("uv", Path("w.whl"), extras) == [
        "uv", "tool", "install", "--force", "--python", python, spec,
    ]  # fmt: skip


def test_uv_is_found_where_its_installer_puts_it(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert install.find_uv() is None
    uv = Path.home() / ".local" / "bin" / ("uv.exe" if os.name == "nt" else "uv")
    uv.parent.mkdir(parents=True)
    uv.write_bytes(b"")

    assert install.find_uv() == str(uv)


@pytest.mark.parametrize(
    ("receipt_extras", "editable", "managed_by", "extras"),
    [
        ("", False, "uv-tool", []),
        (', extras = ["trajectory"]', False, "uv-tool", ["trajectory"]),
        ("", True, "editable", []),
        (None, False, "other", []),
    ],
)
def test_how_sift_is_installed(
    tmp_path: Path, monkeypatch, receipt_extras, editable, managed_by, extras
):
    if receipt_extras is None:
        monkeypatch.setattr(sys, "prefix", str(tmp_path))
    else:
        _uv_tool(tmp_path, monkeypatch, f'{{ name = "sift-eval"{receipt_extras} }}')
    direct_url = json.dumps({"dir_info": {"editable": True}}) if editable else None
    monkeypatch.setattr(install, "direct_url_text", lambda: direct_url)

    state = install.installed_state()

    assert (state["managed_by"], state["extras"]) == (managed_by, extras)


def test_info_reports_the_installed_state(tmp_path: Path, monkeypatch, capsys):
    _uv_tool(tmp_path, monkeypatch, '{ name = "sift-eval", extras = ["trajectory"] }')
    monkeypatch.setattr(sift_eval, "__version__", NEW_VERSION)
    monkeypatch.setattr(install, "direct_url_text", lambda: None)
    monkeypatch.setattr(install, "find_uv", lambda: "/bin/uv")

    assert main(["info", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "version": NEW_VERSION,
        "commit": "81f7c65",
        "install_dir": str(tmp_path / "tools" / "sift-eval"),
        "managed_by": "uv-tool",
        "extras": ["trajectory"],
        "has_ui": (Path(install.__file__).parent / "ui" / "index.html").is_file(),
        "uv": "/bin/uv",
    }


@pytest.mark.parametrize(("version", "code"), [(NEW_VERSION, 0), (OLD_VERSION, 1)])
def test_update_check(tmp_path: Path, monkeypatch, capsys, version, code):
    state = _installed(version=version, managed_by="editable")
    monkeypatch.setattr(install, "installed_state", lambda: state)
    source = str(_latest_file(tmp_path))

    assert main(["update", "--check", "--from", source, "--json"]) == code
    assert json.loads(capsys.readouterr().out) == {
        "installed": {"version": version, "commit": "0000000"},
        "latest": {"version": NEW_VERSION, "commit": COMMIT},
        "update_available": bool(code),
        "updated": False,
        "scheduled": False,
    }


@pytest.mark.parametrize("changes", [{"managed_by": "other"}, {"uv": None}])
def test_update_runs_nothing_when_it_cannot_install(
    tmp_path: Path, monkeypatch, capsys, changes
):
    _uv_tool(tmp_path, monkeypatch)
    monkeypatch.setattr(install, "installed_state", lambda: _installed(**changes))
    calls = _fake_uv(monkeypatch)

    assert main(["update", "--from", str(_latest_file(tmp_path))]) == 2
    assert calls == []


def test_update_installs_over_this_install_and_keeps_what_it_had(
    tmp_path: Path, monkeypatch, capsys
):
    sift = _uv_tool(
        tmp_path,
        monkeypatch,
        '{ name = "sift-eval", extras = ["trajectory"] }',
        '{ name = "litellm", specifier = ">=1.0" }',
    )
    monkeypatch.setattr(install, "installed_state", lambda: _installed(extras=["trajectory"]))
    calls = _fake_uv(monkeypatch)

    assert main(["update", "--from", str(_latest_file(tmp_path)), "--json"]) == 0
    (uv_call, uv_kwargs), (check_call, _) = calls
    assert uv_call[0] == "/bin/uv"
    assert uv_call[-3:-1] == ["--with", "litellm>=1.0"]
    assert uv_call[-1].startswith("sift-eval[trajectory] @ ")
    assert uv_kwargs["env"]["UV_TOOL_DIR"] == str(tmp_path / "tools")
    assert uv_kwargs["env"]["UV_TOOL_BIN_DIR"] == str(tmp_path / "bin")
    assert uv_kwargs["env"]["PATH"] == os.environ["PATH"]
    assert (Path(check_call[0]), check_call[1:]) == (sift, ["--version"])
    result = json.loads(capsys.readouterr().out)
    assert (result["updated"], result["scheduled"], "log" in result) == (True, False, False)


def test_on_windows_update_leaves_uv_to_a_detached_script(tmp_path: Path, monkeypatch, capsys):
    _uv_tool(tmp_path, monkeypatch)
    monkeypatch.setattr(install, "installed_state", _installed)
    monkeypatch.setattr(install, "update_runs_after_exit", lambda: True)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    calls = _fake_uv(monkeypatch)
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, **k: started.append((command, k)))

    assert main(["update", "--from", str(_latest_file(tmp_path)), "--json"]) == 0

    assert calls == []
    ((command, kwargs),) = started
    assert command[0] == "powershell"
    # CREATE_NO_WINDOW, and not DETACHED_PROCESS (0x8): with no console PowerShell exits at once.
    assert kwargs["creationflags"] & 0x08000000
    assert not kwargs["creationflags"] & 0x00000008
    script = Path(command[-1])
    assert script.read_bytes().startswith(b"\xef\xbb\xbf")
    # sift is gone before uv reads the wheel, so the wheel has to outlive the command.
    assert (script.parent / WHEEL).read_bytes() == b"not really a wheel"
    result = json.loads(capsys.readouterr().out)
    assert (result["updated"], result["scheduled"]) == (False, True)
    assert result["log"] == str(script.parent / "update.log")


def test_the_update_script_quotes_what_it_is_given():
    # U+2019 closes a single-quoted PowerShell string just as an apostrophe does.
    folder = Path("C:/Users/Zoë O'Brien/Temp dir")
    command = ["C:/Zoë O'Brien/uv.exe", "tool", "install", "--with", "a>=1", "C:/O’Neil/x.whl"]

    script = install.update_script(
        [111, 222], command, {"UV_TOOL_DIR": "C:/Zoë O'Brien/tools"}, folder
    )

    lines = script.splitlines()
    assert any(line.startswith("Wait-Process -Id 111 ") for line in lines)
    assert any(line.startswith("Wait-Process -Id 222 ") for line in lines)
    assert "$env:UV_TOOL_DIR = 'C:/Zoë O''Brien/tools'" in lines
    ran = (
        "& 'C:/Zoë O''Brien/uv.exe' 'tool' 'install' '--with' 'a>=1' 'C:/O’’Neil/x.whl'"
    )
    assert any(line.strip().startswith(ran) for line in lines)
    assert str(folder).replace("'", "''") in script


def test_update_fails_when_the_installed_sift_did_not_change(tmp_path: Path, monkeypatch, capsys):
    _uv_tool(tmp_path, monkeypatch)
    monkeypatch.setattr(install, "installed_state", _installed)
    _fake_uv(monkeypatch, version_after=OLD_VERSION)

    assert main(["update", "--from", str(_latest_file(tmp_path))]) == 2
    assert capsys.readouterr().out == ""


def test_update_refuses_to_drop_a_package_it_cannot_pass_on(tmp_path: Path, monkeypatch, capsys):
    _uv_tool(
        tmp_path,
        monkeypatch,
        '{ name = "sift-eval" }',
        '{ name = "mylib", url = "https://host.invalid/mylib.whl" }',
    )
    monkeypatch.setattr(install, "installed_state", _installed)
    calls = _fake_uv(monkeypatch)

    assert main(["update", "--from", str(_latest_file(tmp_path)), "--json"]) == 2
    assert "mylib" in json.loads(capsys.readouterr().out)["error"]["message"]
    assert calls == []


def test_update_reports_what_uv_said_when_it_fails(tmp_path: Path, monkeypatch, capsys):
    _uv_tool(tmp_path, monkeypatch)
    monkeypatch.setattr(install, "installed_state", _installed)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda command, **k: subprocess.CompletedProcess(command, 1, "", "error: no such\nplatform\n"),
    )

    assert main(["update", "--from", str(_latest_file(tmp_path)), "--json"]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error == {"kind": "invalid", "message": "uv failed (exit 1): error: no such platform"}


def _fake_installer_run(monkeypatch, bin_dir: Path) -> list:
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        stdout = f"{bin_dir}\n" if command[1:3] == ["tool", "dir"] else ""
        if command[1:] == ["--version"]:
            stdout = f"sift {NEW_VERSION}\n"
        return subprocess.CompletedProcess(command, 0, stdout, "")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(install, "find_uv", lambda: "/bin/uv")
    return calls


def test_the_installer_prints_only_the_result_on_stdout(tmp_path: Path, monkeypatch, capsys):
    calls = _fake_installer_run(monkeypatch, tmp_path / "bin")

    assert install.main(["--trajectory", "--from", str(_latest_file(tmp_path))]) == 0
    sift = calls[-1][0]
    assert Path(sift).parent == tmp_path / "bin"
    assert calls[0][-1].startswith("sift-eval[trajectory] @ ")
    assert capsys.readouterr().out.splitlines() == [f"sift {NEW_VERSION}", sift]


def test_the_installer_succeeds_when_stdout_cannot_encode_the_path(tmp_path: Path, monkeypatch):
    _fake_installer_run(monkeypatch, tmp_path / "Юрий")
    written = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(written, encoding="cp1252"))

    assert install.main(["--from", str(_latest_file(tmp_path))]) == 0
    sys.stdout.flush()
    assert b"\\u042e" in written.getvalue()


def test_the_installer_exits_1_when_sift_does_not_start(tmp_path: Path, monkeypatch, capsys):
    def fake_run(command, **kwargs):
        code = 1 if command[1:] == ["--version"] else 0
        return subprocess.CompletedProcess(command, code, str(tmp_path), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(install, "find_uv", lambda: "/bin/uv")

    assert install.main(["--from", str(_latest_file(tmp_path))]) == 1
    assert capsys.readouterr().out == ""


def test_the_installer_parses_on_python_3_8():
    # An old system Python has to start it before uv can pick a newer one for sift.
    source = Path(install.__file__).read_text(encoding="utf-8")

    ast.parse(source, feature_version=(3, 8))
