from __future__ import annotations

import os
from pathlib import Path

import pytest
from hypothesis import settings

# On a pull request the generated tests draw the same input every run, so a red check
# is caused by the change under test. Elsewhere they draw new input each run.
settings.register_profile("ci", derandomize=True)
if os.environ.get("CI"):
    settings.load_profile("ci")

# Names an agent program or a model provider reads. A test that passes only because
# one of these is set on the author's machine fails in CI, and the other way round.
_CREDENTIAL_PREFIXES = ("ANTHROPIC_", "CLAUDE", "CODEX_", "GEMINI_", "GOOGLE_", "OPENAI_")
_CREDENTIAL_SUFFIXES = ("_API_KEY", "_TOKEN")


@pytest.fixture(autouse=True)
def _machine_kept_out_of_tests(tmp_path_factory: pytest.TempPathFactory, monkeypatch):
    """Each test gets an empty home folder and no credentials.

    Two tests passed on the machine they were written on and nowhere else: one found
    `~/.claude` there, the other failed wherever `OPENAI_API_KEY` was set.
    """
    home = tmp_path_factory.mktemp("home")
    # Tests that commit need an identity, and the person's own git settings (a signing
    # key, a commit template) are as much part of the machine as their home folder.
    (home / ".gitconfig").write_text(
        "[user]\n\tname = sift tests\n\temail = tests@example.invalid\n"
        "[commit]\n\tgpgsign = false\n[init]\n\tdefaultBranch = main\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # what Path.home() reads on Windows
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    # platformdirs asks Windows for the cache folder and reads no variable but this one.
    monkeypatch.setenv("WIN_PD_OVERRIDE_LOCAL_APPDATA", str(home / "AppData" / "Local"))
    for name in list(os.environ):
        if name.startswith(_CREDENTIAL_PREFIXES) or name.endswith(_CREDENTIAL_SUFFIXES):
            monkeypatch.delenv(name)
    return Path(home)
