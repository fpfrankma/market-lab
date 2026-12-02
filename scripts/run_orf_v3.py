"""CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / v3 -- construction stage.

v3 corrects exactly one defect, the one the frozen v2 construction gate found:

    v2 matched events to every fundamentals row without first enforcing one row
    per (security, fiscal period), while the published Compustat `fundq`
    construction supplies one observation per fiscal period. The one-to-many
    join manufactured up to three earnings records for a single quarter. v3
    keeps the first-reported row per period.

Nothing else changes. The RDQ approximation, the earliest-Item-2.02 rule, the
fiscal-quarter filter, FF49, the market factors, the Dimson beta, CAR3, the
`1/d^2` weighting, the 12-quarter oil regression, the oil series, the NYSE
breakpoint approximation and the portfolio arithmetic are all imported unchanged
from the v1/v2 modules.

    python scripts/run_orf_v3.py --end 2014-12-31                     # construction
    python scripts/run_orf_v3.py --end 2014-12-31 --stage portfolio   # full run

The portfolio stage was approved on 2026-09-11. It calls v1's `sort_and_hold`
through the v2 runner, so the sort, the breakpoints, the value weighting and the
holding period are identical across all three versions and only the signal
differs.

Exit codes
    0  completed
    2  REFUSED -- the requested end reaches validation or holdout
"""

from __future__ import annotations

import argparse
import calendar
import collections
import json
import logging
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from marketlab.features.industry import load_definitions          # noqa: E402
from marketlab.studies.market_return import fetch_ff_daily, load_ff_daily  # noqa: E402
from marketlab.studies.monthly import build_monthly_panel, load_ticker_spans  # noqa: E402
from marketlab.studies.orf import (                               # noqa: E402
    BoundaryViolation, CALIBRATION_END, MIN_QUARTERS, assert_bounded,
    load_oil_monthly, quarterly_transforms, refuse_if_not_pre2015,
)
from marketlab.studies.orf_core import (                          # noqa: E402
    abnormal_returns, car3, commodity_betas, load_return_panel,
    rolling_dimson_beta,
)
from marketlab.studies.orf_events import (                        # noqa: E402
    build_announcements, collapse_restatements, dedupe_by_rdq_month,
    load_sf1_periods, quarter_members, to_ord,
)
from marketlab.studies.pit_industry import load_sic_history       # noqa: E402
# Shared helpers, imported rather than reimplemented so v2 and v3 differ only in
# the restatement collapse.
from run_orf_v2 import (                                          # noqa: E402
    COMMON_CATEGORIES, FIRST_CLEAN_QUARTER, MAJOR_EXCHANGES, PANEL_START,
    add_months, compare, diagnostics, load_events_by_security, prev_quarter,
    quarter_months, sort_and_hold, wcar_from_members,
)

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("orf-v3")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"


def members_for(anns, qms, sec_ix, six):
    """Peer sets per quarter, with a full accounting of every exclusion.

    Every announcement in the candidate pool is either admitted or attributed to
    a specific reason. `unexplained` must be zero, which makes the criterion a
    bidirectional test of `floor(FQTR/100) == dates(i-3)` rather than a fixture
    about particular issuers.
    """
    by_month = collections.defaultdict(list)
    for a in anns:
        by_month[a.rdq // 100].append(a)

    members: dict[int, list] = {}
    qends: dict[int, int] = {}
    st = collections.Counter()
    for qm in qms:
        pool = (by_month.get(add_months(qm, -2), []) + by_month.get(add_months(qm, -1), [])
                + by_month.get(qm, []))
        prior = prev_quarter(qm)
        admitted, mode = quarter_members(pool, qm, prior)
        st["pool"] += len(pool)
        st["admitted"] += len(admitted)
        keep = set(id(a) for a in admitted)
        lo = (qm // 100) * 10000 + ((qm % 100) - 2) * 100 + 1
        for a in pool:
            if id(a) in keep:
                continue
            if a.fqtr_month != prior:
                st["excluded_wrong_fiscal_month"] += 1
            elif not (lo <= a.rdq <= qm * 100 + 31):
                st["excluded_rdq_outside_quarter"] += 1
            else:
                st["excluded_unexplained"] += 1
        if not admitted:
            continue
        qends[qm] = to_ord(mode)
        rows = []
        for a in admitted:
            i, j = sec_ix.get(a.security), six.get(a.rdq)
            if i is None or j is None:
                st["admitted_without_panel_row"] += 1
                continue
            rows.append((i, j, to_ord(a.rdq)))
        rows.sort(key=lambda r: r[2])
        members[qm] = rows
    for k in ("pool", "admitted", "excluded_wrong_fiscal_month",
              "excluded_rdq_outside_quarter", "excluded_unexplained",
              "admitted_without_panel_row"):
        st.setdefault(k, 0)
    return members, qends, dict(st)


def run(end: date, with_returns: bool = False, dump_betas=None) -> dict:
    t0 = time.time()
    end_i = end.year * 10000 + end.month * 100 + end.day
    end_ym = end.year * 100 + end.month
    out: dict = {"label": "CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / v3",
                 "end": end.isoformat(), "returns_computed": False}

    ff = load_ff_daily(fetch_ff_daily(ROOT / "data/vendor/ff"), end=end)
    sessions = ff.sessions[ff.sessions >= PANEL_START.year * 10000
                           + PANEL_START.month * 100 + PANEL_START.day]
    ffa = ff.aligned_to(sessions)
    assert_bounded(sessions, "sessions", end_i=end_i)

    spans, sic_now, exch, cat = load_ticker_spans(VENDOR / "tickers.csv")
    keep = sorted(p for p in exch
                  if cat.get(p, "") in COMMON_CATEGORIES
                  and exch.get(p, "") in MAJOR_EXCHANGES)
    sec_ix = {p: i for i, p in enumerate(keep)}
    six = {int(d): i for i, d in enumerate(sessions)}

    hist = load_sic_history(VENDOR / "actions.csv", sic_now, spans=spans)
    ff49 = load_definitions(ROOT / "data/ff/Siccodes49.txt", "ff49")
    abbr = {c: ind.abbr for c, ind in ff49.industries.items()}
    memo: dict = {}

    def code(sic):
        if sic not in memo:
            ind = ff49.classify(sic) if sic is not None else None
            memo[sic] = ind.code if ind else 0
        return memo[sic]

    panel = load_return_panel(VENDOR / "stocks.csv", spans, keep, sessions, exch)
    beta_d = rolling_dimson_beta(panel.rets, ffa.mkt_rf, ffa.rf)
    car = car3(abnormal_returns(panel.rets, beta_d, ffa.mkt_rf))
    del beta_d
    log.info("CAR3 built at t+%.0fs", time.time() - t0)

    qms = quarter_months(FIRST_CLEAN_QUARTER, end_ym)
    industry = np.zeros((len(keep), len(qms)), dtype=np.int32)
    for qi, qm in enumerate(qms):
        day = int(f"{qm}{calendar.monthrange(qm // 100, qm % 100)[1]:02d}")
        for p, i in sec_ix.items():
            industry[i, qi] = code(hist.sic_at(p, day))

    events, ev_stats = load_events_by_security(spans, sec_ix, six, end_i)
    periods = load_sf1_periods(DERIVED / "sf1_arq.csv", spans, end_i=end_i)
    periods = {k: v for k, v in periods.items() if k in sec_ix}

    # ------------------------------------------------------------------ v3
    periods3, collapse_stats = collapse_restatements(periods)
    anns3, match3 = build_announcements(periods3, events)
    anns3, coll3 = dedupe_by_rdq_month(anns3)
    members3, qends3, mstat3 = members_for(anns3, qms, sec_ix, six)
    w3, peers3, _ = wcar_from_members(car, members3, qends3, industry, qms,
                                      sessions, six)

    # ------------------------------------------------- v2 replica, uncollapsed
    anns2, match2 = build_announcements(periods, events)
    anns2, coll2 = dedupe_by_rdq_month(anns2)
    members2, qends2, mstat2 = members_for(anns2, qms, sec_ix, six)
    w2, peers2, _ = wcar_from_members(car, members2, qends2, industry, qms,
                                      sessions, six)
    del car

    months, levels = load_oil_monthly(ROOT / "data/vendor/fred", end_ym=end_ym)
    ch, _ = quarterly_transforms(months, levels)
    mix = {int(m): i for i, m in enumerate(months)}
    oil_ch = np.array([ch[mix[q]] if q in mix else np.nan for q in qms])
    assert_bounded(np.array(qms), "quarter months", end_i=end_i)

    cb3, pr3 = commodity_betas(w3, oil_ch, n_quarters=MIN_QUARTERS,
                               min_quarters=MIN_QUARTERS)
    cb2, pr2 = commodity_betas(w2, oil_ch, n_quarters=MIN_QUARTERS,
                               min_quarters=MIN_QUARTERS)

    out["restatement_collapse"] = collapse_stats
    out["v3_matching"] = dict(match3) | {"rdq_month_collisions": coll3,
                                         "announcements_after_dedup": len(anns3),
                                         **mstat3}
    out["v2_matching_replica"] = dict(match2) | {"rdq_month_collisions": coll2,
                                                 "announcements_after_dedup": len(anns2),
                                                 **mstat2}
    out["comparison_v2_to_v3"] = compare(w2, w3, cb2, cb3, pr2, pr3, peers2, peers3,
                                         qms, members2, members3)
    out["v3_diagnostics"] = diagnostics(cb3, pr3, w3, industry, qms, abbr, oil_ch)
    out["construction_criteria"] = checks(anns3, members3, qends3, qms, cb3, pr3,
                                          sessions, oil_ch, sec_ix, months,
                                          ev_stats, match3, mstat3, hist, end_i)
    out["events"] = ev_stats

    if dump_betas:
        np.savez_compressed(dump_betas, permatickers=np.array(keep, dtype=object),
                            qms=np.array(qms), cbeta=cb3)
        log.info("beta matrix dumped -> %s", dump_betas)

    if with_returns:
        first_form = next(i for i in range(len(qms))
                          if np.isfinite(cb3[:, i]).any())
        mpanel = build_monthly_panel(VENDOR / "tickers.csv", VENDOR / "stocks.csv",
                                     VENDOR / "daily.csv",
                                     start_yyyymm=qms[first_form], end_yyyymm=end_ym)
        assert_bounded(np.array(mpanel.months), "monthly panel", end_i=end_i)
        m_ix = {m: i for i, m in enumerate(mpanel.months)}
        m_sec = {p: i for i, p in enumerate(mpanel.permatickers)}
        xwalk = np.array([m_sec.get(p, -1) for p in keep])
        log.info("monthly panel at t+%.0fs", time.time() - t0)
        out["portfolios"] = {
            "changes": sort_and_hold(pr3, qms, first_form, end_ym, mpanel,
                                     m_ix, xwalk, panel.exchange),
        }
        out["returns_computed"] = True

    out["seconds"] = round(time.time() - t0, 1)
    return out


def checks(anns, members, qends, qms, cb, pred, sessions, oil_ch, sec_ix,
           oil_months, ev_stats, match_stats, mstat, hist, end_i) -> dict:
    """The six frozen criteria. Criterion 3 is now a bidirectional test of the
    published condition, with no assertion about any particular issuer."""
    out: dict = {}
    inv = {i: p for p, i in sec_ix.items()}

    from marketlab.studies.orf import (BETA_WINDOW_DAYS, HORIZON_MONTHS,
                                       MIN_QUARTERS, OIL_LAG_QUARTERS,
                                       WEIGHT_EXPONENT)
    consts = {"beta_window": BETA_WINDOW_DAYS, "weight_exponent": WEIGHT_EXPONENT,
              "horizon_months": HORIZON_MONTHS, "min_quarters": MIN_QUARTERS,
              "oil_lag_quarters": OIL_LAG_QUARTERS}
    out["1_formula_reproduction"] = {
        "verdict": "PASS" if consts == {"beta_window": 252, "weight_exponent": 2,
                                        "horizon_months": 36, "min_quarters": 12,
                                        "oil_lag_quarters": 1} else "FAIL",
        "constants": consts}

    bad_rdq = sum(1 for a in anns if a.rdq > end_i)
    bad_gap = sum(1 for qm, rows in members.items()
                  for _, _, o in rows if o <= qends[qm])
    ok2 = (int(max(sessions)) <= end_i and int(max(oil_months)) <= end_i // 100
           and max(qms) <= end_i // 100 and not bad_rdq and bad_gap == 0)
    out["2_timing_integrity"] = {
        "verdict": "PASS" if ok2 else "FAIL",
        "max_session": int(max(sessions)), "max_oil_month": int(max(oil_months)),
        "max_quarter": max(qms), "announcements_after_end": bad_rdq,
        "announcements_at_or_before_quarter_origin": bad_gap}

    by_ord = {(a.security, to_ord(a.rdq)): a for a in anns}
    violations = unmatched = 0
    for qm, rows in members.items():
        prior = prev_quarter(qm)
        for i, _, o in rows:
            a = by_ord.get((inv[i], o))
            if a is None:
                unmatched += 1
            elif a.fqtr_month != prior:
                violations += 1
    ok3 = (violations == 0 and unmatched == 0
           and mstat["excluded_unexplained"] == 0)
    out["3_fiscal_quarter_matching"] = {
        "verdict": "PASS" if ok3 else "FAIL",
        "admitted_violating_condition": violations,
        "admitted_without_backing_record": unmatched,
        "excluded_wrong_fiscal_month": mstat["excluded_wrong_fiscal_month"],
        "excluded_rdq_outside_quarter": mstat["excluded_rdq_outside_quarter"],
        "excluded_unexplained": mstat["excluded_unexplained"],
        "note": "bidirectional: every admitted record satisfies "
                "floor(FQTR/100)==dates(i-3), and every excluded record is "
                "attributed to a specific reason. No issuer-level fixture."}

    per_period = collections.Counter((a.security, a.fqtr) for a in anns)
    per_event = collections.Counter((a.security, a.rdq) for a in anns)
    per_month = collections.Counter((a.security, a.rdq_month) for a in anns)
    ok4 = (max(per_period.values(), default=0) <= 1
           and max(per_event.values(), default=0) <= 1
           and max(per_month.values(), default=0) <= 1)
    out["4_announcement_record_integrity"] = {
        "verdict": "PASS" if ok4 else "FAIL",
        "max_records_per_security_period": max(per_period.values(), default=0),
        "max_periods_per_event": max(per_event.values(), default=0),
        "max_records_per_security_rdq_month": max(per_month.values(), default=0),
        "records": len(anns)}

    sd, flips, checked = [], 0, 0
    for i in range(len(qms)):
        p = pred[:, i][np.isfinite(pred[:, i])]
        b = cb[:, i][np.isfinite(cb[:, i])]
        if p.size < 50 or not np.isfinite(oil_ch[i]) or oil_ch[i] == 0:
            continue
        sd.append(float(p.std(ddof=1)))
        checked += 1
        want = float((b > 0).mean()) if oil_ch[i] > 0 else 1 - float((b > 0).mean())
        if abs(float((p > 0).mean()) - want) < 1e-6:
            flips += 1
    ok5 = checked > 0 and min(sd) > 0 and flips == checked
    out["5_signal_non_degeneracy"] = {
        "verdict": "PASS" if ok5 else "FAIL", "quarters_checked": checked,
        "sign_flip_matches": flips,
        "pred_sd_min": round(min(sd), 8) if sd else None,
        "pred_sd_max": round(max(sd), 8) if sd else None}

    sic = hist.validate()
    ur = ev_stats.get("unresolved", 0) / max(ev_stats.get("rows", 1), 1)
    oc = ev_stats.get("off_calendar", 0) / max(ev_stats.get("rows", 1), 1)
    br = sic["broken_links"] / max(sic["total_changes"], 1)
    out["6_no_unresolved_mapping_defect"] = {
        "verdict": "PASS" if (ur < 0.05 and oc < 0.01 and br < 0.02) else "FAIL",
        "event_unresolved_rate": round(ur, 4),
        "event_off_calendar_rate": round(oc, 4),
        "sic_chain_break_rate": round(br, 4),
        "sic_tail_mismatches": sic["tail_mismatches"],
        "fiscal_periods_unmatched": match_stats.get("period_unmatched")}

    out["aggregate"] = ("CONSTRUCTION PASS"
                        if all(v["verdict"] == "PASS" for k, v in out.items()
                               if k[0].isdigit()) else "CONSTRUCTION FAIL")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--end", type=lambda s: date(*(int(x) for x in s.split("-"))),
                    default=CALIBRATION_END)
    ap.add_argument("--stage", choices=("construction", "portfolio"),
                    default="construction")
    ap.add_argument("--dump-betas", type=Path, default=None,
                    help="write the v3 commodityBeta matrix for Stage 2 coverage")
    args = ap.parse_args()
    try:
        refuse_if_not_pre2015(args.end)
    except BoundaryViolation as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    result = run(args.end, with_returns=(args.stage == "portfolio"),
                 dump_betas=args.dump_betas)
    name = ("orf_v3_result.json" if args.stage == "portfolio"
            else "orf_v3_construction.json")
    (DERIVED / name).write_text(
        json.dumps(result, indent=2, default=float), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items()
                      if k != "v3_diagnostics"}, indent=2, default=float)[:5000])
    print(f"\nwritten -> {DERIVED / name} ({result['seconds']}s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
