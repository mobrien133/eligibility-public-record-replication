#!/usr/bin/env python3
"""
e101_24_ri_checks.py -- check 3 of the KSR checks for the Section 101 paper: few policy
units. Placebo assignment for the statistics the revised paper rests on.

LOCKED DESIGN DECISIONS (2026-12-15)
  1. Exposure varies across seven software subclasses at one date, so the clustered
     standard error leans on seven treated clusters. With so few treated units a wild
     cluster bootstrap is unreliable as well (MacKinnon and Webb), so the check is the
     paper's own placebo assignment, extended to the revised statistics. It carries no
     design-based guarantee, because treatment was not randomly assigned.
  2. Design is e101_17's: seven control subclasses drawn as pseudo-treated from the
     rule-based size_floor pool (controls with at least as many pre-period first
     actions as the smallest software subclass), each placebo estimated against all
     other control subclasses; 2,000 draws; seed 20261117; two-sided
     p = (1 + draws with |placebo| >= |actual|) / (1 + draws), by entity size.
  3. Statistics:
       S1 the paper's window (-8 to +4). GATE: the first 50 draws must equal
          e101_ri_fullctrl_draws_size_floor_top25_top50.csv to 1e-9.
       S2 the full lead window from 2012Q1 (-28 to +4), same specification.
       S3 the within-cohort step: on e101_panel_oa_cohort_month.csv.gz, the paper's
          window, filing-year-by-arm fixed effects, the coefficient on treated x
          (2019Q1 or 2019Q2), with treated x (2019Q3 to 2020Q1) as a second term
          (e101_23's B2). The arm in the fixed effect follows the placebo assignment.
  4. Writes e101_check3/ri_draws.csv, e101_check3/ri_summary.txt. Prints the measured
     seconds per draw after the first ten draws of each statistic.
USAGE  python e101_24_ri_checks.py [--draws 2000] [--stats S1,S2,S3]
ASCII only.
"""
import argparse, importlib.util, os, sys, time, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
R = load("e101_10", "e101_10_randomization_inference.py"); E = R.E
C4 = load("e101_23", "e101_23_check4_clock.py")
OUT = os.path.join(HERE, "e101_check3")
RECORD = "e101_ri_fullctrl_draws_size_floor_top25_top50.csv"
CLV = {"CRV1": "subclass"}


def fit_p1(cells, entity):
    d = cells[cells.entity_size == entity]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = E._fit("n_101 ~ p1 + p2 | subclass + q + fy_arm", d, "log_first", CLV)
    return float(m.coef()["p1"])


def cohort_cells(cp, treated_set, evq):
    d = cp[(cp.q >= evq - 8) & (cp.q <= evq + 4)].copy()
    d["treated"] = d.subclass.isin(treated_set).astype(int)
    d["fy_arm"] = d.filing_year.astype(str) + "_" + d.treated.astype(str)
    d["p1"] = d.treated * d.q.isin([evq, evq + 1]).astype(int)
    d["p2"] = d.treated * d.q.isin([evq + 2, evq + 3, evq + 4]).astype(int)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=2000); ap.add_argument("--stats", default="S1,S2,S3")
    a = ap.parse_args(); os.makedirs(OUT, exist_ok=True)
    out = []
    def say(s=""):
        print(s, flush=True); out.append(s)
    panel = E.load_panel(HERE, "2024-12"); evq = E.ev_qindex(R.EVENT)
    ctrl = panel[panel["group"] == "control"].copy()
    win = ctrl[(ctrl["q"] >= evq - R.PRE) & (ctrl["q"] < evq)]
    size = win.groupby("subclass")["n_first"].sum()
    sw = panel[panel["group"] == "software"]
    floor = int(sw[(sw["q"] >= evq - R.PRE) & (sw["q"] < evq)].groupby("subclass")["n_first"].sum().min())
    pool = sorted(size.index[size >= floor])
    say("pool size_floor: %d control subclasses eligible; comparison group: all other controls" % len(pool))
    say("policy units: %d software subclasses, one date (2019Q1)" % sw.subclass.nunique())

    cp_all = C4.load(HERE)
    cp_ctrl = cp_all[cp_all.group == "control"]
    pre_full = evq - 2012 * 4
    stats = a.stats.split(",")
    actual = {}
    for st in stats:
        for e in ("large", "small"):
            if st == "S1":
                actual[(st, e)] = R.coef(E.make_long(panel, "software", evq, R.PRE, R.POST), e)
            elif st == "S2":
                actual[(st, e)] = R.coef(E.make_long(panel, "software", evq, pre_full, R.POST), e)
            else:
                sw_set = set(cp_all.loc[cp_all.group == "software", "subclass"])
                actual[(st, e)] = fit_p1(cohort_cells(cp_all, sw_set, evq), e)
            say("actual %s %-5s %+.4f (%+.1f%%)" % (st, e, actual[(st, e)], 100 * (np.exp(actual[(st, e)]) - 1)))
    chk = pd.read_csv(os.path.join(HERE, "e101_check4", "estimates.csv"))
    for e in ("large", "small"):
        if "S3" in stats:
            ref = chk[(chk.spec == "B2 2019Q1-Q2") & (chk.entity == e)].coef.iloc[0]
            if abs(ref - actual[("S3", e)]) > 1e-9:
                sys.exit("S3 actual does not match e101_check4/estimates.csv")

    rows = []; rec = pd.read_csv(os.path.join(HERE, RECORD)); rec = rec[rec.set == "size_floor"].set_index("draw")
    for st in stats:
        rng = np.random.default_rng(R.SEED); t0 = time.time()
        for b in range(a.draws):
            pick = set(rng.choice(pool, size=R.K, replace=False))
            r = {"stat": st, "draw": b}
            for e in ("large", "small"):
                try:
                    if st in ("S1", "S2"):
                        p = ctrl.copy(); p["group"] = np.where(p["subclass"].isin(pick), "software", "control")
                        r[e] = R.coef(E.make_long(p, "software", evq, R.PRE if st == "S1" else pre_full, R.POST), e)
                    else:
                        r[e] = fit_p1(cohort_cells(cp_ctrl, pick, evq), e)
                except Exception:
                    r[e] = np.nan
            rows.append(r)
            if st == "S1" and b < 50:
                for e in ("large", "small"):
                    if abs(r[e] - rec.loc[b, e]) > 1e-9:
                        sys.exit("GATE FAIL: S1 draw %d %s differs from the record" % (b, e))
                if b == 49:
                    say("GATE PASS: S1 draws 0-49 equal the recorded e101_17 draws")
            if b == 9:
                say("  %s: %.2f s per draw measured; about %.0f min for %d draws"
                    % (st, (time.time() - t0) / 10, (time.time() - t0) / 10 * a.draws / 60, a.draws))
            if (b + 1) % 250 == 0:
                print("  %s draw %d (%.0f s)" % (st, b + 1, time.time() - t0), flush=True)
        pd.DataFrame(rows).to_csv(os.path.join(OUT, "ri_draws.csv"), index=False)
    df = pd.DataFrame(rows)
    say()
    for st in stats:
        d = df[df.stat == st]
        for e in ("large", "small"):
            x = d[e].dropna().values; ge = int((np.abs(x) >= abs(actual[(st, e)])).sum())
            lo, hi = np.percentile(x, [2.5, 97.5])
            say("%s %-5s draws %d failed %d  placebo 2.5%%..97.5%%: %+.1f%% .. %+.1f%%  actual %+.1f%%  exceed %d  p = %.4f"
                % (st, e, len(x), int(d[e].isna().sum()), 100 * (np.exp(lo) - 1), 100 * (np.exp(hi) - 1),
                   100 * (np.exp(actual[(st, e)]) - 1), ge, (1 + ge) / (1 + len(x))))
    with open(os.path.join(OUT, "ri_summary.txt"), "w") as fh:
        fh.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
