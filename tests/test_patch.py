import os
from pathlib import Path

from sift_eval.patch import patch_files, read_patch
from sift_eval.workspace import capture_diff, provision_workspace


def test_every_changed_file_is_found_in_the_patch_git_writes(tmp_path: Path):
    # A file's name cannot hold a double quote on Windows.
    quoted_name = "naïve q.txt" if os.name == "nt" else 'naïve "q".txt'
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "app.py").write_bytes(b"a\n-- a/fake.py\nc\n")
    (fixture / "gone.txt").write_bytes(b"bye\n")
    (fixture / "old name.txt").write_bytes(b"same\n" * 5)
    (fixture / "was_a_file.py").write_bytes(b"print('hello')\n")
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        # Once git prefixes them, the removed and the added line both read as file headers.
        (ws.path / "app.py").write_bytes(b"a\n++ b/fake.py\nc\n")
        # One line to git. Read with the carriage returns as line breaks, it is a made-up
        # section that shows gone.txt gaining a line.
        (ws.path / "aaa.txt").write_bytes(
            b"x\rdiff --git a/gone.txt b/gone.txt\r--- a/gone.txt\r+++ b/gone.txt\r"
            b"@@ -1 +1,2 @@\r bye\r+made up\n"
        )
        (ws.path / "gone.txt").unlink()
        (ws.path / "old name.txt").rename(ws.path / "new name.txt")
        # git quotes and escapes this name in the patch, and not in the list of files.
        (ws.path / quoted_name).write_bytes(b"x\ny")
        (ws.path / "blob.bin").write_bytes(bytes(range(256)))
        (ws.path / "was_a_file.py").unlink()
        (ws.path / "was_a_file.py").symlink_to("/etc/passwd")
        captured = capture_diff(ws, max_diff_bytes=1 << 20)
    finally:
        ws.remove()
    saved_patch = tmp_path / "diff.patch"
    saved_patch.write_bytes(captured.patch_bytes)

    changed = patch_files(read_patch(saved_patch))

    listed = {path for paths in captured.changed_files.values() for path in paths}
    # With rename detection on, the old name is in the new name's section.
    assert {file.path for file in changed} | {file.renamed_from for file in changed} - {
        None
    } == listed

    def changes_of(path: str) -> list[tuple[int, int, list[str]]]:
        found = patch_files(read_patch(saved_patch), only_paths={path})
        return [(file.added, file.removed, file.hunk_text.split("\n")[1:]) for file in found]

    assert changes_of("app.py") == [(1, 1, [" a", "--- a/fake.py", "+++ b/fake.py", " c"])]
    assert changes_of("gone.txt") == [(0, 1, ["-bye"])]
    assert changes_of(quoted_name) == [(2, 0, ["+x", "+y", "\\ No newline at end of file"])]
    # A file swapped for a symlink is taken away and then added.
    assert changes_of("was_a_file.py") == [
        (0, 1, ["-print('hello')"]),
        (1, 0, ["+/etc/passwd", "\\ No newline at end of file"]),
    ]
    assert [file.path for file in changed if file.is_binary] == ["blob.bin"]


def test_a_patch_cut_off_inside_a_line_loses_that_line_only():
    whole = (
        "diff --git a/src/app.py b/src/app.py\n--- a/src/app.py\n+++ b/src/app.py\n"
        "@@ -1 +1,2 @@\n one\n+two\n"
        "diff --git a/src/other.py b/src/other.py\n--- a/src/other.py\n+++ b/src/oth"
    )

    cut_in_a_header = patch_files(whole)
    cut_in_a_hunk = patch_files(whole[: whole.index("+two") + 2])

    # The second file's name comes from its first line; `src/oth` is never taken for it.
    assert [(file.path, file.added) for file in cut_in_a_header] == [
        ("src/app.py", 1),
        ("src/other.py", 0),
    ]
    assert [file.hunk_text for file in cut_in_a_hunk] == ["@@ -1 +1,2 @@\n one"]
