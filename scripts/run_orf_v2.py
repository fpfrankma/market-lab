"""CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / v2 -- construction stage.

v2 is a correctness rerun of v1, not a new hypothesis. It fixes the two
implementation defects the v1 postmortem found:

  1. announcements are matched to a fiscal period and deduplicated by the
     published month-level rule, instead of by the input file's sort order;
  2. the published peer-set condition `floor(FQTR/100) == dates(i-3)` is applied,
     so firms reporting a different fiscal quarter no longer enter the peer set.

The beta estimator is byte-for-byte the v1 one: `marketlab.studies.orf_core` is
imported unchanged.

    python scripts/run_orf_v2.py --end 2014-12-31                     # construction
    python scripts/run_orf_v2.py --end 2014-12-31 --stage portfolio   # full run

The portfolio stage was approved on 2026-09-10 after the v2 pre-registration was
accepted. It imports v1's `sort_and_hold` unchanged, so the portfolio arithmetic
is identical and only the signal differs.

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
    rolling_dimson_beta, weighted_car3,
)
from marketlab.studies.orf_events import (                        # noqa: E402
    build_announcements, dedupe_by_rdq_month, load_sf1_periods, quarter_members,
    to_ord,
)
from marketlab.studies.pit_industry import load_sic_history       # noqa: E402
# v1's portfolio stage, imported rather than reimplemented: the sort, the
# breakpoints, the value weighting and the holding period must be identical so
# that only the signal differs between v1 and v2.
from run_orf_calibration import sort_and_hold                    # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("orf-v2")

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "data/vendor/sharadar"
DERIVED = ROOT / "data/derived"

PANEL_START = date(2003, 6, 1)
FIRST_CLEAN_QUARTER = 200412
COMMON_CATEGORIES = {
    "Domestic Common Stock", "Domestic Common Stock Primary Class",
    "Domestic Common Stock Secondary Class", "Canadian Common Stock",
    "Canadian Common Stock Primary Class", "Canadian Common Stock Secondary Class",
}
MAJOR_EXCHANGES = {"NYSE", "NASDAQ", "NYSEMKT"}

#: Issuers confirmed off-calendar from EDGAR during the v1 postmortem. None of
#: them has a fiscal quarter ending in Mar/Jun/Sep/Dec, so after the published
#: filter each must contribute ZERO admitted announcements.
NEVER_ADMISSIBLE = {
    "TGT": "Feb FYE, quarters end Apr/Jul/Oct/Jan",
    "COST": "Aug FYE, quarters end Nov/Feb/May/Aug",
    "ADBE": "Nov FYE, quarters end Feb/May/Aug/Nov",
    "AGX": "Jan FYE, quarters end Apr/Jul/Oct/Jan",
    "MTN": "Jul FYE, quarters end Oct/Jan/Apr/Jul",
}


def month_end_ord(ym: int) -> int:
    y, m = ym // 100, ym % 100
    return date(y, m, calendar.monthrange(y, m)[1]).toordinal()


def prev_quarter(ym: int) -> int:
    y, m = ym // 100, ym % 100
    m -= 3
    return (y - 1) * 100 + m + 12 if m <= 0 else y * 100 + m


def add_months(ym: int, k: int) -> int:
    t = (ym // 100) * 12 + (ym % 100) - 1 + k
    return (t // 12) * 100 + (t % 12) + 1


def quarter_months(first: int, last: int) -> list[int]:
    out, ym = [], first
    while ym <= last:
        out.append(ym)
        ym = add_months(ym, 3)
    return [q for q in out if q % 100 in (3, 6, 9, 12)]


def load_events_by_security(spans, sec_ix, six, end_i):
    """permaticker -> sorted Item 2.02 dates, plus the raw v1-style tallies."""
    ev: dict[str, list[int]] = collections.defaultdict(list)
    st = collections.Counter()
    with (DERIVED / "events_item202_pre2015.csv").open(encoding="utf-8") as fh:
        for line in fh:
            t, _, d = line.strip().partition(",")
            if not d:
                continue
            v = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if v > end_i:
                continue
            st["rows"] += 1
            if v not in six:
                st["off_calendar"] += 1
                continue
            p = spans.resolve(t, v)
            if p is None or p not in sec_ix:
                st["unresolved"] += 1
                continue
            ev[p].append(v)
    for v in ev.values():
        v.sort()
    return ev, dict(st)


def wcar_from_members(car, members_by_quarter, qends, industry, qms, sessions, six):
    """Run the frozen `weighted_car3` once per quarter over a member list."""
    n_sec = car.shape[0]
    w = np.full((n_sec, len(qms)), np.nan, dtype=np.float32)
    peers = np.zeros((n_sec, len(qms)), dtype=np.int32)
    stats = collections.Counter()
    for qi, qm in enumerate(qms):
        rows = members_by_quarter.get(qm, [])
        if not rows:
            continue
        blk, st = weighted_car3(car, {qm: rows}, industry[:, qi], [qm],
                                sessions, {qm: qends[qm]})
        w[:, qi] = blk[:, 0]
        for k, v in st.items():
            stats[k] += v
        counts = collections.Counter(industry[s, qi] for s, _, _ in rows)
        for s, _, _ in rows:
            peers[s, qi] = counts[industry[s, qi]]
    return w, peers, dict(stats)


def run(end: date, with_returns: bool) -> dict:
    t0 = time.time()
    end_i = end.year * 10000 + end.month * 100 + end.day
    end_ym = end.year * 100 + end.month
    out: dict = {"label": "CALIBRATION / MOORE_VELIKOV_ORF / PRE2015 / v2",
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

    # ---------------------------------------------------------------- v2
    periods = load_sf1_periods(DERIVED / "sf1_arq.csv", spans, end_i=end_i)
    periods = {k: v for k, v in periods.items() if k in sec_ix}
    anns, match_stats = build_announcements(periods, events)
    anns, collisions = dedupe_by_rdq_month(anns)

    by_sec_quarter: dict[int, list] = collections.defaultdict(list)
    for a in anns:
        by_sec_quarter[a.rdq // 100].append(a)

    v2_members: dict[int, list] = {}
    v2_qends: dict[int, int] = {}
    fqtr_excluded = 0
    for qm in qms:
        pool = (by_sec_quarter.get(add_months(qm, -2), [])
                + by_sec_quarter.get(add_months(qm, -1), [])
                + by_sec_quarter.get(qm, []))
        members, mode = quarter_members(pool, qm, prev_quarter(qm))
        fqtr_excluded += len(pool) - len(members)
        if not members:
            continue
        v2_qends[qm] = to_ord(mode)
        rows = []
        for a in members:
            i = sec_ix.get(a.security)
            j = six.get(a.rdq)
            if i is None or j is None:
                continue
            rows.append((i, j, to_ord(a.rdq)))
        rows.sort(key=lambda r: r[2])
        v2_members[qm] = rows

    wcar2, peers2, wstats2 = wcar_from_members(
        car, v2_members, v2_qends, industry, qms, sessions, six)

    # ---------------------------------------------------------------- v1 replica
    v1_members: dict[int, list] = {}
    v1_qends = {qm: month_end_ord(prev_quarter(qm)) for qm in qms}
    seen: set = set()
    raw_desc = []
    with (DERIVED / "events_item202_pre2015.csv").open(encoding="utf-8") as fh:
        for line in fh:
            t, _, d = line.strip().partition(",")
            if not d:
                continue
            v = int(d[0:4]) * 10000 + int(d[5:7]) * 100 + int(d[8:10])
            if v > end_i:
                continue
            raw_desc.append((t, v))
    for t, v in raw_desc:                       # file order: descending
        j = six.get(v)
        if j is None:
            continue
        ym = v // 100
        qm = (ym // 100) * 100 + ((ym % 100 - 1) // 3) * 3 + 3
        if qm not in v1_qends:
            continue
        p = spans.resolve(t, v)
        i = sec_ix.get(p) if p else None
        if i is None or (i, qm) in seen:
            continue
        seen.add((i, qm))
        v1_members.setdefault(qm, []).append((i, j, to_ord(v)))
    for rows in v1_members.values():
        rows.sort(key=lambda r: r[2])
    wcar1, peers1, wstats1 = wcar_from_members(
        car, v1_members, v1_qends, industry, qms, sessions, six)
    del car

    months, levels = load_oil_monthly(ROOT / "data/vendor/fred", end_ym=end_ym)
    ch, _ = quarterly_transforms(months, levels)
    mix = {int(m): i for i, m in enumerate(months)}
    oil_ch = np.array([ch[mix[q]] if q in mix else np.nan for q in qms])
    assert_bounded(np.array(qms), "quarter months", end_i=end_i)

    cb2, pr2 = commodity_betas(wcar2, oil_ch, n_quarters=MIN_QUARTERS,
                               min_quarters=MIN_QUARTERS)
    cb1, pr1 = commodity_betas(wcar1, oil_ch, n_quarters=MIN_QUARTERS,
                               min_quarters=MIN_QUARTERS)

    out["events"] = ev_stats
    out["v2_matching"] = match_stats | {"rdq_month_collisions": collisions,
                                        "announcements_after_dedup": len(anns),
                                        "excluded_by_fqtr_filter": fqtr_excluded}
    out["comparison"] = compare(wcar1, wcar2, cb1, cb2, pr1, pr2, peers1, peers2,
                                qms, v1_members, v2_members)
    out["v2_diagnostics"] = diagnostics(cb2, pr2, wcar2, industry, qms, abbr, oil_ch)
    out["construction_criteria"] = construction_checks(
        anns, v2_members, v2_qends, qms, cb2, pr2, wcar2, sessions, oil_ch,
        sec_ix, spans, months, ev_stats, match_stats, hist, end_i)

    if with_returns:
        first_form = next(i for i in range(len(qms))
                          if np.isfinite(cb2[:, i]).any())
        mpanel = build_monthly_panel(VENDOR / "tickers.csv", VENDOR / "stocks.csv",
                                     VENDOR / "daily.csv",
                                     start_yyyymm=qms[first_form], end_yyyymm=end_ym)
        assert_bounded(np.array(mpanel.months), "monthly panel", end_i=end_i)
        m_ix = {m: i for i, m in enumerate(mpanel.months)}
        m_sec = {p: i for i, p in enumerate(mpanel.permatickers)}
        xwalk = np.array([m_sec.get(p, -1) for p in keep])
        log.info("monthly panel at t+%.0fs", time.time() - t0)
        out["portfolios"] = {
            "changes": sort_and_hold(pr2, qms, first_form, end_ym, mpanel,
                                     m_ix, xwalk, panel.exchange),
        }
        out["returns_computed"] = True

    out["seconds"] = round(time.time() - t0, 1)
    return out


def construction_checks(anns, members, qends, qms, cb, pred, wcar, sessions,
                        oil_ch, sec_ix, spans, oil_months, ev_stats, match_stats,
                        hist, end_i) -> dict:
    """The six frozen v2 criteria, evaluated individually.

    Each returns PASS/FAIL plus the evidence it was judged on. Portfolio
    performance is not an input to any of them.
    """
    out: dict = {}
    inv_sec = {i: p for p, i in sec_ix.items()}

    # ---- 1. formula reproduction --------------------------------------------
    from marketlab.studies.orf import (BETA_WINDOW_DAYS, HORIZON_MONTHS,
                                       MIN_QUARTERS, OIL_LAG_QUARTERS,
                                       WEIGHT_EXPONENT)
    consts = {"beta_window": BETA_WINDOW_DAYS, "weight_exponent": WEIGHT_EXPONENT,
              "horizon_months": HORIZON_MONTHS, "min_quarters": MIN_QUARTERS,
              "oil_lag_quarters": OIL_LAG_QUARTERS}
    ok1 = (consts == {"beta_window": 252, "weight_exponent": 2,
                      "horizon_months": 36, "min_quarters": 12,
                      "oil_lag_quarters": 1})
    out["1_formula_reproduction"] = {
        "verdict": "PASS" if ok1 else "FAIL", "constants": consts,
        "note": "estimator imported unmodified from orf_core; hand-checked "
                "1/d^2, the compounded CAR3 and the raw-vs-excess convention "
                "are pinned by tests/test_orf_semantics.py and "
                "tests/test_orf_construction.py"}

    # ---- 2. timing integrity -------------------------------------------------
    max_sess = int(max(sessions))
    max_oil = int(max(oil_months))
    max_q = max(qms)
    bad_rdq = [a for a in anns if a.rdq > end_i]
    # every admitted announcement must sit strictly after its quarter's origin
    bad_gap = 0
    for qm, rows in members.items():
        for _, _, o in rows:
            if o <= qends[qm]:
                bad_gap += 1
    ok2 = (max_sess <= end_i and max_oil <= end_i // 100 and max_q <= end_i // 100
           and not bad_rdq and bad_gap == 0)
    out["2_timing_integrity"] = {
        "verdict": "PASS" if ok2 else "FAIL",
        "max_session": max_sess, "max_oil_month": max_oil,
        "max_quarter": max_q, "announcements_after_end": len(bad_rdq),
        "announcements_at_or_before_quarter_origin": bad_gap}

    # ---- 3. fiscal-quarter matching -----------------------------------------
    by_ord = {(a.security, to_ord(a.rdq)): a for a in anns}
    violations = unmatched = 0
    for qm, rows in members.items():
        prior = prev_quarter(qm)
        for i, _, o in rows:
            a = by_ord.get((inv_sec[i], o))
            if a is None:
                unmatched += 1
            elif a.fqtr_month != prior:
                violations += 1

    # Each named issuer maps to one or more permatickers; count admitted rows.
    named_secs: dict[str, set] = {}
    for tkr in NEVER_ADMISSIBLE:
        secs = set()
        for qm in qms:
            r = spans.resolve(tkr, qm * 100 + 28)
            if r is not None and r in sec_ix:
                secs.add(sec_ix[r])
        named_secs[tkr] = secs
    admitted_named = {t: 0 for t in NEVER_ADMISSIBLE}
    for rows in members.values():
        for i, _, _ in rows:
            for t, secs in named_secs.items():
                if i in secs:
                    admitted_named[t] += 1
    ok3 = violations == 0 and unmatched == 0 and not any(admitted_named.values())
    out["3_fiscal_quarter_matching"] = {
        "verdict": "PASS" if ok3 else "FAIL",
        "members_violating_floor_fqtr_rule": violations,
        "members_with_no_backing_record": unmatched,
        "named_off_calendar_issuers_admitted": admitted_named,
        "excluded_by_filter": match_stats.get("excluded_by_fqtr_filter")}

    # ---- 4. announcement-record integrity ------------------------------------
    per_period = collections.Counter((a.security, a.fqtr) for a in anns)
    per_event = collections.Counter((a.security, a.rdq) for a in anns)
    per_month = collections.Counter((a.security, a.rdq_month) for a in anns)
    ok4 = (max(per_period.values(), default=0) <= 1
           and max(per_event.values(), default=0) <= 1
           and max(per_month.values(), default=0) <= 1)
    out["4_announcement_record_integrity"] = {
        "verdict": "PASS" if ok4 else "FAIL",
        "max_announcements_per_security_period": max(per_period.values(), default=0),
        "max_periods_per_event": max(per_event.values(), default=0),
        "max_records_per_security_rdq_month": max(per_month.values(), default=0),
        "records": len(anns)}

    # ---- 5. signal non-degeneracy -------------------------------------------
    sd, flips, checked = [], 0, 0
    for i in range(len(qms)):
        p = pred[:, i][np.isfinite(pred[:, i])]
        b = cb[:, i][np.isfinite(cb[:, i])]
        if p.size < 50 or not np.isfinite(oil_ch[i]) or oil_ch[i] == 0:
            continue
        sd.append(float(p.std(ddof=1)))
        checked += 1
        pos_b = float((b > 0).mean())
        pos_p = float((p > 0).mean())
        want = pos_b if oil_ch[i] > 0 else 1 - pos_b
        if abs(pos_p - want) < 1e-6:
            flips += 1
    ok5 = checked > 0 and min(sd) > 0 and flips == checked
    out["5_signal_non_degeneracy"] = {
        "verdict": "PASS" if ok5 else "FAIL",
        "quarters_checked": checked, "sign_flip_matches": flips,
        "pred_sd_min": round(min(sd), 8) if sd else None,
        "pred_sd_max": round(max(sd), 8) if sd else None}

    # ---- 6. no unresolved mapping defect -------------------------------------
    sic = hist.validate()
    unresolved_rate = ev_stats.get("unresolved", 0) / max(ev_stats.get("rows", 1), 1)
    offcal_rate = ev_stats.get("off_calendar", 0) / max(ev_stats.get("rows", 1), 1)
    break_rate = sic["broken_links"] / max(sic["total_changes"], 1)
    ok6 = unresolved_rate < 0.05 and offcal_rate < 0.01 and break_rate < 0.02
    out["6_no_unresolved_mapping_defect"] = {
        "verdict": "PASS" if ok6 else "FAIL",
        "event_unresolved_rate": round(unresolved_rate, 4),
        "event_off_calendar_rate": round(offcal_rate, 4),
        "sic_chain_break_rate": round(break_rate, 4),
        "sic_tail_mismatches": sic["tail_mismatches"],
        "fiscal_periods_unmatched": match_stats.get("period_unmatched")}

    out["aggregate"] = ("CONSTRUCTION PASS"
                        if all(v["verdict"] == "PASS" for k, v in out.items()
                               if k[0].isdigit())
                        else "CONSTRUCTION FAIL")
    return out


def compare(w1, w2, b1, b2, p1, p2, pe1, pe2, qms, m1, m2) -> dict:
    def corr(a, b):
        m = np.isfinite(a) & np.isfinite(b)
        return round(float(np.corrcoef(a[m], b[m])[0, 1]), 5) if m.sum() > 10 else None

    both_b = np.isfinite(b1) & np.isfinite(b2)
    both_w = np.isfinite(w1) & np.isfinite(w2)
    return {
        "wcar3_finite_v1": int(np.isfinite(w1).sum()),
        "wcar3_finite_v2": int(np.isfinite(w2).sum()),
        "wcar3_cells_in_both": int(both_w.sum()),
        "wcar3_correlation": corr(w1, w2),
        "beta_finite_v1": int(np.isfinite(b1).sum()),
        "beta_finite_v2": int(np.isfinite(b2).sum()),
        "beta_cells_in_both": int(both_b.sum()),
        "beta_correlation": corr(b1, b2),
        "beta_rank_correlation": (
            round(float(np.corrcoef(np.argsort(np.argsort(b1[both_b])),
                                    np.argsort(np.argsort(b2[both_b])))[0, 1]), 5)
            if both_b.sum() > 10 else None),
        "beta_sign_change_rate": round(float(
            (np.sign(b1[both_b]) != np.sign(b2[both_b])).mean()), 4),
        "beta_median_abs_diff_over_median_abs_v1": round(float(
            np.median(np.abs(b1[both_b] - b2[both_b])) /
            np.median(np.abs(b1[both_b]))), 4),
        "predictedCAR_correlation": corr(p1, p2),
        "announcements_v1": sum(len(v) for v in m1.values()),
        "announcements_v2": sum(len(v) for v in m2.values()),
        "firms_per_formation_v1": per_quarter_counts(b1),
        "firms_per_formation_v2": per_quarter_counts(b2),
        "peer_events_median_v1": int(np.median(pe1[pe1 > 0])) if (pe1 > 0).any() else 0,
        "peer_events_median_v2": int(np.median(pe2[pe2 > 0])) if (pe2 > 0).any() else 0,
        "usable_signal_coverage": [
            {"quarter": qms[i],
             "wcar3_v1": int(np.isfinite(w1[:, i]).sum()),
             "wcar3_v2": int(np.isfinite(w2[:, i]).sum()),
             "beta_v1": int(np.isfinite(b1[:, i]).sum()),
             "beta_v2": int(np.isfinite(b2[:, i]).sum())}
            for i in range(len(qms))],
    }


def per_quarter_counts(b) -> dict:
    n = [int(np.isfinite(b[:, i]).sum()) for i in range(b.shape[1])]
    n = [x for x in n if x > 0]
    return {"min": min(n), "median": int(np.median(n)), "max": max(n),
            "quarters": len(n)} if n else {}


def diagnostics(cb, pred, wcar, industry, qms, abbr, oil_ch) -> dict:
    first = next((i for i in range(len(qms)) if np.isfinite(cb[:, i]).any()), None)
    if first is None:
        return {}
    rows = []
    for i in range(first, len(qms)):
        b = cb[:, i][np.isfinite(cb[:, i])]
        if b.size == 0:
            continue
        p = pred[:, i][np.isfinite(pred[:, i])]
        rows.append({"quarter": qms[i], "oil_change": round(float(oil_ch[i]), 2),
                     "n_beta": int(b.size),
                     "beta_mean": round(float(b.mean()), 6),
                     "beta_p50": round(float(np.median(b)), 6),
                     "beta_pos_pct": round(100 * float((b > 0).mean()), 1),
                     "pred_sd": round(float(p.std(ddof=1)), 6) if p.size > 2 else None})
    ind_last = industry[:, -1]
    per_ind = {}
    for c, name in abbr.items():
        v = np.abs(cb[ind_last == c, first:])
        v = v[np.isfinite(v)]
        if v.size >= 50:
            per_ind[name] = {"n": int(v.size),
                             "median_abs_beta": round(float(np.median(v)), 7),
                             "signed_mean_x100": round(
                                 100 * float(np.mean(cb[ind_last == c, first:][
                                     np.isfinite(cb[ind_last == c, first:])])), 5)}
    return {"first_formation": qms[first], "last_formation": qms[-1],
            "formations": len(rows), "per_quarter": rows,
            "industry_summary": dict(sorted(per_ind.items(),
                                            key=lambda kv: -kv[1]["median_abs_beta"]))}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--end", type=lambda s: date(*(int(x) for x in s.split("-"))),
                    default=CALIBRATION_END)
    ap.add_argument("--stage", choices=("construction", "portfolio"),
                    default="construction")
    args = ap.parse_args()
    try:
        refuse_if_not_pre2015(args.end)
    except BoundaryViolation as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    result = run(args.end, with_returns=(args.stage == "portfolio"))
    name = ("orf_v2_result.json" if args.stage == "portfolio"
            else "orf_v2_construction.json")
    (DERIVED / name).write_text(
        json.dumps(result, indent=2, default=float), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ("v2_diagnostics",)}, indent=2, default=float)[:4000])
    print(f"\nwritten -> {DERIVED / name} ({result['seconds']}s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
