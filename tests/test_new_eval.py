"""`POST /api/evals`: what it makes, and every request it refuses."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from small_eval import make_eval
from test_blank_eval import PYTHON, git, make_repo, propose_mul
from test_serve import _get_json, _make_eval, _request, _running_server

from sift_eval.cli import main
from sift_eval.new_eval import split_repository
from sift_eval.store import load_suite
from sift_eval.workspace import provision_workspace

# The files the UI's folder shows as papers, checked here against what is written.
INIT_FILES = Path(__file__).parents[1] / "ui" / "src" / "lib" / "data" / "initFiles.json"


def _post(addr: tuple[str, int], body: dict[str, Any], **sent: Any) -> tuple[int, Any]:
    status, _, raw = _request(addr, "/api/evals", method="POST", body=body, **sent)
    return status, json.loads(raw)


def _wanted(folder: Path, name: str, **changed: Any) -> dict[str, Any]:
    return {"name": name, "template": "coding-agent", "folder": str(folder), **changed}


def _everything_in(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*"))


@pytest.fixture
def served(tmp_path: Path) -> Path:
    folder = tmp_path / "evals"
    _make_eval(folder / "shop", "Shop", [])
    return folder


@pytest.mark.parametrize(
    "template, agent", [("coding-agent", "codex"), ("python-agent", None)]
)
def test_a_new_eval_is_what_sift_init_writes(served: Path, template: str, agent: str | None):
    wanted = _wanted(served.resolve(), "orders", template=template)
    if agent:
        wanted["agent"] = agent

    with _running_server(served) as addr:
        status, entry = _post(addr, wanted)
        assert (status, entry["name"], entry["error"], entry["trial_count"]) == (
            200, "orders", None, 0,
        )
        assert entry["guide_path"] == str(served.resolve() / "orders" / "AGENTS.md")
        assert (entry["run_script_path"] is None) == (template == "coding-agent")
        listed = [e["name"] for e in _get_json(addr, "/api/evals")[1]["evals"]]
        assert listed == ["Shop", "orders"]

    written = [p for p in _everything_in(served / "orders") if (served / "orders" / p).is_file()]
    shown = json.loads(INIT_FILES.read_text(encoding="utf-8"))[template]
    assert written == sorted(name.replace("{agent}", agent or "") for name in shown)
    # Nothing is left of the folder it was built in.
    assert sorted(child.name for child in served.iterdir()) == ["orders", "shop"]
    assert main(["validate", str(served / "orders")]) == 0


def test_only_folders_of_evals_are_offered(tmp_path: Path, served: Path):
    single = tmp_path / "single"
    _make_eval(single, "single", [])

    with _running_server(single) as addr:
        assert _get_json(addr, "/api/evals")[1]["new_eval_folders"] == []
        status, body = _post(addr, _wanted(single.resolve(), "orders"))
        assert (status, body["code"]) == (400, "folder_not_offered")
    with _running_server(single, served) as addr:
        assert _get_json(addr, "/api/evals")[1]["new_eval_folders"] == [str(served.resolve())]


def test_no_folder_but_an_offered_one_is_written_to(tmp_path: Path, served: Path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    before = _everything_in(tmp_path)

    with _running_server(served) as addr:
        for folder in (
            str(elsewhere),
            str(tmp_path),
            str(served / "shop"),
            f"{served.resolve()}/../elsewhere",
            f"{served.resolve()}/",
            "evals",
            "",
        ):
            status, body = _post(addr, _wanted(served, "orders") | {"folder": folder})
            assert (status, body["code"]) == (400, "folder_not_offered"), folder

    assert _everything_in(tmp_path) == before


@pytest.mark.parametrize(
    "name",
    [
        "", ".", "..", "a/b", "a\\b", "../up", "/abs", "C:x", "a b", "café", "a\nb", "a\0b",
        "end.", "end ", "x" * 65, "CON", "nul", "Com1", "lpt9.txt", "aux.tar.gz",
    ],
)
def test_a_name_no_system_can_take_is_refused(tmp_path: Path, served: Path, name: str):
    before = _everything_in(tmp_path)

    with _running_server(served) as addr:
        status, body = _post(addr, _wanted(served.resolve(), name))

    assert (status, body["code"]) == (400, "invalid_name"), repr(name)
    assert _everything_in(tmp_path) == before


@pytest.mark.parametrize("name", ["x" * 64, "console", "com10", "v1.2_final-b"])
def test_a_name_near_a_refused_one_is_taken(served: Path, name: str):
    with _running_server(served) as addr:
        assert _post(addr, _wanted(served.resolve(), name))[0] == 200


def test_nothing_that_exists_is_written_over(tmp_path: Path, served: Path):
    other = tmp_path / "other"
    _make_eval(other / "folder-name", "billing", [])
    (served / "notes").write_text("mine", encoding="utf-8")
    (served / "Empty").mkdir()
    before = _everything_in(tmp_path)

    with _running_server(served, other) as addr:
        # A folder, a file, an eval's name in this folder and one in another, each in any case.
        for name in ("empty", "Notes", "SHOP", "Billing"):
            status, body = _post(addr, _wanted(served.resolve(), name))
            assert (status, body["code"]) == (409, "eval_exists"), name

    assert _everything_in(tmp_path) == before
    assert (served / "notes").read_text(encoding="utf-8") == "mine"


def test_a_failure_part_way_leaves_nothing(
    served: Path, monkeypatch: pytest.MonkeyPatch
):
    def fail(*args: Any, **kwargs: Any) -> None:
        raise PermissionError("disk says no")

    # The runner is written last, after the eval's other files.
    monkeypatch.setattr("sift_eval.cli.add_runner", fail)
    before = _everything_in(served)

    with _running_server(served) as addr:
        status, body = _post(addr, _wanted(served.resolve(), "orders", agent="claude"))

    assert (status, body["code"]) == (500, "create_failed")
    assert "disk says no" in body["error"]
    assert _everything_in(served) == before


def test_a_body_that_asks_for_something_else_is_refused(served: Path):
    folder = served.resolve()
    before = _everything_in(served)

    with _running_server(served) as addr:
        for changed, code in (
            ({"template": "python-agent", "agent": "claude"}, "agent_not_allowed"),
            ({"agent": "gemini"}, "invalid_request"),
            ({"agent": ["claude"]}, "invalid_request"),
            ({"template": "../x"}, "invalid_request"),
            ({"name": 7}, "invalid_request"),
            ({"folder": None}, "invalid_request"),
            ({"workspace": str(served)}, "blank_only"),
            ({"test_command": "pytest"}, "blank_only"),
            ({"workspace": ["x"]}, "invalid_request"),
        ):
            status, body = _post(addr, _wanted(folder, "orders") | changed)
            assert (status, body["code"]) == (400, code), changed

    assert _everything_in(served) == before


def test_a_new_eval_is_held_to_the_rules_for_writes(served: Path):
    wanted = _wanted(served.resolve(), "orders")

    with _running_server(served) as addr:
        for sent, code in (
            ({"origin": "http://evil.example"}, "foreign_origin"),
            ({"origin": ""}, "foreign_origin"),
            ({"host": "evil.example"}, "foreign_host"),
        ):
            status, body = _post(addr, wanted, **sent)
            assert (status, body["code"]) == (403, code), sent
    with _running_server(served, host="0.0.0.0") as addr:
        assert _post(addr, wanted)[1]["code"] == "remote_writes_off"
    assert not (served / "orders").exists()
    with _running_server(served, host="0.0.0.0", allow_remote_writes=True) as addr:
        assert _post(addr, wanted)[0] == 200


@pytest.mark.parametrize(
    "raw, wanted",
    [
        ("https://github.com/o/r.git", ("https://github.com/o/r.git", None, True)),
        ("https://github.com/o/r.git@v1.2", ("https://github.com/o/r.git", "v1.2", True)),
        ("https://user@host/o/r", ("https://user@host/o/r", None, True)),
        ("git@github.com:o/r.git", ("git@github.com:o/r.git", None, True)),
        ("git@github.com:o/r.git@main", ("git@github.com:o/r.git", "main", True)),
        ("ssh://git@host:22/o/r.git@abc123", ("ssh://git@host:22/o/r.git", "abc123", True)),
        (
            "https://user@host/o/r.git@feature/x",
            ("https://user@host/o/r.git", "feature/x", True),
        ),
        ("git@github.com:o/r.git@feature/x", ("git@github.com:o/r.git", "feature/x", True)),
        ("https://host", ("https://host", None, True)),
        ("ext::sh -c touch% /tmp/x", ("ext::sh -c touch% /tmp/x", None, False)),
        ("/nowhere/app@v1", ("/nowhere/app", "v1", False)),
    ],
)
def test_a_repository_splits_into_source_and_ref(raw: str, wanted: tuple[str, str | None, bool]):
    assert split_repository(raw) == wanted


def blank(served: Path, name: str, **fields: str) -> dict[str, str]:
    fields = {"agent": "codex", "test_command": "pytest -q", **fields}
    return _wanted(served.resolve(), name, template="blank", **fields)


def test_a_blank_eval_writes_its_files_and_passes_validate(tmp_path: Path, served: Path):
    repo = make_repo(tmp_path / "app")
    command = 'pytest -k "not slow"'
    wanted = blank(served, "blank-one", workspace=f"{repo}@HEAD", test_command=command)

    with _running_server(served) as addr:
        status, entry = _post(addr, wanted)
        assert (status, entry["name"], entry["error"]) == (200, "blank-one", None)

    folder = served / "blank-one"
    written = [p for p in _everything_in(folder) if (folder / p).is_file()]
    shown = json.loads(INIT_FILES.read_text(encoding="utf-8"))["blank"]
    assert written == sorted(name.replace("{agent}", "codex") for name in shown)
    suite = load_suite(folder)
    assert suite.workspace == f"{repo.resolve()}@HEAD"
    assert suite.tasks == {}
    [check] = suite.graders["default"].checks
    # The quotes in the command would break a TOML string written without escaping.
    assert (check.name, check.type, check.config["cmd"]) == ("tests", "command", command)
    assert list(suite.configs) == ["codex"] and suite.default_config == "codex"
    canvas = json.loads((folder / "canvas.sift").read_text(encoding="utf-8"))
    assert canvas == {"version": 1, "cards": [], "links": []}
    assert main(["validate", str(folder)]) == 0


def test_an_eval_with_no_task_and_no_workspace_still_fails_validate(tmp_path: Path):
    root = make_eval(tmp_path / "empty")
    for task_file in (root / "tasks").iterdir():
        task_file.unlink()
    assert main(["validate", str(root)]) != 0


@pytest.mark.parametrize(
    "fields, code",
    [
        ({"workspace": None}, "invalid_workspace"),
        ({"workspace": "relative/path"}, "invalid_workspace"),
        ({"workspace": "{missing}"}, "invalid_workspace"),
        ({"workspace": "{repo}@no-such-ref"}, "invalid_workspace"),
        ({"workspace": "{repo}@--upload-pack=x"}, "invalid_workspace"),
        ({"workspace": "{repo}", "agent": None}, "agent_required"),
        ({"workspace": "{repo}", "test_command": "   "}, "test_command_required"),
        ({"workspace": "{repo}", "test_command": None}, "test_command_required"),
        ({"workspace": "{repo}", "test_command": 'pytest -k "slow'}, "test_command_required"),
    ],
)
def test_a_blank_eval_missing_what_it_needs_is_refused(
    tmp_path: Path, served: Path, fields: dict[str, str | None], code: str
):
    repo = make_repo(tmp_path / "app")
    wanted = blank(served, "blank-two")
    for key, value in fields.items():
        if value is None:
            wanted.pop(key, None)
        else:
            wanted[key] = value.format(repo=repo, missing=tmp_path / "nowhere")
    with _running_server(served) as addr:
        status, body = _post(addr, wanted)
    assert (status, body["code"]) == (400, code)
    assert not (served / "blank-two").exists()


def test_a_git_url_with_a_ref_is_cloned_and_its_tasks_can_be_proposed(
    tmp_path: Path, served: Path
):
    work = make_repo(tmp_path / "work")
    git(work, "checkout", "-q", "-b", "feature/x")
    (work / "only_on_the_branch.py").write_text("", encoding="utf-8")
    git(work, "add", ".")
    git(work, "commit", "-q", "-m", "branch")
    git(work, "checkout", "-q", "-")
    # A clone has no local branch but the remote's default one.
    git(tmp_path, "clone", "-q", "--bare", str(work), "app.git")
    git(served, "init", "-q")
    url = f"{(tmp_path / 'app.git').as_uri()}@feature/x"
    # The starter check runs the hidden test a proposed task brings.
    wanted = blank(served, "cloned", workspace=url, test_command=f"{PYTHON} hidden_mul.py")

    with _running_server(served) as addr:
        status, _ = _post(addr, wanted)

    assert status == 200
    folder = served / "cloned"
    workspace = load_suite(folder).workspace
    assert workspace == f"{(folder / 'repo').resolve()}@feature/x"
    # Relative, so the eval still loads after its folder moves.
    assert 'workspace = "repo@feature/x"' in (folder / "eval.toml").read_text(encoding="utf-8")
    assert main(["validate", str(folder)]) == 0
    trial = provision_workspace(workspace)
    try:
        assert (trial.path / "only_on_the_branch.py").is_file()
    finally:
        trial.remove()
    untracked = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=served,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "cloned/eval.toml" in untracked and "cloned/repo/" not in untracked
    for written in ("../repo", "../repo@feature/x"):
        assert propose_mul(folder, written).revisions[-1].new_task is not None
    assert sorted(child.name for child in served.iterdir()) == [".git", "cloned", "shop"]


@pytest.mark.parametrize(
    "url, code",
    [
        ("{base}/no-repo", "clone_failed"),
        ("{base}/app@no-such-ref", "invalid_workspace"),
        # Nothing listens on port 1, so this fails without the network.
        ("https://someone:s3cret@127.0.0.1:1/r.git", "clone_failed"),
    ],
)
def test_a_url_that_gives_no_eval_leaves_nothing(
    tmp_path: Path, served: Path, url: str, code: str
):
    make_repo(tmp_path / "app")
    wanted = blank(served, "nope", workspace=url.format(base=tmp_path.as_uri()))
    with _running_server(served) as addr:
        status, body = _post(addr, wanted)
    assert (status, body["code"]) == (400, code)
    assert "s3cret" not in json.dumps(body)
    assert sorted(child.name for child in served.iterdir()) == ["shop"]


def test_the_clone_follows_the_persons_git_config_and_keeps_no_token(
    tmp_path: Path, served: Path, monkeypatch: pytest.MonkeyPatch
):
    work = make_repo(tmp_path / "app")
    git(work, "branch", "other")
    git(work, "checkout", "-q", "-b", "main-line")
    config = tmp_path / "gitconfig"
    url = "https://someone:s3cret@example.invalid/app.git"
    config.write_text(
        f'[url "{work.as_uri()}"]\n\tinsteadOf = {url}\n'
        # Would leave no `origin` for the branch and the URL to be found under.
        "[clone]\n\tdefaultRemoteName = upstream\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))

    with _running_server(served) as addr:
        status, body = _post(addr, blank(served, "rewritten", workspace=f"{url}@other"))

    assert status == 200, body
    repo = served / "rewritten" / "repo"
    assert (repo / "app.py").is_file()
    kept = [path for path in (repo / ".git").rglob("*") if path.is_file()]
    assert not [path for path in kept if b"s3cret" in path.read_bytes()]
    remote = subprocess.run(
        ["git", "config", "remote.origin.url"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert remote == "https://example.invalid/app.git"


@pytest.mark.parametrize(
    "url", ["ssh://git@example.invalid/app.git", "git@example.invalid:app.git"]
)
def test_the_clone_keeps_the_ssh_user_a_later_fetch_logs_in_as(
    tmp_path: Path, served: Path, monkeypatch: pytest.MonkeyPatch, url: str
):
    make_repo(tmp_path / "app")
    config = tmp_path / "gitconfig"
    config.write_text(
        f'[url "{(tmp_path / "app").as_uri()}"]\n\tinsteadOf = {url}\n', encoding="utf-8"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))

    with _running_server(served) as addr:
        status, body = _post(addr, blank(served, "over-ssh", workspace=url))

    assert status == 200, body
    stored = (served / "over-ssh" / "repo" / ".git" / "config").read_text(encoding="utf-8")
    assert f"url = {url}\n" in stored


def test_a_taken_name_is_refused_before_the_clone(tmp_path: Path, served: Path):
    wanted = blank(served, "shop", workspace=(tmp_path / "no-repo").as_uri())
    with _running_server(served) as addr:
        status, body = _post(addr, wanted)
    # The URL does not clone, so a clone that ran first would answer clone_failed.
    assert (status, body["code"]) == (409, "eval_exists")


def test_a_server_without_git_says_so(
    tmp_path: Path, served: Path, monkeypatch: pytest.MonkeyPatch
):
    wanted = blank(served, "no-git", workspace=(tmp_path / "app").as_uri())
    with _running_server(served) as addr:
        monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
        status, body = _post(addr, wanted)
    assert (status, body["code"]) == (400, "clone_failed"), body
    assert "git is not installed" in body["error"]
