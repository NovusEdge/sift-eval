"""The two scripts the release workflow runs."""

import hashlib
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stamp_version = _load("stamp_version")
write_latest_json = _load("write_latest_json")
collect_changelog = _load("collect_changelog")


def test_a_release_takes_the_unreleased_entries_and_the_collected_ones():
    changelog = (
        "# Changelog\n\n## [Unreleased]\n\n### Added\n- by hand\n\n### Known gaps\n- kept\n\n"
        "## [0.2.0] - 2026-12-25\n\n### Added\n- old\n"
    )
    entries = [("fixed", "- a bug\n"), ("added", "- from a file\n")]
    assert collect_changelog.release_section(changelog, entries, "## [0.3.0] - 2027-01-01") == (
        "# Changelog\n\n## [Unreleased]\n\n## [0.3.0] - 2027-01-01\n\n"
        "### Added\n- by hand\n- from a file\n\n### Fixed\n- a bug\n\n### Known gaps\n- kept\n\n"
        "## [0.2.0] - 2026-12-25\n\n### Added\n- old\n"
    )


def test_every_waiting_changelog_entry_can_be_collected():
    # A misnamed file would otherwise be found only when a release is made.
    collect_changelog.entry_kinds(SCRIPTS.parent / "changelog.d")


def test_a_dev_version_carries_the_count_and_a_seven_character_commit():
    version = stamp_version.dev_version("0.1.3", 412, "81f7c65c0f4e")
    assert version == "0.1.3.dev412+g81f7c65"


def test_stamping_a_stamped_tree_again_replaces_the_stamp():
    version = stamp_version.dev_version("0.1.3.dev412+g81f7c65", 413, "0000000")
    assert version == "0.1.3.dev413+g0000000"


def test_a_tag_that_differs_from_the_project_version_is_refused():
    assert stamp_version.tag_version("0.1.3", "v0.1.3") == "0.1.3"
    with pytest.raises(ValueError):
        stamp_version.tag_version("0.1.3", "v0.1.4")


def test_stamping_rewrites_the_two_version_lines_and_nothing_else(tmp_path):
    # A version key in an earlier and a later table, and a longer key, must all survive.
    pyproject = (
        '[tool.other]\nversion = "9.9"\n\n'
        '[project]\nname = "sift-eval"\nkeywords = ["a"]\nversion = "0.1.3"\n'
        'requires-python = ">=3.11"\n\n[tool.last]\nversion = "8.8"\n'
    )
    init = '"""Doc."""\n\n__version__ = "0.1.3"\n\nfrom sift_eval.models import InfraError\n'
    package = tmp_path / "src" / "sift_eval"
    package.mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_bytes(pyproject.encode())
    (package / "__init__.py").write_bytes(init.encode())

    stamp_version.stamp(tmp_path, "0.1.3.dev2+gabc1234")

    stamped = 'version = "0.1.3.dev2+gabc1234"'
    assert (tmp_path / "pyproject.toml").read_bytes() == pyproject.replace(
        'version = "0.1.3"', stamped
    ).encode()
    assert (package / "__init__.py").read_bytes() == init.replace(
        '"0.1.3"', '"0.1.3.dev2+gabc1234"'
    ).encode()


def test_latest_json_describes_the_wheel(tmp_path):
    wheel = tmp_path / "sift_eval-0.1.3.dev2+gabc1234-py3-none-any.whl"
    wheel.write_bytes(b"wheel bytes")
    commit = "abc1234" + "0" * 33
    built_at = datetime(2026, 12, 25, 1, 30, 5, tzinfo=timezone(timedelta(hours=2)))

    fields = write_latest_json.latest_fields(
        wheel, commit, f"https://example.test/download/{wheel.name}", built_at
    )

    assert fields == {
        "schema": 1,
        "version": "0.1.3.dev2+gabc1234",
        "commit": commit,
        "wheel": wheel.name,
        "url": "https://example.test/download/sift_eval-0.1.3.dev2%2Bgabc1234-py3-none-any.whl",
        "sha256": hashlib.sha256(b"wheel bytes").hexdigest(),
        "built_at": "2026-12-24T23:30:05Z",
    }


def test_install_py_finds_the_wheel_a_relative_url_names(tmp_path):
    # The smoke job installs from such a file, and install.py does not decode a path.
    from sift_eval import install

    wheel = tmp_path / "sift_eval-0.1.3.dev2+gabc1234-py3-none-any.whl"
    wheel.write_bytes(b"wheel bytes")
    write_latest_json.main([str(wheel), "--commit", "a" * 40, "--url", wheel.name])

    latest = install.read_latest(str(tmp_path / "latest.json"))

    assert install.download_wheel(latest, tmp_path).read_bytes() == b"wheel bytes"
