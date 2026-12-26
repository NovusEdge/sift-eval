"""The canvas sketch kept beside eval.toml: what a valid one holds, and reading it."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

CANVAS_FILE_NAME = "canvas.sift"
EMPTY_CANVAS: dict[str, Any] = {"version": 1, "cards": [], "links": []}
CARD_KINDS = frozenset(
    {
        "task",
        "config",
        "check",
        "judge",
        "branch",
        "verdict_rule",
        "dataset",
        "files",
        "workspace",
        "trial",
        "instruction",
        "intent",
    }
)
MOST_CARDS = 1000
MOST_LINKS = 2000
_MOST_ID = 100
_MOST_TITLE = 200
_MOST_TEXT = 4000
_MOST_LABEL = 100
# Cards made in the UI get ids with this prefix; any other link end names a stage of the
# eval, which only the UI knows.
CARD_ID_PREFIX = "c-"


class CanvasError(ValueError):
    """A canvas document that breaks the version 1 shape. The message names the field."""


def check_canvas(data: object) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise CanvasError("the canvas must be a JSON object")
    # `True == 1`, and the UI would not take `true` as a version.
    if type(data.get("version")) is not int or data["version"] != 1:
        raise CanvasError("version must be 1")
    if set(data) != {"version", "cards", "links"}:
        raise CanvasError("the canvas holds exactly version, cards and links")
    cards, links = data["cards"], data["links"]
    if not isinstance(cards, list) or len(cards) > MOST_CARDS:
        raise CanvasError(f"cards must be a list of at most {MOST_CARDS}")
    if not isinstance(links, list) or len(links) > MOST_LINKS:
        raise CanvasError(f"links must be a list of at most {MOST_LINKS}")
    card_ids: set[str] = set()
    for index, card in enumerate(cards):
        _check_card(card, index, card_ids)
    for card in cards:
        pinned = card["pinned_to"]
        if pinned is not None and (
            card["kind"] != "instruction" or not _names_a_thing(pinned, card_ids)
        ):
            raise CanvasError(
                f"card {card['id']}: pinned_to is for an instruction and names a card or stage"
            )
    link_ids: set[str] = set()
    for index, link in enumerate(links):
        _check_link(link, index, link_ids, card_ids)
    return data


def _check_card(card: object, index: int, seen: set[str]) -> None:
    where = f"cards[{index}]"
    fields = {"id", "kind", "title", "text", "x", "y", "pinned_to"}
    if not isinstance(card, dict) or set(card) != fields:
        raise CanvasError(f"{where} holds exactly id, kind, title, text, x, y and pinned_to")
    card_id = card["id"]
    if (
        not _is_text(card_id, _MOST_ID)
        or not card_id.startswith(CARD_ID_PREFIX)
        or card_id in seen
    ):
        raise CanvasError(f"{where}: id must be a unique string starting with {CARD_ID_PREFIX!r}")
    seen.add(card_id)
    if not isinstance(card["kind"], str) or card["kind"] not in CARD_KINDS:
        raise CanvasError(f"{where}: kind must be one of {', '.join(sorted(CARD_KINDS))}")
    if not _is_text(card["title"], _MOST_TITLE, allow_empty=True):
        raise CanvasError(f"{where}: title must be a string of at most {_MOST_TITLE} characters")
    if not _is_text(card["text"], _MOST_TEXT, allow_empty=True):
        raise CanvasError(f"{where}: text must be a string of at most {_MOST_TEXT} characters")
    for axis in ("x", "y"):
        value = card[axis]
        # A range, not `math.isfinite`, which raises OverflowError for a huge integer.
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not -sys.float_info.max <= value <= sys.float_info.max
        ):
            raise CanvasError(f"{where}: {axis} must be a finite number")
    if card["pinned_to"] is not None and not _is_text(card["pinned_to"], _MOST_ID):
        raise CanvasError(f"{where}: pinned_to must be null or an id")


def _check_link(link: object, index: int, seen: set[str], card_ids: set[str]) -> None:
    where = f"links[{index}]"
    if not isinstance(link, dict) or set(link) != {"id", "from", "to", "label"}:
        raise CanvasError(f"{where} holds exactly id, from, to and label")
    if not _is_text(link["id"], _MOST_ID) or link["id"] in seen:
        raise CanvasError(f"{where}: id must be a unique string")
    seen.add(link["id"])
    for end in ("from", "to"):
        if not _is_text(link[end], _MOST_ID) or not _names_a_thing(link[end], card_ids):
            raise CanvasError(f"{where}: {end} must name a card on the canvas or a stage")
    if not _is_text(link["label"], _MOST_LABEL, allow_empty=True):
        raise CanvasError(f"{where}: label must be a string of at most {_MOST_LABEL} characters")


def _names_a_thing(end: object, card_ids: set[str]) -> bool:
    if not isinstance(end, str) or not end:
        return False
    return end in card_ids if end.startswith(CARD_ID_PREFIX) else True


def _is_text(value: object, most: int, *, allow_empty: bool = False) -> bool:
    return isinstance(value, str) and len(value) <= most and (allow_empty or value != "")


def read_canvas(root_dir: Path) -> dict[str, Any] | None:
    """The eval's canvas, or None when it has none or the file cannot be read as one."""
    try:
        return check_canvas(json.loads((root_dir / CANVAS_FILE_NAME).read_text(encoding="utf-8")))
    except (OSError, ValueError, RecursionError):
        return None


def canvas_problem(root_dir: Path) -> str | None:
    """Why the eval's canvas cannot be read, or None when it can."""
    try:
        check_canvas(json.loads((root_dir / CANVAS_FILE_NAME).read_text(encoding="utf-8")))
    except FileNotFoundError:
        return f"{CANVAS_FILE_NAME} is missing"
    except (OSError, ValueError, RecursionError) as exc:
        return f"{CANVAS_FILE_NAME} is broken: {exc}"
    return None
