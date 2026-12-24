"""install.py and the two commands that act on the installed sift."""

import ast
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from sift_eval import install
from sift_eval.cli import main

WHEEL = "sift_eval-0.1.3.dev412+g81f7c65-py3-none-any.whl"
COMMIT = "81f7c65c0f4e2b1d9a7c3e5f8b6d4a2c1e0f9a8b"


def _latest_file(folder: Path, **changes) -> Path:
    content = b"not really a wheel"
    (folder / "wheels").mkdir(exist_ok=True)
    (folder / "wheels" / WHEEL).write_bytes(content)
    latest = {
        "schema": 1,
        "version": "0.1.3.dev412+g81f7c65",
        "commit": COMMIT,
        "wheel": WHEEL,
        "url": f"wheels/{WHEEL}",
        "sha256": hashlib.sha256(content).hexdigest(),
        **changes,
    }
    path = folder / "latest.json"
    path.write_text(json.dumps({k: v for k, v in latest.items() if v is not None}), encoding="utf-8")
    return path


def _installed(**changes) -> dict:
    return {
        "version": "0.1.3.dev412+g81f7c65",
        "commit": "81f7c65",
        "install_dir": "/tools/sift-eval",
        "managed_by": "uv-tool",
        "extras": [],
        "has_ui": True,
        "uv": "/bin/uv",
        **changes,
    }


@pytest.mark.parametrize("changes", [{"schema": 2}, {"sha256": None}])
def test_a_latest_json_sift_cannot_read_says_to_reinstall(tmp_path: Path, changes):
    with pytest.raises(install.InstallError, match="install.py"):
        install.read_latest(str(_latest_file(tmp_path, **changes)))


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
        ("0.1.3.dev412+g81f7c65", None, "81f7c65"),
        ("0.1.3", json.dumps({"vcs_info": {"commit_id": COMMIT}}), COMMIT),
        ("0.1.3", None, None),
        ("0.1.3", json.dumps({"dir_info": {"editable": True}}), None),
    ],
)
def test_the_installed_commit(version, direct_url, commit):
    assert install.installed_commit(version, direct_url) == commit


@pytest.mark.parametrize(
    ("installed", "latest", "newer"),
    [
        ("81f7c65", COMMIT, False),
        (COMMIT, "81f7c65", False),
        ("0000000", COMMIT, True),
        (None, COMMIT, True),
    ],
)
def test_when_an_update_is_available(installed, latest, newer):
    assert install.is_update_available(installed, latest) is newer


def test_the_uv_command_keeps_the_extras():
    command = install.uv_command("uv", Path("w.whl"), ["trajectory"])

    assert command[-1] == "sift-eval[trajectory] @ w.whl"
    assert install.uv_command("uv", Path("w.whl"), [])[-1] == "w.whl"


@pytest.mark.parametrize(("commit", "code"), [("81f7c65", 0), ("0000000", 1)])
def test_update_check(tmp_path: Path, monkeypatch, capsys, commit, code):
    monkeypatch.setattr(install, "installed_state", lambda: _installed(commit=commit, managed_by="editable"))
    source = str(_latest_file(tmp_path))

    assert main(["update", "--check", "--from", source, "--json"]) == code
    assert json.loads(capsys.readouterr().out) == {
        "installed": {"version": "0.1.3.dev412+g81f7c65", "commit": commit},
        "latest": {"version": "0.1.3.dev412+g81f7c65", "commit": COMMIT},
        "update_available": bool(code),
        "updated": False,
    }


def test_update_leaves_an_install_that_is_not_a_uv_tool(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.setattr(install, "installed_state", lambda: _installed(commit=None, managed_by="other"))
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: ran.append(a))

    assert main(["update", "--from", str(_latest_file(tmp_path))]) == 2
    assert ran == []


def test_update_installs_the_checked_wheel_with_the_receipts_extras(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.setattr(
        install, "installed_state", lambda: _installed(commit="0000000", extras=["trajectory"])
    )
    ran = []

    def fake_run(command, **kwargs):
        ran.append((command, Path(command[-1].partition(" @ ")[2]).read_bytes()))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert main(["update", "--from", str(_latest_file(tmp_path)), "--json"]) == 0
    [(command, installed_bytes)] = ran
    assert command[0] == "/bin/uv" and command[-1].startswith("sift-eval[trajectory] @ ")
    assert installed_bytes == b"not really a wheel"
    assert json.loads(capsys.readouterr().out)["updated"] is True


def test_update_reports_what_uv_said_when_it_fails(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.setattr(install, "installed_state", lambda: _installed(commit="0000000"))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda command, **k: subprocess.CompletedProcess(command, 1, "", "error: no such\nplatform\n"),
    )

    assert main(["update", "--from", str(_latest_file(tmp_path)), "--json"]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error == {"kind": "invalid", "message": "uv failed (exit 1): error: no such platform"}


def test_info_has_the_seven_fields(capsys):
    assert main(["info", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)

    assert set(info) == {"version", "commit", "install_dir", "managed_by", "extras", "has_ui", "uv"}


def test_the_installer_prints_only_the_result_on_stdout(tmp_path: Path, monkeypatch, capsys):
    ran = []

    def fake_run(command, **kwargs):
        ran.append(command)
        stdout = str(tmp_path / "bin") + "\n" if command[1:3] == ["tool", "dir"] else ""
        if command[1:] == ["--version"]:
            stdout = "sift 0.1.3.dev412+g81f7c65\n"
        return subprocess.CompletedProcess(command, 0, stdout, "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(install, "find_uv", lambda: "/bin/uv")

    assert install.main(["--from", str(_latest_file(tmp_path))]) == 0
    sift = ran[-1][0]
    assert Path(sift).parent == tmp_path / "bin"
    assert capsys.readouterr().out.splitlines() == ["sift 0.1.3.dev412+g81f7c65", sift]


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
