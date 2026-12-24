from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_serve import _make_eval, _request, _running_server

from sift_eval.user_config import user_config_dir


@pytest.fixture(autouse=True)
def _own_config_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test out of the real configuration folder, whatever the platform."""
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert user_config_dir().is_relative_to(tmp_path)


def _eval_at(tmp_path: Path, name: str = "alpha") -> Path:
    folder = tmp_path / "evals" / name
    _make_eval(folder, name, [])
    return folder


def _put(
    addr: tuple[str, int], path: str, body: bytes | dict[str, Any], tag: str | None, **kwargs: Any
) -> tuple[int, dict[str, str], bytes]:
    headers = {} if tag is None else {"If-Match": tag}
    return _request(addr, path, method="PUT", body=body, headers=headers, **kwargs)


def _tag(addr: tuple[str, int], path: str) -> str:
    return _request(addr, path)[1]["ETag"]


def test_the_persons_document_is_saved_in_the_config_folder(tmp_path: Path) -> None:
    stored = user_config_dir() / "ui.json"
    with _running_server(_eval_at(tmp_path)) as addr:
        status, headers, raw = _request(addr, "/api/preferences")
        assert (status, json.loads(raw)) == (200, {})
        assert headers["ETag"].startswith('"') and headers["ETag"].endswith('"')
        assert not stored.parent.exists()

        document = {"theme": "dark", "currency": "€"}
        status, saved, raw = _put(addr, "/api/preferences", document, headers["ETag"])
        assert (status, json.loads(raw)) == (200, {"saved": True})
        assert saved["ETag"] != headers["ETag"]

        status, after, raw = _request(addr, "/api/preferences")
        assert (status, json.loads(raw), after["ETag"]) == (200, document, saved["ETag"])
        assert stored.read_text(encoding="utf-8").splitlines() == raw.decode().splitlines()
        assert raw.decode().index('"currency": "€"') < raw.decode().index('"theme"')

        # A client may send the tag without its quotes.
        status, _, _ = _put(addr, "/api/preferences", {}, after["ETag"].strip('"'))
        assert status == 200


def test_each_eval_keeps_its_own_document(tmp_path: Path) -> None:
    alpha, beta = _eval_at(tmp_path, "alpha"), _eval_at(tmp_path, "beta")
    with _running_server(alpha, beta) as addr:
        for name in ("alpha", "beta"):
            path = f"/api/evals/{name}/settings"
            assert _put(addr, path, {"of": name}, _tag(addr, path))[0] == 200
        for name in ("alpha", "beta"):
            assert json.loads(_request(addr, f"/api/evals/{name}/settings")[2]) == {"of": name}
    assert json.loads((alpha / "ui.json").read_text(encoding="utf-8")) == {"of": "alpha"}
    assert json.loads((beta / "ui.json").read_text(encoding="utf-8")) == {"of": "beta"}


def test_the_single_eval_route_addresses_the_served_eval(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    with _running_server(folder) as addr:
        assert _put(addr, "/api/settings", {"kept": [1]}, _tag(addr, "/api/settings"))[0] == 200
        assert json.loads(_request(addr, "/api/evals/alpha/settings")[2]) == {"kept": [1]}
    assert (folder / "ui.json").is_file()


def test_a_write_needs_the_current_tag(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    with _running_server(folder) as addr:
        first = _tag(addr, "/api/settings")
        current = _put(addr, "/api/settings", {"n": 1}, first)[1]["ETag"]
        stored = (folder / "ui.json").read_bytes()

        for stale in (first, "*", f"W/{current}"):
            status, headers, raw = _put(addr, "/api/settings", {"n": 2}, stale)
            assert (status, json.loads(raw)["code"]) == (412, "settings_changed"), stale
            assert headers["ETag"] == current

        status, _, raw = _put(addr, "/api/settings", {"n": 2}, None)
        assert (status, json.loads(raw)["code"]) == (428, "precondition_required")
    assert (folder / "ui.json").read_bytes() == stored


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b"[1]", 400),
        (b"{not json", 400),
        (b'{"a": "\\ud800"}', 400),
        (b'{"a": NaN}', 400),
        (b'{"a": "' + b"x" * 70_000 + b'"}', 413),
    ],
    ids=["array", "malformed", "lone_surrogate", "nan", "too_large"],
)
def test_a_refused_body_writes_nothing(tmp_path: Path, body: bytes, expected: int) -> None:
    folder = _eval_at(tmp_path)
    with _running_server(folder) as addr:
        status, _, _ = _put(addr, "/api/settings", body, _tag(addr, "/api/settings"))
        assert status == expected
    assert not (folder / "ui.json").exists()


@pytest.mark.parametrize("damaged", [b"{half", b"[1]", b"\xff\xfe", b'{"a": "\\ud800"}'])
def test_a_damaged_file_is_reported_and_left_alone(tmp_path: Path, damaged: bytes) -> None:
    folder = _eval_at(tmp_path)
    (folder / "ui.json").write_bytes(damaged)
    with _running_server(folder) as addr:
        status, _, raw = _request(addr, "/api/settings")
        assert (status, json.loads(raw)["code"]) == (500, "settings_unreadable")
        assert str(folder / "ui.json") in json.loads(raw)["error"]
        status, _, raw = _put(addr, "/api/settings", {}, '"anything"')
        assert (status, json.loads(raw)["code"]) == (500, "settings_unreadable")
    assert (folder / "ui.json").read_bytes() == damaged


def _nested(depth: int) -> bytes:
    """A small object holding `depth` containers, itself included."""
    return b'{"a": ' + b"[" * (depth - 1) + b"]" * (depth - 1) + b"}"


def test_a_document_nested_past_64_levels_is_refused(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    stored = folder / "ui.json"
    with _running_server(folder) as addr:
        tag = _tag(addr, "/api/settings")
        status, _, raw = _put(addr, "/api/settings", _nested(65), tag)
        assert (status, json.loads(raw)["code"]) == (400, "invalid_request")
        assert not stored.exists()
        assert _put(addr, "/api/settings", _nested(64), tag)[0] == 200

        stored.write_bytes(_nested(65))
        status, _, raw = _request(addr, "/api/settings")
        assert (status, json.loads(raw)["code"]) == (500, "settings_unreadable")


def test_a_write_never_stores_a_file_too_large_to_read(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    # 10 KB as sent, over 600 KB once every item is on its own indented line.
    body = b'{"a": ' + b"[" * 60 + b",".join([b"0"] * 5000) + b"]" * 60 + b"}"
    with _running_server(folder) as addr:
        status, _, _ = _put(addr, "/api/settings", body, _tag(addr, "/api/settings"))
        assert status == 400
    assert not (folder / "ui.json").exists()


def test_a_file_over_1_mb_is_refused(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    # Valid JSON, so only its size can be the reason.
    (folder / "ui.json").write_bytes(b"{}" + b" " * (1024 * 1024))
    with _running_server(folder) as addr:
        status, _, raw = _request(addr, "/api/settings")
    assert (status, json.loads(raw)["code"]) == (500, "settings_unreadable")


@pytest.mark.parametrize(
    "make",
    [
        Path.mkdir,
        pytest.param(
            getattr(os, "mkfifo", None),
            marks=pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs here"),
        ),
    ],
    ids=["folder", "fifo"],
)
def test_a_ui_json_that_is_no_regular_file_is_refused(
    tmp_path: Path, make: Callable[[Path], None]
) -> None:
    folder = _eval_at(tmp_path)
    make(folder / "ui.json")
    with _running_server(folder) as addr:
        status, _, raw = _request(addr, "/api/settings")
    assert (status, json.loads(raw)["code"]) == (500, "settings_unreadable")


def test_a_write_from_another_site_is_refused(tmp_path: Path) -> None:
    with _running_server(_eval_at(tmp_path)) as addr:
        tag = _tag(addr, "/api/preferences")
        status, _, raw = _put(addr, "/api/preferences", {}, tag, origin="http://evil.example")
        assert (status, json.loads(raw)["code"]) == (403, "foreign_origin")
    assert not (user_config_dir() / "ui.json").exists()


def test_a_server_bound_beyond_loopback_saves_settings_only_when_allowed(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    with _running_server(folder, host="0.0.0.0") as addr:
        status, _, raw = _put(addr, "/api/settings", {}, _tag(addr, "/api/settings"))
        assert (status, json.loads(raw)["code"]) == (403, "remote_writes_off")
        assert not (folder / "ui.json").exists()
    with _running_server(folder, host="0.0.0.0", allow_remote_writes=True) as addr:
        assert _put(addr, "/api/settings", {}, _tag(addr, "/api/settings"))[0] == 200


@pytest.mark.parametrize("eval_count", [0, 2])
def test_preferences_need_no_particular_eval(tmp_path: Path, eval_count: int) -> None:
    for index in range(eval_count):
        _eval_at(tmp_path, f"eval{index}")
    (tmp_path / "evals").mkdir(exist_ok=True)
    with _running_server(tmp_path / "evals") as addr:
        tag = _tag(addr, "/api/preferences")
        assert _put(addr, "/api/preferences", {"theme": "light"}, tag)[0] == 200


def test_no_home_folder_is_an_error_with_a_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_home(cls: type[Path]) -> Path:
        raise RuntimeError("Could not determine home directory.")

    folder = _eval_at(tmp_path)
    monkeypatch.setattr(Path, "home", classmethod(no_home))
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.delenv("APPDATA")
    with _running_server(folder) as addr:
        status, _, raw = _request(addr, "/api/preferences")
    assert (status, json.loads(raw)["code"]) == (500, "no_home_folder")


@pytest.mark.parametrize(
    ("platform", "env", "expected"),
    [
        ("win32", {"APPDATA": "{tmp}/roaming"}, "roaming/sift"),
        ("win32", {}, "home/AppData/Roaming/sift"),
        ("darwin", {}, "home/Library/Application Support/sift"),
        ("linux", {"XDG_CONFIG_HOME": "{tmp}/xdg"}, "xdg/sift"),
        ("linux", {"XDG_CONFIG_HOME": "relative/config"}, "home/.config/sift"),
        ("linux", {}, "home/.config/sift"),
    ],
)
def test_the_config_folder_of_each_platform(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
    env: dict[str, str],
    expected: str,
) -> None:
    monkeypatch.delenv("APPDATA")
    monkeypatch.delenv("XDG_CONFIG_HOME")
    for name, value in env.items():
        monkeypatch.setenv(name, value.format(tmp=tmp_path))
    monkeypatch.setattr(sys, "platform", platform)
    assert user_config_dir() == tmp_path / expected
    assert not (tmp_path / expected).exists()
