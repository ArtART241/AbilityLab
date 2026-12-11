"""Small statistics for the analysis (experiments/decisions.md, O3, O14-O18).

Everything that needs a distribution comes from scipy; what is here is bookkeeping around it:
intervals, the cluster bootstrap over descriptions (O17), McNemar, Holm, Cohen's kappa.
"""

from __future__ import annotations

import math
import random
from typing import Hashable, Sequence

from scipy import stats as _stats

Z95 = 1.959963984540054


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """95 % Wilson score interval for k successes in n trials; (nan, nan) for n = 0."""
    if n == 0:
        return math.nan, math.nan
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def _resampled_means(sums: list[tuple[float, int]], reps: int, seed: int) -> list[float]:
    """Pooled means when the groups (sum, count) are drawn with replacement, `reps` times."""
    rng = random.Random(seed)
    k = len(sums)
    results = []
    for _ in range(reps):
        total = count = 0.0
        for _ in range(k):
            s, c = sums[rng.randrange(k)]
            total += s
            count += c
        results.append(total / count)
    results.sort()
    return results


def _percentiles(results: list[float], level: float) -> tuple[float, float]:
    reps = len(results)
    return results[int((1 - level) / 2 * reps)], results[min(reps - 1, int((1 + level) / 2 * reps))]


def cluster_bootstrap(groups: dict[Hashable, Sequence[float]], reps: int = 2000, seed: int = 20261211,
                      level: float = 0.95) -> tuple[float, float]:
    """Percentile interval of the pooled mean when whole groups are resampled.

    The groups are the descriptions: their answers stay together, because ten answers to one
    description aren't ten independent observations (O17).
    """
    sums = [(float(sum(v)), len(v)) for v in groups.values() if len(v)]
    if not sums:
        return math.nan, math.nan
    return _percentiles(_resampled_means(sums, reps, seed), level)


def paired_bootstrap_diff(groups: dict[Hashable, Sequence[tuple[float, float]]], reps: int = 2000,
                          seed: int = 20261211, level: float = 0.95) -> tuple[float, float, float]:
    """Mean of (b - a) over all pairs, with a percentile interval from resampling whole groups."""
    sums = [(float(sum(b - a for a, b in v)), len(v)) for v in groups.values() if len(v)]
    if not sums:
        return math.nan, math.nan, math.nan
    point = sum(s for s, _ in sums) / sum(c for _, c in sums)
    return (point, *_percentiles(_resampled_means(sums, reps, seed), level))


def mcnemar(only_b: int, only_a: int) -> float:
    """Exact two-sided McNemar p-value from the discordant pairs (only the second / only the first succeeded)."""
    n = only_b + only_a
    if n == 0:
        return 1.0
    return float(_stats.binomtest(min(only_b, only_a), n, 0.5).pvalue)


def wilcoxon(a: Sequence[float], b: Sequence[float]) -> float:
    """Two-sided Wilcoxon signed-rank p-value for paired samples; 1.0 if every pair is equal."""
    diffs = [y - x for x, y in zip(a, b)]
    if all(d == 0 for d in diffs):
        return 1.0
    return float(_stats.wilcoxon(a, b, zero_method="wilcox").pvalue)


def friedman(*samples: Sequence[float]) -> float:
    """Friedman test p-value for related samples (one list per condition, aligned by description)."""
    if len(samples[0]) < 2 or all(len(set(s)) == 1 and s[0] == samples[0][0] for s in samples):
        return 1.0
    return float(_stats.friedmanchisquare(*samples).pvalue)


def spearman(x: Sequence[float], y: Sequence[float]) -> tuple[float, float]:
    """Spearman's rank correlation and its p-value; (nan, nan) if either side is constant."""
    if len(set(x)) < 2 or len(set(y)) < 2:
        return math.nan, math.nan
    result = _stats.spearmanr(x, y)
    return float(result.statistic), float(result.pvalue)


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm-adjusted p-values (step-down, monotone, capped at 1)."""
    order = sorted(pvalues, key=pvalues.get)
    m = len(order)
    adjusted, running = {}, 0.0
    for i, name in enumerate(order):
        running = max(running, min(1.0, (m - i) * pvalues[name]))
        adjusted[name] = running
    return adjusted


def cohen_kappa(a: Sequence[bool], b: Sequence[bool]) -> float:
    """Cohen's kappa for two raters with yes/no judgements."""
    n = len(a)
    if n == 0:
        return math.nan
    observed = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    expected = pa * pb + (1 - pa) * (1 - pb)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def quantile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated quantile (q in 0..1)."""
    if not values:
        return math.nan
    s = sorted(values)
    pos = (len(s) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)
