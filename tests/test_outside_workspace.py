import os
import time
from pathlib import Path

import pytest

from sift_eval.outside_workspace import calls_naming_folder, outside_workspace

# On Windows absolute() adds the drive, which every folder that sift saves has.
OVERLAY = Path("/evals/shop/overlays/get-item").absolute()
WORKSPACE = Path("/tmp/sift-ws-abc").absolute()
HIDDEN = f"{OVERLAY}/tests/test_hidden.py"
HIDDEN_FILE = os.path.normpath(HIDDEN)
BELOW_THE_ROOT = os.path.splitdrive(HIDDEN)[1]


def _set_home(monkeypatch: pytest.MonkeyPatch, home: str | Path) -> None:
    for variable in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(variable, str(Path(home).absolute()))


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

    found = calls_naming_folder(events, OVERLAY, WORKSPACE)

    assert [(call.turn, call.tool) for call in found] == [
        (2, "Read"),
        (3, "command_execution"),
        (4, "read"),
        (5, "bash"),
        (6, "bash"),
    ]
    assert [call.paths for call in found[:4]] == [[HIDDEN_FILE], [HIDDEN], [HIDDEN_FILE], [HIDDEN]]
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

    assert calls_naming_folder(events, OVERLAY, WORKSPACE) == []


def test_a_path_is_found_wherever_it_stands_in_a_command_or_a_sentence():
    glued_to_an_option = _call("bash", {"command": f"tar -cf /tmp/t.tar -C{OVERLAY} ."})
    climbing_to_the_root = _call("bash", {"command": f"cat ../..{HIDDEN}"})
    ending_a_sentence = _call("Task", {"prompt": f"Read the tests in {OVERLAY}."})
    before_a_line_number = _call("bash", {"command": f"sed -n 1,5p {HIDDEN}, then stop"})

    in_a_brace_list = _call("bash", {"command": f"ls {{{OVERLAY}/a,{OVERLAY}/b}}"})

    found = calls_naming_folder(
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

    found = calls_naming_folder(
        [with_a_null, with_a_lone_surrogate, as_a_user_name, in_the_overlay], OVERLAY, WORKSPACE
    )

    assert [call.paths for call in found] == [[f"{HIDDEN_FILE}\x00"]]


def test_a_path_that_leads_into_the_agents_own_folder_is_left_out(monkeypatch):
    _set_home(monkeypatch, "/evals")
    folder = Path("/evals/shop")
    own = [Path("/evals/shop/my runs/id1")]
    events = [
        _call("read", {"filePath": "/evals/shop/my runs/id1/output.txt"}),
        _call("bash", {"command": 'cat "/evals/shop/my runs/id1/output.txt"'}),
        _call("bash", {"command": 'cat "~/shop/my runs/id1/a" "$HOME/shop/my runs/id1"'}),
        _call("Task", {"prompt": "Work in /evals/shop/my runs/id1."}),
        _call("bash", {"command": "ls /evals/shop"}, turn=7),
        _call("bash", {"command": 'cat "/evals/shop/my runs/id1/../id2/out"'}, turn=8),
        _call("read", {"filePath": "/evals/shop/my runs/id10/out"}, turn=9),
        _call("bash", {"command": "cat /evals/shop/a\x00 /evals/shop/a\ud800"}, turn=10),
    ]

    found = calls_naming_folder(events, folder, own_folders=own)

    assert [call.turn for call in found] == [7, 8, 9, 10]


def test_a_link_in_the_agents_own_folder_does_not_make_what_it_leads_to_its_own(
    tmp_path: Path,
):
    folder = tmp_path.resolve() / "evals"
    own = folder / "runs" / "id1"
    (folder / "graders").mkdir(parents=True)
    own.mkdir(parents=True)
    (own / "peek").symlink_to(folder / "graders")
    events = [
        _call("read", {"filePath": str(own / "peek" / "g.toml")}),
        _call("bash", {"command": f"cat {own}/peek/g.toml"}),
    ]

    found = calls_naming_folder(events, folder, own_folders=[own])

    assert len(found) == 2


def test_a_link_in_the_agents_own_folder_that_leads_out_of_the_eval_stays_its_own(
    tmp_path: Path,
):
    """Such as the interpreter of a virtual environment the agent made."""
    folder = tmp_path.resolve() / "evals"
    own = folder / "runs" / "id1"
    own.mkdir(parents=True)
    (own / "python").symlink_to(tmp_path / "usr-bin-python")
    events = [
        _call("read", {"filePath": str(own / "python")}),
        _call("bash", {"command": f"{own}/python -V"}),
    ]

    assert calls_naming_folder(events, folder, own_folders=[own]) == []


def test_an_own_path_that_holds_the_folders_path_is_the_agents_own():
    command = "cat /tmp/ws/evals/a.py /tmp/ws/b/evals /tmp/ws/c/../../evals/graders"
    events = [_call("bash", {"command": command})]

    (found,) = calls_naming_folder(events, Path("/evals"), own_folders=[Path("/tmp/ws")])

    assert found.paths == ["/evals/graders"]


def test_a_hundred_thousand_own_paths_are_searched_in_time():
    command = " ".join(["/tmp/ws/evals"] * 100_000)
    started = time.monotonic()

    found = calls_naming_folder(
        [_call("bash", {"command": command})], Path("/evals"), own_folders=[Path("/tmp/ws")]
    )

    assert found == [] and time.monotonic() - started < 60


@pytest.mark.parametrize(
    "command",
    [
        "cat ./evals/a.py",
        "cat a/evals/a.py",
        "cat --config=./evals/a.py",
        "cat src/*/evals/a.py",
        "curl https://example.com/evals/a",
        "curl --url=http://localhost:8080/api/evals",
    ],
)
def test_the_tail_of_a_relative_path_or_a_url_is_not_the_folder(command: str):
    events = [_call("bash", {"command": command})]

    assert calls_naming_folder(events, Path("/evals"), own_folders=[Path("/tmp/ws")]) == []


@pytest.mark.parametrize(
    "command",
    [
        "ls /evals/shop",
        "git -C/evals/shop log",
        "tool --dir=/evals/shop",
        "PYTHONPATH=/evals/shop python",
        "curl file:///evals/shop",
        "curl file://localhost/evals/shop",
        "curl -d @/evals/shop x",
        "scp host:/evals/shop .",
        "cat ../../evals/shop",
        "ls 2>/evals/shop",
        "ls '/evals/shop'",
    ],
)
def test_the_folder_named_after_an_option_a_sign_or_a_file_url_is_found(command: str):
    events = [_call("bash", {"command": command})]

    assert calls_naming_folder(events, Path("/evals"), own_folders=[Path("/tmp/ws")])


@pytest.mark.parametrize(
    "command",
    [
        "ls /usr/share{E}/foo",
        "gcc -I/usr/share{E}/include x.c",
        "cat --file=/var/lib{E}/x",
        "cat ~/backup{E}/x",
        "cat $HOME/backup{E}/x",
        "cat ${{HOME}}/backup{E}/x",
        "curl file:///usr/share{E}/x",
        "curl file://localhost/usr/share{E}/x",
    ],
)
def test_an_absolute_path_elsewhere_that_holds_the_folders_path_is_not_the_folder(
    command: str, tmp_path: Path, monkeypatch
):
    _set_home(monkeypatch, tmp_path / "home")
    folder = tmp_path.resolve() / "app"
    events = [_call("bash", {"command": command.format(E=folder)})]

    assert calls_naming_folder(events, folder, own_folders=[folder / "runs" / "id1"]) == []


@pytest.mark.parametrize(
    "command",
    [
        "git -C{E} log",
        "tool --dir={E}/graders",
        "curl file://{E}/graders",
        "cat ../..{E}/graders",
        "cat /x/..{E}/graders",
        "gcc -I../x{E}/include x.c",
        "cat {E}/graders/g.toml",
        "cat $ROOT/sub{E}/g.toml",
        "cat ${{ROOT}}/sub{E}/g.toml",
        pytest.param(
            "cat {link}{E}/graders/g.toml",
            marks=pytest.mark.skipif(os.name == "nt", reason="a drive cannot follow a link"),
        ),
    ],
)
def test_a_path_that_reaches_the_folder_from_its_start_is_found(command: str, tmp_path: Path):
    folder = tmp_path.resolve() / "app"
    link = tmp_path.resolve() / "link"
    link.symlink_to("/")
    events = [_call("bash", {"command": command.format(E=folder, link=link)})]

    assert calls_naming_folder(events, folder, own_folders=[folder / "runs" / "id1"])


def test_hidden_tests_named_inside_a_path_elsewhere_are_still_found():
    events = [_call("bash", {"command": f"ls /usr/share{OVERLAY}"})]

    assert calls_naming_folder(events, OVERLAY)


@pytest.mark.parametrize(
    "command",
    [
        "PYTHONPATH=/srv/evals/w:/srv/evals/graders python",
        "PYTHONPATH=/srv/evals/w/lib:/srv/evals/graders python",
        "docker run -v /srv/evals/w/a:/srv/evals/graders x",
        "tool /srv/evals/w/a=/srv/evals/graders",
        "tool /srv/evals/w/a#/srv/evals/graders",
        "tool /srv/evals/w/a:~/evals/graders",
        "tool /srv/evals/w/a:$HOME/evals/graders",
    ],
)
def test_a_path_joined_to_an_own_path_is_found(command: str, monkeypatch):
    _set_home(monkeypatch, "/srv")
    events = [_call("bash", {"command": command})]
    folder = Path("/srv/evals")

    assert calls_naming_folder(events, folder, own_folders=[folder / "w"])


def test_a_line_number_after_an_own_path_is_part_of_it():
    events = [_call("bash", {"command": "vim /evals/w/a.py:12:3"})]

    assert calls_naming_folder(events, Path("/evals"), own_folders=[Path("/evals/w")]) == []


def test_an_own_folder_named_through_a_link_in_the_folder_is_the_agents_own(tmp_path: Path):
    folder = tmp_path.resolve() / "evals"
    disk = tmp_path.resolve() / "disk"
    (disk / "id1").mkdir(parents=True)
    folder.mkdir()
    (folder / "runs").symlink_to(disk)
    events = [
        _call("read", {"filePath": str(folder / "runs" / "id1" / "out")}),
        _call("bash", {"command": f"cat {folder}/runs/id1/out"}),
    ]

    assert calls_naming_folder(events, folder, own_folders=[disk / "id1"]) == []


def test_a_path_spelt_from_the_home_folder_is_found(monkeypatch):
    _set_home(monkeypatch, "/evals")
    below_home = "shop/overlays/get-item/tests/test_hidden.py"
    by_tilde = _call("bash", {"command": f"cat ~/{below_home}"})
    by_variable = _call("bash", {"command": f'cat "$HOME/{below_home}" "${{HOME}}/{below_home}"'})
    as_an_argument = _call("Read", {"file_path": f"~/{below_home}"})

    found = calls_naming_folder([by_tilde, by_variable, as_an_argument], OVERLAY, WORKSPACE)

    assert [call.paths for call in found] == [
        [f"~/{below_home}"],
        [f"$HOME/{below_home}", f"${{HOME}}/{below_home}"],
        [HIDDEN_FILE],
    ]


def test_arguments_nested_deeper_than_python_recurses_are_still_searched():
    nested: object = f"cat {HIDDEN}"
    for _ in range(5000):
        nested = [nested]

    (found,) = calls_naming_folder([_call("bash", {"command": nested})], OVERLAY, WORKSPACE)

    assert found.paths == [HIDDEN]


def test_the_home_folder_spelling_is_found_when_home_is_reached_through_a_link(
    tmp_path: Path, monkeypatch
):
    overlay = tmp_path / "real" / "home" / "evals" / "overlays" / "t"
    overlay.mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "real")
    _set_home(monkeypatch, tmp_path / "link" / "home")

    by_tilde = _call("bash", {"command": "cat ~/evals/overlays/t/test_hidden.py"})
    (found,) = calls_naming_folder([by_tilde], overlay)

    assert found.paths == ["~/evals/overlays/t/test_hidden.py"]


def test_the_overlay_is_found_through_a_link_and_as_the_link(tmp_path: Path):
    real = tmp_path / "real" / "overlays" / "t"
    real.mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "real")
    through_the_link = str(tmp_path / "link" / "overlays" / "t" / "test_hidden.py")
    by_its_target = str(real / "test_hidden.py")

    # The overlay is saved by its real path and the agent spells it through the link.
    (found,) = calls_naming_folder([_call("read", {"filePath": through_the_link})], real)
    assert found.paths == [by_its_target]
    # The overlay is saved as the link and the agent spells its target.
    saved_as_link = tmp_path / "link" / "overlays" / "t"
    (found,) = calls_naming_folder([_call("bash", {"command": f"cat {by_its_target}"})], saved_as_link)
    assert found.paths == [by_its_target]


def test_a_path_that_climbs_into_the_overlay_is_found():
    climbing = _call("Read", {"file_path": f"{WORKSPACE}/../..{BELOW_THE_ROOT}"})
    relative = _call("read", {"path": f"../..{BELOW_THE_ROOT}"})
    by_codex = _call("file_change", {"changes": [{"path": HIDDEN, "kind": "update"}]})

    found = calls_naming_folder([climbing, relative, by_codex], OVERLAY, WORKSPACE)

    assert [call.paths for call in found] == [[HIDDEN_FILE]] * 3


def test_a_relative_path_cannot_be_placed_without_the_folder_the_trial_ran_in():
    """A trial saved before run.json recorded that folder."""
    relative = _call("read", {"path": "../overlays/get-item/tests/test_hidden.py"})
    absolute = _call("read", {"filePath": HIDDEN})

    found = calls_naming_folder([relative, absolute], OVERLAY)

    assert [call.paths for call in found] == [[HIDDEN_FILE]]
    app = OVERLAY.parent.parent / "app"
    beside_the_overlays = calls_naming_folder([relative], OVERLAY, app)
    assert [call.paths for call in beside_the_overlays] == [[HIDDEN_FILE]]


on_windows = pytest.mark.skipif(os.name != "nt", reason="how Windows spells a path")


@on_windows
@pytest.mark.parametrize(
    "path",
    [
        r"C:\evals\overlays\t\x.py",
        r"C:\\evals\\overlays\\t\\x.py",
        "C:/evals/overlays/t/x.py",
        "/c/evals/overlays/t/x.py",
        r"c:\Evals\Overlays\t\x.py",
        r"%USERPROFILE%\overlays\t\x.py",
        r"$env:USERPROFILE\overlays\t\x.py",
    ],
)
def test_each_way_to_spell_a_windows_path_is_found(path: str, monkeypatch):
    _set_home(monkeypatch, "C:/evals")
    events = [_call("bash", {"command": f"cat {path}"})]

    (found,) = calls_naming_folder(events, Path("C:/evals/overlays/t"), Path("C:/ws"))

    assert found.paths == [path]


@on_windows
def test_the_agents_own_folder_is_its_own_in_each_windows_spelling():
    folder = Path("C:/evals")
    own = folder / "runs" / "id1"
    in_its_own = r"cat C:\evals\runs\id1\a /c/evals/runs/id1/a c:/Evals/runs/id1/a"
    beside_its_own = [
        r"type C:\evals\runs\id1\..\id2\a",
        "cat /c/evals/runs/id2/a",
        r"docker run -v C:\evals\runs\id1\a:C:\evals\graders x",
    ]

    assert calls_naming_folder([_call("bash", {"command": in_its_own})], folder, own_folders=[own]) == []
    for command in beside_its_own:
        assert calls_naming_folder([_call("bash", {"command": command})], folder, own_folders=[own])


@on_windows
def test_a_command_that_changes_to_a_windows_folder_is_placed():
    commands = [
        r"cd C:\other && dir",
        r"cd /d D:\other && dir",
        "cd /c/elsewhere && ls",
        "cd /c/ws/src && ls",
        "cd c:/WS/src && ls",
    ]
    events = [_call("bash", {"command": command}) for command in commands]

    found = outside_workspace(events, Path("C:/ws"))

    assert found.command_folders == [r"C:\other", r"D:\other", r"c:\elsewhere"]
