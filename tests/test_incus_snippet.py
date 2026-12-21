from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INCUS_PY = REPO_ROOT / "snippets" / "sandboxes" / "incus.py"


def _make_fake_incus(tmp_path: Path) -> tuple[Path, Path]:
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir(exist_ok=True)
    log_file = tmp_path / "incus_calls.jsonl"
    fake_incus = fake_bin / "incus"
    fake_incus.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        f"with open({str(log_file)!r}, 'a', encoding='utf-8') as f:\n"
        "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "sub = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "if sub == 'list':\n"
        "    out = os.environ.get('FAKE_INCUS_LIST', '')\n"
        "    if out:\n"
        "        sys.stdout.write(out)\n"
        "    sys.exit(0)\n"
        "if sub == os.environ.get('FAKE_INCUS_FAIL_CMD', ''):\n"
        "    sys.stderr.write(f'simulated failure in {sub}\\n')\n"
        "    sys.exit(1)\n"
        "if sub == 'exec':\n"
        "    if os.environ.get('FAKE_INCUS_WAIT_FOR_SIGNAL') == '1':\n"
        "        sys.stdout.write('READY\\n')\n"
        "        sys.stdout.flush()\n"
        "        sys.stdin.read()\n"
        "    sys.exit(int(os.environ.get('FAKE_INCUS_EXEC_RC', '0')))\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    fake_incus.chmod(0o755)
    return fake_bin, log_file


def _run_wrapper(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(INCUS_PY), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _read_calls(log_file: Path) -> list[list[str]]:
    if not log_file.exists():
        return []
    return [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line]


def _extract_env_pairs(exec_call: list[str]) -> list[str]:
    pairs: list[str] = []
    i = 0
    while i < len(exec_call):
        if exec_call[i] == "--":
            break
        if exec_call[i] == "--env" and i + 1 < len(exec_call):
            pairs.append(exec_call[i + 1])
            i += 2
        else:
            i += 1
    return pairs


def test_incus_snippet_exists_executable_and_compiles():
    assert INCUS_PY.is_file(), f"Missing snippet: {INCUS_PY}"
    assert os.access(INCUS_PY, os.X_OK), f"Snippet not executable: {INCUS_PY}"
    res = subprocess.run(
        [sys.executable, "-m", "py_compile", str(INCUS_PY)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"Syntax error in {INCUS_PY}: {res.stderr}"


def test_incus_missing_on_path_exits_75(tmp_path: Path):
    empty_bin = tmp_path / "empty_bin"
    empty_bin.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    res_normal = _run_wrapper(
        ["--mode", "runner", "--workspace", str(ws), "--run-dir", str(rdir), "--", "echo", "hi"],
        env={"PATH": str(empty_bin)},
    )
    assert res_normal.returncode == 75
    assert "incus not found" in res_normal.stderr

    res_cleanup = _run_wrapper(["--cleanup"], env={"PATH": str(empty_bin)})
    assert res_cleanup.returncode == 75
    assert "incus not found" in res_cleanup.stderr


def test_runner_mode_without_image_exits_75(tmp_path: Path):
    fake_bin, log_file = _make_fake_incus(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    res = _run_wrapper(
        ["--mode", "runner", "--workspace", str(ws), "--run-dir", str(rdir), "--", "echo", "hi"],
        env={"PATH": str(fake_bin)},
    )
    assert res.returncode == 75
    assert "SIFT_INCUS_IMAGE is required" in res.stderr
    assert _read_calls(log_file) == []


def test_runner_mode_lifecycle_env_forwarding_and_multiline_prompt(tmp_path: Path):
    fake_bin, log_file = _make_fake_incus(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    multiline_prompt = "Fix the bug\nSIFT_FAKE=1\nThanks"
    env = {
        "PATH": str(fake_bin),
        "SIFT_INCUS_IMAGE": "my-agent-image",
        "SIFT_INCUS_CPUS": "4",
        "SIFT_INCUS_MEMORY": "4GiB",
        "SIFT_INCUS_VM": "1",
        "SIFT_INCUS_SHIFT": "1",
        "SIFT_TRIAL": "trial-1",
        "SIFT_PROMPT": multiline_prompt,
        "SIFT_WORKSPACE": "/host/should-not-win",
        "SIFT_RUN_DIR": "/host/run-should-not-win",
        "SIFT_PASSTHROUGH_ENV": "ANTHROPIC_API_KEY, MISSING_VAR , OPENAI_API_KEY",
        "ANTHROPIC_API_KEY": "sk-ant-test",
        "OPENAI_API_KEY": "sk-oai-test",
        "UNRELATED_SECRET": "must-not-forward",
    }

    res = _run_wrapper(
        [
            "--mode",
            "runner",
            "--workspace",
            str(ws),
            "--run-dir",
            str(rdir),
            "--",
            "python3",
            "-c",
            "print('ok')",
        ],
        env=env,
    )
    assert res.returncode == 0, res.stderr

    calls = _read_calls(log_file)
    # init, device work, device siftrun, start, exec, delete (NO eth0 none in runner mode)
    assert [c[0] for c in calls] == ["init", "config", "config", "start", "exec", "delete"]

    init_call = calls[0]
    assert init_call[1] == "my-agent-image"
    instance_name = init_call[2]
    assert instance_name.startswith("sift-trial-1-runner-")
    assert re.fullmatch(r"[a-z0-9][a-z0-9-]*[a-z0-9]", instance_name)
    assert len(instance_name) <= 63
    assert "--ephemeral" in init_call
    assert "--vm" in init_call
    assert init_call[init_call.index("-c") :] == [
        "-c",
        "user.sift.managed=true",
        "-c",
        "limits.cpu=4",
        "-c",
        "limits.memory=4GiB",
    ]

    assert calls[1] == [
        "config",
        "device",
        "add",
        instance_name,
        "work",
        "disk",
        f"source={ws}",
        "path=/work",
        "shift=true",
    ]
    assert calls[2] == [
        "config",
        "device",
        "add",
        instance_name,
        "siftrun",
        "disk",
        f"source={rdir}",
        "path=/sift-run",
        "shift=true",
    ]
    assert not any("eth0" in c for c in calls)
    assert calls[3] == ["start", instance_name]

    exec_call = calls[4]
    assert exec_call[:4] == ["exec", instance_name, "--cwd", "/work"]
    sep = exec_call.index("--")
    assert exec_call[sep + 1 :] == ["python3", "-c", "print('ok')"]

    env_pairs = _extract_env_pairs(exec_call)
    assert "SIFT_WORKSPACE=/work" in env_pairs
    assert "SIFT_RUN_DIR=/sift-run" in env_pairs
    assert f"SIFT_WORKSPACE={env['SIFT_WORKSPACE']}" not in env_pairs
    assert f"SIFT_RUN_DIR={env['SIFT_RUN_DIR']}" not in env_pairs
    assert f"SIFT_PROMPT={multiline_prompt}" in env_pairs
    assert "SIFT_FAKE=1" not in env_pairs
    assert "ANTHROPIC_API_KEY=sk-ant-test" in env_pairs
    assert "OPENAI_API_KEY=sk-oai-test" in env_pairs
    assert not any(p.startswith("MISSING_VAR=") for p in env_pairs)
    assert not any(p.startswith("UNRELATED_SECRET=") for p in env_pairs)

    assert calls[5] == ["delete", "--force", instance_name]


def test_checker_mode_defaults_and_disables_network(tmp_path: Path):
    fake_bin, log_file = _make_fake_incus(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    res = _run_wrapper(
        ["--mode", "checker", "--workspace", str(ws), "--run-dir", str(rdir), "--", "pytest", "-q"],
        env={"PATH": str(fake_bin)},
    )
    assert res.returncode == 0, res.stderr

    calls = _read_calls(log_file)
    # init, device work, device siftrun, device eth0 none, start, exec, delete
    assert [c[0] for c in calls] == [
        "init",
        "config",
        "config",
        "config",
        "start",
        "exec",
        "delete",
    ]

    init_call = calls[0]
    instance_name = init_call[2]
    assert init_call == [
        "init",
        "images:ubuntu/24.04",
        instance_name,
        "--ephemeral",
        "-c",
        "user.sift.managed=true",
        "-c",
        "limits.cpu=2",
        "-c",
        "limits.memory=2GiB",
    ]
    assert "--vm" not in init_call
    assert calls[1] == [
        "config",
        "device",
        "add",
        instance_name,
        "work",
        "disk",
        f"source={ws}",
        "path=/work",
    ]
    assert calls[2] == [
        "config",
        "device",
        "add",
        instance_name,
        "siftrun",
        "disk",
        f"source={rdir}",
        "path=/sift-run",
    ]
    assert calls[3] == ["config", "device", "add", instance_name, "eth0", "none"]
    assert calls[4] == ["start", instance_name]
    assert calls[5][:4] == ["exec", instance_name, "--cwd", "/work"]
    assert calls[6] == ["delete", "--force", instance_name]


def test_preserves_exit_codes_and_always_cleans_up(tmp_path: Path):
    fake_bin, log_file = _make_fake_incus(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    for code in (0, 42, 75):
        log_file.unlink(missing_ok=True)
        res = _run_wrapper(
            ["--mode", "runner", "--workspace", str(ws), "--run-dir", str(rdir), "--", "true"],
            env={
                "PATH": str(fake_bin),
                "SIFT_INCUS_IMAGE": "agent:latest",
                "FAKE_INCUS_EXEC_RC": str(code),
            },
        )
        assert res.returncode == code
        calls = _read_calls(log_file)
        instance_name = calls[0][2]
        assert calls[-1] == ["delete", "--force", instance_name]


def test_setup_failure_exits_75_and_cleans_up(tmp_path: Path):
    fake_bin, log_file = _make_fake_incus(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    res = _run_wrapper(
        ["--mode", "checker", "--workspace", str(ws), "--run-dir", str(rdir), "--", "true"],
        env={"PATH": str(fake_bin), "FAKE_INCUS_FAIL_CMD": "start"},
    )
    assert res.returncode == 75
    calls = _read_calls(log_file)
    instance_name = calls[0][2]
    assert not any(c[0] == "exec" for c in calls)
    assert calls[-1] == ["delete", "--force", instance_name]


def test_instance_name_sanitization_and_length_limit(tmp_path: Path):
    fake_bin, log_file = _make_fake_incus(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    long_dirty_trial = "Trial_UPPER/with.dots/and_" + ("x" * 100) + "---"
    res = _run_wrapper(
        ["--mode", "checker", "--workspace", str(ws), "--run-dir", str(rdir), "--", "true"],
        env={"PATH": str(fake_bin), "SIFT_TRIAL": long_dirty_trial},
    )
    assert res.returncode == 0
    calls = _read_calls(log_file)
    instance_name = calls[0][2]
    assert len(instance_name) <= 63
    assert re.fullmatch(r"[a-z0-9][a-z0-9-]*[a-z0-9]", instance_name)
    assert instance_name.startswith("sift-trial-upper-with-dots-and-")
    assert "-checker-" in instance_name


def test_cleanup_flag_deletes_listed_instances(tmp_path: Path):
    fake_bin, log_file = _make_fake_incus(tmp_path)

    res = _run_wrapper(
        ["--cleanup"],
        env={
            "PATH": str(fake_bin),
            "FAKE_INCUS_LIST": "sift-t1-runner-101\nsift-t2-checker-202\n",
        },
    )
    assert res.returncode == 0
    calls = _read_calls(log_file)
    assert calls == [
        ["list", "--format", "csv", "-c", "n", "user.sift.managed=true"],
        ["delete", "--force", "sift-t1-runner-101", "sift-t2-checker-202"],
    ]

    # Empty list should not invoke delete
    log_file.unlink()
    res_empty = _run_wrapper(
        ["--cleanup"],
        env={"PATH": str(fake_bin), "FAKE_INCUS_LIST": ""},
    )
    assert res_empty.returncode == 0
    assert _read_calls(log_file) == [
        ["list", "--format", "csv", "-c", "n", "user.sift.managed=true"]
    ]


def test_sigterm_triggers_force_delete_cleanup(tmp_path: Path):
    fake_bin, log_file = _make_fake_incus(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    proc = subprocess.Popen(
        [
            sys.executable,
            str(INCUS_PY),
            "--mode",
            "checker",
            "--workspace",
            str(ws),
            "--run-dir",
            str(rdir),
            "--",
            "sleep",
            "10",
        ],
        env={"PATH": str(fake_bin), "FAKE_INCUS_WAIT_FOR_SIGNAL": "1"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    ready_line = proc.stdout.readline()
    assert ready_line.strip() == "READY"

    proc.send_signal(signal.SIGTERM)
    rc = proc.wait(timeout=5)
    assert rc == 128 + signal.SIGTERM

    calls = _read_calls(log_file)
    instance_name = calls[0][2]
    delete_calls = [c for c in calls if c[0] == "delete"]
    assert delete_calls == [["delete", "--force", instance_name]]
