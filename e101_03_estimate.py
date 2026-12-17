#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_03_estimate.py  (subclass-level)
=====================================

Run the guidance-vs-court race on the filing margin at the CPC-subclass level:
treated subclasses (an affected arm) vs the control subclasses (never §101-
litigated), fepois, clustered on the subclass. This supersedes the arm-level
estimator, whose two-group structure produced degenerate standard errors.

--------------------------------------------------------------------------
DESIGN DECISIONS (locked)
--------------------------------------------------------------------------
1. UNIT = CPC subclass (from e101_panel_subclass.csv). Treated = subclasses in
   the arm under test; control = subclasses tagged 'control'. Inference clusters
   on subclass (many control units, 7 software / 4 life / 7 other; business is a
   single subclass G06Q so its inference is the event-study path only).
2. SHORT POST WINDOW. Pre-period 8 quarters (to pin the trend), post-period 4
   quarters (the decision: measure the jump before the wider world moves). The
   ATT is the treated x post coefficient over that 4-quarter post window.
3. PRE-TREND handling is CANONICAL, not hand-fit: the event-study path (ref =
   -1) is estimated and EXPORTED with its vcov so Rambachan-Roth / HonestDiD (in
   R) provides the robust confidence set that allows the pre-trend to continue.
   No linear detrend term is added here; HonestDiD does that job honestly.
4. EVENTS. Guidance = treatment, court = placebo. The 2014-16 guidance stream
   (IEG, 2015, 2016 updates) is POOLED and dated at the 2014 IEG (Dec 2014):
   these land on top of one another and cannot be separated. PEG (Jan 2019) and
   2024 AI are isolated. 2024 AI has only ~2 clean post-quarters after the
   completeness trim, so it is reported but data-limited on filings.
5. ENTITY: large, small, and small-minus-large (triple), per event x arm.

Outputs: e101_desc_filings_quarterly.csv (arm x entity x quarter), e101_estimates.csv
(event x arm x entity ATT matrix), e101_eventstudy_coefs.csv (path for plotting),
and e101_honestdid/ (betahat + sigma per event x arm for the R HonestDiD step).

Usage
-----
    python e101_03_estimate.py --selftest
    python e101_03_estimate.py --run [--pre 8 --post 4 --until 2024-12]
"""
from __future__ import annotations

import argparse
import os
import sys
import warnings
from datetime import datetime

import numpy as np
import pandas as pd

PANEL = "e101_panel_subclass.csv"
ARMS = ["software", "business_method", "life_science", "other_affected"]
ARM_SHORT = {"software": "software", "business_method": "business",
             "life_science": "life", "other_affected": "other"}

OUT_DESC = "e101_desc_filings_quarterly.csv"
OUT_EST = "e101_estimates.csv"
OUT_ES = "e101_eventstudy_coefs.csv"
HD_DIR = "e101_honestdid"

# Guidance = treatment, court = placebo. 2014-16 guidance pooled at Dec 2014.
ANALYSIS_EVENTS = [
    ("2010-06-28", "court",    "Bilski",                "null"),
    ("2012-03-20", "court",    "Mayo",                  "null"),
    ("2013-06-13", "court",    "Myriad",                "null"),
    ("2014-06-19", "court",    "Alice",                 "null"),
    ("2014-12-16", "guidance", "2014-16 Guidance (pooled)", "cost_event"),
    ("2016-05-12", "court",    "Enfish",                "null"),
    ("2016-09-13", "court",    "McRO",                  "null"),
    ("2018-02-08", "court",    "Berkheimer",            "null"),
    ("2019-01-07", "guidance", "2019 PEG",              "cost_event"),
    ("2020-07-31", "court",    "American Axle",         "null"),
    ("2024-07-17", "guidance", "2024 AI (data-limited)", "null"),
]


def log(m): print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def q_index(period: str) -> int:
    if "Q" in period:
        y, q = period.split("Q"); return int(y) * 4 + int(q) - 1
    y, m = int(period[:4]), int(period[5:7]); return y * 4 + (m - 1) // 3


def ev_qindex(date: str) -> int:
    y, m = int(date[:4]), int(date[5:7]); return y * 4 + (m - 1) // 3


def load_panel(data_dir: str, until: str | None) -> pd.DataFrame:
    df = pd.read_csv(os.path.join(data_dir, PANEL),
                     dtype={"subclass": str, "group": str, "entity_size": str, "period": str})
    df["q"] = df["period"].map(q_index)
    if until:
        df = df[df["q"] <= ev_qindex(until)]
    g = (df.groupby(["subclass", "group", "entity_size", "q"], as_index=False)["n_filings"]
           .sum())
    return g


# ==========================================================================
# one event x arm
# ==========================================================================

def make_long(panel, arm, ev_q, pre, post):
    keep = panel[panel["group"].isin([arm, "control"])].copy()
    w = keep[(keep["q"] >= ev_q - pre) & (keep["q"] <= ev_q + post)].copy()
    w["treated"] = (w["group"] == arm).astype(int)
    w["rel"] = w["q"] - ev_q
    w["post"] = (w["rel"] >= 0).astype(int)
    w["treat_post"] = w["treated"] * w["post"]
    w["small"] = (w["entity_size"] == "small").astype(int)
    w["treat_post_small"] = w["treat_post"] * w["small"]
    w = w.rename(columns={"n_filings": "n"})
    return w


def _att(model, term):
    t = model.tidy()
    if term not in t.index:
        return (None,) * 5
    b, se = t.loc[term, "Estimate"], t.loc[term, "Std. Error"]
    return (100 * (np.exp(b) - 1), 100 * (np.exp(b - 1.96 * se) - 1),
            100 * (np.exp(b + 1.96 * se) - 1), b, se)


def _row(ev, arm, entity, att, lo, hi, coef, se, n_treated):
    return {"event": ev["label"], "date": ev["date"], "kind": ev["kind"],
            "predicted": ev["predicted"], "arm": ARM_SHORT[arm], "entity": entity,
            "att_pct": att, "lo_pct": lo, "hi_pct": hi, "coef": coef, "se": se,
            "n_treated_subclasses": n_treated}


def run_cell(long, ev, arm, data_dir):
    import pyfixest as pf
    rows, es_rows = [], []
    n_tr = long.loc[long.treated == 1, "subclass"].nunique()
    if n_tr == 0 or long["treat_post"].sum() == 0:
        return rows, es_rows
    clv = {"CRV1": "subclass"}

    def fit(fml, data, vcov=clv):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                return pf.fepois(fml, data=data, vcov=vcov)
            except Exception as e:  # noqa: BLE001
                log(f"    fit failed [{ARM_SHORT[arm]}/{ev['label']}]: {type(e).__name__}")
                return None

    # per-entity ATT (short post window), clustered on subclass
    for ent in ("large", "small"):
        sub = long[long["entity_size"] == ent]
        if sub.treated.nunique() == 2 and sub["treat_post"].sum() > 0:
            m = fit("n ~ treat_post | subclass + q", sub)
            if m is not None:
                rows.append(_row(ev, arm, ent, *_att(m, "treat_post"), n_tr))

    # triple differential (small minus large)
    m = fit("n ~ treat_post + treat_post_small | subclass^entity_size + q^entity_size", long)
    if m is not None:
        rows.append(_row(ev, arm, "small_minus_large", *_att(m, "treat_post_small"), n_tr))

    # event study (pooled entity), ref = -1, exported for HonestDiD
    es = fit("n ~ i(rel, treated, ref=-1) | subclass^entity_size + q^entity_size", long)
    if es is not None:
        t = es.tidy()
        terms, rels = [], []
        for term in t.index:
            r = _parse_rel(term)
            if r is not None and "treated" in term:
                terms.append(term); rels.append(r)
        order = np.argsort(rels)
        terms = [terms[i] for i in order]; rels = [rels[i] for i in order]
        for term, r in zip(terms, rels):
            b, se = t.loc[term, "Estimate"], t.loc[term, "Std. Error"]
            es_rows.append({"event": ev["label"], "kind": ev["kind"],
                            "arm": ARM_SHORT[arm], "rel": r,
                            "att_pct": 100 * (np.exp(b) - 1),
                            "lo_pct": 100 * (np.exp(b - 1.96 * se) - 1),
                            "hi_pct": 100 * (np.exp(b + 1.96 * se) - 1),
                            "coef": b, "se": se})
        _export_honestdid(es, terms, rels, ev, arm, data_dir)
    return rows, es_rows


def _parse_rel(term):
    import re
    m = re.search(r"rel::?(-?\d+)", term) or re.search(r"\[T\.(-?\d+)", term)
    return int(m.group(1)) if m else None


def _export_honestdid(model, terms, rels, ev, arm, data_dir):
    """Write betahat (ordered by rel) and its vcov submatrix for HonestDiD (R)."""
    try:
        names = list(model._coefnames)
        V = np.asarray(model._vcov)
        idx = [names.index(t) for t in terms]
        coefs = model.coef()
        beta = np.array([coefs[t] for t in terms])
        sigma = V[np.ix_(idx, idx)]
    except Exception:  # noqa: BLE001
        return
    d = os.path.join(data_dir, HD_DIR)
    os.makedirs(d, exist_ok=True)
    tag = f"{ev['date']}_{ARM_SHORT[arm]}"
    pd.DataFrame({"rel": rels, "beta": beta}).to_csv(
        os.path.join(d, f"betahat_{tag}.csv"), index=False)
    pd.DataFrame(sigma).to_csv(os.path.join(d, f"sigma_{tag}.csv"), index=False)


# ==========================================================================
# driver
# ==========================================================================

def run(data_dir, pre, post, until):
    panel = load_panel(data_dir, until)
    log(f"panel: {panel['subclass'].nunique()} subclasses "
        f"({panel.loc[panel.group=='control','subclass'].nunique()} control), "
        f"pre={pre} post={post} until={until}")

    # descriptive: arm x entity x quarter (from the subclass panel)
    desc = (panel.groupby(["q", "entity_size", "group"], as_index=False)["n_filings"].sum()
                 .rename(columns={"group": "arm"}))
    desc["period"] = desc["q"].map(lambda i: f"{i // 4}Q{i % 4 + 1}")
    desc.sort_values(["period", "entity_size", "arm"]).to_csv(
        os.path.join(data_dir, OUT_DESC), index=False)

    all_rows, all_es = [], []
    for date, kind, label, pred in ANALYSIS_EVENTS:
        ev = {"date": date, "kind": kind, "label": label, "predicted": pred}
        ev_q = ev_qindex(date)
        for arm in ARMS:
            long = make_long(panel, arm, ev_q, pre, post)
            r, es = run_cell(long, ev, arm, data_dir)
            all_rows += r; all_es += es
        log(f"  {date} {kind:8} {label}")

    est = pd.DataFrame(all_rows)
    est.to_csv(os.path.join(data_dir, OUT_EST), index=False)
    pd.DataFrame(all_es).to_csv(os.path.join(data_dir, OUT_ES), index=False)
    log(f"wrote {OUT_EST} ({len(est)}), {OUT_ES}, and {HD_DIR}/ for HonestDiD")

    if not est.empty:
        key = est[est.entity.isin(["large", "small"])]
        log("headline ATTs (arm vs control subclasses, short post window):")
        for lbl in ["Alice", "2014-16 Guidance (pooled)", "2019 PEG", "2024 AI (data-limited)"]:
            for _, r in key[(key.event == lbl) & (key.arm.isin(["software", "life"]))].iterrows():
                log(f"    {lbl[:24]:24} {r['arm']:8} {r['entity']:6} "
                    f"{r['att_pct']:+6.1f}% [{r['lo_pct']:+.1f},{r['hi_pct']:+.1f}]  "
                    f"(k={int(r['n_treated_subclasses'])})")


# ==========================================================================
# selftest: subclass panel with trend + planted break
# ==========================================================================

def selftest(data_dir):
    import pyfixest  # noqa: F401
    rng = np.random.default_rng(11)
    rows = []
    sw_subs = [f"S{i:02d}" for i in range(8)]      # 8 treated software subclasses
    ctrl_subs = [f"C{i:02d}" for i in range(40)]   # 40 control subclasses
    for yi in range(2016, 2022):
        for mi in range(1, 13):
            per = f"{yi}-{mi:02d}"
            after = (yi * 12 + mi - 1) >= (2019 * 12 + 0)
            for ent in ("large", "small"):
                shock = 0.80 if after else 1.0     # clean -20% on BOTH entities, no trend
                for sc in sw_subs:
                    rows.append({"subclass": sc, "group": "software", "entity_size": ent,
                                 "period": per, "n_filings": int(rng.uniform(200, 800) * shock)})
                for sc in ctrl_subs:
                    rows.append({"subclass": sc, "group": "control", "entity_size": ent,
                                 "period": per, "n_filings": int(rng.uniform(200, 800))})
    pd.DataFrame(rows).to_csv(os.path.join(data_dir, PANEL), index=False)

    global ANALYSIS_EVENTS
    saved = ANALYSIS_EVENTS
    ANALYSIS_EVENTS = [("2019-01-07", "guidance", "2019 PEG", "cost_event"),
                       ("2017-05-12", "court", "Placebo", "null")]
    run(data_dir, pre=8, post=4, until=None)
    ANALYSIS_EVENTS = saved

    est = pd.read_csv(os.path.join(data_dir, OUT_EST))
    es = pd.read_csv(os.path.join(data_dir, OUT_ES))
    ok = True
    def ck(c, m):
        nonlocal ok; ok = ok and c; print(("  PASS " if c else "  FAIL ") + m)

    peg = est[(est.event == "2019 PEG") & (est.arm == "software") & (est.entity == "small")]
    ck(len(peg) and peg.se.iloc[0] > 1e-4,
       f"SEs non-degenerate (se={peg.se.iloc[0]:.4f})" if len(peg) else "PEG present")
    ck(len(peg) and -30 < peg.att_pct.iloc[0] < -10,
       f"DiD recovers ~-20% (got {peg.att_pct.iloc[0]:.1f}%)" if len(peg) else "PEG att present")
    espeg = es[(es.event == "2019 PEG") & (es.arm == "software")]
    pre_mean = espeg[espeg.rel < 0]["att_pct"].mean()
    post_mean = espeg[espeg.rel >= 0]["att_pct"].mean()
    ck(-6 < pre_mean < 6 and -30 < post_mean < -10,
       f"event study: flat pre ({pre_mean:.1f}%), step to post ({post_mean:.1f}%)")
    ck(os.path.exists(os.path.join(data_dir, HD_DIR, "betahat_2019-01-07_software.csv"))
       and os.path.exists(os.path.join(data_dir, HD_DIR, "sigma_2019-01-07_software.csv")),
       "HonestDiD betahat + sigma exported")
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=os.getcwd())
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--pre", type=int, default=8)
    ap.add_argument("--post", type=int, default=4)
    ap.add_argument("--until", default="2024-12")
    a = ap.parse_args(argv)
    if a.selftest:
        import tempfile
        return selftest(tempfile.mkdtemp())
    if a.run:
        run(a.data_dir, a.pre, a.post, a.until); return 0
    ap.print_help(); return 0


if __name__ == "__main__":
    sys.exit(main())