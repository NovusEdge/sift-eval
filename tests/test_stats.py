import math

import pytest

from sift_eval.stats import clopper_pearson, fisher_exact, sign_test


@pytest.mark.parametrize(
    ("passes", "trials", "low", "high"),
    [(6, 6, 0.5407, 1.0), (0, 6, 0.0, 0.4593), (5, 10, 0.1871, 0.8129)],
)
def test_interval_matches_published_clopper_pearson_values(passes, trials, low, high):
    assert clopper_pearson(passes, trials, 0.95) == pytest.approx((low, high), abs=5e-5)


def test_interval_holds_for_more_trials_than_a_float_binomial_coefficient():
    # With every trial passing, the low end has the closed form 0.025 ** (1 / n).
    low, high = clopper_pearson(5000, 5000, 0.95)
    assert math.isclose(low, 0.025 ** (1 / 5000), rel_tol=1e-9)
    assert high == 1.0
    low, high = clopper_pearson(2500, 5000, 0.95)
    assert low < 0.5 < high


def test_sign_test_needs_six_one_sided_tasks_to_reach_five_percent():
    assert sign_test(5, 0) == 2 / 32
    assert sign_test(0, 6) == 2 / 64
    # 8 splits of 7 against 1, and 1 of 8 against 0, on each side of 2 ** 8.
    assert sign_test(7, 1) == 18 / 256
    assert sign_test(2, 2) == 1.0
    assert sign_test(0, 0) == 1.0


def test_fisher_exact_on_tables_counted_by_hand():
    # Margins 4/4 and 4/4: the tables have 1, 16, 36, 16, 1 ways out of 70.
    assert fisher_exact(3, 1, 1, 3) == 34 / 70
    assert fisher_exact(4, 0, 0, 4) == 2 / 70
    # Unequal margins: rows of 2 and 4, 3 passes, ways 4, 12, 4 out of 20.
    assert fisher_exact(2, 0, 1, 3) == 8 / 20
    assert fisher_exact(6, 0, 6, 0) == 1.0
    assert fisher_exact(0, 0, 3, 1) == 1.0
