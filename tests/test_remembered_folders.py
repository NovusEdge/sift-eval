"""Folders sift serves every time: the list, `sift folders`, `POST /api/folders` and `sift serve`."""

from __future__ import annotations

import json
import multiprocessing
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from test_serve import _get_json, _make_eval, _request, _running_server

from sift_eval import cli
from sift_eval import remembered_folders as remembered
from sift_eval.cli import main
from sift_eval.remembered_folders import list_path, remember, remembered_folders
from sift_eval.serve import create_server
from sift_eval.store import file_lock


@pytest.fixture(autouse=True)
def _own_config_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The person's own list is never read or written, whatever the platform."""
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert list_path().is_relative_to(tmp_path)


@pytest.fixture
def world(tmp_path: Path) -> Path:
    """Two folders of evals, `given` and `other`, and an empty folder."""
    root = (tmp_path / "world").resolve()
    _make_eval(root / "given" / "shop", "shop", [])
    _make_eval(root / "other" / "billing", "billing", [])
    (root / "empty").mkdir()
    (root / "file.txt").write_text("x", encoding="utf-8")
    return root


def _add(addr: tuple[str, int], body: Any, **sent: Any) -> tuple[int, Any]:
    status, _, raw = _request(addr, "/api/folders", method="POST", body=body, **sent)
    return status, json.loads(raw)


def _names(addr: tuple[str, int]) -> list[str]:
    return [entry["name"] for entry in _get_json(addr, "/api/evals")[1]["evals"]]


def test_a_folder_added_to_a_running_server_is_listed_offered_and_kept(world: Path) -> None:
    with _running_server(world / "given") as addr:
        assert _get_json(addr, "/api/evals")[1]["can_add_folders"] is True
        # A spelling with `..` is saved and served as the folder it names.
        status, body = _add(addr, {"path": str(world / "empty" / ".." / "other")})
        assert (status, body) == (200, {"folder": str(world / "other")})
        listing = _get_json(addr, "/api/evals")[1]
        assert [e["name"] for e in listing["evals"]] == ["billing", "shop"]
        assert listing["new_eval_folders"] == [str(world / "given"), str(world / "other")]

        assert _add(addr, {"path": str(world / "other")})[0] == 200
        # A served folder that was only given is remembered and not served twice.
        assert _add(addr, {"path": str(world / "given")})[1] == {"folder": str(world / "given")}
        assert len(_get_json(addr, "/api/evals")[1]["new_eval_folders"]) == 2
    assert remembered_folders() == [world / "other", world / "given"]


def test_a_path_from_the_home_folder_is_expanded(
    world: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(world))
    monkeypatch.setenv("USERPROFILE", str(world))
    with _running_server(world / "given") as addr:
        assert _add(addr, {"path": "~/other"}) == (200, {"folder": str(world / "other")})


@pytest.mark.parametrize(
    "parts, code",
    [
        (None, "invalid_path"),  # relative
        (("nowhere",), "folder_not_found"),
        (("file.txt",), "folder_not_found"),
        (("given", "shop"), "inside_an_eval"),
        (("given", "shop", "tasks"), "inside_an_eval"),
        (("empty\0",), "invalid_path"),
    ],
)
def test_the_route_and_the_command_refuse_the_same_folders(
    world: Path, parts: tuple[str, ...] | None, code: str, capsys: pytest.CaptureFixture[str]
) -> None:
    path = "other" if parts is None else str(world.joinpath(*parts))
    with _running_server(world / "given") as addr:
        status, body = _add(addr, {"path": path})
        assert (status, body["code"]) == (400, code)
        assert _names(addr) == ["shop"]
    assert not list_path().exists()

    # The command takes a relative path from where it is typed, so that one is not refused.
    if parts is not None:
        assert main(["folders", "add", path]) == 2
        err = capsys.readouterr().err
        assert err.startswith("sift folders: ") and err.count("\n") == 1
        assert not list_path().exists()


@pytest.mark.parametrize(
    "body, status, code",
    [
        ({}, 400, "invalid_request"),
        ({"path": 3}, 400, "invalid_request"),
        (b"[", 400, "invalid_request"),
        (b'{"path": "' + b"a" * 70_000 + b'"}', 413, "body_too_large"),
    ],
)
def test_a_body_that_names_no_folder_is_refused(
    world: Path, body: Any, status: int, code: str
) -> None:
    with _running_server(world / "given") as addr:
        answered, error = _add(addr, body)
    assert (answered, error["code"]) == (status, code)


def test_another_site_cannot_add_a_folder(world: Path) -> None:
    with _running_server(world / "given") as addr:
        wanted = {"path": str(world / "other")}
        assert _add(addr, wanted, origin="http://evil.example")[1]["code"] == "foreign_origin"
        assert _add(addr, wanted, host="evil.example")[1]["code"] == "foreign_host"
    assert remembered_folders() == []


@pytest.mark.parametrize("allowed, code", [(False, "remote_writes_off"), (True, "local_only")])
def test_no_folder_is_added_beyond_loopback(world: Path, allowed: bool, code: str) -> None:
    with _running_server(world / "given", host="0.0.0.0", allow_remote_writes=allowed) as addr:
        assert _get_json(addr, "/api/evals")[1]["can_add_folders"] is False
        status, body = _add(addr, {"path": str(world / "other")})
        assert (status, body["code"]) == (403, code)
        assert _names(addr) == ["shop"]
    assert remembered_folders() == []


@pytest.mark.parametrize("damaged", [b"{", b"{}", b'["relative"]', b"[1]"])
def test_a_list_that_cannot_be_read_is_empty_and_is_left_alone(
    world: Path, damaged: bytes, capsys: pytest.CaptureFixture[str]
) -> None:
    list_path().parent.mkdir(parents=True)
    list_path().write_bytes(damaged)

    assert remembered_folders() == []
    assert remembered_folders() == []
    assert capsys.readouterr().err.count("No folder is remembered") == 1
    assert main(["folders", "add", str(world / "other")]) == 2
    assert main(["folders", "remove", str(world / "other")]) == 2
    with _running_server(world / "given") as addr:
        status, body = _add(addr, {"path": str(world / "other")})
        assert (status, body["code"]) == (500, "folders_unreadable")
        assert _names(addr) == ["shop"]
    assert list_path().read_bytes() == damaged


@pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="needs a folder its owner cannot list"
)
def test_a_folder_that_cannot_be_listed_is_refused(world: Path) -> None:
    (world / "empty").chmod(0)
    try:
        with _running_server(world / "given") as addr:
            status, body = _add(addr, {"path": str(world / "empty")})
    finally:
        (world / "empty").chmod(0o755)
    assert (status, body["code"]) == (400, "folder_not_readable")
    assert remembered_folders() == []


def test_a_list_another_process_holds_is_not_written(
    world: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(remembered, "_LOCK_WAIT_SECS", 0.1)
    list_path().parent.mkdir(parents=True)
    lock = list_path().with_name(f".{list_path().name}.lock")
    with file_lock(lock), _running_server(world / "given") as addr:
        status, body = _add(addr, {"path": str(world / "other")})
        assert _names(addr) == ["shop"]
    assert (status, body["code"]) == (409, "folders_busy")
    assert not list_path().exists()


def _remember_each(folders: list[Path]) -> None:
    for folder in folders:
        remember(folder)


def test_two_processes_writing_the_list_lose_nothing(tmp_path: Path) -> None:
    folders = [tmp_path / f"f{n}" for n in range(60)]
    for folder in folders:
        folder.mkdir()
    # `spawn` everywhere: a fork of a process with threads can hang.
    context = multiprocessing.get_context("spawn")
    writers = [context.Process(target=_remember_each, args=(folders[n::2],)) for n in (0, 1)]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join(timeout=60)

    assert [writer.exitcode for writer in writers] == [0, 0]
    assert sorted(remembered_folders()) == sorted(folders)


def test_folders_are_listed_added_and_removed(
    world: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(world)
    assert main(["folders", "add", "other"]) == 0
    assert main(["folders", "add", str(world / "empty")]) == 0
    assert main(["folders", "add", str(world / "other")]) == 0
    capsys.readouterr()
    assert main(["folders"]) == 0
    assert capsys.readouterr().out.splitlines() == [str(world / "other"), str(world / "empty")]

    # A folder that is gone can still be forgotten.
    (world / "empty").rmdir()
    assert main(["folders", "remove", "empty"]) == 0
    capsys.readouterr()
    assert main(["folders", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"folders": [str(world / "other")]}

    assert main(["folders", "remove", "empty"]) == 2
    assert "Not a remembered folder" in capsys.readouterr().err


@pytest.fixture
def served_by(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    """What `sift serve` hands the server, without starting one."""
    handed: dict[str, Any] = {}

    def keep(paths: list[Path], **options: Any) -> int:
        handed.update(paths=paths, remembered=options["remembered"])
        return 0

    monkeypatch.setattr(cli, "serve_paths", keep)
    yield handed


def test_what_sift_serve_serves(
    world: Path,
    served_by: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(world / "given")

    assert main(["serve"]) == 0
    assert served_by == {"paths": [Path.cwd()], "remembered": []}

    remember(world / "other")
    remember(world / "gone")
    assert main(["serve"]) == 0
    assert served_by == {"paths": [Path.cwd()], "remembered": [world / "other"]}
    assert f"skipping {world / 'gone'}" in capsys.readouterr().err
    assert world / "gone" in remembered_folders()

    assert main(["serve", str(world / "empty")]) == 0
    assert served_by == {"paths": [world / "empty"], "remembered": [world / "other"]}

    assert main(["serve", "--no-remembered"]) == 0
    assert served_by == {"paths": [Path.cwd()], "remembered": []}


@pytest.mark.parametrize(
    "current, is_served",
    [(("given", "shop"), True), (("given",), True), (("empty",), False)],
    ids=["is an eval", "holds evals", "holds none"],
)
def test_with_no_path_the_current_folder_is_served_when_it_holds_evals(
    world: Path,
    served_by: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    current: tuple[str, ...],
    is_served: bool,
) -> None:
    remember(world / "other")
    monkeypatch.chdir(world.joinpath(*current))

    assert main(["serve"]) == 0
    expected = [Path.cwd()] if is_served else []
    assert served_by == {"paths": expected, "remembered": [world / "other"]}


def test_sift_mcp_serves_the_remembered_folders_from_any_folder(
    world: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    handed: list[list[Path]] = []
    monkeypatch.setattr(
        "sift_eval.mcp_server.serve_mcp", lambda paths, **_: handed.append(paths) or 0
    )
    remember(world / "other")
    monkeypatch.chdir(world / "empty")

    assert main(["mcp"]) == 0
    assert main(["mcp", "--no-remembered"]) == 0
    assert main(["mcp", str(world / "given")]) == 0
    assert handed == [[world / "other"], [Path.cwd()], [world / "given", world / "other"]]


def test_a_remembered_folder_is_served_once_beside_one_eval(world: Path) -> None:
    server = create_server(
        [world / "given" / "shop"],
        port=0,
        remembered=[world / "other", world / "given" / "shop", world / "other"],
    )
    try:
        # Still "started on one eval", so the routes without its name stay.
        assert server.single_eval_dir == world / "given" / "shop"
    finally:
        server.server_close()
