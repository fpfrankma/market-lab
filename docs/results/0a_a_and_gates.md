# Gates, 0a-A, and 0b — results

`code_sha=0e7fbc4`. Window 1999–2024, licensed vendor data (not shipped).

## Delisting-imputation sensitivity — PASS (GATING)

4,950 of 11,453 in-window stops classified performance-related by our rule
(bankruptcy or liquidation, or a bare delisting with no acquisition).

| scenario | mean_corr | coverage_corr | mean %/mo | verdict |
|---|---|---|---|---|
| shumway | 0.9942 | 0.8349 | 1.791 | PASS |
| total_loss | 0.9942 | 0.8349 | 1.785 | PASS |
| half_loss | 0.9942 | 0.8349 | 1.790 | PASS |
| no_adjustment | 0.9943 | 0.8349 | 1.795 | PASS |

The means genuinely differ, so the gate ran. **The first version of it did not:**
`DELIST_ACTIONS` contained action names that never occur in the input, and
the lookup asked for a security id in a ticker-keyed dict. Either bug alone
forces zero matches, and the gate "passed" with zero affected securities — a
vacuous pass. An adapter test
had encoded the same fiction and passed against it.

Treating a bare delisting with no acquisition as performance-related is an
explicit assumption, chosen because it **maximises** imputation impact.

## Data-quality gates — PASS (GATING)

| check | value | required |
|---|---|---|
| \|monthly return\| > 100% | *vendor-specific; omitted* | reported |
| returns within 0.1% of a split ratio | *vendor-specific; omitted* | reported |
| eligible after last observation | **0** | 0 |
| overlapping ticker claims | **0** | 0 |
| SIC coverage | *vendor-specific; omitted* | reported |

SIC in these runs is today's value, not point-in-time. Recorded, not assumed.

## 0a-A — modern partial Hou-style test (NON-GATING)

Weekly Wed→Wed, FF12, top/bottom 30% by **real market capitalisation**, delisted
securities included, 1,359 weeks, 16,284 industry-week observations.

| window | big→small | t | small→big | cross-ind | verdict |
|---|---|---|---|---|---|
| **1999–2024** | **+0.1693** | **+8.40** | −0.0158 | +0.0840 | 3/4 |
| 1999–2007 | +0.2258 | +3.83 | −0.0068 | +0.1243 | 3/4 |
| 2007–2016 | +0.2072 | +8.57 | −0.0477 | +0.0946 | 4/4 |
| 2016–2024 | +0.0652 | +2.16 | −0.0185 | +0.0553 | 3/4 |

H1, H1-asymmetry and H2 hold in every window. **H3 fails in three of four.**

### A scoring bug found while reading our own output

The first run reported 4/4 everywhere. The H3 check was implemented as
`b_neg > 0`, which is true whenever any lead-lag exists in either direction. The
stated prediction — and the pre-registration's own table — is
`big_lag_negative > big_lag_positive`, "stronger following negative information".
The code never implemented what the document specified.

Corrected, H3 holds only in 2007–2016 (b_neg 0.2501 > b_pos 0.1648). In the full
sample the effect is **stronger on good news** (0.1377 vs 0.1977), contradicting
Hou. The fix makes our own result look worse, which is the direction that
indicates it is not motivated reasoning.

### Contrast with the free-data run

| | free-data run (Yahoo, proxy size) | this run (real market cap) |
|---|---|---|
| big→small | −0.0304 (t = −0.93) | **+0.1693 (t = +8.40)** |

The earlier null was correctly labelled INCONCLUSIVE / INVALID FOR REPLICATION.
It used a dollar-volume size proxy on currently listed securities; this run uses
real market capitalisation with delisted securities included, as the
specification requires.

The monotone decay — 0.226 → 0.207 → 0.065 — is consistent with an anomaly that
weakened after its publication, which the pre-registration anticipated as the
reason 0a-A could not be a gate.

**0a-A is non-gating and this does not change the calibration verdict.**

## 0b — customer momentum: NOT RUN

Requires customer–supplier links from 10-K major-customer disclosures (Reg S-K
requires naming customers above 10% of revenue). That extraction does not exist:
the EDGAR pipeline ingests Form 4 and 8-K, not 10-K customer sections.

Building it is new architecture for a **non-gating** test whose reachable
pre-discovery window in the 1999–2024 study period is ~1999–2004 — six years,
low power, where the pre-registration already says a null would be uninformative.

Recorded as not run, with the reason. Not silently skipped, not faked.
