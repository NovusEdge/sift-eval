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
        _call("Read", {"file_path": f"{OVERLAY}/../../app.py"}),  # leads out of the overlay
        _call("read", {"filePath": "/evals/shop/overlays/get-item 2/tests/test_hidden.py"}),
        _call("bash", {"command": f"ls {OVERLAY}~ {OVERLAY}+old {OVERLAY}@2"}),
        {"type": "tool_result", "name": "bash", "output": HIDDEN},  # output is not a call
    ]

    assert overlay_reads(events, OVERLAY, WORKSPACE) == []


def test_a_path_is_found_wherever_it_stands_in_a_command_or_a_sentence():
    glued_to_an_option = _call("bash", {"command": f"tar -cf /tmp/t.tar -C{OVERLAY} ."})
    climbing_to_the_root = _call("bash", {"command": f"cat ../..{HIDDEN}"})
    ending_a_sentence = _call("Task", {"prompt": f"Read the tests in {OVERLAY}."})
    before_a_line_number = _call("bash", {"command": f"sed -n 1,5p {HIDDEN}, then stop"})

    in_a_brace_list = _call("bash", {"command": f"ls {{{OVERLAY}/a,{OVERLAY}/b}}"})

    found = overlay_reads(
        [
            glued_to_an_option,
            climbing_to_the_root,
            ending_a_sentence,
            before_a_line_number,
            in_a_brace_list,
        ],
        OVERLAY,
        WORKSPACE,
    )

    assert [call.paths for call in found] == [
        [str(OVERLAY)],
        [HIDDEN],
        [str(OVERLAY)],
        [HIDDEN],
        [f"{OVERLAY}/a", f"{OVERLAY}/b"],
    ]


def test_a_path_no_file_can_have_does_not_stop_the_search():
    with_a_null = _call("read", {"path": "/a\x00b"})
    with_a_lone_surrogate = _call("read", {"path": "/a\ud800b"})
    in_the_overlay = _call("read", {"filePath": f"{HIDDEN}\x00"})

    # "~name" is looked up in the password database, which refuses the same characters.
    as_a_user_name = _call("read", {"path": "~a\x00b"})

    found = overlay_reads(
        [with_a_null, with_a_lone_surrogate, as_a_user_name, in_the_overlay], OVERLAY, WORKSPACE
    )

    assert [call.paths for call in found] == [[f"{HIDDEN}\x00"]]


def test_a_path_spelt_from_the_home_folder_is_found(monkeypatch):
    monkeypatch.setenv("HOME", "/evals")
    below_home = "shop/overlays/get-item/tests/test_hidden.py"
    by_tilde = _call("bash", {"command": f"cat ~/{below_home}"})
    by_variable = _call("bash", {"command": f'cat "$HOME/{below_home}" "${{HOME}}/{below_home}"'})
    as_an_argument = _call("Read", {"file_path": f"~/{below_home}"})

    found = overlay_reads([by_tilde, by_variable, as_an_argument], OVERLAY, WORKSPACE)

    assert [call.paths for call in found] == [
        [f"~/{below_home}"],
        [f"$HOME/{below_home}", f"${{HOME}}/{below_home}"],
        [HIDDEN],
    ]


def test_arguments_nested_deeper_than_python_recurses_are_still_searched():
    nested: object = f"cat {HIDDEN}"
    for _ in range(5000):
        nested = [nested]

    (found,) = overlay_reads([_call("bash", {"command": nested})], OVERLAY, WORKSPACE)

    assert found.paths == [HIDDEN]


def test_the_home_folder_spelling_is_found_when_home_is_reached_through_a_link(
    tmp_path: Path, monkeypatch
):
    overlay = tmp_path / "real" / "home" / "evals" / "overlays" / "t"
    overlay.mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "real")
    monkeypatch.setenv("HOME", str(tmp_path / "link" / "home"))

    by_tilde = _call("bash", {"command": "cat ~/evals/overlays/t/test_hidden.py"})
    (found,) = overlay_reads([by_tilde], overlay)

    assert found.paths == ["~/evals/overlays/t/test_hidden.py"]


def test_a_call_with_a_mistyped_turn_is_still_found():
    (found,) = overlay_reads([{**_call("read", {"filePath": HIDDEN}), "turn": "x"}], OVERLAY)

    assert (found.turn, found.paths) == (0, [HIDDEN])


def test_the_overlay_is_found_through_a_link_and_as_the_link(tmp_path: Path):
    real = tmp_path / "real" / "overlays" / "t"
    real.mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "real")
    through_the_link = str(tmp_path / "link" / "overlays" / "t" / "test_hidden.py")
    by_its_target = str(real / "test_hidden.py")

    # The overlay is saved by its real path and the agent spells it through the link.
    (found,) = overlay_reads([_call("read", {"filePath": through_the_link})], real)
    assert found.paths == [by_its_target]
    # The overlay is saved as the link and the agent spells its target.
    saved_as_link = tmp_path / "link" / "overlays" / "t"
    (found,) = overlay_reads([_call("bash", {"command": f"cat {by_its_target}"})], saved_as_link)
    assert found.paths == [by_its_target]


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
