"""Regression with HAC standard errors, and the significance bar.

Only numpy. statsmodels would do this in one line, but the estimator is short,
and writing it means the Newey-West lag choice is a visible decision rather than
a default someone inherited.

WHY NEWEY-WEST IS NOT OPTIONAL HERE
===================================

Overlapping-window return regressions have autocorrelated residuals by
construction: if you hold for 5 days and observe daily, consecutive observations
share 4 days of return. OLS standard errors under that are too small, often by a
factor of two or more, which turns a t of 1.4 into a t of 3 and a null result
into a discovery. Every t-statistic this project reports is HAC-corrected.

THE BAR
=======

Harvey, Liu & Zhu argue that given the extent of data mining in this field, a
newly-claimed factor needs t > 3.0, not 2.0. `SIGNIFICANCE_BAR` is 3.0 and is
used for novel claims. Replication of a published result is judged differently --
against the paper's reported magnitude and sign, not against a fresh discovery
threshold -- which is why `Regression` reports the number and lets the caller
apply the appropriate standard.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

#: Harvey/Liu/Zhu hurdle for a NEWLY DISCOVERED effect.
SIGNIFICANCE_BAR = 3.0
#: Conventional hurdle, used only when replicating something already published.
REPLICATION_BAR = 2.0


@dataclass(frozen=True)
class Regression:
    """OLS fit with HAC (Newey-West) standard errors."""
    names: tuple[str, ...]
    coefficients: np.ndarray
    std_errors: np.ndarray
    t_stats: np.ndarray
    n_observations: int
    r_squared: float
    hac_lags: int

    def coefficient(self, name: str) -> float:
        return float(self.coefficients[self.names.index(name)])

    def t_stat(self, name: str) -> float:
        return float(self.t_stats[self.names.index(name)])

    def summary(self) -> dict:
        return {
            "n": self.n_observations,
            "r_squared": self.r_squared,
            "hac_lags": self.hac_lags,
            "terms": {
                name: {
                    "coefficient": float(self.coefficients[i]),
                    "std_error": float(self.std_errors[i]),
                    "t_stat": float(self.t_stats[i]),
                }
                for i, name in enumerate(self.names)
            },
        }


def newey_west_lags(n: int) -> int:
    """Automatic bandwidth, floor(4 * (n/100)^(2/9)) -- the common rule.

    Stated explicitly rather than left to a library default, because the lag
    choice moves t-statistics and a reader should be able to disagree with it.
    """
    return max(1, int(math.floor(4.0 * (n / 100.0) ** (2.0 / 9.0))))


def ols_hac(y: np.ndarray, X: np.ndarray, names: tuple[str, ...],
            *, lags: int | None = None, add_constant: bool = True) -> Regression:
    """OLS with Newey-West heteroskedasticity- and autocorrelation-consistent
    standard errors.

    `X` is (n, k) without a constant column; one is prepended when
    add_constant. Rows with any non-finite value are dropped, and the count of
    surviving observations is reported -- silently regressing on 40 of 4,000
    rows is a failure mode worth surfacing.
    """
    y = np.asarray(y, dtype=float).ravel()
    X = np.asarray(X, dtype=float)
    if X.ndim == 1:
        X = X.reshape(-1, 1)
    if len(y) != X.shape[0]:
        raise ValueError(f"y has {len(y)} rows, X has {X.shape[0]}")

    keep = np.isfinite(y) & np.all(np.isfinite(X), axis=1)
    y, X = y[keep], X[keep]

    if add_constant:
        X = np.column_stack([np.ones(len(y)), X])
        names = ("const",) + tuple(names)
    if len(names) != X.shape[1]:
        raise ValueError(f"{len(names)} names for {X.shape[1]} columns")

    n, k = X.shape
    if n <= k:
        raise ValueError(f"only {n} usable observations for {k} parameters")

    XtX_inv = np.linalg.pinv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    resid = y - X @ beta

    L = newey_west_lags(n) if lags is None else lags

    # S = Gamma_0 + sum_j w_j (Gamma_j + Gamma_j')
    S = (X * resid[:, None]).T @ (X * resid[:, None])
    for j in range(1, L + 1):
        w = 1.0 - j / (L + 1.0)
        Xu_t = X[j:] * resid[j:, None]
        Xu_lag = X[:-j] * resid[:-j, None]
        Gamma = Xu_t.T @ Xu_lag
        S += w * (Gamma + Gamma.T)

    cov = XtX_inv @ S @ XtX_inv
    se = np.sqrt(np.maximum(np.diag(cov), 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(se > 0, beta / se, np.nan)

    tss = float(np.sum((y - y.mean()) ** 2))
    rss = float(np.sum(resid ** 2))
    r2 = 1.0 - rss / tss if tss > 0 else float("nan")

    return Regression(tuple(names), beta, se, t, n, r2, L)


def mean_with_hac_t(series: np.ndarray, *, lags: int | None = None) -> tuple[float, float, int]:
    """Mean of a return series and its HAC t-statistic.

    A regression on a constant alone, which is the right test for "is this
    portfolio's average return different from zero" when returns overlap.
    Returns (mean, t_stat, n).
    """
    series = np.asarray(series, dtype=float).ravel()
    series = series[np.isfinite(series)]
    if len(series) < 3:
        return (float("nan"), float("nan"), len(series))
    reg = ols_hac(series, np.zeros((len(series), 0)), (), lags=lags, add_constant=True)
    return (reg.coefficient("const"), reg.t_stat("const"), reg.n_observations)
