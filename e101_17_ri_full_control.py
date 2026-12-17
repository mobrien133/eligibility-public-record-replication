#!/usr/bin/env python3
"""
e101_17_ri_full_control.py -- placebo-assignment check for the 2019 Revised PEG examiner
effect with the control group held fixed (outside review R3, section 4.2).

LOCKED DESIGN DECISIONS
  1. R3's objection to e101_10 and e101_11: the actual estimate compares software with
     ALL control subclasses, but a restricted-pool placebo compared its pseudo-treated
     set only with the other subclasses inside the pool. So the pool changed the
     comparison group as well as the assignment. The objection is correct.
  2. Here the pool restricts only WHICH control subclasses may be drawn as
     pseudo-treated. Every placebo is estimated against all remaining control
     subclasses, as the actual estimate is. Statistic, draws (2,000), seed and p-value
     are e101_10's.
  3. Pools: size_floor (controls at least as large as the smallest software subclass),
     the largest 25, 50, 100, 200, 400. The all-controls pool already had this design
     in e101_10 and is not rerun.
  4. These are sensitivity diagnostics. Treatment was not randomly assigned among
     subclasses, so the p-values carry no design-based guarantee, and the paper says so.
USAGE  python e101_17_ri_full_control.py [--pools a,b] [--draws 2000]
OUTPUT e101_ri_fullctrl_draws_<pools>.csv, e101_ri_fullctrl_summary_<pools>.txt
ASCII only.
"""
import argparse, importlib.util, os, time
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("e101_10", os.path.join(HERE, "e101_10_randomization_inference.py"))
R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)
E = R.E


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=2000)
    ap.add_argument("--pools", default="size_floor,top25,top50,top100,top200,top400")
    a = ap.parse_args()
    out = []
    def say(s=""):
        print(s, flush=True); out.append(s)
    panel = E.load_panel(HERE, "2024-12"); evq = E.ev_qindex(R.EVENT)
    actual_long = E.make_long(panel, "software", evq, R.PRE, R.POST)
    actual = {e: R.coef(actual_long, e) for e in ("large", "small")}
    ctrl = panel[panel["group"] == "control"].copy()
    win = ctrl[(ctrl["q"] >= evq - R.PRE) & (ctrl["q"] < evq)]
    size = win.groupby("subclass")["n_first"].sum().sort_values(ascending=False)
    sw = panel[panel["group"] == "software"]
    floor = int(sw[(sw["q"] >= evq - R.PRE) & (sw["q"] < evq)].groupby("subclass")["n_first"].sum().min())
    sets = {}
    for name in a.pools.split(","):
        sets[name] = sorted(size.index[size >= floor]) if name == "size_floor" else sorted(size.index[:int(name[3:])])
        say("pool %-10s %4d subclasses eligible to be pseudo-treated; comparison group: all other controls" % (name, len(sets[name])))
    rows = []; t0 = time.time()
    for name, pool in sets.items():
        rng = np.random.default_rng(R.SEED)
        for b in range(a.draws):
            pick = set(rng.choice(pool, size=R.K, replace=False))
            p = ctrl.copy()
            p["group"] = np.where(p["subclass"].isin(pick), "software", "control")
            long = E.make_long(p, "software", evq, R.PRE, R.POST)
            r = {"set": name, "draw": b}
            for e in ("large", "small"):
                try:
                    r[e] = R.coef(long, e)
                except Exception:
                    r[e] = np.nan
            rows.append(r)
            if (b + 1) % 500 == 0:
                print("  %s draw %d  (%.0f s)" % (name, b + 1, time.time() - t0), flush=True)
    df = pd.DataFrame(rows); tag = a.pools.replace(",", "_")
    df.to_csv(os.path.join(HERE, "e101_ri_fullctrl_draws_%s.csv" % tag), index=False)
    say()
    for name in sets:
        d = df[df["set"] == name]
        for e in ("large", "small"):
            x = d[e].dropna().values; ge = int((np.abs(x) >= abs(actual[e])).sum())
            lo, hi = np.percentile(x, [2.5, 97.5])
            say("%-10s %-5s draws %d failed %d  placebo 2.5%%..97.5%%: %+.1f%% .. %+.1f%%  exceed %d  p = %.4f"
                % (name, e, len(x), int(d[e].isna().sum()), 100 * (np.exp(lo) - 1), 100 * (np.exp(hi) - 1), ge, (1 + ge) / (1 + len(x))))
    open(os.path.join(HERE, "e101_ri_fullctrl_summary_%s.txt" % tag), "w").write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
