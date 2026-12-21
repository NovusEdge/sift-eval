from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DAYTONA_PY = REPO_ROOT / "snippets" / "sandboxes" / "daytona.py"


def _write_fake_daytona(bin_dir: Path, log_path: Path, state_dir: Path) -> Path:
    script = bin_dir / "daytona"
    script.write_text(
        f"#!{sys.executable}\n"
        "import base64, io, json, os, shutil, subprocess, sys, tarfile\n"
        "from pathlib import Path\n"
        f"LOG = Path({str(log_path)!r})\n"
        f"STATE = Path({str(state_dir)!r})\n"
        "STATE.mkdir(parents=True, exist_ok=True)\n"
        "args = sys.argv[1:]\n"
        "with LOG.open('a', encoding='utf-8') as f:\n"
        "    f.write(json.dumps(args) + '\\n')\n"
        "if args[:2] == ['sandbox', 'create']:\n"
        "    rc = int(os.environ.get('FAKE_CREATE_RC', '0'))\n"
        "    sys.exit(rc)\n"
        "if args[:2] == ['sandbox', 'delete']:\n"
        "    sys.exit(0)\n"
        "if args[:2] == ['sandbox', 'list']:\n"
        "    print(os.environ.get('FAKE_LIST_JSON', json.dumps({'items': []})))\n"
        "    sys.exit(0)\n"
        "if args[:2] == ['sandbox', 'exec']:\n"
        "    sep = args.index('--')\n"
        "    shell_cmd = ' '.join(args[sep + 1:])\n"
        "    remote_work = STATE / 'work'\n"
        "    remote_work.mkdir(exist_ok=True)\n"
        "    if '/tmp/.sift_in.b64' in shell_cmd:\n"
        "        sys.exit(0)\n"
        "    if '__SIFT_TAR_BEGIN__' in shell_cmd:\n"
        "        buf = io.BytesIO()\n"
        "        with tarfile.open(fileobj=buf, mode='w:gz') as tf:\n"
        "            payload = os.environ.get('FAKE_REMOTE_FILE', 'updated\\n').encode()\n"
        "            ti = tarfile.TarInfo(os.environ.get('FAKE_REMOTE_NAME', 'calc.py'))\n"
        "            ti.size = len(payload)\n"
        "            tf.addfile(ti, io.BytesIO(payload))\n"
        "        print('__SIFT_TAR_BEGIN__')\n"
        "        print(base64.b64encode(buf.getvalue()).decode('ascii'))\n"
        "        print('__SIFT_TAR_END__')\n"
        "        sys.exit(0)\n"
        "    if 'FAKE_EXEC_OUT' in os.environ:\n"
        "        print(os.environ['FAKE_EXEC_OUT'])\n"
        "    sys.exit(int(os.environ.get('FAKE_EXEC_RC', '0')))\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def test_daytona_snippet_exists_executable_and_compiles():
    assert DAYTONA_PY.is_file()
    assert os.access(DAYTONA_PY, os.X_OK)
    res = subprocess.run([sys.executable, "-m", "py_compile", str(DAYTONA_PY)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_daytona_missing_binary_exits_75(tmp_path: Path):
    empty_bin = tmp_path / "empty"
    empty_bin.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    for extra in (["--mode", "runner", "--workspace", str(ws), "--run-dir", str(rdir), "--", "echo", "hi"], ["--cleanup"]):
        res = subprocess.run(
            [sys.executable, str(DAYTONA_PY), *extra],
            env={"PATH": str(empty_bin)},
            capture_output=True,
            text=True,
        )
        assert res.returncode == 75
        assert "daytona not found" in res.stderr


def test_daytona_runner_and_checker_lifecycle_and_exit_codes(tmp_path: Path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    log_path = tmp_path / "daytona.log"
    state_dir = tmp_path / "state"
    _write_fake_daytona(fake_bin, log_path, state_dir)

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "calc.py").write_text("old\n", encoding="utf-8")
    rdir = tmp_path / "run"
    rdir.mkdir()

    # 1. Runner mode: network enabled, syncs back workspace changes, preserves exit codes
    for code in (0, 42, 75):
        log_path.unlink(missing_ok=True)
        env = dict(os.environ)
        env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
        env["SIFT_TRIAL"] = "T1"
        env["SIFT_PROMPT"] = "fix\nSIFT_FAKE=1"
        env["SIFT_PASSTHROUGH_ENV"] = "HOME,MY_SECRET"
        env["MY_SECRET"] = "tok123"
        env["SIFT_DAYTONA_CPU"] = "2"
        env["SIFT_DAYTONA_MEMORY"] = "2048"
        env["FAKE_EXEC_RC"] = str(code)
        env["FAKE_EXEC_OUT"] = "ran ok"
        env["FAKE_REMOTE_FILE"] = f"edited-{code}\n"

        res = subprocess.run(
            [
                sys.executable,
                str(DAYTONA_PY),
                "--mode",
                "runner",
                "--workspace",
                str(ws),
                "--run-dir",
                str(rdir),
                "--",
                "python3",
                "-c",
                "print(1)",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        assert res.returncode == code
        assert "ran ok" in res.stdout
        assert (ws / "calc.py").read_text(encoding="utf-8") == f"edited-{code}\n"

        calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
        create_call = calls[0]
        assert create_call[:2] == ["sandbox", "create"]
        assert "--network-block-all" not in create_call
        assert "sift.managed=true" in create_call
        assert "MY_SECRET=tok123" in create_call
        assert not any(arg.startswith("HOME=") for arg in create_call)
        assert not any(arg.startswith("SIFT_FAKE=") for arg in create_call)
        assert calls[-1][:2] == ["sandbox", "delete"]

    # 2. Checker mode: passes --network-block-all and does NOT overwrite host workspace
    log_path.unlink(missing_ok=True)
    (ws / "calc.py").write_text("keep-me\n", encoding="utf-8")
    env_chk = dict(os.environ)
    env_chk["PATH"] = f"{fake_bin}:{env_chk.get('PATH', '')}"
    env_chk["FAKE_REMOTE_FILE"] = "should-not-download\n"
    res_chk = subprocess.run(
        [
            sys.executable,
            str(DAYTONA_PY),
            "--mode",
            "checker",
            "--workspace",
            str(ws),
            "--run-dir",
            str(rdir),
            "--",
            "pytest",
            "-v",
        ],
        env=env_chk,
        capture_output=True,
        text=True,
    )
    assert res_chk.returncode == 0
    assert (ws / "calc.py").read_text(encoding="utf-8") == "keep-me\n"
    calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    assert "--network-block-all" in calls[0]
    assert calls[-1][:2] == ["sandbox", "delete"]


def test_daytona_cleanup_and_path_traversal_rejection(tmp_path: Path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    log_path = tmp_path / "daytona.log"
    state_dir = tmp_path / "state"
    _write_fake_daytona(fake_bin, log_path, state_dir)

    # --cleanup deletes ONLY sift.managed=true sandboxes
    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    env["FAKE_LIST_JSON"] = json.dumps(
        {
            "items": [
                {"id": "sbx-sift-1", "labels": {"sift.managed": "true"}},
                {"id": "sbx-other-2", "labels": {"owner": "someone"}},
            ]
        }
    )
    res = subprocess.run(
        [sys.executable, str(DAYTONA_PY), "--cleanup"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    deletes = [c for c in calls if c[:2] == ["sandbox", "delete"]]
    assert deletes == [["sandbox", "delete", "sbx-sift-1"]]

    # Malicious tar member '../escape.txt' from sandbox must be rejected with exit 75
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "ok.txt").write_text("hi\n", encoding="utf-8")
    rdir = tmp_path / "run"
    rdir.mkdir()
    env_bad = dict(env)
    env_bad["FAKE_REMOTE_NAME"] = "../escape.txt"
    res_bad = subprocess.run(
        [
            sys.executable,
            str(DAYTONA_PY),
            "--mode",
            "runner",
            "--workspace",
            str(ws),
            "--run-dir",
            str(rdir),
            "--",
            "echo",
            "hi",
        ],
        env=env_bad,
        capture_output=True,
        text=True,
    )
    assert res_bad.returncode == 75
    assert not (tmp_path / "escape.txt").exists()
