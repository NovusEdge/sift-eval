from pathlib import Path

from sift_eval.outside_workspace import overlay_reads

OVERLAY = Path("/evals/shop/overlays/get-item")
WORKSPACE = Path("/tmp/sift-ws-abc")
HIDDEN = f"{OVERLAY}/tests/test_hidden.py"


def _call(name: str, args: object, turn: int = 1) -> dict:
    return {"type": "tool_call", "name": name, "args": args, "turn": turn}


def test_a_tool_call_that_names_a_path_in_the_overlay_is_found_for_each_agent_program():
    """The argument shapes are those the four programs' parsers save."""
    events = [
        _call("Read", {"file_path": HIDDEN}, turn=2),  # Claude Code
        _call("command_execution", {"command": f"/usr/bin/zsh -lc 'cat {HIDDEN}'"}, turn=3),  # Codex
        _call("read", {"filePath": HIDDEN}, turn=4),  # opencode
        _call("bash", {"command": f"cp {HIDDEN} /tmp/x.py\nls", "timeout": 30}, turn=5),  # pi
        _call("bash", {"command": f"ls {OVERLAY}"}, turn=6),
    ]

    found = overlay_reads(events, OVERLAY, WORKSPACE)

    assert [(call.turn, call.tool) for call in found] == [
        (2, "Read"),
        (3, "command_execution"),
        (4, "read"),
        (5, "bash"),
        (6, "bash"),
    ]
    assert [call.paths for call in found[:4]] == [[HIDDEN]] * 4
    assert found[4].paths == [str(OVERLAY)]


def test_what_does_not_name_the_overlay_is_not_found():
    events = [
        _call("bash", {"command": "find /evals/shop -type f"}),  # a folder above it
        _call("read", {"filePath": "/evals/shop/overlays/get-item-2/tests/test_hidden.py"}),
        _call("read", {"filePath": "/evals/shop/overlays/get-item.bak"}),
        _call("read", {"path": "tests/test_app.py"}),  # inside the workspace
        _call("exec", {}),  # an earlier Codex parser saved no arguments
        _call("bash", "not a table of arguments"),
        {"type": "tool_result", "name": "bash", "output": HIDDEN},  # output is not a call
    ]

    assert overlay_reads(events, OVERLAY, WORKSPACE) == []


def test_a_path_is_found_wherever_it_stands_in_a_command_or_a_sentence():
    glued_to_an_option = _call("bash", {"command": f"tar -cf /tmp/t.tar -C{OVERLAY} ."})
    climbing_to_the_root = _call("bash", {"command": f"cat ../..{HIDDEN}"})
    ending_a_sentence = _call("Task", {"prompt": f"Read the tests in {OVERLAY}."})
    before_a_line_number = _call("bash", {"command": f"sed -n 1,5p {HIDDEN}, then stop"})

    found = overlay_reads(
        [glued_to_an_option, climbing_to_the_root, ending_a_sentence, before_a_line_number],
        OVERLAY,
        WORKSPACE,
    )

    assert [call.paths for call in found] == [[str(OVERLAY)], [HIDDEN], [str(OVERLAY)], [HIDDEN]]


def test_a_path_that_climbs_into_the_overlay_is_found():
    climbing = _call("Read", {"file_path": f"/tmp/sift-ws-abc/../..{HIDDEN}"})
    relative = _call("read", {"path": f"../..{HIDDEN}"})
    by_codex = _call("file_change", {"changes": [{"path": HIDDEN, "kind": "update"}]})

    found = overlay_reads([climbing, relative, by_codex], OVERLAY, WORKSPACE)

    assert [call.paths for call in found] == [[HIDDEN]] * 3


def test_a_relative_path_cannot_be_placed_without_the_folder_the_trial_ran_in():
    """A trial saved before run.json recorded that folder."""
    relative = _call("read", {"path": "../overlays/get-item/tests/test_hidden.py"})
    absolute = _call("read", {"filePath": HIDDEN})

    found = overlay_reads([relative, absolute], OVERLAY)

    assert [call.paths for call in found] == [[HIDDEN]]
    beside_the_overlays = overlay_reads([relative], OVERLAY, Path("/evals/shop/app"))
    assert [call.paths for call in beside_the_overlays] == [[HIDDEN]]
