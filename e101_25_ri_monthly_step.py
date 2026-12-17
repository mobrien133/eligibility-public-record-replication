#!/usr/bin/env python3
"""
e101_25_ri_monthly_step.py -- placebo assignment for the dated step at the 2019 Revised
PEG, by month (Section 101 paper, check 3 continued; Michael approved 2026-12-15).

LOCKED DESIGN DECISIONS (fixed before any estimate)
  1. The statistic is the step itself: first actions in February to May 2019 against
     September to December 2018. January 2019 is left out, because the guidance took
     effect on 7 January and January actions straddle it. Eight months in all.
  2. Two versions, by entity size, Poisson with offset log(first actions), clustered on
     subclass, on e101_panel_oa_cohort_month.csv.gz:
       M1  subclass and month fixed effects (the paper's specification, by month);
       M2  M1 plus filing-year-by-arm fixed effects (within filing cohort).
  3. Placebo design is e101_17's and e101_24's: seven pseudo-treated subclasses drawn
     from the size_floor pool (control subclasses with at least as many first actions
     in 2017Q1 to 2018Q4 as the smallest software subclass, taken from the panel of
     record), each estimated against all other control subclasses; real software and
     the other affected arms are left out of placebo panels; 2,000 draws; seed
     20261117; two-sided p = (1 + draws with |placebo| >= |actual|) / (1 + draws).
  4. GATE: the pool must be the 29 subclasses e101_24 used, in the same order, so the
     draws are the same seven-subclass sets.
  5. Writes e101_check3/ri_monthly_draws.csv and ri_monthly_summary.txt. Prints the
     measured seconds per draw after ten draws.
USAGE  python e101_25_ri_monthly_step.py [--draws 2000]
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
CLV = {"CRV1": "subclass"}
PRE_M = [2018 * 12 + k for k in (8, 9, 10, 11)]      # Sep-Dec 2018
POST_M = [2019 * 12 + k for k in (1, 2, 3, 4)]       # Feb-May 2019
FES = {"M1": "subclass + mi", "M2": "subclass + mi + fy_arm"}


def cells(cp, treated_set):
    d = cp[cp.mi.isin(PRE_M + POST_M)].copy()
    d["treated"] = d.subclass.isin(treated_set).astype(int)
    d["fy_arm"] = d.filing_year.astype(str) + "_" + d.treated.astype(str)
    d["treat_post"] = d.treated * d.mi.isin(POST_M).astype(int)
    return d


def coef(d, entity, spec):
    x = d[d.entity_size == entity]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = E._fit("n_101 ~ treat_post | " + FES[spec], x, "log_first", CLV)
    return float(m.coef()["treat_post"]), float(m.se()["treat_post"])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--draws", type=int, default=2000)
    a = ap.parse_args(); os.makedirs(OUT, exist_ok=True)
    out = []
    def say(s=""):
        print(s, flush=True); out.append(s)
    panel = E.load_panel(HERE, "2024-12"); evq = E.ev_qindex(R.EVENT)
    ctrl = panel[panel["group"] == "control"]
    size = ctrl[(ctrl["q"] >= evq - R.PRE) & (ctrl["q"] < evq)].groupby("subclass")["n_first"].sum()
    sw = panel[panel["group"] == "software"]
    floor = int(sw[(sw["q"] >= evq - R.PRE) & (sw["q"] < evq)].groupby("subclass")["n_first"].sum().min())
    pool = sorted(size.index[size >= floor])
    if len(pool) != 29:
        sys.exit("GATE FAIL: pool has %d subclasses, e101_24 used 29" % len(pool))
    say("GATE PASS: size_floor pool of 29 control subclasses, as in e101_24")

    cp = C4.load(HERE)
    sw_set = set(cp.loc[cp.group == "software", "subclass"])
    act = cells(cp, sw_set)
    actual = {}
    for sp in FES:
        for e in ("large", "small"):
            b, se = coef(act, e, sp); actual[(sp, e)] = b
            say("actual %s %-5s %+.1f%% (clustered 95%% CI %+.1f .. %+.1f)" % (
                sp, e, 100 * (np.exp(b) - 1), 100 * (np.exp(b - 1.96 * se) - 1), 100 * (np.exp(b + 1.96 * se) - 1)))
    cpc = cp[cp.group == "control"]
    rng = np.random.default_rng(R.SEED); rows = []; t0 = time.time()
    for k in range(a.draws):
        pick = set(rng.choice(pool, size=R.K, replace=False))
        d = cells(cpc, pick); r = {"draw": k}
        for sp in FES:
            for e in ("large", "small"):
                try:
                    r[f"{sp}_{e}"] = coef(d, e, sp)[0]
                except Exception:
                    r[f"{sp}_{e}"] = np.nan
        rows.append(r)
        if k == 9:
            say("  %.2f s per draw measured; about %.0f min for %d draws"
                % ((time.time() - t0) / 10, (time.time() - t0) / 10 * a.draws / 60, a.draws))
        if (k + 1) % 250 == 0:
            print("  draw %d (%.0f s)" % (k + 1, time.time() - t0), flush=True)
            pd.DataFrame(rows).to_csv(os.path.join(OUT, "ri_monthly_draws.csv"), index=False)
    df = pd.DataFrame(rows); df.to_csv(os.path.join(OUT, "ri_monthly_draws.csv"), index=False)
    say()
    for sp in FES:
        for e in ("large", "small"):
            x = df[f"{sp}_{e}"].dropna().values; ge = int((np.abs(x) >= abs(actual[(sp, e)])).sum())
            lo, hi = np.percentile(x, [2.5, 97.5])
            say("%s %-5s draws %d failed %d  placebo 2.5%%..97.5%%: %+.1f%% .. %+.1f%%  actual %+.1f%%  exceed %d  p = %.4f"
                % (sp, e, len(x), int(df[f"{sp}_{e}"].isna().sum()), 100 * (np.exp(lo) - 1), 100 * (np.exp(hi) - 1),
                   100 * (np.exp(actual[(sp, e)]) - 1), ge, (1 + ge) / (1 + len(x))))
    with open(os.path.join(OUT, "ri_monthly_summary.txt"), "w") as fh:
        fh.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
