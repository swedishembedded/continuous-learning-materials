# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""The statistics behind a verdict: unbiased pass@k, pass^k, family-clustered intervals, the minimum
detectable effect and the resampling a target effect needs."""

from __future__ import annotations

import math

import pytest

from materials.stats import (
    attempts_needed,
    clustered_mean,
    minimum_detectable_effect,
    pass_at_k,
    pass_hat_k,
    t_quantile,
)


def test_pass_at_k_is_the_unbiased_estimator_of_chen_et_al() -> None:
    # n=5 attempts, c=2 correct: 1 - C(3,k)/C(5,k)
    assert pass_at_k(5, 2, 1) == pytest.approx(0.4)
    assert pass_at_k(5, 2, 2) == pytest.approx(1 - 3 / 10)
    assert pass_at_k(5, 2, 3) == pytest.approx(1 - 1 / 10)
    assert pass_at_k(5, 2, 4) == 1.0  # fewer failures than draws: some draw must succeed
    assert pass_at_k(5, 0, 5) == 0.0
    assert pass_at_k(5, 5, 3) == 1.0


def test_pass_hat_k_is_the_probability_all_k_draws_succeed() -> None:
    assert pass_hat_k(5, 2, 1) == pytest.approx(0.4)
    assert pass_hat_k(5, 2, 2) == pytest.approx(1 / 10)  # C(2,2)/C(5,2)
    assert pass_hat_k(5, 2, 3) == 0.0
    assert pass_hat_k(5, 5, 5) == 1.0


def test_k_beyond_the_attempts_is_refused() -> None:
    with pytest.raises(ValueError):
        pass_at_k(3, 1, 4)
    with pytest.raises(ValueError):
        pass_hat_k(3, 1, 0)


def test_t_quantile_matches_published_values() -> None:
    assert t_quantile(0.975, 1) == pytest.approx(12.706, abs=1e-3)
    assert t_quantile(0.975, 4) == pytest.approx(2.776, abs=1e-3)
    assert t_quantile(0.975, 30) == pytest.approx(2.042, abs=1e-3)
    assert t_quantile(0.975, 10_000) == pytest.approx(1.960, abs=2e-3)
    assert t_quantile(0.5, 7) == pytest.approx(0.0, abs=1e-9)
    assert t_quantile(0.025, 4) == pytest.approx(-2.776, abs=1e-3)


def test_clustered_mean_widens_when_items_of_a_family_move_together() -> None:
    values = [1.0, 1.0, 1.0, 0.0, 0.0, 0.0]
    independent = clustered_mean(values, [str(i) for i in range(6)])
    families = clustered_mean(values, ["a", "a", "a", "b", "b", "b"])
    assert independent.mean == families.mean == pytest.approx(0.5)
    assert families.clusters == 2 and independent.clusters == 6
    assert families.standard_error > independent.standard_error
    assert families.interval[0] < independent.interval[0] < 0.5 < independent.interval[1] < families.interval[1]


def test_clustered_mean_of_equal_values_has_no_spread() -> None:
    result = clustered_mean([0.25] * 6, ["a", "a", "b", "b", "c", "c"])
    assert result.mean == 0.25 and result.standard_error == 0.0
    assert result.interval == (0.25, 0.25)


def test_one_cluster_has_no_standard_error() -> None:
    result = clustered_mean([0.0, 1.0], ["a", "a"])
    assert result.standard_error is None and result.interval is None


def test_singleton_clusters_reduce_to_the_ordinary_standard_error() -> None:
    values = [0.1, 0.4, 0.2, 0.9, 0.5]
    mean = sum(values) / 5
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / 4)
    assert clustered_mean(values, list("abcde")).standard_error == pytest.approx(sd / math.sqrt(5))


def test_minimum_detectable_effect_scales_with_the_standard_error() -> None:
    small = minimum_detectable_effect(0.01, clusters=50)
    large = minimum_detectable_effect(0.02, clusters=50)
    assert large == pytest.approx(2 * small)
    # 5% two-sided, 80% power, ~infinite df: (1.96 + 0.8416) * se
    assert minimum_detectable_effect(0.01, clusters=100_000) == pytest.approx(0.028, abs=2e-4)
    # few clusters cost more than many
    assert minimum_detectable_effect(0.01, clusters=4) > minimum_detectable_effect(0.01, clusters=40)
    assert minimum_detectable_effect(None, clusters=1) is None


def test_attempts_needed_stops_at_the_floor_that_resampling_cannot_lower() -> None:
    # Per item: both sides pass half the time (within-item variance 0.5), items differ little.
    rates_base = [0.5] * 40
    rates_candidate = [0.5] * 40
    families = [f"f{i % 10}" for i in range(40)]
    # With nothing between items, more attempts always help.
    k = attempts_needed(target_mde=0.05, base_rates=rates_base, candidate_rates=rates_candidate,
                        families=families, attempts=2)
    assert k is not None and k > 2
    smaller = attempts_needed(target_mde=0.10, base_rates=rates_base, candidate_rates=rates_candidate,
                              families=families, attempts=2)
    assert smaller is not None and smaller < k
    # The candidate solves a different half of the items: between-item spread is a floor no K removes.
    base = [1.0, 0.0] * 20
    candidate = [0.0, 1.0] * 20
    assert attempts_needed(target_mde=0.001, base_rates=base, candidate_rates=candidate,
                           families=families, attempts=4) is None


def test_a_design_mde_is_the_verdicts_mde_of_the_planned_standard_error_and_falls_with_items_and_attempts() -> None:
    """Before any run: the within-item variance of sides at p and p + gain, plus the assumed between-item variance, over the items and
    attempts, times the design effect, through the same MDE formula a verdict applies."""
    from materials.stats import design_minimum_detectable_effect, standard_error_at

    plan = dict(items=200, clusters=40, attempts=3, base_rate=0.4, gain=0.1, between=0.05, design_effect=1.2)
    within = 0.4 * 0.6 + 0.5 * 0.5
    se = 1.2 * math.sqrt((0.05 + within / 3) / 200)
    assert standard_error_at(items=200, between=0.05, within_k1=within, attempts=3, design_effect=1.2) == pytest.approx(se)
    assert design_minimum_detectable_effect(**plan) == pytest.approx(minimum_detectable_effect(se, 40))
    assert design_minimum_detectable_effect(**{**plan, "items": 400}) < design_minimum_detectable_effect(**plan)
    assert design_minimum_detectable_effect(**{**plan, "attempts": 6}) < design_minimum_detectable_effect(**plan)
    assert design_minimum_detectable_effect(**{**plan, "clusters": 1}) is None
