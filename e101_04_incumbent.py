#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_04_incumbent.py
====================

Decompose the filing margin by firm status: for each event, classify each
application by whether its assignee is an INCUMBENT (>= THRESHOLD utility filings
cumulatively before the event date, using full history) or an ENTRANT (has an
assignee but fewer prior filings), then run the same subclass-level DiD + event
study + HonestDiD export separately for each cohort. This tells us whether the
aggregate filing null is behavioral (established software firms did not change
filing) or a composition wash (incumbents retreat, entrants arrive, netting flat).

--------------------------------------------------------------------------
DESIGN DECISIONS (locked)
--------------------------------------------------------------------------
1. INCUMBENT = assignee with >= 4 utility filings before the event date,
   cumulative over full history (established-firm definition; robust to the 2005
   assignee-coverage floor since it only requires prior filings to exist).
   ENTRANT = has an assignee but < 4 prior filings. Applications with no assignee
   (assignee_missing) are EXCLUDED from this analysis - status is undefined - so
   the incumbent panel rests on the ~60-77% assignee-covered subset. Stated, not
   patched: the dropped set is one-shot abandoners, who are not incumbents.
2. Status is fixed at the event date (a rolling cohort defined per event), so an
   application's cohort is the same in the pre and post window of a given event.
3. Estimation mirrors e101_03: treated arm subclasses vs control subclasses,
   fepois, clustered on subclass, pre=8 / post=4 quarters, event-study path
   exported for HonestDiD. Run e101_03_honestdid.R on e101_honestdid_incumbent/.

Outputs: e101_incumbent_estimates.csv (event x cohort x arm x entity ATT matrix),
e101_incumbent_eventstudy.csv, and e101_honestdid_incumbent/ (betahat + sigma).

Added 2026-12-17 (outside review R3, replication deposit): --export-cells runs only the
two passes over the enriched files and writes the aggregated cohort panel,
e101_incumbent_cells.csv.gz (event x cohort x subclass x group x entity x quarter
counts), which holds no application-level data. --from-cells reads that panel instead
of the enriched files, estimates, and stops unless every estimate equals the recorded
e101_incumbent_estimates.csv to 1e-6 in log points; it then rewrites the outputs. So
the cohort estimates regenerate from the deposit without the raw files.

Usage
-----
    python e101_04_incumbent.py --selftest
    python e101_04_incumbent.py --build [--threshold 4 --until 2024-12]
    python e101_04_incumbent.py --export-cells [--threshold 4 --until 2024-12]
    python e101_04_incumbent.py --from-cells
"""
from __future__ import annotations

import argparse
import bisect
import csv
import glob
import json
import os
import re
import sys
import warnings
from collections import defaultdict
from datetime import datetime

import numpy as np
import pandas as pd

ENRICHED_GLOB = "e101_apps_enriched_*.csv"
AFFECTED_JSON = "e101_affected_cpc.json"
DROP_SERIES = {"29", "60", "61", "62", "63", "90", "91", "92", "93", "94", "95", "96"}
HD_DIR = "e101_honestdid_incumbent"
OUT_EST = "e101_incumbent_estimates.csv"
OUT_CELLS = "e101_incumbent_cells.csv.gz"
OUT_ES = "e101_incumbent_eventstudy.csv"

ARMS = ["software", "business_method", "life_science", "other_affected"]
ARM_SHORT = {"software": "software", "business_method": "business",
             "life_science": "life", "other_affected": "other"}

ANALYSIS_EVENTS = [
    ("2012-03-20", "court",    "Mayo",                  "null"),
    ("2013-06-13", "court",    "Myriad",                "null"),
    ("2014-06-19", "court",    "Alice",                 "null"),
    ("2014-12-16", "guidance", "2014-16 Guidance (pooled)", "cost_event"),
    ("2018-02-08", "court",    "Berkheimer",            "null"),
    ("2019-01-07", "guidance", "2019 PEG",              "cost_event"),
    ("2020-07-31", "court",    "American Axle",         "null"),
    ("2024-07-17", "guidance", "2024 AI (data-limited)", "null"),
]
PRE, POST = 8, 4


def log(m): print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def month_index(d: str) -> int:
    return int(d[:4]) * 12 + int(d[5:7]) - 1


def q_index_m(mi: int) -> int:
    return (mi // 12) * 4 + (mi % 12) // 3


def ev_qindex(date: str) -> int:
    return q_index_m(month_index(date))


def is_utility_nonprov(app_num: str) -> bool:
    raw = (app_num or "").strip()
    if not raw or not raw[0].isdigit():
        return False
    d = re.sub(r"\D", "", raw)
    return len(d) >= 7 and d.zfill(8)[:2] not in DROP_SERIES


def load_group_map(data_dir):
    path = os.path.join(data_dir, AFFECTED_JSON)
    if not os.path.exists(path):  # the taxonomy is committed beside this script
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), AFFECTED_JSON)
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    gm = {}
    for key in ("software", "business_method", "life_science", "other_affected"):
        for sc in d.get(key, []):
            gm[sc] = key
    return gm


# ==========================================================================
# passes
# ==========================================================================

def pass1_assignee_history(files):
    """assignee -> sorted list of filing month indices (utility nonprov, has assignee)."""
    hist = defaultdict(list)
    for path in files:
        with open(path, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("assignee_missing", "1").strip() in ("1", "1.0", "True"):
                    continue
                if not is_utility_nonprov(row.get("app_num", "")):
                    continue
                fd = (row.get("filing_date") or "").strip()
                a = (row.get("assignee_key") or "").strip()
                if len(fd) >= 7 and a:
                    hist[a].append(month_index(fd))
    for a in hist:
        hist[a].sort()
    return hist


def pass2_cells(files, hist, gm, threshold, until_q):
    """(event, cohort, subclass, group, entity, q) -> count."""
    ev_windows = [(lbl, ev_qindex(date), month_index(date))
                  for date, _, lbl, _ in ANALYSIS_EVENTS]
    cells = defaultdict(int)
    for path in files:
        with open(path, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("assignee_missing", "1").strip() in ("1", "1.0", "True"):
                    continue
                if not is_utility_nonprov(row.get("app_num", "")):
                    continue
                fd = (row.get("filing_date") or "").strip()
                a = (row.get("assignee_key") or "").strip()
                subs = [s for s in (row.get("cpc_all") or "").split(";") if s]
                if len(fd) < 7 or not a or not subs:
                    continue
                aq = q_index_m(month_index(fd))
                if until_q is not None and aq > until_q:
                    continue
                ent = (row.get("entity_size") or "unknown").strip() or "unknown"
                amonths = hist.get(a, [])
                for lbl, ev_q, ev_mi in ev_windows:
                    if ev_q - PRE <= aq <= ev_q + POST:
                        prior = bisect.bisect_left(amonths, ev_mi)  # filings before event month
                        cohort = "incumbent" if prior >= threshold else "entrant"
                        for sc in subs:
                            grp = gm.get(sc, "control")
                            cells[(lbl, cohort, sc, grp, ent, aq)] += 1
    return cells


# ==========================================================================
# estimation (mirrors e101_03)
# ==========================================================================

def cells_to_df(cells):
    rows = [{"event": e, "cohort": c, "subclass": sc, "group": g,
             "entity_size": ent, "q": q, "n": n}
            for (e, c, sc, g, ent, q), n in cells.items()]
    return pd.DataFrame(rows)


def _att(model, term):
    t = model.tidy()
    if term not in t.index:
        return (None,) * 5
    b, se = t.loc[term, "Estimate"], t.loc[term, "Std. Error"]
    return (100 * (np.exp(b) - 1), 100 * (np.exp(b - 1.96 * se) - 1),
            100 * (np.exp(b + 1.96 * se) - 1), b, se)


def _parse_rel(term):
    m = re.search(r"rel::?(-?\d+)", term) or re.search(r"\[T\.(-?\d+)", term)
    return int(m.group(1)) if m else None


def estimate(df, data_dir, threshold):
    import pyfixest as pf
    est_rows, es_rows = [], []
    hd = os.path.join(data_dir, HD_DIR)
    os.makedirs(hd, exist_ok=True)

    for (date, kind, lbl, pred) in ANALYSIS_EVENTS:
        ev_q = ev_qindex(date)
        for cohort in ("incumbent", "entrant"):
            sub_ev = df[(df.event == lbl) & (df.cohort == cohort)]
            if sub_ev.empty:
                continue
            for arm in ARMS:
                keep = sub_ev[sub_ev.group.isin([arm, "control"])].copy()
                keep = keep[(keep.q >= ev_q - PRE) & (keep.q <= ev_q + POST)]
                if keep.empty:
                    continue
                keep["treated"] = (keep.group == arm).astype(int)
                keep["rel"] = keep.q - ev_q
                keep["post"] = (keep.rel >= 0).astype(int)
                keep["treat_post"] = keep.treated * keep.post
                if keep.loc[keep.treated == 1, "subclass"].nunique() == 0 or keep.treat_post.sum() == 0:
                    continue
                n_tr = keep.loc[keep.treated == 1, "subclass"].nunique()
                clv = {"CRV1": "subclass"}

                def fit(fml, data):
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        try:
                            return pf.fepois(fml, data=data, vcov=clv)
                        except Exception:  # noqa: BLE001
                            return None

                for ent in ("large", "small"):
                    s = keep[keep.entity_size == ent]
                    if s.treated.nunique() == 2 and s.treat_post.sum() > 0:
                        m = fit("n ~ treat_post | subclass + q", s)
                        if m is not None:
                            a, lo, hi, co, se = _att(m, "treat_post")
                            est_rows.append({"event": lbl, "date": date, "kind": kind,
                                             "cohort": cohort, "arm": ARM_SHORT[arm],
                                             "entity": ent, "att_pct": a, "lo_pct": lo,
                                             "hi_pct": hi, "coef": co, "se": se,
                                             "n_treated_subclasses": n_tr})

                es = fit("n ~ i(rel, treated, ref=-1) | subclass^entity_size + q^entity_size", keep)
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
                        es_rows.append({"event": lbl, "cohort": cohort,
                                        "arm": ARM_SHORT[arm], "rel": r,
                                        "att_pct": 100 * (np.exp(b) - 1),
                                        "coef": b, "se": se})
                    _export_hd(es, terms, rels, date, arm, cohort, hd)
        log(f"  estimated {lbl}")
    return est_rows, es_rows


def _export_hd(model, terms, rels, date, arm, cohort, hd):
    try:
        names = list(model._coefnames)
        V = np.asarray(model._vcov)
        idx = [names.index(t) for t in terms]
        coefs = model.coef()
        beta = np.array([coefs[t] for t in terms])
        sigma = V[np.ix_(idx, idx)]
    except Exception:  # noqa: BLE001
        return
    tag = f"{date}_{ARM_SHORT[arm]}_{cohort}"
    pd.DataFrame({"rel": rels, "beta": beta}).to_csv(
        os.path.join(hd, f"betahat_{tag}.csv"), index=False)
    pd.DataFrame(sigma).to_csv(os.path.join(hd, f"sigma_{tag}.csv"), index=False)


# ==========================================================================
# driver
# ==========================================================================

def export_cells(data_dir, threshold, until):
    files = sorted(glob.glob(os.path.join(data_dir, ENRICHED_GLOB)))
    if not files:
        log(f"no enriched files ({ENRICHED_GLOB})"); return 1
    gm = load_group_map(data_dir)
    until_q = ev_qindex(until) if until else None
    hist = pass1_assignee_history(files)
    df = cells_to_df(pass2_cells(files, hist, gm, threshold, until_q))
    df = df.sort_values(["event", "cohort", "subclass", "entity_size", "q"])
    df.to_csv(os.path.join(data_dir, OUT_CELLS), index=False, compression="gzip")
    log(f"wrote {OUT_CELLS}: {len(df):,} cells, {int(df.n.sum()):,} application-subclass counts")
    return 0


def from_cells(data_dir, threshold):
    df = pd.read_csv(os.path.join(data_dir, OUT_CELLS), dtype={"subclass": str, "group": str, "entity_size": str, "event": str, "cohort": str})
    rec = pd.read_csv(os.path.join(data_dir, OUT_EST))
    import tempfile
    tmp = tempfile.mkdtemp()
    for f in (AFFECTED_JSON,):
        if os.path.exists(os.path.join(data_dir, f)):
            import shutil; shutil.copy(os.path.join(data_dir, f), tmp)
    est_rows, es_rows = estimate(df, tmp, threshold)
    new = pd.DataFrame(est_rows)
    key = [c for c in ("event", "cohort", "arm", "entity") if c in rec.columns]
    m = rec.merge(new, on=key, suffixes=("_rec", "_new"))
    if len(m) != len(rec) or len(m) != len(new):
        sys.exit(f"GATE FAIL: {len(rec)} recorded estimates, {len(new)} new, {len(m)} matched")
    d = (m["coef_rec"] - m["coef_new"]).abs().max() if "coef_rec" in m else (m["att_pct_rec"] - m["att_pct_new"]).abs().max()
    if not d <= 1e-6 * (100 if "coef_rec" not in m else 1):
        sys.exit(f"GATE FAIL: largest difference from the recorded estimates {d}")
    log(f"GATE PASS: {len(m)} estimates reproduce {OUT_EST} (largest difference {d:.2e})")
    import shutil
    pd.DataFrame(est_rows).to_csv(os.path.join(data_dir, OUT_EST), index=False)
    pd.DataFrame(es_rows).to_csv(os.path.join(data_dir, OUT_ES), index=False)
    shutil.rmtree(os.path.join(data_dir, HD_DIR), ignore_errors=True)
    shutil.copytree(os.path.join(tmp, HD_DIR), os.path.join(data_dir, HD_DIR))
    log(f"rewrote {OUT_EST}, {OUT_ES} and {HD_DIR}/ from {OUT_CELLS}")
    return 0


def build(data_dir, threshold, until):
    files = sorted(glob.glob(os.path.join(data_dir, ENRICHED_GLOB)))
    if not files:
        log(f"no enriched files ({ENRICHED_GLOB})"); return
    gm = load_group_map(data_dir)
    until_q = ev_qindex(until) if until else None

    log("pass 1: building assignee filing history...")
    hist = pass1_assignee_history(files)
    log(f"  {len(hist):,} assignees with history")
    log("pass 2: classifying cohorts and accumulating cells...")
    cells = pass2_cells(files, hist, gm, threshold, until_q)
    df = cells_to_df(cells)
    log(f"  {len(df):,} (event,cohort,subclass,entity,q) cells")

    # cohort sizes (share of filings that are incumbent) for the descriptive
    share = (df.groupby(["event", "cohort"])["n"].sum().unstack(fill_value=0))
    if "incumbent" in share and "entrant" in share:
        share["incumbent_share"] = share["incumbent"] / (share["incumbent"] + share["entrant"])
        log("incumbent share of assignee-covered filings by event:")
        for ev in share.index:
            log(f"    {ev[:28]:28} {share.loc[ev, 'incumbent_share']:.1%}")

    log("estimating...")
    est_rows, es_rows = estimate(df, data_dir, threshold)
    pd.DataFrame(est_rows).to_csv(os.path.join(data_dir, OUT_EST), index=False)
    pd.DataFrame(es_rows).to_csv(os.path.join(data_dir, OUT_ES), index=False)
    log(f"wrote {OUT_EST}, {OUT_ES}, and {HD_DIR}/ (run e101_03_honestdid.R on it)")

    est = pd.DataFrame(est_rows)
    if not est.empty:
        log("PEG software, incumbent vs entrant (naive ATT; HonestDiD is the verdict):")
        for _, r in est[(est.event == "2019 PEG") & (est.arm == "software")].iterrows():
            log(f"    {r['cohort']:9} {r['entity']:6} {r['att_pct']:+6.1f}% "
                f"[{r['lo_pct']:+.1f},{r['hi_pct']:+.1f}]")


# ==========================================================================
# selftest
# ==========================================================================

def selftest(data_dir):
    import pyfixest  # noqa: F401
    hdr = ("app_num,customer,ebd,filing_date,grant_date,status,entity_raw,"
           "entity_size,is_cont,cpc_primary,cpc_all,is_software,cpc_missing,"
           "assignee_key,assignee_norm,assignee_missing\n")
    lines = [hdr]
    ser = [100000]
    def app(fd, ent, cpc, asg):
        ser[0] += 1
        return (f"16{ser[0]:06d},1,,{fd},2022-01-01,150,{ent},{ent},0,{cpc},"
                f"{cpc},0,0,{asg},{asg},0\n")

    sw_subs = ["G06F", "G06K", "G06N", "G06T", "H04L", "H04M", "H04W"]
    ctrl_subs = ["B23K", "F16H", "C08L", "H02K", "B60R", "F02D", "C22C", "H01L",
                 "A01B", "G01B", "B29C", "F16C", "C09D", "H05K", "A61F", "B01D",
                 "F04B", "C07C", "G02B", "B65D"]
    rng = np.random.default_rng(3)
    base = {sc: rng.uniform(4, 12) for sc in sw_subs + ctrl_subs}   # per-subclass level
    # 5 incumbent firms file across all subclasses every period (>=4 prior -> incumbent),
    # with a -30% software drop after the PEG. Entrants get a unique assignee each (<4).
    for yi in (2016, 2017, 2018, 2019, 2020):
        for mo in (2, 5, 8, 11):
            fd = f"{yi}-{mo:02d}-15"; after = yi >= 2019
            for k in range(5):
                for sc in sw_subs:
                    n = max(1, int(base[sc] * (0.7 if after else 1.0) * rng.uniform(0.8, 1.2)))
                    for _ in range(n):
                        lines.append(app(fd, "large", sc, f"INC{k}"))
                for sc in ctrl_subs:
                    n = max(1, int(base[sc] * rng.uniform(0.8, 1.2)))
                    for _ in range(n):
                        lines.append(app(fd, "large", sc, f"INC{k}"))
            for sc in sw_subs + ctrl_subs:
                for _ in range(int(rng.uniform(2, 5))):
                    lines.append(app(fd, "small", sc, f"E{ser[0]}"))
    with open(os.path.join(data_dir, "e101_apps_enriched_2099.csv"), "w") as fh:
        fh.writelines(lines)
    with open(os.path.join(data_dir, AFFECTED_JSON), "w") as fh:
        json.dump({"software": sw_subs, "business_method": [], "life_science": [],
                   "other_affected": []}, fh)

    global ANALYSIS_EVENTS
    saved = ANALYSIS_EVENTS
    ANALYSIS_EVENTS = [("2019-01-07", "guidance", "2019 PEG", "cost_event")]
    build(data_dir, threshold=4, until=None)
    ANALYSIS_EVENTS = saved

    est = pd.read_csv(os.path.join(data_dir, OUT_EST))
    ok = True
    def ck(c, m):
        nonlocal ok; ok = ok and c; print(("  PASS " if c else "  FAIL ") + m)
    inc = est[(est.cohort == "incumbent") & (est.arm == "software") & (est.entity == "large")]
    ck(len(inc) and inc.se.iloc[0] > 1e-4,
       f"incumbent SEs non-degenerate (se={inc.se.iloc[0]:.4f})" if len(inc) else "inc present")
    ck(len(inc) and -40 < inc.att_pct.iloc[0] < -18,
       f"incumbent software drop ~-30% ({inc.att_pct.iloc[0]:.1f}%)" if len(inc) else "inc att")
    ck(os.path.exists(os.path.join(data_dir, HD_DIR, "betahat_2019-01-07_software_incumbent.csv")),
       "incumbent HonestDiD export written")
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=os.getcwd())
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--export-cells", action="store_true")
    ap.add_argument("--from-cells", action="store_true")
    ap.add_argument("--threshold", type=int, default=4)
    ap.add_argument("--until", default="2024-12")
    a = ap.parse_args(argv)
    if a.selftest:
        import tempfile
        return selftest(tempfile.mkdtemp())
    if a.build:
        build(a.data_dir, a.threshold, a.until); return 0
    if a.export_cells:
        return export_cells(a.data_dir, a.threshold, a.until)
    if a.from_cells:
        return from_cells(a.data_dir, a.threshold)
    ap.print_help(); return 0


if __name__ == "__main__":
    sys.exit(main())
