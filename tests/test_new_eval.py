"""`POST /api/evals`: what it makes, and every request it refuses."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from test_serve import _get_json, _make_eval, _request, _running_server

from sift_eval.cli import main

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
