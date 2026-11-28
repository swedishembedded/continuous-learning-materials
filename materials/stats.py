# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for deciding, with honest statistics, whether a retrained model
# is really better for its clients. If your team needs expertise in powered, clustered evaluation of
# language-model and agent changes then you can procure our services by sending an email to
# info@swedishembedded.com.
"""The statistics behind a verdict, stdlib only.

* ``pass_at_k`` is the unbiased estimator of Chen et al. (2021): the chance that at least one of ``k`` attempts,
  drawn without replacement from the ``n`` made, is correct. ``pass_hat_k`` is its consistency counterpart
  (``pass^k``): the chance that all ``k`` drawn attempts are correct.
* ``clustered_mean`` is a mean over items that belong to clusters (task families): items of one family move
  together, so the standard error is taken across clusters (the cluster-robust sandwich estimator with the
  ``G/(G-1)`` small-sample correction) and the interval uses Student's t with ``G - 1`` degrees of freedom.
* ``sign_test_p`` and ``paired_outcomes`` are the paired exact sign test between two models graded on the same items.
* ``minimum_detectable_effect`` is the smallest true effect a design of that standard error detects with the
  given power; ``attempts_needed`` projects how many attempts per item (K resampling) bring it to a target, and
  ``design_minimum_detectable_effect`` gives it before any run, from a pre-registered design's planning values.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import NormalDist

MAX_ATTEMPTS = 256  # the most resampling ``attempts_needed`` will ask for


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased pass@k from ``c`` correct among ``n`` attempts: 1 - C(n-c, k) / C(n, k)."""
    _check(n, c, k)
    if n - c < k:
        return 1.0
    miss = 1.0
    for i in range(n - c - k + 1, n - c + 1):  # C(n-c,k)/C(n,k) as a product of k ratios, stable for large n
        miss *= i / (i + c)
    return 1.0 - miss


def pass_hat_k(n: int, c: int, k: int) -> float:
    """Unbiased pass^k from ``c`` correct among ``n`` attempts: C(c, k) / C(n, k)."""
    _check(n, c, k)
    if c < k:
        return 0.0
    hit = 1.0
    for i in range(k):
        hit *= (c - i) / (n - i)
    return hit


def _check(n: int, c: int, k: int) -> None:
    if not (0 <= c <= n and 1 <= k <= n):
        raise ValueError(f"need 0 <= c <= n and 1 <= k <= n, got n={n} c={c} k={k}")


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction of the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        change = d * c
        h *= change
        if abs(change - 1.0) < 1e-14:
            break
    return h


def _incomplete_beta(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def _t_cdf(t: float, df: float) -> float:
    tail = 0.5 * _incomplete_beta(df / 2.0, 0.5, df / (df + t * t))  # P(T > |t|)
    return 1.0 - tail if t > 0 else tail


def t_quantile(p: float, df: float) -> float:
    """The ``p`` quantile of Student's t with ``df`` degrees of freedom (the normal quantile for very large df)."""
    if not 0.0 < p < 1.0:
        raise ValueError(f"p must be in (0, 1), got {p}")
    if df <= 0:
        raise ValueError(f"df must be positive, got {df}")
    if df > 1e6:
        return NormalDist().inv_cdf(p)
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_quantile(1.0 - p, df)
    low, high = 0.0, 1.0
    while _t_cdf(high, df) < p:
        high *= 2.0
        if high > 1e12:
            return math.inf
    for _ in range(200):
        mid = (low + high) / 2.0
        if _t_cdf(mid, df) < p:
            low = mid
        else:
            high = mid
    return (low + high) / 2.0


@dataclass(frozen=True)
class ClusteredMean:
    mean: float
    standard_error: float | None  # None with fewer than two clusters: no spread can be estimated
    interval: tuple[float, float] | None
    clusters: int
    items: int


def clustered_mean(values: list[float], clusters: list[str], level: float = 0.95) -> ClusteredMean:
    """Mean of ``values`` with a cluster-robust standard error and a Student-t interval at ``level``
    (two-sided). ``clusters[i]`` names the cluster of ``values[i]``."""
    if len(values) != len(clusters):
        raise ValueError("one cluster label per value")
    if not values:
        raise ValueError("no values")
    n = len(values)
    mean = sum(values) / n
    sums: dict[str, float] = {}
    for value, cluster in zip(values, clusters, strict=True):
        sums[cluster] = sums.get(cluster, 0.0) + (value - mean)
    g = len(sums)
    if g < 2:
        return ClusteredMean(mean, None, None, g, n)
    variance = g / (g - 1) * sum(s * s for s in sums.values()) / (n * n)
    error = math.sqrt(variance)
    half = t_quantile(0.5 + level / 2.0, g - 1) * error
    return ClusteredMean(mean, error, (mean - half, mean + half), g, n)


def minimum_detectable_effect(
    standard_error: float | None, clusters: int, alpha: float = 0.05, power: float = 0.8
) -> float | None:
    """The smallest true effect a design with this standard error detects at two-sided ``alpha`` with
    ``power`` (the Student-t critical value over ``clusters - 1`` degrees of freedom, plus the power quantile).
    None when the standard error is unknown."""
    if standard_error is None or clusters < 2:
        return None
    return (t_quantile(1.0 - alpha / 2.0, clusters - 1) + NormalDist().inv_cdf(power)) * standard_error


def attempts_needed(
    *,
    target_mde: float,
    base_rates: list[float],
    candidate_rates: list[float],
    families: list[str],
    attempts: int,
    alpha: float = 0.05,
    power: float = 0.8,
) -> int | None:
    """Attempts per item (K resampling) at which the design's minimum detectable effect falls to ``target_mde``.

    Per item, the paired difference of pass rates has a between-item part (the two models solve different
    items: no resampling lowers it) and a within-item part (sampling noise of ``attempts`` Bernoulli draws on each
    side, which shrinks as 1/K). The within part is estimated from the item rates (Bessel-corrected); the
    between part is what is left of the observed variance. The standard error of the mean difference at K is
    the observed one scaled by sqrt(variance at K / variance now). None when even unlimited resampling stays
    above the target, or when one attempt per item hides the within-item noise (run at least two first)."""
    if attempts < 2 or not base_rates:
        return None
    n = len(base_rates)
    deltas = [c - b for b, c in zip(base_rates, candidate_rates, strict=True)]
    mean = sum(deltas) / n
    observed = sum((d - mean) ** 2 for d in deltas) / (n - 1) if n > 1 else 0.0
    correction = attempts / (attempts - 1)
    within_k1 = correction * sum(b * (1 - b) + c * (1 - c) for b, c in zip(base_rates, candidate_rates, strict=True)) / n
    between = max(0.0, observed - within_k1 / attempts)  # per-item variances; within_k1 is at one attempt
    current = clustered_mean(deltas, families)
    if current.standard_error is None:
        return None
    naive = math.sqrt(observed / n)
    design_effect = current.standard_error / naive if naive > 0 else 1.0
    clusters = current.clusters
    for k in range(attempts, MAX_ATTEMPTS + 1):
        error = standard_error_at(items=n, between=between, within_k1=within_k1, attempts=k, design_effect=design_effect)
        if minimum_detectable_effect(error, clusters, alpha, power) <= target_mde:  # type: ignore[operator]
            return k
    return None


def standard_error_at(*, items: int, between: float, within_k1: float, attempts: int, design_effect: float = 1.0) -> float:
    """The standard error of a mean paired difference over ``items`` at ``attempts`` per item: the per-item variance is the between-item
    part plus the within-item part at one attempt over K (the decomposition ``attempts_needed`` estimates from data), inflated by the
    clustering's ``design_effect`` (clustered over naive standard error)."""
    return design_effect * math.sqrt((between + within_k1 / attempts) / items)


def design_minimum_detectable_effect(
    *, items: int, clusters: int, attempts: int, base_rate: float, gain: float, between: float, design_effect: float,
    alpha: float = 0.05, power: float = 0.8,
) -> float | None:
    """The minimum detectable effect a design will have before it runs, from planning values: the paired difference of a side at
    ``base_rate`` and one at ``base_rate + gain`` has the within-item variance ``p(1-p) + q(1-q)`` at one attempt; with the assumed
    between-item variance and design effect, the standard error is ``standard_error_at`` and the MDE ``minimum_detectable_effect``, the
    same formula a verdict applies to the measured standard error. None with fewer than two clusters."""
    if items < 1 or attempts < 1:
        raise ValueError("a design needs at least one item and one attempt per item")
    later = min(1.0, base_rate + gain)
    within_k1 = base_rate * (1 - base_rate) + later * (1 - later)
    error = standard_error_at(items=items, between=between, within_k1=within_k1, attempts=attempts, design_effect=design_effect)
    return minimum_detectable_effect(error, clusters, alpha, power)


def paired_outcomes(later: list[bool], earlier: list[bool]) -> tuple[int, int]:
    """``(wins, losses)`` of two models graded on the same items: a win is an item only the later one answers, a loss the reverse."""
    if len(later) != len(earlier):
        raise ValueError("the two models answered different numbers of items")
    wins = sum(1 for a, b in zip(later, earlier, strict=True) if a and not b)
    losses = sum(1 for a, b in zip(later, earlier, strict=True) if b and not a)
    return wins, losses


def sign_test_p(wins: int, losses: int) -> float:
    """One-sided exact sign test: P(X >= wins) for X ~ Binomial(wins + losses, 1/2), the p of "the later model wins more often".
    Ties are not counted; 1.0 when no item differs."""
    n = wins + losses
    if n == 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(wins, n + 1)) / 2**n
