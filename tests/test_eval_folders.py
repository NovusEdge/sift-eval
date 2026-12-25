from __future__ import annotations

from pathlib import Path

import pytest
from small_eval import make_eval

from sift_eval.eval_folders import (
    EvalInvalidError,
    EvalNameSharedError,
    EvalNotFoundError,
    load_named_eval,
)


def test_each_reason_an_eval_cannot_be_opened_has_its_own_error(tmp_path: Path) -> None:
    orders = make_eval(tmp_path / "orders", "orders")
    first = make_eval(tmp_path / "a", "twin")
    second = make_eval(tmp_path / "b", "twin")
    served = [tmp_path]

    assert load_named_eval(served, "orders").root_dir == orders.resolve()

    with pytest.raises(EvalNotFoundError):
        load_named_eval(served, "absent")

    with pytest.raises(EvalNameSharedError) as shared:
        load_named_eval(served, "twin")
    assert str(first.resolve()) in str(shared.value)
    assert str(second.resolve()) in str(shared.value)

    (orders / "graders" / "default.toml").write_text("not toml", encoding="utf-8")
    with pytest.raises(EvalInvalidError) as invalid:
        load_named_eval(served, "orders")
    assert "default.toml" in str(invalid.value)
