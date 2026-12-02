# Phase 0a-B, level B' — RESOLVED: PASS

Window 199901–202412, 311 overlapping months. Thresholds from
`CALIBRATION_PREREGISTRATION.md`, **unchanged across all three runs**.

| statistic | run 1 | run 2 | run 3 | bar | verdict |
|---|---|---|---|---|---|
| `mean_corr` | 0.9335 | 0.9947 | **0.9943** | ≥0.90 | PASS |
| `sd_corr` | 0.5593 | 0.9560 | **0.9554** | ≥0.70 | PASS |
| `mean_gap_bp` | 106.7 | 32.2 | **29.1** | ≤50 | PASS |
| `quantile_gap_bp` | 175.8 | 77.1 | **66.5** | ≤100 | PASS |
| `coverage_corr` | −0.6160 | 0.4633 | **0.8349** | ≥0.70 | PASS |
| `coverage_logratio_sd` | 0.2759 | 0.2485 | **0.1749** | ≤0.50 | PASS |
| monthly mean | 1.407 | 1.749 | **1.795** %/mo | — | oracle 1.696 |
| monthly sd | 0.0404 | 0.0401 | **0.0417** | — | oracle 0.0403 |
| median coverage | 15,613 | 4,322 | **3,653** | — | oracle 2,767 |

**B' VERDICT: PASS.** `code_sha=c2c4ad8`.

## What each run changed

**Run 1 → 2: a bug in our population.** Missing cells were initialised to `0.0`,
which is finite, so `relrank` accepted dead securities as the smallest firms in
their industry; and membership came from the security's industry code rather than
from having an observation that month. Fixed with NaN sentinels and an `eligible`
mask. Two narrow regression tests.

**Run 2 → 3: an externally discovered universe specification.** Not tuning —
`SignalMasterTable.py:49` screens `shrcd ∈ {10,11,12}` and `exchcd ∈ {1,2,3}`,
and we had no analogue. The mapping was written and committed *before* the run
(`ORACLE_UNIVERSE_MAP.md`, commit `c2c4ad8`).

## The screen, exactly

**Retained:**

- domestic and Canadian ordinary common stock, all share classes
- exchanges: NYSE, NASDAQ, NYSE American

Canadian ordinary common is retained deliberately: `shrcd 12` is ordinary common
of a **non-US-incorporated** issuer, so the oracle includes it. Secondary classes
are retained because CRSP assigns a separate permno per share class.

**Dropped:** ADR common and preferred stock, domestic and Canadian preferred
stock, and common stock listed on NYSE Arca, BATS or OTC.

## The prediction held

`ORACLE_UNIVERSE_MAP.md`, committed before the run, predicted coverage would land
**3,500–3,700** and that the gap would narrow but not close. Actual: **3,653**.

That the pre-recorded prediction was accurate is mild evidence the mapping came
from reasoning about the share-code taxonomy rather than from fitting a number.

## Residual gap, as anticipated

3,653 vs 2,767 — still 1.32×, and the two documented approximations in our
screen both push our coverage up:

1. **REITs.** CRSP gives REIT ordinary common its own share code outside
   10/11/12; our screen has no REIT exclusion, so we include names the oracle
   excludes.
2. **Exchange.** Our screen uses each security's current exchange, while CRSP's
   is monthly, so a firm that moved venue is screened by its latest one.

Both were recorded before the run, and `coverage_corr` at 0.8349 says the two
series now move together despite the level difference.

## Status

**B' is resolved. No further universe changes.** Per instruction, any subsequent
change to the universe would require declaring B' unresolved and starting over.

Next gating item in the pre-registration: the **delisting-imputation sensitivity**
— re-run under `shumway`, `total_loss`, `half_loss`, `no_adjustment` and confirm
the verdict does not flip. Then the data-quality gates. 0a-A and 0b remain
non-gating.
