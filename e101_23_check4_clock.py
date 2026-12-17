#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_23_check4_clock.py
=======================

Check 4 of the KSR checks for the Section 101 paper: clock and exposure. Reads
e101_panel_oa_cohort_month.csv.gz (built on the PC by e101_22, gate PASS against
the panel of record on 2026-12-15).

--------------------------------------------------------------------------
DESIGN DECISIONS (locked 2026-12-15, before estimation)
--------------------------------------------------------------------------
1. The clock. An application enters the period of its first non-final action.
   The question is whether software and control differ in the time from filing
   to that action, and whether the applications reaching a first action change
   in filing cohort around 2019 differently by arm.
2. LAG. Mean years from filing to first action, by arm and quarter:
   (oa year + (month - 0.5) / 12) - (filing year + 0.5). Filing month is not in
   the panel, so the lag is accurate to about half a year per application; the
   comparison between arms is what is read.
3. ESTIMATES, per entity, Poisson with offset log(first actions), clustered on
   subclass, on the paper's window (2017Q1 to 2020Q1) and the full window
   (2012Q1 to 2020Q1):
     A  the paper's two-period DiD at cell level (subclass, quarter, filing
        year). By the aggregation property of Poisson with fixed effects coarser
        than the cells, A must reproduce e101_oa_estimates.csv to 1e-6 on the
        paper's window. This is the gate.
     B  A plus filing-year-by-arm fixed effects: the effect is identified within
        a filing cohort of an arm, before against after the guidance.
     C  A on applications filed in or before 2016, whose cohorts reach first
        action on both sides of the paper's window.
     D  A on applications whose first action falls in the calendar year 1, or 2,
        after the filing year (lag held fixed; added 2026-12-15 after B).
     B2 B with the post-period split into 2019Q1-Q2 and 2019Q3-2020Q1 (paper's
        window; added 2026-12-15 after the monthly path).
4. MONTHS. Event study by month, 2018-01 to 2019-12, reference 2018-12, both
   entities pooled with subclass^entity and month^entity fixed effects, with and
   without filing-year-by-arm fixed effects. Tests whether the fall is a step in
   January 2019 or a slope.
5. Outputs to e101_check4/: lag_by_quarter.csv, estimates.csv,
   monthly_eventstudy.csv, run_log.txt. Requires pyfixest >= 0.60.

Usage:  python e101_23_check4_clock.py --run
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

PANEL = "e101_panel_oa_cohort_month.csv.gz"
OUT_DIR = "e101_check4"
CLV = {"CRV1": "subclass"}
EVQ = 2019 * 4  # 2019Q1
_LOG = []


def log(m):
    line = f"[{datetime.now():%H:%M:%S}] {m}"
    print(line, flush=True); _LOG.append(line)


def load(root):
    d = pd.read_csv(os.path.join(root, PANEL),
                    dtype={"subclass": str, "group": str, "entity_size": str, "oa_month": str})
    d = d[d.group.isin(["software", "control"]) & d.entity_size.isin(["large", "small"])].copy()
    y = d.oa_month.str[:4].astype(int); m = d.oa_month.str[5:7].astype(int)
    d["mi"] = y * 12 + m - 1
    d["q"] = y * 4 + (m - 1) // 3
    d["treated"] = (d.group == "software").astype(int)
    d["log_first"] = np.log(d.n_first)
    d["fy_arm"] = d.filing_year.astype(str) + "_" + d.treated.astype(str)
    d["lag"] = (y + (m - 0.5) / 12) - (d.filing_year + 0.5)
    return d


def did(sub, fe):
    m = e6._fit(f"n_101 ~ treat_post | {fe}", sub, "log_first", CLV)
    return e6._att(m, "treat_post")


def run(root):
    od = os.path.join(root, OUT_DIR); os.makedirs(od, exist_ok=True)
    d = load(root)
    log(f"panel: {len(d):,} cells, {d.subclass.nunique()} subclasses, filing years "
        f"{d.filing_year.min()}-{d.filing_year.max()}")

    # lag by arm and quarter
    w = d.assign(wl=d.lag * d.n_first)
    lag = (w.groupby(["q", "group"])[["wl", "n_first"]].sum().assign(lag=lambda x: x.wl / x.n_first)
           .lag.unstack("group"))
    lag.index = [f"{q // 4}Q{q % 4 + 1}" for q in lag.index]
    lag["diff_sw_minus_ct"] = lag.software - lag.control
    lag.to_csv(os.path.join(od, "lag_by_quarter.csv"), index_label="quarter")
    for a, b in [("2017Q1", "2018Q4"), ("2019Q1", "2020Q1")]:
        s = lag.loc[a:b]
        log(f"lag {a}-{b}: software {s.software.mean():.2f} y, control {s.control.mean():.2f} y, "
            f"difference {s.diff_sw_minus_ct.mean():+.2f} y")

    # estimates
    rec = pd.read_csv(os.path.join(root, e6.OUT_EST))
    rec = rec[(rec.event == "2019 PEG") & (rec.arm == "software") & (rec.ground.astype(str) == "101")]
    rows = []
    for win, q0 in [("paper 2017Q1", EVQ - 8), ("full 2012Q1", 2012 * 4)]:
        base = d[(d.q >= q0) & (d.q <= EVQ + 4)].copy()
        base["treat_post"] = base.treated * (base.q >= EVQ).astype(int)
        for ent in ("large", "small"):
            sub = base[base.entity_size == ent]
            lagy = sub.oa_month.str[:4].astype(int) - sub.filing_year
            specs = {"A paper": (sub, "subclass + q"),
                     "D first action 1 calendar year after filing": (sub[lagy == 1], "subclass + q"),
                     "D first action 2 calendar years after filing": (sub[lagy == 2], "subclass + q"),
                     "B + filing-year-by-arm FE": (sub, "subclass + q + fy_arm"),
                     "C filed 2016 or earlier": (sub[sub.filing_year <= 2016], "subclass + q")}
            for name, (s, fe) in specs.items():
                att, lo, hi, b, se = did(s, fe)
                rows.append({"window": win, "spec": name, "entity": ent, "att_pct": att, "lo_pct": lo,
                             "hi_pct": hi, "coef": b, "se": se, "n_first": int(s.n_first.sum())})
                if win == "paper 2017Q1" and name == "A paper":
                    dd = abs(b - rec[rec.entity == ent].coef.iloc[0])
                    log(f"gate {ent}: |coef - record| {dd:.1e}")
                    if dd > 1e-6:
                        raise SystemExit("GATE FAIL: cell-level A does not reproduce the record")
    log("GATE PASS")
    base = d[(d.q >= EVQ - 8) & (d.q <= EVQ + 4)].copy()
    for ent in ("large", "small"):
        s = base[base.entity_size == ent].copy()
        s["p1"] = s.treated * s.q.isin([EVQ, EVQ + 1]).astype(int)
        s["p2"] = s.treated * s.q.isin([EVQ + 2, EVQ + 3, EVQ + 4]).astype(int)
        mdl = e6._fit("n_101 ~ p1 + p2 | subclass + q + fy_arm", s, "log_first", CLV)
        for k, lab in [("p1", "B2 2019Q1-Q2"), ("p2", "B2 2019Q3-2020Q1")]:
            b, se = float(mdl.coef()[k]), float(mdl.se()[k])
            rows.append({"window": "paper 2017Q1", "spec": lab, "entity": ent,
                         "att_pct": 100 * (np.exp(b) - 1), "lo_pct": 100 * (np.exp(b - 1.96 * se) - 1),
                         "hi_pct": 100 * (np.exp(b + 1.96 * se) - 1), "coef": b, "se": se,
                         "n_first": int(s.n_first.sum())})
    est = pd.DataFrame(rows); est.to_csv(os.path.join(od, "estimates.csv"), index=False)
    for r in rows:
        log(f"  {r['window']:13s} {r['spec']:45s} {r['entity']:5s} {r['att_pct']:+6.1f}% "
            f"[{r['lo_pct']:+.1f}, {r['hi_pct']:+.1f}]")

    # monthly event study
    lo_m, hi_m, ref = 2018 * 12, 2019 * 12 + 11, 2018 * 12 + 11
    mm = d[(d.mi >= lo_m) & (d.mi <= hi_m)].copy()
    mm["rel"] = mm.mi - (ref + 1)
    out = []
    for name, extra in [("months", ""), ("months + filing-year-by-arm FE", " + fy_arm^entity_size")]:
        es = e6._fit(f"n_101 ~ i(rel, treated, ref=-1) | subclass^entity_size + mi^entity_size{extra}",
                     mm, "log_first", CLV)
        for t, b in es.coef().items():
            r = e6._parse_rel(t)
            if r is None or "treated" not in t:
                continue
            se = float(es.se()[t])
            out.append({"spec": name, "rel_month": r, "month": f"{(ref + 1 + r) // 12}-{(ref + 1 + r) % 12 + 1:02d}",
                        "coef": b, "se": se, "att_pct": 100 * (np.exp(b) - 1)})
    mes = pd.DataFrame(out).sort_values(["spec", "rel_month"])
    mes.to_csv(os.path.join(od, "monthly_eventstudy.csv"), index=False)
    for name in mes.spec.unique():
        s = mes[mes.spec == name].set_index("rel_month").coef
        log(f"{name}: Nov 2018 {s.get(-2, np.nan):+.3f}, Jan 2019 {s.get(0, np.nan):+.3f}, "
            f"Feb {s.get(1, np.nan):+.3f}, mean Jan-Dec 2019 {s[s.index >= 0].mean():+.3f}, "
            f"mean Jan-Oct 2018 {s[s.index <= -3].mean():+.3f}")

    with open(os.path.join(od, "run_log.txt"), "w") as fh:
        import pyfixest as pf
        fh.write(f"pyfixest {pf.__version__}, pandas {pd.__version__}, numpy {np.__version__}\n")
        fh.write("\n".join(_LOG) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=HERE)
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args(argv)
    if a.run:
        run(a.root)
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
