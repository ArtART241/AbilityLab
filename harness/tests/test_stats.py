"""The statistics helpers against known values."""

import math

import pytest

from harness import stats


def test_wilson_matches_known_bounds():
    lo, hi = stats.wilson(2, 2)
    assert lo == pytest.approx(0.342, abs=1e-3) and hi == 1.0
    assert stats.wilson(6, 6)[0] == pytest.approx(0.610, abs=1e-3)
    assert stats.wilson(10, 10)[0] == pytest.approx(0.722, abs=1e-3)
    lo, hi = stats.wilson(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-3) and hi == pytest.approx(0.5962, abs=1e-3)
    assert all(math.isnan(x) for x in stats.wilson(0, 0))


def test_cluster_bootstrap_is_wider_when_answers_stick_together():
    # 30 descriptions, 10 answers each: all-or-nothing per description vs. mixed within each description
    clustered = {d: [1.0] * 10 if d < 15 else [0.0] * 10 for d in range(30)}
    mixed = {d: [1.0] * 5 + [0.0] * 5 for d in range(30)}
    lo_c, hi_c = stats.cluster_bootstrap(clustered)
    lo_m, hi_m = stats.cluster_bootstrap(mixed)
    assert hi_c - lo_c > 0.25          # about the width of 30 coin tosses
    assert hi_m - lo_m == 0.0           # every description is exactly 50 %
    assert lo_c < 0.5 < hi_c
    assert stats.cluster_bootstrap(clustered) == (lo_c, hi_c)  # fixed seed


def test_paired_bootstrap_difference():
    groups = {d: [(0.0, 1.0)] * 3 for d in range(10)}
    diff, lo, hi = stats.paired_bootstrap_diff(groups)
    assert diff == lo == hi == 1.0


def test_mcnemar_exact():
    assert stats.mcnemar(0, 0) == 1.0
    assert stats.mcnemar(10, 0) == pytest.approx(2 * 0.5 ** 10)
    assert stats.mcnemar(5, 5) == 1.0


def test_holm_step_down():
    adjusted = stats.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adjusted == pytest.approx({"a": 0.03, "b": 0.06, "c": 0.06})


def test_cohen_kappa():
    assert stats.cohen_kappa([True, False, True, False], [True, False, True, False]) == 1.0
    assert stats.cohen_kappa([True, True, False, False], [True, False, True, False]) == pytest.approx(0.0)


def test_quantile():
    assert stats.quantile([1, 2, 3, 4, 5], 0.5) == 3
    assert stats.quantile([1, 2, 3, 4, 5], 0.95) == pytest.approx(4.8)
