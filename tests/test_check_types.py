from __future__ import annotations

from sift_eval.check_types import CHECK_TYPES
from sift_eval.store import _CHECK_OPTIONS, _DEFAULT_LAYERS


def test_every_check_type_is_described_with_the_settings_sift_accepts() -> None:
    assert set(CHECK_TYPES) == set(_DEFAULT_LAYERS)
    for name, described in CHECK_TYPES.items():
        if name != "exec":  # its script reads its own settings
            assert set(described.settings) == set(_CHECK_OPTIONS[name]), name
