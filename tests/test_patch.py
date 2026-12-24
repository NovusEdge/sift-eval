import shutil
from pathlib import Path

from sift_eval.patch import patch_files
from sift_eval.workspace import capture_diff, provision_workspace


def test_every_changed_file_is_found_in_the_patch_git_writes(tmp_path: Path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "app.py").write_text("a\n-- a/fake.py\nc\n")
    (fixture / "gone.txt").write_text("bye\n")
    (fixture / "old name.txt").write_text("same\n" * 5)
    ws = provision_workspace(str(fixture), ignore_globs=())
    try:
        # Once git prefixes them, the removed and the added line both read as file headers.
        (ws.path / "app.py").write_text("a\n++ b/fake.py\nc\n")
        (ws.path / "gone.txt").unlink()
        (ws.path / "old name.txt").rename(ws.path / "new name.txt")
        # git quotes and escapes this name in the patch, and not in the list of files.
        (ws.path / 'naïve "q".txt').write_text("x\ny")
        (ws.path / "blob.bin").write_bytes(bytes(range(256)))
        captured = capture_diff(ws.path, max_diff_bytes=1 << 20)
    finally:
        shutil.rmtree(ws.path, ignore_errors=True)

    changed = patch_files(captured.patch_bytes.decode("utf-8", "replace"))
    by_path = {file.path: file for file in changed}

    listed = {path for paths in captured.changed_files.values() for path in paths}
    # With rename detection on, the old name is in the new name's section.
    assert set(by_path) | {file.renamed_from for file in changed} - {None} == listed
    assert (by_path["app.py"].added, by_path["app.py"].removed) == (1, 1)
    assert by_path["app.py"].hunk_lines[2:4] == ["--- a/fake.py", "+++ b/fake.py"]
    assert (by_path["gone.txt"].added, by_path["gone.txt"].removed) == (0, 1)
    assert by_path['naïve "q".txt'].hunk_lines[1:] == ["+x", "+y", "\\ No newline at end of file"]
    assert by_path["blob.bin"].is_binary
    assert not by_path["app.py"].is_binary
