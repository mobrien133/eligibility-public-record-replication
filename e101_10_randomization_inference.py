#!/usr/bin/env python3
"""
e101_10_randomization_inference.py -- randomization inference for the 2019 Revised PEG
examiner effect (Section 101 paper; outside review R1, point D).

LOCKED DESIGN DECISIONS
  1. Question: with only seven treated software subclasses, is the clustered standard
     error trustworthy? Answer by permutation, which needs no asymptotics in the
     number of treated clusters.
  2. Statistic: the treated-by-post coefficient from the paper's own specification
     (e101_06: Poisson, subclass and quarter fixed effects, exposure offset
     log(first actions), window -8 to +4 quarters), by entity size, as reported.
  3. Placebo draws: the actual treated subclasses of every arm are removed. Seven of
     the never-litigated control subclasses are drawn at random as pseudo-treated and
     the rest are their controls. 2,000 draws, seed 20261117.
  4. Two reference sets, because software subclasses are far larger than a typical
     control: (a) all control subclasses; (b) the 100 control subclasses with the most
     pre-period first actions.
  5. p-value: two-sided, (1 + number of draws with |placebo| >= |actual|) / (1 + draws).
  6. Imports the estimator's own load_panel, make_long, ev_qindex and _fit, so the
     specification cannot drift from the paper's. Needs the pyfixest that e101_06
     needs (0.60.0). Reads e101_panel_oa_subclass.csv; writes two files and nothing else.
USAGE
  python e101_10_randomization_inference.py [--data-dir .] [--draws 2000]
OUTPUT
  e101_ri_peg_draws.csv, e101_ri_peg_summary.txt
ASCII only.
"""
import argparse, importlib.util, os, sys, time, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("e101_06", os.path.join(HERE, "e101_06_estimate_oa.py"))
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)
EVENT = "2019-01-07"; PRE, POST, K, SEED = 8, 4, 7, 20261117


def coef(long, entity):
    d = long[long["entity_size"] == entity]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = E._fit("n_101 ~ treat_post | subclass + q", d, "log_first", {"CRV1": "subclass"})
    return float(m.coef()["treat_post"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=HERE); ap.add_argument("--draws", type=int, default=2000)
    a = ap.parse_args()
    panel = E.load_panel(a.data_dir, "2024-12")
    evq = E.ev_qindex(EVENT)
    out = []
    def say(s=""):
        print(s, flush=True); out.append(s)
    say("e101_10 randomization inference, 2019 Revised PEG, software Section 101 rate")
    actual_long = E.make_long(panel, "software", evq, PRE, POST)
    actual = {e: coef(actual_long, e) for e in ("large", "small")}
    for e in actual:
        say("actual %-5s coef %.4f  (%.1f%%)" % (e, actual[e], 100 * (np.exp(actual[e]) - 1)))
    ctrl = panel[panel["group"] == "control"].copy()
    win = ctrl[(ctrl["q"] >= evq - PRE) & (ctrl["q"] < evq)]
    size = win.groupby("subclass")["n_first"].sum().sort_values(ascending=False)
    sets = {"all_controls": sorted(ctrl["subclass"].unique()), "largest_100": sorted(size.index[:100])}
    sw = panel[panel["group"] == "software"]
    sw_pre = sw[(sw["q"] >= evq - PRE) & (sw["q"] < evq)].groupby("subclass")["n_first"].sum()
    say("pre-period first actions per subclass: software median %d; all controls median %d; largest-100 controls median %d"
        % (sw_pre.median(), size.median(), size.iloc[:100].median()))
    rows = []
    t0 = time.time()
    for name, pool in sets.items():
        rng = np.random.default_rng(SEED)
        base = ctrl[ctrl["subclass"].isin(pool)] if name != "all_controls" else ctrl
        for b in range(a.draws):
            pick = set(rng.choice(pool, size=K, replace=False))
            p = base.copy()
            p["group"] = np.where(p["subclass"].isin(pick), "software", "control")
            long = E.make_long(p, "software", evq, PRE, POST)
            r = {"set": name, "draw": b}
            for e in ("large", "small"):
                try:
                    r[e] = coef(long, e)
                except Exception as exc:
                    r[e] = np.nan
            rows.append(r)
            if (b + 1) % 250 == 0:
                print("  %s draw %d  (%.0f s)" % (name, b + 1, time.time() - t0), flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(a.data_dir, "e101_ri_peg_draws.csv"), index=False)
    say()
    for name in sets:
        d = df[df["set"] == name]
        for e in ("large", "small"):
            x = d[e].dropna().values
            ge = int((np.abs(x) >= abs(actual[e])).sum())
            p = (1 + ge) / (1 + len(x))
            lo, hi = np.percentile(x, [2.5, 97.5])
            say("%-13s %-5s draws %d  failed %d  placebo 2.5%%..97.5%%: %+.1f%% .. %+.1f%%  largest |placebo| %.1f%%  draws >= |actual|: %d  p = %.4f"
                % (name, e, len(x), int(d[e].isna().sum()), 100 * (np.exp(lo) - 1), 100 * (np.exp(hi) - 1),
                   100 * (np.exp(np.abs(x).max()) - 1), ge, p))
    with open(os.path.join(a.data_dir, "e101_ri_peg_summary.txt"), "w") as fh:
        fh.write("\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
