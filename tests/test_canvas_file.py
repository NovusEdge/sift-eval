"""The canvas.sift document: its routes and its checks."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_serve import _make_eval, _request, _running_server

from sift_eval.canvas_file import EMPTY_CANVAS, CanvasError, check_canvas, read_canvas


def _eval_at(tmp_path: Path, name: str = "alpha") -> Path:
    folder = tmp_path / name
    _make_eval(folder, name, [])
    return folder


def _card(card_id: str = "c-1", **fields: object) -> dict:
    card = {
        "id": card_id,
        "kind": "task",
        "title": "t",
        "text": "",
        "x": 0,
        "y": 0,
        "pinned_to": None,
    }
    card.update(fields)
    return card


def _canvas(cards: list | None = None, links: list | None = None) -> dict:
    return {"version": 1, "cards": cards or [], "links": links or []}


def _tag(addr: tuple[str, int], path: str) -> str:
    status, headers, _ = _request(addr, path)
    assert status == 200
    return headers["ETag"]


def _put(addr: tuple[str, int], path: str, body: dict, tag: str | None):
    headers = {"If-Match": tag} if tag else {}
    return _request(addr, path, method="PUT", body=body, headers=headers)


CANVAS = "/api/evals/alpha/canvas"


def test_missing_file_reads_as_empty(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    with _running_server(folder) as addr:
        status, _, raw = _request(addr, CANVAS)
    assert status == 200
    assert json.loads(raw) == EMPTY_CANVAS
    assert not (folder / "canvas.sift").exists()


def test_saved_canvas_is_written_beside_eval_toml(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    document = _canvas([_card()])
    with _running_server(folder) as addr:
        status, headers, _ = _put(addr, CANVAS, document, _tag(addr, CANVAS))
        assert status == 200
        assert headers["ETag"] == _tag(addr, CANVAS)
    assert json.loads((folder / "canvas.sift").read_text(encoding="utf-8")) == document


def test_stale_tag_is_refused(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    with _running_server(folder) as addr:
        first = _tag(addr, CANVAS)
        assert _put(addr, CANVAS, _canvas([_card()]), first)[0] == 200
        status, _, raw = _put(addr, CANVAS, _canvas(), first)
        assert status == 412
        assert json.loads(raw)["code"] == "settings_changed"
        assert _put(addr, CANVAS, _canvas(), None)[0] == 428


@pytest.mark.parametrize(
    ("document", "named"),
    [
        ({"version": 2, "cards": [], "links": []}, "version"),
        ({"version": True, "cards": [], "links": []}, "version"),
        (_canvas([_card(kind="hexagon")]), "kind"),
        (_canvas([_card(kind=[])]), "kind"),
        (_canvas([_card(), _card()]), "id"),
        (_canvas([_card(x="left")]), "x"),
        (_canvas([_card(x=10**400)]), "x"),
        (_canvas([_card(title="x" * 201)]), "title"),
        (_canvas([_card(pinned_to="c-1", id="c-2")]), "pinned_to"),
        (_canvas([_card()], [{"id": "l-1", "from": "c-1", "to": "c-9", "label": ""}]), "to"),
    ],
)
def test_put_refuses_bad_canvas(tmp_path: Path, document: dict, named: str) -> None:
    folder = _eval_at(tmp_path)
    with _running_server(folder) as addr:
        status, _, raw = _put(addr, CANVAS, document, _tag(addr, CANVAS))
    assert status == 400
    answer = json.loads(raw)
    assert answer["code"] == "invalid_canvas"
    assert named in answer["error"]
    assert not (folder / "canvas.sift").exists()


def test_large_canvas_round_trips_and_a_larger_body_is_refused(tmp_path: Path) -> None:
    folder = _eval_at(tmp_path)
    cards = [
        _card(f"c-{index}", title="t" * 200, text="w" * 600, x=index, y=index)
        for index in range(500)
    ]
    with _running_server(folder) as addr:
        status, _, _ = _put(addr, CANVAS, _canvas(cards), _tag(addr, CANVAS))
        assert status == 200
        _, _, raw = _request(addr, CANVAS)
        assert len(json.loads(raw)["cards"]) == 500

        over = _canvas([_card(f"c-{index}", text="w" * 4000) for index in range(140)])
        status, _, raw = _put(addr, CANVAS, over, _tag(addr, CANVAS))
        assert (status, json.loads(raw)["code"]) == (413, "body_too_large")


def test_read_canvas_ignores_a_damaged_file(tmp_path: Path) -> None:
    (tmp_path / "canvas.sift").write_text("{not json", encoding="utf-8")
    assert read_canvas(tmp_path) is None
    assert read_canvas(tmp_path / "missing") is None


def test_check_canvas_accepts_an_instruction_pinned_to_a_stage() -> None:
    document = _canvas([_card(kind="instruction", pinned_to="check guard")])
    assert check_canvas(document) == document
    with pytest.raises(CanvasError):
        check_canvas([])
