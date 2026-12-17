#!/usr/bin/env python3
"""
e101_34_export_monthly_honestdid.py -- exports the monthly event-study paths of check 4
for a sensitivity analysis targeted at the dated step (outside review R2, Major 2;
Michael approved 2026-12-16). The R side is e101_35_honestdid_monthly.R (PC).

LOCKED DESIGN DECISIONS (fixed before any sensitivity result)
  1. Paths: e101_23's two monthly event studies, first actions January 2018 to December
     2019, reference December 2018, both entity sizes pooled with subclass-by-entity and
     month-by-entity fixed effects; "m1" as e101_23 "months", "m2" adding
     filing-year-by-arm-by-entity effects. Eleven leads (January to November 2018) and
     twelve post months (January to December 2019).
  2. Target: the average of February to May 2019 (post months 2 to 5), the months the
     placebo statistic of e101_25 uses; January is left out because the guidance took
     effect on 7 January. Exported as the weight column w of the betahat file.
  3. Restriction and conventions as e101_21: relative magnitudes, breakdown by bisection
     to 0.01, robust interval at Mbar = 1.
  4. GATE: every exported coefficient equals e101_check4/monthly_eventstudy.csv to 1e-10.
  5. Writes e101_honestdid_monthly/betahat_<tag>.csv (rel, beta, w) and sigma_<tag>.csv,
     tags monthly_m1_febmay and monthly_m2_febmay, and prints the target estimate each
     tag should return in R.
USAGE  python e101_34_export_monthly_honestdid.py
ASCII only.
"""
import importlib.util, os, sys
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
C4 = load("e101_23", "e101_23_check4_clock.py"); e6 = C4.e6
OUT = os.path.join(HERE, "e101_honestdid_monthly")
SPECS = {"m1": ("months", ""), "m2": ("months + filing-year-by-arm FE", " + fy_arm^entity_size")}


def main():
    d = C4.load(HERE)
    lo_m, hi_m, ref = 2018 * 12, 2019 * 12 + 11, 2018 * 12 + 11
    mm = d[(d.mi >= lo_m) & (d.mi <= hi_m)].copy(); mm["rel"] = mm.mi - (ref + 1)
    rec = pd.read_csv(os.path.join(HERE, "e101_check4", "monthly_eventstudy.csv"))
    os.makedirs(OUT, exist_ok=True)
    for key, (name, extra) in SPECS.items():
        es = e6._fit(f"n_101 ~ i(rel, treated, ref=-1) | subclass^entity_size + mi^entity_size{extra}",
                     mm, "log_first", C4.CLV)
        names = [t for t in es.coef().index if e6._parse_rel(t) is not None and "treated" in t]
        rels = [e6._parse_rel(t) for t in names]
        o = np.argsort(rels); names = [names[i] for i in o]; rels = np.array([rels[i] for i in o])
        allnames = list(es._coefnames); idx = [allnames.index(t) for t in names]
        beta = np.array([es.coef()[t] for t in names]); V = np.asarray(es._vcov)[np.ix_(idx, idx)]
        r = rec[rec.spec == name].set_index("rel_month").coef
        gap = max(abs(beta[i] - r[rels[i]]) for i in range(len(rels)))
        if gap > 1e-10 or len(rels) != len(r):
            sys.exit("GATE FAIL %s: max difference %.2e" % (key, gap))
        assert (rels < 0).sum() == 11 and (rels >= 0).sum() == 12
        w = np.where((rels >= 1) & (rels <= 4), 0.25, 0.0)
        tag = "monthly_%s_febmay" % key
        pd.DataFrame({"rel": rels, "beta": beta, "w": w}).to_csv(os.path.join(OUT, "betahat_%s.csv" % tag), index=False)
        pd.DataFrame(V).to_csv(os.path.join(OUT, "sigma_%s.csv" % tag), index=False)
        theta = float((w * beta).sum())
        print("GATE PASS %s (max difference %.1e); %s target, Feb-May 2019 average: %+.1f%%"
              % (key, gap, tag, 100 * (np.exp(theta) - 1)))


if __name__ == "__main__":
    main()
