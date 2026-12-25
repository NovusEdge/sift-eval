"""The Daytona wrapper against a stand-in for Daytona's API.

The stand-in runs the wrapper's shell commands for real, with a folder of its own in place
of the sandbox's /tmp/sift.
"""

from __future__ import annotations

import io
import json
import os
import re
import signal
import subprocess
import sys
import tarfile
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

DAYTONA_PY = Path(__file__).resolve().parent.parent / "snippets" / "sandboxes" / "daytona.py"

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="the stand-in runs the commands of a Linux sandbox"
)


class FakeDaytona:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir()
        self.created: list[dict[str, Any]] = []
        self.deleted: list[str] = []
        self.uploads: list[bytes] = []
        self.listed: list[dict[str, Any]] = []
        self.state = "started"
        # What a download of the workspace gives in place of the real archive.
        self.archive: bytes | None = None
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: object) -> None:
                pass

            def _answer(self, body: bytes, status: int = 200) -> None:
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _body(self) -> bytes:
                return self.rfile.read(int(self.headers["Content-Length"]))

            def _path_asked_for(self) -> Path:
                return Path(fake.here(parse_qs(urlsplit(self.path).query)["path"][0]))

            def do_POST(self) -> None:
                body = self._body()
                if self.path == "/api/sandbox":
                    fake.created.append(json.loads(body))
                    self._answer(b"{}")
                elif "/files/upload-v2" in self.path:
                    content = body.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
                    fake.uploads.append(content)
                    there = self._path_asked_for()
                    if there.name == "run.sh":
                        content = fake.here(content.decode()).encode()
                    there.write_bytes(content)
                    self._answer(b"{}")
                else:
                    done = subprocess.run(
                        fake.here(json.loads(body)["command"]),
                        shell=True,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                    )
                    answer = {"exitCode": done.returncode, "result": done.stdout.decode()}
                    self._answer(json.dumps(answer).encode())

            def do_GET(self) -> None:
                if "/files/download" in self.path:
                    there = self._path_asked_for()
                    is_workspace = there.name == "out.tgz" and fake.archive is not None
                    self._answer(fake.archive if is_workspace else there.read_bytes())
                elif self.path.startswith("/api/sandbox?"):
                    self._answer(json.dumps({"items": fake.listed}).encode())
                else:
                    info = {"id": "sbx-1", "state": fake.state, "toolboxProxyUrl": fake.url + "/box"}
                    self._answer(json.dumps(info).encode())

            def do_DELETE(self) -> None:
                fake.deleted.append(self.path.rsplit("/", 1)[1])
                self._answer(b"{}")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def here(self, text: str) -> str:
        return re.sub(r"/tmp/sift\b", str(self.folder), text)


@pytest.fixture
def daytona(tmp_path: Path) -> Iterator[FakeDaytona]:
    fake = FakeDaytona(tmp_path / "sandbox")
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    folder = tmp_path / "ws"
    folder.mkdir()
    (folder / "calc.py").write_text("old\n")
    (folder / "unused.py").write_text("x\n")
    return folder


def _command(mode: str, workspace: Path, script: str) -> list[str]:
    run_dir = workspace.parent / "run"
    run_dir.mkdir(exist_ok=True)
    options = ["--mode", mode, "--workspace", str(workspace), "--run-dir", str(run_dir)]
    return [sys.executable, str(DAYTONA_PY), *options, "--", "sh", "-c", script]


def _env(daytona: FakeDaytona, **more: str) -> dict[str, str]:
    inherited = {k: v for k, v in os.environ.items() if not k.startswith(("SIFT_", "GIT_"))}
    return {
        **inherited,
        "DAYTONA_API_KEY": "the account's key",
        "DAYTONA_API_URL": f"{daytona.url}/api",
        "SIFT_DAYTONA_POLL_SECS": "0.05",
        "SIFT_TRIAL": "T1",
        **more,
    }


def _run(
    daytona: FakeDaytona, mode: str, workspace: Path, script: str, **env: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        _command(mode, workspace, script),
        env=_env(daytona, **env),
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize("code", [0, 42, 75])
def test_a_runner_works_on_a_copy_that_comes_back(
    daytona: FakeDaytona, workspace: Path, code: int
) -> None:
    done = _run(
        daytona,
        "runner",
        workspace,
        'echo "$MY_SECRET $SIFT_PROMPT"; echo to-stderr >&2; echo new > calc.py; rm unused.py; '
        f'echo "{{}}" > "$SIFT_RUN_DIR/agent.json"; exit {code}',
        SIFT_PASSTHROUGH_ENV="MY_SECRET,HOME,DAYTONA_API_KEY",
        MY_SECRET="it's $HOME",
        SIFT_PROMPT="two\nlines",
    )

    assert done.returncode == code, done.stderr
    assert done.stdout == "it's $HOME two\nlines\n"
    assert done.stderr == "to-stderr\n"
    assert [path.name for path in workspace.iterdir()] == ["calc.py"]
    assert (workspace / "calc.py").read_text() == "new\n"
    # Without it sift does not know which program ran, and the trial has no trace.
    assert (workspace.parent / "run" / "agent.json").read_text() == "{}\n"
    [spec] = daytona.created
    assert spec["labels"] == {"sift.managed": "true"}
    assert "networkBlockAll" not in spec
    # Daytona keeps and shows what a sandbox is created with.
    assert "it's $HOME" not in json.dumps(spec)
    assert daytona.deleted == [spec["name"]]


def test_the_sandbox_does_not_get_the_key_to_the_account(
    daytona: FakeDaytona, workspace: Path
) -> None:
    passed_on = {"SIFT_PASSTHROUGH_ENV": "DAYTONA_API_KEY,OTHER", "OTHER": "another value"}
    _run(daytona, "runner", workspace, "true", **passed_on)

    sent = b"".join(daytona.uploads) + json.dumps(daytona.created).encode()
    assert b"another value" in sent
    assert b"account" not in sent


def test_a_check_has_no_network_and_changes_nothing(daytona: FakeDaytona, workspace: Path) -> None:
    done = _run(
        daytona, "checker", workspace, "cat calc.py; echo x > calc.py; exit 1",
        SIFT_DAYTONA_ALLOW_DOMAINS="example.com",
    )

    assert (done.returncode, done.stdout) == (1, "old\n")
    assert (workspace / "calc.py").read_text() == "old\n"
    [spec] = daytona.created
    assert spec["networkBlockAll"] is True and "domainAllowList" not in spec
    assert daytona.deleted == [spec["name"]]


def _git(folder: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", *identity, *args], cwd=folder, check=True, capture_output=True)


@pytest.fixture
def image_checkout(tmp_path: Path, workspace: Path) -> Path:
    """The same files as the workspace, as an image has them after its build."""
    folder = tmp_path / "app"
    folder.mkdir()
    for path in workspace.iterdir():
        (folder / path.name).write_bytes(path.read_bytes())
    (workspace / ".gitignore").write_text("deps/\n")
    (workspace / "lock.json").write_text("as committed\n")
    (folder / ".gitignore").write_text("deps/\n")
    (folder / "lock.json").write_text("as committed\n")
    _git(folder, "init", "-q")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-q", "-m", "base")
    (folder / "deps").mkdir()
    (folder / "deps" / "lib.py").write_text("installed\n")
    (folder / "lock.json").write_text("changed by the image's build\n")
    return folder


def _task(workdir: Path) -> str:
    keys = {"sandbox_image": "registry.example/app:1", "sandbox_workdir": str(workdir)}
    return json.dumps({"name": "t", "extra": keys})


def test_a_task_with_an_image_is_worked_on_in_the_images_own_checkout(
    daytona: FakeDaytona, workspace: Path, image_checkout: Path
) -> None:
    done = _run(
        daytona,
        "runner",
        workspace,
        # Committed, staged and left as they are: all of it is the agent's work.
        "cat deps/lib.py; echo new > calc.py; git add calc.py; "
        "git -c user.name=a -c user.email=a@a commit -qm wip; rm unused.py; "
        "mkdir 'a b'; printf '\\000\\001' > 'a b/é.bin'; echo x > deps/more.py",
        SIFT_TASK_JSON=_task(image_checkout),
        SIFT_DAYTONA_IMAGE_RUN="install-agent",
        SIFT_DAYTONA_ALLOW_DOMAINS="api.example.com",
        SIFT_DAYTONA_MEMORY_GB="8",
    )

    assert (done.returncode, done.stdout, done.stderr) == (0, "installed\n", "")
    files = {
        path.relative_to(workspace).as_posix(): path.read_bytes()
        for path in workspace.rglob("*")
        if path.is_file()
    }
    assert files == {
        ".gitignore": b"deps/\n",
        "calc.py": b"new\n",
        "a b/é.bin": b"\0\1",
        # Not the agent's change, and a diff with it would blame the agent for it.
        "lock.json": b"as committed\n",
    }
    [spec] = daytona.created
    assert spec["buildInfo"]["dockerfileContent"] == (
        "FROM registry.example/app:1\nRUN install-agent\n"
    )
    assert spec["domainAllowList"] == "api.example.com"
    assert spec["memory"] == 8


def test_a_file_the_build_and_the_agent_changed_comes_back(
    daytona: FakeDaytona, workspace: Path, image_checkout: Path
) -> None:
    script = "echo by-the-agent >> lock.json"
    done = _run(daytona, "runner", workspace, script, SIFT_TASK_JSON=_task(image_checkout))

    assert done.returncode == 0, done.stderr
    changed = (workspace / "lock.json").read_text()
    assert changed == "changed by the image's build\nby-the-agent\n"


def test_an_image_with_other_files_than_the_workspace_is_not_the_agents_failure(
    daytona: FakeDaytona, workspace: Path, image_checkout: Path
) -> None:
    (workspace / "calc.py").write_text("another version\n")
    script = "echo new > calc.py"
    done = _run(daytona, "runner", workspace, script, SIFT_TASK_JSON=_task(image_checkout))

    assert done.returncode == 75
    assert "same files as the image" in done.stderr


def test_work_done_until_the_time_limit_is_kept(daytona: FakeDaytona, workspace: Path) -> None:
    done = _run(
        daytona, "runner", workspace, "echo half > calc.py; echo printed; sleep 30",
        SIFT_DAYTONA_TIMEOUT="1",
    )

    assert done.returncode == 124
    assert done.stdout == "printed\n"
    assert "time limit of 1s" in done.stderr
    assert (workspace / "calc.py").read_text() == "half\n"


def test_long_output_arrives_whole_and_while_the_command_runs(
    daytona: FakeDaytona, workspace: Path
) -> None:
    script = "echo first; sleep 2; head -c 5000000 /dev/zero | tr '\\0' x; echo; echo last"
    started = time.monotonic()
    proc = subprocess.Popen(
        _command("runner", workspace, script),
        env=_env(daytona),
        stdout=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    assert proc.stdout.readline() == "first\n"
    assert time.monotonic() - started < 2
    rest = proc.stdout.read()
    assert proc.wait(timeout=30) == 0
    assert len(rest) == 5_000_001 + len("last\n") and rest.endswith("x\nlast\n")


def test_a_stopped_wrapper_deletes_its_sandbox(daytona: FakeDaytona, workspace: Path) -> None:
    proc = subprocess.Popen(
        _command("runner", workspace, "echo running; sleep 20"),
        env=_env(daytona),
        stdout=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None and proc.stdout.readline() == "running\n"
    proc.send_signal(signal.SIGTERM)

    # sift kills a wrapper that takes longer than 5 seconds.
    assert proc.wait(timeout=5) == 128 + signal.SIGTERM
    assert daytona.deleted == [daytona.created[0]["name"]]


def test_a_sandbox_that_cannot_be_made_is_not_the_agents_failure(
    daytona: FakeDaytona, workspace: Path
) -> None:
    daytona.state = "build_failed"
    done = _run(daytona, "runner", workspace, "true")

    assert done.returncode == 75 and "build_failed" in done.stderr
    assert daytona.deleted == [daytona.created[0]["name"]]
    assert _run(daytona, "runner", workspace, "true", DAYTONA_API_KEY="").returncode == 75


@pytest.mark.parametrize("kind", ["path", "link"])
def test_an_archive_that_leads_out_of_the_workspace_is_refused(
    daytona: FakeDaytona, workspace: Path, kind: str
) -> None:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        member = tarfile.TarInfo("../escape.txt" if kind == "path" else "link")
        if kind == "link":
            member.type, member.linkname = tarfile.SYMTYPE, "../.."
        archive.addfile(member)
    daytona.archive = buffer.getvalue()

    assert _run(daytona, "runner", workspace, "true").returncode == 75
    assert not (workspace.parent / "escape.txt").exists()
    assert (workspace / "calc.py").read_text() == "old\n"


def test_cleanup_deletes_only_what_the_wrapper_made(daytona: FakeDaytona) -> None:
    daytona.listed = [
        {"id": "ours", "labels": {"sift.managed": "true"}},
        {"id": "someone-elses", "labels": {"owner": "x"}},
        {"id": "unlabelled"},
    ]
    done = subprocess.run([sys.executable, str(DAYTONA_PY), "--cleanup"], env=_env(daytona))

    assert done.returncode == 0
    assert daytona.deleted == ["ours"]
