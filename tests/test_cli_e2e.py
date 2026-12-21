import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from sift_eval.cli import main
from sift_eval.store import load_suite

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cli_full_lifecycle_init_run_grade_regrade_report_gate_inspect(tmp_path: Path, capsys):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0
    assert (suite_dir / "eval.toml").is_file()

    # Create a real fixture repo and a deterministic mock runner + mock sandbox wrapper
    fx = tmp_path / "fixture"
    fx.mkdir()
    (fx / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (fx / "test_calc.py").write_text("from calc import add\ndef test_add():\n    assert add(2, 3) == 5\n")

    runner = suite_dir / "mock_agent.py"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import pathlib\n"
        "pathlib.Path('calc.py').write_text('def add(a, b):\\n    return a + b\\n')\n"
        "print('fixed')\n"
    )
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)

    sandbox_log = tmp_path / "sandbox_modes.log"
    sandbox = suite_dir / "mock_sandbox.py"
    sandbox.write_text(
        f"#!{sys.executable}\n"
        "import subprocess, sys, pathlib\n"
        "args = sys.argv[1:]\n"
        "mode = args[args.index('--mode') + 1]\n"
        f"with open({str(sandbox_log)!r}, 'a') as f: f.write(mode + '\\n')\n"
        "cmd = args[args.index('--') + 1:]\n"
        "sys.exit(subprocess.call(cmd))\n"
    )
    sandbox.chmod(sandbox.stat().st_mode | stat.S_IEXEC)

    (suite_dir / "tasks" / "example.toml").write_text(
        f'name = "fix-add"\nprompt = "Fix add"\nworkspace = "{fx}"\nimmutable_paths = ["test_calc.py"]\n'
    )
    (suite_dir / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../mock_agent.py"\nsandbox = "../mock_sandbox.py"\n'
    )
    (suite_dir / "graders" / "default.toml").write_text(
        'name = "default"\n\n'
        '[[checks]]\nname = "dg"\ntype = "diff_guard"\nanti_cheat = true\nrequired = true\n\n'
        '[[checks]]\nname = "ut"\ntype = "test_truth"\nframework = "pytest"\n'
        f'cmd = "{sys.executable} -m pytest -q"\nneeds_workspace = true\nrequired = true\n'
    )

    assert main(["run", str(suite_dir), "-n", "3", "-g"]) == 0
    modes = sandbox_log.read_text().splitlines()
    assert "runner" in modes and "checker" in modes

    assert main(["grade", str(suite_dir), "--regrade"]) == 0

    capsys.readouterr()
    assert main(["report", str(suite_dir), "--k", "3", "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["configs"]["default"]["pass^3"] == 1.0

    assert main(["gate", str(suite_dir), "--k", "3", "--min-trials", "3", "--min-pass-all-k", "1.0"]) == 0

    trial_dirs = list((suite_dir / "runs" / rep["suite"] / "fix-add" / "default").iterdir())
    assert len(trial_dirs) == 3
    capsys.readouterr()
    assert main(["inspect", str(trial_dirs[0])]) == 0
    inspected = capsys.readouterr().out
    assert "fix-add" in inspected and "pass" in inspected


def test_shell_snippets_pass_bash_syntax_and_exit_75_translation(tmp_path: Path):
    shell_files = [
        REPO_ROOT / "snippets" / "sandboxes" / "docker.sh",
        REPO_ROOT / "snippets" / "sandboxes" / "nix-develop.sh",
        REPO_ROOT / "snippets" / "runners" / "run-pi.sh",
        REPO_ROOT / "snippets" / "runners" / "run-claude.sh",
        REPO_ROOT / "snippets" / "runners" / "run-codex.sh",
    ]
    for sf in shell_files:
        assert sf.is_file(), f"Missing snippet {sf}"
        assert os.access(sf, os.X_OK), f"Snippet not executable: {sf}"
        res = subprocess.run(["bash", "-n", str(sf)], capture_output=True, text=True)
        assert res.returncode == 0, f"Syntax error in {sf}: {res.stderr}"

    # Verify bundled runner translates HTTP 429 rate-limit exit 1 -> exit 75 (EX_TEMPFAIL)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_claude = fake_bin / "claude"
    fake_claude.write_text("#!/usr/bin/env bash\necho 'HTTP 429 rate_limit_error' >&2\nexit 1\n")
    fake_claude.chmod(0o755)

    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    env["ANTHROPIC_API_KEY"] = "dummy"
    env["SIFT_PROMPT"] = "hello"
    env["SIFT_RUN_DIR"] = str(tmp_path)
    res = subprocess.run(
        [str(REPO_ROOT / "snippets" / "runners" / "run-claude.sh")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 75


def test_docker_sandbox_preserves_exit_codes_across_cleanup_trap(tmp_path: Path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    docker_log = tmp_path / "docker.log"
    fake_docker = fake_bin / "docker"
    fake_docker.write_text(
        "#!/usr/bin/env bash\n"
        f"echo \"$1\" >> {str(docker_log)!r}\n"
        "if [[ \"$1\" == \"run\" ]]; then\n"
        "  exit \"${FAKE_DOCKER_RC:-0}\"\n"
        "fi\n"
        "exit 0\n"
    )
    fake_docker.chmod(0o755)

    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    for code in (75, 42, 0):
        docker_log.unlink(missing_ok=True)
        env = dict(os.environ)
        env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
        env["FAKE_DOCKER_RC"] = str(code)
        res = subprocess.run(
            [
                str(REPO_ROOT / "snippets" / "sandboxes" / "docker.sh"),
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
            env=env,
            capture_output=True,
            text=True,
        )
        assert res.returncode == code
        logged = docker_log.read_text().splitlines()
        assert "run" in logged and "rm" in logged


def test_bundled_templates_load_cleanly_via_load_suite():
    for template_name in ("coding-agent", "python-agent"):
        tdir = REPO_ROOT / "snippets" / "templates" / template_name
        assert tdir.is_dir(), f"Missing template dir: {tdir}"
        suite = load_suite(tdir)
        assert suite.tasks
        assert suite.configs
        assert suite.graders


def test_cli_gate_exposes_allow_ungraded_and_allow_stale(tmp_path: Path):
    suite_dir = tmp_path / "evals"
    assert main(["init", str(suite_dir), "--template", "coding-agent"]) == 0

    fx = tmp_path / "fixture"
    fx.mkdir()
    (fx / "hello.txt").write_text("hi\n")

    runner = suite_dir / "mock_agent.py"
    runner.write_text(f"#!{sys.executable}\nprint('ok')\n")
    runner.chmod(runner.stat().st_mode | stat.S_IEXEC)

    (suite_dir / "tasks" / "example.toml").write_text(
        f'name = "t1"\nprompt = "Say hi"\nworkspace = "{fx}"\n'
    )
    (suite_dir / "configs" / "default.toml").write_text(
        'name = "default"\nrunner = "../mock_agent.py"\n'
    )

    # Run once WITHOUT grading -> 1 ungraded run, 0 graded
    assert main(["run", str(suite_dir), "-n", "1"]) == 0
    assert main(["gate", str(suite_dir), "--min-trials", "0"]) == 1
    assert main(["gate", str(suite_dir), "--min-trials", "0", "--allow-ungraded", "1"]) == 0

    # Grade, then mutate grader so grade becomes stale
    assert main(["grade", str(suite_dir)]) == 0
    (suite_dir / "graders" / "default.toml").write_text(
        'name = "default"\n\n'
        '[[checks]]\nname = "dg"\ntype = "diff_guard"\nanti_cheat = true\nrequired = true\n\n'
        '[[checks]]\nname = "out"\ntype = "output"\ncontains = ["ok"]\n'
    )
    assert main(["gate", str(suite_dir), "--min-trials", "1"]) == 1
    assert main(["gate", str(suite_dir), "--min-trials", "1", "--allow-stale", "1"]) == 0


def test_docker_sandbox_exits_75_when_docker_missing_and_handles_multiline_prompt(
    tmp_path: Path,
):
    docker_sh = REPO_ROOT / "snippets" / "sandboxes" / "docker.sh"
    bash_bin = shutil.which("bash") or "/bin/bash"
    empty_bin = tmp_path / "empty_bin"
    empty_bin.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()
    rdir = tmp_path / "run"
    rdir.mkdir()

    # (a) Missing docker binary -> exit 75 (EX_TEMPFAIL)
    res_missing = subprocess.run(
        [
            bash_bin,
            str(docker_sh),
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
        env={"PATH": str(empty_bin)},
        capture_output=True,
        text=True,
    )
    assert res_missing.returncode == 75
    assert "docker not found" in res_missing.stderr

    res_cleanup_missing = subprocess.run(
        [bash_bin, str(docker_sh), "--cleanup"],
        env={"PATH": str(empty_bin)},
        capture_output=True,
        text=True,
    )
    assert res_cleanup_missing.returncode == 75

    # (b) Multi-line SIFT_PROMPT containing "\nSIFT_FAKE=1" must NOT pass "-e SIFT_FAKE"
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    args_log = tmp_path / "docker_args.log"
    fake_docker = fake_bin / "docker"
    fake_docker.write_text(
        "#!/usr/bin/env bash\n"
        "if [[ \"$1\" == \"run\" ]]; then\n"
        f"  printf '%s\\n' \"$@\" > {str(args_log)!r}\n"
        "fi\n"
        "exit 0\n"
    )
    fake_docker.chmod(0o755)

    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    env["SIFT_PROMPT"] = "Fix the bug\nSIFT_FAKE=1\nThanks"
    env.pop("SIFT_FAKE", None)

    res_multi = subprocess.run(
        [
            str(docker_sh),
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
        env=env,
        capture_output=True,
        text=True,
    )
    assert res_multi.returncode == 0
    logged_args = args_log.read_text(encoding="utf-8").splitlines()
    assert "SIFT_PROMPT" in logged_args
    assert "SIFT_FAKE" not in logged_args
