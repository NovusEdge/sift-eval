from __future__ import annotations

import io
import re
import sys
from pathlib import Path

from sift_eval import serve


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def _evals(folder: Path, *names: str) -> None:
    for name in names:
        (folder / name).mkdir()
        (folder / name / "eval.toml").write_text(f'name = "{name}"\n', encoding="utf-8")


def _stop_at_once(monkeypatch) -> None:
    def interrupted(self) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(serve._SiftServer, "serve_forever", interrupted)


def test_piped_serve_prints_only_the_plain_lines(tmp_path, monkeypatch, capsys):
    _evals(tmp_path, "alpha")
    _stop_at_once(monkeypatch)

    serve.serve_paths([tmp_path / "alpha"], port=0)

    assert re.fullmatch(
        r"sift serve listening on http://127\.0\.0\.1:\d+/\n", capsys.readouterr().out
    )


def test_the_start_panel_names_every_served_eval(tmp_path, monkeypatch):
    _evals(tmp_path, "alpha", "beta")
    _stop_at_once(monkeypatch)
    terminal = _Terminal()
    monkeypatch.setattr(sys, "stdout", terminal)

    serve.serve_paths([tmp_path], port=0)

    assert "alpha" in terminal.getvalue()
    assert "beta" in terminal.getvalue()
