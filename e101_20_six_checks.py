#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_20_six_checks.py
=====================

Checks 1 and 2 of the KSR paper's six checks, applied to the Section 101
examiner margin, plus the Berkheimer Memorandum as a reported event. Reads
e101_panel_oa_subclass.csv (in the repository); needs no PC data.

--------------------------------------------------------------------------
DESIGN DECISIONS (locked 2026-12-15, Michael: "go from 2012 and report all
baselines; Berkheimer is a reported event")
--------------------------------------------------------------------------
1. LEVELS FIRST (check 1). The first-action s.101 rate by group (software,
   control), entity (large, small, both) and office-action quarter, 2007Q1 to
   2024Q4, with the software/control ratio. No model. Quarters before 2012 are
   written but flagged: the office-action extract holds 1 to 94 percent of first
   non-final actions before 2012 (Section 4.2 of the manuscript).
2. FULL LEAD WINDOW (check 2). The 2019 Revised PEG event study is re-estimated
   from 2012Q1 (relative quarter -28) to 2020Q1 (+4), reference 2018Q4 (-1),
   with exactly the e101_06 specification: Poisson, offset log(first actions),
   subclass^entity and quarter^entity fixed effects, clustered on subclass.
   2012Q1 is the first quarter at which the extract is complete.
3. ALL BASELINES. Three pre-periods, fixed before estimation, and their union:
     B1 2012Q1-2014Q1  before Alice
     B2 2014Q3-2016Q4  after Alice and the 2014 guidance, before the 2017 rise
     B3 2017Q1-2018Q4  the paper's window (must reproduce the record exactly)
     BA 2012Q1-2018Q4  all of them
   Each is reported two ways: (a) the paper's per-entity two-period DiD on
   baseline quarters plus the five post quarters; (b) from the single full-window
   path, the post-period average minus the baseline average, with its standard
   error from the path's covariance. 2014Q2 (Alice and the June instructions)
   is left out of every baseline.
4. BERKHEIMER. The Memorandum (2018-04-19) is dated 2018Q2. Its post-period
   stops at 2018Q4, before the 2019 PEG (relative quarters 0 to 2). The court
   decision (2018-02-08) falls in 2018Q1, the Memorandum's reference quarter, so
   a second cell dates the pair at the decision (post 2018Q1 to 2018Q4). The two
   are 70 days apart and the design cannot separate them, as at Alice.
5. HONESTDID INPUTS. betahat/sigma pairs go to e101_honestdid_checks/ for
   e101_21_honestdid_checks.R (run on the PC). Exported paths: the full window,
   windows opening at B2 and B3, and both Berkheimer cells.
6. A validation gate runs first: the B3 per-entity estimates and the 8-quarter
   path must reproduce e101_oa_estimates.csv and e101_oa_eventstudy.csv to 1e-6.

Outputs (folder e101_six_checks/): levels.csv, fullwindow_eventstudy.csv,
baselines.csv, berkheimer.csv, pretrend_tests.txt, run_log.txt.

Usage
-----
    python e101_20_six_checks.py --selftest
    python e101_20_six_checks.py --run
Requires pyfixest >= 0.60 (offset argument), as e101_06 does.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import e101_06_estimate_oa as e6  # noqa: E402

OUT_DIR = "e101_six_checks"
HD_DIR = "e101_honestdid_checks"
CLV = {"CRV1": "subclass"}
PEG = "2019-01-07"
BASELINES = {"B1": ("2012Q1", "2014Q1"), "B2": ("2014Q3", "2016Q4"),
             "B3": ("2017Q1", "2018Q4"), "BA": ("2012Q1", "2018Q4")}
EXCLUDE_FROM_BASELINE = {"2014Q2"}
_LOG = []


def log(m):
    line = f"[{datetime.now():%H:%M:%S}] {m}"
    print(line, flush=True); _LOG.append(line)


def qi(label):
    return int(label[:4]) * 4 + int(label[-1]) - 1


def ql(q):
    return f"{q // 4}Q{q % 4 + 1}"


# ---------------------------------------------------------------- check 1
def levels(panel_raw):
    d = panel_raw[panel_raw.group.isin(["software", "control"])
                  & panel_raw.entity_size.isin(["large", "small"])].copy()
    rows = []
    for ent, sub in [("both", d)] + [(e, d[d.entity_size == e]) for e in ("large", "small")]:
        t = sub.groupby(["q", "group"])[["n_first", "n_101"]].sum().unstack("group").dropna()
        for q in t.index:
            sw_f, ct_f = t.loc[q, ("n_first", "software")], t.loc[q, ("n_first", "control")]
            sw_r = t.loc[q, ("n_101", "software")] / sw_f
            ct_r = t.loc[q, ("n_101", "control")] / ct_f
            rows.append({"quarter": ql(q), "entity": ent, "sw_first": int(sw_f),
                         "ct_first": int(ct_f), "sw_rate": sw_r, "ct_rate": ct_r,
                         "gap_pts": 100 * (sw_r - ct_r), "ratio": sw_r / ct_r,
                         "extract_complete": int(q >= qi("2012Q1"))})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- check 2
def path(long, ref=-1):
    es = e6._fit(f"n_101 ~ i(rel, treated, ref={ref}) | subclass^entity_size + q^entity_size",
                 long, "log_first", CLV)
    names = [t for t in es.coef().index if e6._parse_rel(t) is not None and "treated" in t]
    rels = [e6._parse_rel(t) for t in names]
    o = np.argsort(rels); names = [names[i] for i in o]; rels = [rels[i] for i in o]
    allnames = list(es._coefnames); idx = [allnames.index(t) for t in names]
    beta = np.array([es.coef()[t] for t in names])
    V = np.asarray(es._vcov)[np.ix_(idx, idx)]
    return np.array(rels), beta, V, es


def export(tag, rels, beta, V, out_root):
    d = os.path.join(out_root, HD_DIR); os.makedirs(d, exist_ok=True)
    pd.DataFrame({"rel": rels, "beta": beta}).to_csv(os.path.join(d, f"betahat_{tag}.csv"), index=False)
    pd.DataFrame(V).to_csv(os.path.join(d, f"sigma_{tag}.csv"), index=False)


def lincomb(rels, beta, V, post_rels, base_rels):
    w = np.zeros(len(rels))
    for i, r in enumerate(rels):
        if r in post_rels: w[i] += 1 / len(post_rels)
        if r in base_rels: w[i] -= 1 / len(base_rels)
    # The reference quarter (-1) has no coefficient; dividing by len(base_rels),
    # which counts it, enters its value of zero in the baseline mean.
    est = float(w @ beta); se = float(np.sqrt(w @ V @ w))
    return est, se


def wald(beta, V):
    k = len(beta); stat = float(beta @ np.linalg.solve(V, beta))
    return stat, k


def did(long, ent, keep_q):
    sub = long[(long.entity_size == ent) & long.q.isin(keep_q)]
    m = e6._fit("n_101 ~ treat_post | subclass + q", sub, "log_first", CLV)
    return e6._att(m, "treat_post"), sub.subclass.nunique()


def run(root, out_root=None):
    out_root = out_root or root
    od = os.path.join(out_root, OUT_DIR); os.makedirs(od, exist_ok=True)
    raw = pd.read_csv(os.path.join(root, e6.PANEL),
                      dtype={"subclass": str, "group": str, "entity_size": str, "oa_period": str})
    raw["q"] = raw.oa_period.map(e6.q_index)
    raw = raw[raw.q <= e6.ev_qindex("2024-12")]
    panel = e6.load_panel(root, "2024-12")
    evq = e6.ev_qindex(PEG)

    # validation gate
    l8 = e6.make_long(panel, "software", evq, 8, 4)
    rec = pd.read_csv(os.path.join(root, e6.OUT_EST))
    rec = rec[(rec.event == "2019 PEG") & (rec.arm == "software") & (rec.ground.astype(str) == "101")]
    gate = True
    for ent in ("large", "small"):
        (att, lo, hi, b, se), _ = did(l8, ent, set(l8.q))
        d = abs(b - rec[rec.entity == ent].coef.iloc[0]); gate &= d < 1e-6
        log(f"gate {ent}: coef {b:.6f}, |diff| {d:.1e}")
    r8, b8, V8, _ = path(l8)
    res = pd.read_csv(os.path.join(root, e6.OUT_ES))
    res = res[(res.event == "2019 PEG") & (res.arm == "software") & (res.ground.astype(str) == "101")]
    d = max(abs(b8[list(r8).index(int(r))] - c) for r, c in zip(res.rel, res.coef)); gate &= d < 1e-6
    log(f"gate path: max |diff| {d:.1e}")
    if not gate:
        raise SystemExit("GATE FAIL: does not reproduce the record")
    log("GATE PASS")

    # check 1
    lv = levels(raw); lv.to_csv(os.path.join(od, "levels.csv"), index=False)
    log(f"levels.csv: {len(lv)} rows")

    # check 2: full window path
    pre_full = evq - qi("2012Q1")
    lf = e6.make_long(panel, "software", evq, pre_full, 4)
    rf, bf, Vf, _ = path(lf)
    fw = pd.DataFrame({"rel": rf, "quarter": [ql(evq + r) for r in rf], "coef": bf,
                       "se": np.sqrt(np.diag(Vf)), "att_pct": 100 * (np.exp(bf) - 1)})
    fw.to_csv(os.path.join(od, "fullwindow_eventstudy.csv"), index=False)
    export("peg_full_2012", rf, bf, Vf, out_root)
    log(f"full-window path: rel {rf.min()} to {rf.max()}, {len(rf)} coefficients, "
        f"{lf.subclass.nunique()} subclasses")

    tests = []
    pre = rf < 0
    st, k = wald(bf[pre], Vf[np.ix_(pre, pre)])
    G = lf.subclass.nunique()
    tests.append(f"Full window, leads jointly zero: Wald {st:.2f} on {k} leads, F = {st / k:.2f} "
                 f"(cluster count {G}); p from chi2 = "
                 f"{__import__('scipy.stats', fromlist=['chi2']).chi2.sf(st, k):.2e}")
    pre8 = (rf < 0) & (rf >= -8)
    st8, k8 = wald(bf[pre8], Vf[np.ix_(pre8, pre8)])
    tests.append(f"Leads -8 to -2 on the full-window path: Wald {st8:.2f} on {k8}, "
                 f"p = {__import__('scipy.stats', fromlist=['chi2']).chi2.sf(st8, k8):.2e}")
    st0, k0 = wald(b8[r8 < 0], V8[np.ix_(r8 < 0, r8 < 0)])
    tests.append(f"Paper's 8-quarter path, leads jointly zero: Wald {st0:.2f} on {k0}, "
                 f"p = {__import__('scipy.stats', fromlist=['chi2']).chi2.sf(st0, k0):.2e}")

    # windows opening at B2 and at B3 for HonestDiD
    for tag, start in [("peg_from_2014Q3", "2014Q3"), ("peg_from_2017Q1", "2017Q1")]:
        lw = e6.make_long(panel, "software", evq, evq - qi(start), 4)
        rw, bw, Vw, _ = path(lw)
        export(tag, rw, bw, Vw, out_root)
        log(f"exported {tag}: {len(rw)} coefficients")

    # baselines
    post_q = set(range(evq, evq + 5)); post_rel = set(range(0, 5))
    brows = []
    for key, (a, b) in BASELINES.items():
        bq = {q for q in range(qi(a), qi(b) + 1) if ql(q) not in EXCLUDE_FROM_BASELINE}
        brel = {q - evq for q in bq}
        for ent in ("large", "small"):
            (att, lo, hi, coef, se), ns = did(lf, ent, bq | post_q)
            brows.append({"baseline": key, "from": a, "to": b, "method": "two-period DiD",
                          "entity": ent, "att_pct": att, "lo_pct": lo, "hi_pct": hi,
                          "coef": coef, "se": se, "n_quarters_base": len(bq), "subclasses": ns})
        est, se = lincomb(rf, bf, Vf, post_rel, brel)
        brows.append({"baseline": key, "from": a, "to": b, "method": "full-window path, post mean minus baseline mean",
                      "entity": "both", "att_pct": 100 * (np.exp(est) - 1),
                      "lo_pct": 100 * (np.exp(est - 1.96 * se) - 1), "hi_pct": 100 * (np.exp(est + 1.96 * se) - 1),
                      "coef": est, "se": se, "n_quarters_base": len(bq), "subclasses": lf.subclass.nunique()})
    bdf = pd.DataFrame(brows); bdf.to_csv(os.path.join(od, "baselines.csv"), index=False)
    b3 = bdf[(bdf.baseline == "B3") & (bdf.method == "two-period DiD")]
    for ent in ("large", "small"):
        d = abs(b3[b3.entity == ent].coef.iloc[0] - rec[rec.entity == ent].coef.iloc[0])
        if d > 1e-6:
            raise SystemExit(f"B3 does not reproduce the record for {ent}: {d}")
    log("B3 reproduces the record (paper's window)")

    # Berkheimer
    berk = []
    for tag, date, post in [("berkheimer_memo", "2018-04-19", 2), ("berkheimer_decision_and_memo", "2018-02-08", 3)]:
        eq = e6.ev_qindex(date)
        assert eq + post < evq, "Berkheimer post-period must end before the 2019 PEG"
        lb = e6.make_long(panel, "software", eq, 8, post)
        for ent in ("large", "small"):
            (att, lo, hi, coef, se), ns = did(lb, ent, set(lb.q))
            berk.append({"cell": tag, "date": date, "post_quarters": post + 1, "entity": ent,
                         "att_pct": att, "lo_pct": lo, "hi_pct": hi, "coef": coef, "se": se})
        rb, bb, Vb, _ = path(lb)
        export(tag, rb, bb, Vb, out_root)
        pm = np.mean(bb[rb >= 0])
        berk.append({"cell": tag, "date": date, "post_quarters": post + 1, "entity": "both (path, post mean)",
                     "att_pct": 100 * (np.exp(pm) - 1), "lo_pct": np.nan, "hi_pct": np.nan, "coef": pm, "se": np.nan})
        stb, kb = wald(bb[rb < 0], Vb[np.ix_(rb < 0, rb < 0)])
        tests.append(f"{tag}: leads jointly zero, Wald {stb:.2f} on {kb}, "
                     f"p = {__import__('scipy.stats', fromlist=['chi2']).chi2.sf(stb, kb):.2e}")
    pd.DataFrame(berk).to_csv(os.path.join(od, "berkheimer.csv"), index=False)

    with open(os.path.join(od, "pretrend_tests.txt"), "w") as fh:
        fh.write("\n".join(tests) + "\n")
    for t in tests: log(t)
    with open(os.path.join(od, "run_log.txt"), "w") as fh:
        import pyfixest as pf
        fh.write(f"pyfixest {pf.__version__}, pandas {pd.__version__}, numpy {np.__version__}\n")
        fh.write("\n".join(_LOG) + "\n")
    log(f"wrote {od}")


# ---------------------------------------------------------------- selftest
def selftest():
    """Plant a panel with a 2019 effect of -0.25 log points in software and a
    run-up of +0.20 over 2017-2018 that ends at the event. Against B1 the
    estimate must be near -0.25; against B3, whose quarters all carry the
    run-up, near -0.45. The test fails if the baseline restriction does not
    reach the fit, because then every baseline returns the same number."""
    import tempfile
    rng = np.random.default_rng(11)
    tmp = tempfile.mkdtemp()
    rows = []
    sw = [f"S{i}" for i in range(7)]; ct = [f"C{i:02d}" for i in range(40)]
    for q in range(qi("2011Q1"), qi("2021Q4") + 1):
        lab = ql(q); post = q >= qi("2019Q1"); runup = qi("2017Q1") <= q <= qi("2018Q4")
        for ent in ("large", "small"):
            for sc in sw + ct:
                nf = int(rng.uniform(400, 900)); base = 0.30 if sc in sw else 0.10
                lr = np.log(base)
                if sc in sw and post: lr += -0.25
                if sc in sw and runup: lr += 0.20
                n1 = rng.binomial(nf, min(np.exp(lr), 0.95))
                rows.append({"subclass": sc, "group": "software" if sc in sw else "control",
                             "entity_size": ent, "oa_period": lab, "n_first": nf, "n_101": n1,
                             "n_102": int(nf * 0.10), "n_103": int(nf * 0.30),
                             "n_112": int(nf * 0.15)})
    pd.DataFrame(rows).to_csv(os.path.join(tmp, e6.PANEL), index=False)
    # record files the gate needs: produce them with e6 on the same panel
    saved = e6.ANALYSIS_EVENTS
    e6.ANALYSIS_EVENTS = [("2019-01-07", "guidance", "2019 PEG", "cost_event")]
    e6.run(tmp, 8, 4, "2024-12"); e6.ANALYSIS_EVENTS = saved
    run(tmp)
    b = pd.read_csv(os.path.join(tmp, OUT_DIR, "baselines.csv"))
    g = lambda k: b[(b.baseline == k) & (b.method == "two-period DiD") & (b.entity == "large")].coef.iloc[0]
    ok = True
    def ck(c, m):
        nonlocal ok; ok &= bool(c); print(("  PASS " if c else "  FAIL ") + m)
    ck(abs(g("B1") + 0.25) < 0.05, f"B1 recovers the planted -0.25 ({g('B1'):.3f})")
    ck(g("B3") < g("B1") - 0.10, f"B3 ({g('B3'):.3f}) absorbs the run-up and lies below B1")
    ck(abs(g("B1") - g("B3")) > 0.10, "baseline restriction reaches the fit")
    bk = pd.read_csv(os.path.join(tmp, OUT_DIR, "berkheimer.csv"))
    ck(len(bk) == 6, "two Berkheimer cells written")
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=HERE)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest: return selftest()
    if a.run: run(a.root); return 0
    ap.print_help(); return 0


if __name__ == "__main__":
    sys.exit(main())
