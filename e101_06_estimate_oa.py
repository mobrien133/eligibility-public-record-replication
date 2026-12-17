#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_06_estimate_oa.py
======================

The examiner-margin race. Subclass-level Poisson DiD of the FIRST-ACTION
rejection RATE from e101_panel_oa_subclass.csv: outcome n_<ground> with an
exposure offset of log(n_first), so the treated x post coefficient is the change
in the rejection rate. §101 is the primary outcome (with event study + HonestDiD
export); §102 / §103 / §112 are placebo grounds - Alice and the guidance should
move eligibility (§101) and NOT novelty/obviousness/clarity.

The core asymmetry this tests:
  guidance moves the §101 rate (2014 IEG up, 2019 PEG down), courts do not,
  §102/103/112 stay flat, and (from e101_03/04) filing never moved at all.

Design mirrors e101_03: treated arm subclasses vs control subclasses, clustered
on subclass, pre=8 / post=4 quarters, events dated by OA quarter, 2014-16
guidance pooled at Dec 2014, courts as placebos.

SPECIFICATION NOTE (2026-10-27, revision protocol Pass 2). Exposure enters as a
true offset, log(n_first) with its coefficient fixed at 1, which is what the
manuscript states. Every run before this date estimated that coefficient freely
(0.93 to 1.12 across event-study cells), because pyfixest 0.50.1 has no offset
argument and _fit fell back to a covariate without saying so. The script now
refuses to run if the installed pyfixest cannot take the offset; set
E101_EXPOSURE=covariate to reproduce the earlier record for comparison.

Usage
-----
    python e101_06_estimate_oa.py --selftest
    python e101_06_estimate_oa.py --run [--pre 8 --post 4 --until 2024-12]
"""
from __future__ import annotations

import argparse
import os
import sys
import warnings
from datetime import datetime

import numpy as np
import pandas as pd

PANEL = "e101_panel_oa_subclass.csv"
GROUNDS = ["n_101", "n_102", "n_103", "n_112"]
PRIMARY = "n_101"
ARMS = ["software", "business_method", "life_science", "other_affected"]
ARM_SHORT = {"software": "software", "business_method": "business",
             "life_science": "life", "other_affected": "other"}
OUT_EST = "e101_oa_estimates.csv"
OUT_ES = "e101_oa_eventstudy.csv"
HD_DIR = "e101_honestdid_oa"

ANALYSIS_EVENTS = [
    ("2010-06-28", "court",    "Bilski",                       "null"),
    ("2012-03-20", "court",    "Mayo",                         "null"),
    ("2013-06-13", "court",    "Myriad",                       "null"),
    # June 2014: the Alice decision (Jun 19) and the preliminary examination
    # instructions (Jun 25) are ~6 days apart and inseparable. Dated at the
    # instructions, with an 8-quarter pre-window ending before June 2014 so the
    # baseline is clean (the December-dated version put post-Alice quarters into
    # the "pre" and is kept as a robustness row). Attributed to the guidance on
    # the mechanism that examiners follow USPTO directives; court and guidance
    # cannot be separated at this date (the clean separation is the 2019 PEG).
    ("2014-06-25", "guidance", "2014 tightening (Jun instr.)", "tighten"),
    ("2014-12-16", "guidance", "2014 IEG (Dec, robustness)",   "tighten"),
    ("2016-05-12", "court",    "Enfish",                       "null"),
    ("2018-02-08", "court",    "Berkheimer",                   "null"),
    ("2019-01-07", "guidance", "2019 PEG",                     "cost_event"),
    ("2020-07-31", "court",    "American Axle",                "null"),
    ("2024-07-17", "guidance", "2024 AI",                      "null"),
]


def log(m): print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def q_index(period):
    if "Q" in str(period):
        y, q = str(period).split("Q"); return int(y) * 4 + int(q) - 1
    y, m = int(str(period)[:4]), int(str(period)[5:7]); return y * 4 + (m - 1) // 3


def ev_qindex(date):
    y, m = int(date[:4]), int(date[5:7]); return y * 4 + (m - 1) // 3


def load_panel(data_dir, until):
    df = pd.read_csv(os.path.join(data_dir, PANEL),
                     dtype={"subclass": str, "group": str, "entity_size": str, "oa_period": str})
    df["q"] = df["oa_period"].map(q_index)
    if until:
        df = df[df["q"] <= ev_qindex(until)]
    agg = {"n_first": "sum", **{g: "sum" for g in GROUNDS}}
    return df.groupby(["subclass", "group", "entity_size", "q"], as_index=False).agg(agg)


def make_long(panel, arm, ev_q, pre, post):
    keep = panel[panel["group"].isin([arm, "control"])].copy()
    w = keep[(keep["q"] >= ev_q - pre) & (keep["q"] <= ev_q + post)].copy()
    w["treated"] = (w["group"] == arm).astype(int)
    w["rel"] = w["q"] - ev_q
    w["post"] = (w["rel"] >= 0).astype(int)
    w["treat_post"] = w["treated"] * w["post"]
    w["small"] = (w["entity_size"] == "small").astype(int)
    w["treat_post_small"] = w["treat_post"] * w["small"]
    w["log_first"] = np.log(w["n_first"].clip(lower=1))
    return w


def _att(model, term):
    t = model.tidy()
    if term not in t.index:
        return (None,) * 5
    b, se = t.loc[term, "Estimate"], t.loc[term, "Std. Error"]
    return (100 * (np.exp(b) - 1), 100 * (np.exp(b - 1.96 * se) - 1),
            100 * (np.exp(b + 1.96 * se) - 1), b, se)


def _parse_rel(term):
    import re
    m = re.search(r"rel::?(-?\d+)", term) or re.search(r"\[T\.(-?\d+)", term)
    return int(m.group(1)) if m else None


EXPOSURE = os.environ.get("E101_EXPOSURE", "offset")   # "offset" (the manuscript) or "covariate" (the 2026-07 record)
_EXPOSURE_LOGGED = False


def _fit(fml, data, offcol, clv):
    """Exposure handling, corrected 2026-10-27. "offset" passes offcol as a true
    offset (coefficient fixed at 1) and refuses to run on a pyfixest that cannot
    do that; "covariate" adds offcol as a free regressor, which is what every run
    before this date did because pyfixest 0.50.1 has no offset argument and the
    old code fell back to it silently. Set E101_EXPOSURE=covariate to reproduce
    the old record; never fall back on your own."""
    import pyfixest as pf
    global _EXPOSURE_LOGGED
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            if EXPOSURE == "covariate":
                m = pf.fepois(fml.replace("|", f"+ {offcol} |"), data=data.copy(), vcov=clv)
            else:
                m = pf.fepois(fml, data=data, offset=offcol, vcov=clv)
        except TypeError as e:
            raise SystemExit(f"[e101_06] E101_EXPOSURE={EXPOSURE!r} but pyfixest {pf.__version__} rejected the "
                             f"offset= call ({e}). 0.50.1 has no offset argument: run under a newer pyfixest, "
                             f"or set E101_EXPOSURE=covariate to reproduce the 2026-07 record.")
        except Exception as e:                  # noqa: BLE001
            log(f"    fit failed: {type(e).__name__}"); return None
    has_cov = offcol in list(m.coef().index)
    if EXPOSURE != "covariate" and has_cov:
        raise SystemExit(f"[e101_06] offset requested but {offcol} appears as a coefficient: the offset did not reach the fit")
    if not _EXPOSURE_LOGGED:
        log(f"  exposure: {EXPOSURE} ({offcol} "
            f"{'as a free covariate' if has_cov else 'as an offset, coefficient fixed at 1'}); pyfixest {pf.__version__}")
        _EXPOSURE_LOGGED = True
    return m


def run_cell(long, ev, arm, ground, data_dir):
    rows, es_rows = [], []
    n_tr = long.loc[long.treated == 1, "subclass"].nunique()
    if n_tr == 0 or long["treat_post"].sum() == 0:
        return rows, es_rows
    clv = {"CRV1": "subclass"}

    for ent in ("large", "small"):
        sub = long[long.entity_size == ent]
        if sub.treated.nunique() == 2 and sub["treat_post"].sum() > 0:
            m = _fit(f"{ground} ~ treat_post | subclass + q", sub, "log_first", clv)
            if m is not None:
                rows.append(_row(ev, arm, ground, ent, *_att(m, "treat_post"), n_tr))

    m = _fit(f"{ground} ~ treat_post + treat_post_small | subclass^entity_size + q^entity_size",
             long, "log_first", clv)
    if m is not None:
        rows.append(_row(ev, arm, ground, "small_minus_large", *_att(m, "treat_post_small"), n_tr))

    if ground in ("n_101", "n_103"):
        es = _fit(f"{ground} ~ i(rel, treated, ref=-1) | subclass^entity_size + q^entity_size",
                  long, "log_first", clv)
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
                es_rows.append({"event": ev["label"], "kind": ev["kind"], "arm": ARM_SHORT[arm],
                                "ground": ground[2:], "rel": r,
                                "att_pct": 100 * (np.exp(b) - 1), "coef": b, "se": se})
            if ground == PRIMARY:
                _export_hd(es, terms, rels, ev, arm, data_dir)
    return rows, es_rows


def _row(ev, arm, ground, entity, att, lo, hi, coef, se, n_tr):
    return {"event": ev["label"], "date": ev["date"], "kind": ev["kind"],
            "predicted": ev["predicted"], "arm": ARM_SHORT[arm], "ground": ground[2:],
            "entity": entity, "att_pct": att, "lo_pct": lo, "hi_pct": hi,
            "coef": coef, "se": se, "n_treated_subclasses": n_tr}


def _export_hd(model, terms, rels, ev, arm, data_dir):
    try:
        names = list(model._coefnames)
        V = np.asarray(model._vcov)
        idx = [names.index(t) for t in terms]
        coefs = model.coef()
        beta = np.array([coefs[t] for t in terms])
        sigma = V[np.ix_(idx, idx)]
    except Exception:  # noqa: BLE001
        return
    os.makedirs(os.path.join(data_dir, HD_DIR), exist_ok=True)
    tag = f"{ev['date']}_{ARM_SHORT[arm]}"
    pd.DataFrame({"rel": rels, "beta": beta}).to_csv(
        os.path.join(data_dir, HD_DIR, f"betahat_{tag}.csv"), index=False)
    pd.DataFrame(sigma).to_csv(os.path.join(data_dir, HD_DIR, f"sigma_{tag}.csv"), index=False)


def run(data_dir, pre, post, until):
    panel = load_panel(data_dir, until)
    log(f"OA panel: {panel.subclass.nunique()} subclasses "
        f"({panel.loc[panel.group=='control','subclass'].nunique()} control), "
        f"pre={pre} post={post} until={until}")
    all_rows, all_es = [], []
    for date, kind, label, pred in ANALYSIS_EVENTS:
        ev = {"date": date, "kind": kind, "label": label, "predicted": pred}
        ev_q = ev_qindex(date)
        for arm in ARMS:
            long = make_long(panel, arm, ev_q, pre, post)
            for ground in GROUNDS:
                r, es = run_cell(long, ev, arm, ground, data_dir)
                all_rows += r; all_es += es
        log(f"  {date} {kind:8} {label}")
    est = pd.DataFrame(all_rows)
    est.to_csv(os.path.join(data_dir, OUT_EST), index=False)
    pd.DataFrame(all_es).to_csv(os.path.join(data_dir, OUT_ES), index=False)
    log(f"wrote {OUT_EST} ({len(est)}), {OUT_ES}, {HD_DIR}/")

    if not est.empty:
        est["ground"] = est["ground"].astype(str)
        key = est[(est.entity.isin(["large", "small"])) & (est.arm == "software")]
        log("§101-rate ATT, software vs control (guidance should move; sign: tighten +, PEG -):")
        for lbl in ["2014 tightening (Jun instr.)", "2014 IEG (Dec, robustness)", "2019 PEG"]:
            for _, r in key[(key.event == lbl) & (key.ground == "101")].iterrows():
                log(f"    {lbl[:28]:28} {r['entity']:6} 101 {r['att_pct']:+6.1f}% "
                    f"[{r['lo_pct']:+.1f},{r['hi_pct']:+.1f}]")
        log("court placebos, §101 software large (should be ~0 / not survive HonestDiD):")
        for lbl in ["Bilski", "Mayo", "Myriad", "Enfish", "Berkheimer", "American Axle"]:
            for _, r in key[(key.event == lbl) & (key.ground == "101") & (key.entity == "large")].iterrows():
                log(f"    {lbl[:16]:16} {r['att_pct']:+6.1f}% [{r['lo_pct']:+.1f},{r['hi_pct']:+.1f}]")
        log("§103 placebo (KSR shocks known) at PEG and 2014 tightening (should be ~0):")
        for lbl in ["2019 PEG", "2014 tightening (Jun instr.)"]:
            for _, r in key[(key.event == lbl) & (key.ground == "103") & (key.entity == "large")].iterrows():
                log(f"    {lbl[:28]:28} §103 large: {r['att_pct']:+.1f}% "
                    f"[{r['lo_pct']:+.1f},{r['hi_pct']:+.1f}]")
        log("(§112 is computed in the CSV but demoted from the placebo claim - its "
            "shocks are unmapped; it needs its own analysis.)")


def selftest(data_dir):
    import pyfixest  # noqa: F401
    rng = np.random.default_rng(5)
    sw = [f"S{i:02d}" for i in range(8)]; ct = [f"C{i:02d}" for i in range(40)]
    rows = []
    for yi in range(2016, 2022):
        for qq in range(4):
            per = f"{yi}Q{qq+1}"; after = yi >= 2019
            for ent in ("large", "small"):
                for sc in sw:
                    nf = int(rng.uniform(300, 900))
                    rate = 0.20 * (1.5 if after else 1.0)     # §101 rate rises 50% post-PEG
                    rows.append({"subclass": sc, "group": "software", "entity_size": ent,
                                 "oa_period": per, "n_first": nf,
                                 "n_101": int(nf * rate * rng.uniform(.9, 1.1)),
                                 "n_102": int(nf * 0.10), "n_103": int(nf * 0.30),  # placebos flat
                                 "n_112": int(nf * 0.15)})
                for sc in ct:
                    nf = int(rng.uniform(300, 900))
                    rows.append({"subclass": sc, "group": "control", "entity_size": ent,
                                 "oa_period": per, "n_first": nf,
                                 "n_101": int(nf * 0.05), "n_102": int(nf * 0.10),
                                 "n_103": int(nf * 0.30), "n_112": int(nf * 0.15)})
    pd.DataFrame(rows).to_csv(os.path.join(data_dir, PANEL), index=False)

    global ANALYSIS_EVENTS
    saved = ANALYSIS_EVENTS
    ANALYSIS_EVENTS = [("2019-01-07", "guidance", "2019 PEG", "cost_event")]
    run(data_dir, pre=8, post=4, until=None)
    ANALYSIS_EVENTS = saved

    est = pd.read_csv(os.path.join(data_dir, OUT_EST))
    est["ground"] = est["ground"].astype(str)
    ok = True
    def ck(c, m):
        nonlocal ok; ok = ok and c; print(("  PASS " if c else "  FAIL ") + m)
    r101 = est[(est.event == "2019 PEG") & (est.arm == "software") & (est.ground == "101")
               & (est.entity == "large")]
    r103 = est[(est.event == "2019 PEG") & (est.arm == "software") & (est.ground == "103")
               & (est.entity == "large")]
    ck(len(r101) and r101.se.iloc[0] > 1e-4, "§101 SEs non-degenerate")
    ck(len(r101) and r101.att_pct.iloc[0] > 25,
       f"§101 rate rises ~+50% at PEG ({r101.att_pct.iloc[0]:.1f}%)" if len(r101) else "101 present")
    ck(len(r103) and -12 < r103.att_pct.iloc[0] < 12,
       f"§103 placebo flat ({r103.att_pct.iloc[0]:.1f}%)" if len(r103) else "103 present")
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