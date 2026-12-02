"""Phase 1B core: two-session reactions, A->B loadings, peer-specific signals.

Implements docs/PHASE1B_PREREGISTRATION.md sections 1-3 as pure functions over
arrays. No I/O and no eligibility screens here -- those live with the panel so
that peers and benchmarks are screened by one function.

The constants below are the preregistered values. They are not tuned here and
the runner does not override them.
"""

from __future__ import annotations

import numpy as np

CAP = 0.30               # winsorisation of every two-session abnormal return
LOADING_CAP = 2.0        # |loading| above this is estimation noise, not economics
MAX_PAST = 20            # most recent prior announcer events used in the slope
MIN_PAIRS = 8            # surviving (shock, reaction) pairs required
CAUSAL_GAP = 3           # past event session j' must satisfy j' <= j - CAUSAL_GAP
DEDUP_SESSIONS = 32      # an event within this many sessions of a prior one is dropped
VAR_FLOOR = 1e-8         # slope undefined below this shock variance


def market_two_session(adjclose: np.ndarray) -> np.ndarray:
    """M[j] = (1 + m[j])(1 + m[j+1]) - 1, with m the equal-weighted mean of
    single-session total returns across the whole loaded panel.

    m[t] is the return from close t-1 to close t, so M[j] spans sessions j and
    j+1 -- close j-1 to close j+1 -- matching the reaction window exactly.
    """
    n = adjclose.shape[1]
    with np.errstate(invalid="ignore", divide="ignore"):
        step = adjclose[:, 1:] / adjclose[:, :-1] - 1.0
    step = np.where(np.isfinite(step), step, np.nan)
    m = np.full(n, np.nan)
    with np.errstate(invalid="ignore"):
        m[1:] = np.nanmean(step, axis=0)
    M = np.full(n, np.nan)
    M[:-1] = (1.0 + m[:-1]) * (1.0 + m[1:]) - 1.0
    return M


def reaction_matrix(adjclose: np.ndarray) -> np.ndarray:
    """react[i, j] = clip( adjclose[i, j+1] / adjclose[i, j-1] - 1 - M[j], +-CAP ).

    One matrix serves three roles in the specification: shock_A is react[A, j],
    observed_B is react[B, j], and the loading inputs are react[., j'] at past
    event sessions. Using one definition for all three is what makes
    expected - observed a like-for-like comparison.
    """
    n_sec, n = adjclose.shape
    M = market_two_session(adjclose)
    react = np.full((n_sec, n), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        raw = adjclose[:, 2:] / adjclose[:, :-2] - 1.0        # raw[:, k] spans k+1, k+2
    react[:, 1:-1] = raw - M[1:-1][None, :]
    return np.where(np.isfinite(react), np.clip(react, -CAP, CAP), np.nan)


def dedup_events(sessions, gap: int = DEDUP_SESSIONS) -> list[int]:
    """Drop an event that follows another within `gap` sessions.

    Motivation measured on the development window: 9.20% of consecutive Item
    2.02 pairs fall inside 32 days and are plausibly amendments, whose "shock" is
    noise. Sorted input means checking the immediately prior event suffices.
    """
    ss = sorted(set(int(s) for s in sessions))
    return [s for i, s in enumerate(ss) if i == 0 or s - ss[i - 1] > gap]


def past_events(events: list[int], j: int) -> list[int]:
    """The most recent MAX_PAST events of an announcer whose reaction windows
    closed at least one full session before D. Asserted, not assumed."""
    past = [e for e in events if e <= j - CAUSAL_GAP][-MAX_PAST:]
    assert all(e <= j - CAUSAL_GAP for e in past), "future event in loading inputs"
    return past


def loadings(react: np.ndarray, a: int, members: np.ndarray,
             past: list[int]) -> np.ndarray:
    """OLS slope (with intercept) of each member's reaction on A's shock across
    A's past events. NaN where the pair has too few observations, degenerate
    shock variance, or a non-finite slope. Clipped to +-LOADING_CAP.

    Vectorised across members: one (m, k) gather rather than m regressions.
    Per-member NaN masks so a missing reaction drops only that pair.
    """
    out = np.full(len(members), np.nan)
    if len(past) < MIN_PAIRS or len(members) == 0:
        return out
    x = react[a, past]                                   # (k,)
    Y = react[np.asarray(members)][:, past]              # (m, k)
    ok = np.isfinite(Y) & np.isfinite(x)[None, :]
    n = ok.sum(axis=1).astype(float)
    xm = np.where(ok, x[None, :], 0.0)
    ym = np.where(ok, Y, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mx = xm.sum(axis=1) / n
        my = ym.sum(axis=1) / n
        dx = (xm - mx[:, None]) * ok
        dy = (ym - my[:, None]) * ok
        sxx = (dx * dx).sum(axis=1)
        sxy = (dx * dy).sum(axis=1)
        slope = sxy / sxx
        var_x = sxx / np.maximum(n - 1.0, 1.0)
    valid = (n >= MIN_PAIRS) & (var_x >= VAR_FLOOR) & np.isfinite(slope)
    out[valid] = np.clip(slope[valid], -LOADING_CAP, LOADING_CAP)
    return out


def signals_for_session(react: np.ndarray, j: int, announcers: list[int],
                        industry: np.ndarray, events_by_sec: dict[int, list[int]],
                        *, shock_override: dict[int, float] | None = None,
                        announcer_industry: dict[int, int] | None = None
                        ) -> tuple[dict[int, tuple[float, int]], dict[int, list[int]]]:
    """Peer-specific signals for every same-industry member of each announcer.

    Returns (signals, contributors):
      signals[B]      = (signal_B, number of announcers contributing)
      contributors[A] = members that received an expected response from A
                        (used for the distinct-signal structural test)

    signal_B = mean over contributing A of loading_AB * shock_A  -  observed_B.

    `shock_override` and `announcer_industry` exist only for the preregistered
    placebos P2 (shuffled shocks within a session) and P3 (peers drawn from an
    unrelated industry). The primary passes neither.
    """
    expected: dict[int, list[float]] = {}
    contributors: dict[int, list[int]] = {}
    for a in announcers:
        code = (announcer_industry or {}).get(a, int(industry[a]))
        if code < 0:
            continue
        shock = (shock_override or {}).get(a, float(react[a, j]))
        if not np.isfinite(shock):
            continue
        past = past_events(events_by_sec.get(a, []), j)
        if len(past) < MIN_PAIRS:
            continue
        members = np.flatnonzero(industry == code)
        members = members[members != a]
        if members.size == 0:
            continue
        L = loadings(react, a, members, past)
        got = []
        for b, l in zip(members, L):
            if np.isfinite(l):
                expected.setdefault(int(b), []).append(float(l) * shock)
                got.append(int(b))
        if got:
            contributors[a] = got

    signals: dict[int, tuple[float, int]] = {}
    for b, exp in expected.items():
        obs = react[b, j]
        if np.isfinite(obs):
            signals[b] = (float(np.mean(exp)) - float(obs), len(exp))
    return signals, contributors
