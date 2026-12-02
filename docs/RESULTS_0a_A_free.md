# Phase 0a-A on free data — result

**Status: INCONCLUSIVE / INVALID FOR REPLICATION.**

> **Public release note.** The Yahoo chart-JSON adapter and `scripts/run_0a_a.py`
> that produced this run are not in the public repository: Yahoo's terms of
> service prohibit automated collection without permission. The result is kept
> because it found the panel look-ahead bug guarded by
> `tests/test_temporal.py::test_panel_size_is_point_in_time_not_full_sample`.
> The re-run on licensed vendor data (not shipped) is in
> `docs/results/0a_a_and_gates.md`.

These coefficients are **not evidence for or against the economic effect** and
must not be cited as either. The run's actual purpose was to put the engine on
real market history, and it achieved that.

## What ran

| | |
|---|---|
| Provider | Yahoo chart JSON, `VALIDATION` grade |
| Universe | 237 currently-listed US securities |
| Period | Jan 2000 – Dec 2024 |
| Frequency | weekly, Wednesday→Wednesday, 1,304 periods |
| Industries | Fama-French 12, from current SIC |
| Size | trailing 365-day median dollar volume — **a proxy, not market equity** |
| Observations | 14,534 industry-period |

## Coefficients

| | b | t |
|---|---|---|
| big→small | −0.0304 | −0.93 |
| small→big | −0.0129 | −0.86 |
| cross-industry | −0.0201 | −0.61 |
| neg big-lag | −0.0557 | −1.26 |
| pos big-lag | −0.0071 | −0.22 |

Subperiods: 2000–08 −0.031 (t=−1.22) · 2008–16 −0.048 (t=−1.44) · 2016–24
−0.009 (t=−0.11). Nothing reaches |t| = 2 anywhere.

## What the run achieved

**It found a real look-ahead bug.** The panel builder computed one median dollar
volume over the entire sample and stamped it on every period, so a firm's 2024
turnover determined its 2000 size rank. Now a trailing 365-day median as of each
endpoint, guarded by a regression test. Fixing it moved the coefficient from
−0.0334 to −0.0304 — small, but the bug would have been fatal on real data where
size dispersion actually matters.

**It confirmed the plumbing.** Returns are sane: AAPL +0.570%/wk, sd 5.14%,
+34.4% annualised over 2000–2024. All securities: mean +0.255%/wk, sd 4.85%. Only
70 of 296,431 observations exceed ±50% (0.024%).

## Why the result cannot be interpreted

Three independent reasons, any one of which is disqualifying:

1. **Survivorship.** Every constituent survived to today. Firms that failed are
   absent, and they are absent because they did badly.
2. **Size is a proxy.** Trailing dollar volume is not market equity. The
   published specification calls for a market-capitalisation split; we did not
   perform one.
3. **Current SIC, not point-in-time.** Industry assignment uses today's
   classification applied to 2000-era observations.

**What we deliberately do not claim.** Earlier drafts of this document compared
the realised big/small *dollar-volume* ratio against the *market-capitalisation*
dispersion in the published work. Those are different quantities and the
comparison was not valid; it has been removed. Earlier drafts also attributed the
negative coefficients to weekly short-term reversal. That is a plausible
hypothesis, but **no control in this run tests it**, so it is recorded here as an
untested conjecture and nothing downstream depends on it.

The honest summary is narrower than any of those explanations: *the specification
was not executed on the data it requires, so the output does not bear on the
hypothesis.*

## What we are NOT doing about it

Not expanding the Yahoo universe with additional currently-listed small caps to
try to make this reproduce. That universe stays survivorship-biased and dollar
volume stays a proxy, so a "success" would be uninterpretable in the same way
this null is. A cheap automated diagnostic is fine; a rescue effort is not.

**Neither B′ nor any purchase decision is contingent on this experiment
reproducing the published result.**
