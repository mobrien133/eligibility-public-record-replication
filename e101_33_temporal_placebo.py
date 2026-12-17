#!/usr/bin/env python3
"""
e101_33_temporal_placebo.py -- temporal placebo for the dated step at the 2019 Revised
PEG (outside review R2, Major 2; Michael approved 2026-12-16).

LOCKED DESIGN DECISIONS (fixed before any estimate)
  1. Statistic: e101_25's step, unchanged. Software against all control subclasses,
     Poisson with offset log(first actions), clustered on subclass, on
     e101_panel_oa_cohort_month.csv.gz; M1 subclass and month fixed effects, M2 adding
     filing-year-by-arm fixed effects; large and small entities.
  2. The actual step compares the four months before January 2019 with the four months
     after it, January left out. A placebo date T moves that comparison: months T-4 to
     T-1 against T+1 to T+4, T left out.
  3. Annual placebo (primary): T is January of every year whose nine months lie in the
     panel, 2013 to 2021, except 2019. These hold the calendar months fixed, so the
     fiscal-year turn and any seasonal pattern sit in every comparison alike.
  4. Rolling placebo (secondary): T is every month whose nine months lie in the panel
     (2012-05 to 2021-08) except those whose span contains January 2019. Spans overlap,
     so the rolling dates are not independent; they describe how often a step this size
     occurs at any date. Dates whose span contains another agency action of the ledger
     are flagged, not dropped.
  5. For each set: the actual estimate, the placebo estimates, and the share of placebo
     dates whose |estimate| is at least |actual|, with (1 + count) / (1 + dates). Both
     are in log points (the Poisson coefficient), not in percent.
  8. Added 2026-12-17 (outside review R3): the court decisions of the ledger in the panel
     years are flagged too (column court_in_span), and the summary reports two screens,
     spans clear of agency actions (the screen first reported, 48 dates) and spans clear
     of every action in the ledger, courts included. Estimates are unchanged. The
     overlapping rolling dates give an empirical exceedance fraction, not a calibrated
     p-value.
  6. GATE: at T = January 2019 the script must reproduce e101_25's actual M1 and M2
     estimates (e101_check3/ri_monthly_summary.txt) to 0.05 points.
  7. Writes e101_check3/temporal_placebo.csv and temporal_placebo_summary.txt.
USAGE  python e101_33_temporal_placebo.py
ASCII only.
"""
import importlib.util, os, re, sys, time, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
R = load("e101_10", "e101_10_randomization_inference.py"); E = R.E
C4 = load("e101_23", "e101_23_check4_clock.py")
OUT = os.path.join(HERE, "e101_check3")
CLV = {"CRV1": "subclass"}
FES = {"M1": "subclass + mi", "M2": "subclass + mi + fy_arm"}
OTHER = {"2014-06": "June 2014 instructions", "2014-12": "2014 Interim Guidance", "2015-07": "July 2015 update",
         "2016-05": "Enfish memorandum", "2016-11": "November 2016 memorandum", "2018-04": "Berkheimer Memorandum",
         "2019-10": "October 2019 update"}
COURTS = {"2012-03": "Mayo", "2013-06": "Myriad", "2014-06": "Alice", "2016-05": "Enfish", "2016-09": "McRO",
          "2018-02": "Berkheimer and Aatrix", "2020-07": "American Axle (modified opinion)"}
mi = lambda y, m: y * 12 + (m - 1)
lab = lambda k: "%d-%02d" % (k // 12, k % 12 + 1)


def cells(cp, sw_set, T):
    pre, post = [T - 4, T - 3, T - 2, T - 1], [T + 1, T + 2, T + 3, T + 4]
    d = cp[cp.mi.isin(pre + post)].copy()
    d["treated"] = d.subclass.isin(sw_set).astype(int)
    d["fy_arm"] = d.filing_year.astype(str) + "_" + d.treated.astype(str)
    d["treat_post"] = d.treated * d.mi.isin(post).astype(int)
    return d


def coef(d, entity, spec):
    x = d[d.entity_size == entity]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = E._fit("n_101 ~ treat_post | " + FES[spec], x, "log_first", CLV)
    return float(m.coef()["treat_post"])


def main():
    os.makedirs(OUT, exist_ok=True); out = []
    def say(s=""):
        print(s, flush=True); out.append(s)
    cp = C4.load(HERE)
    cp = cp[cp.group.isin(["software", "control"])]
    sw_set = set(cp.loc[cp.group == "software", "subclass"])
    lo, hi = int(cp.mi.min()), int(cp.mi.max())
    T19 = mi(2019, 1)
    rec = open(os.path.join(OUT, "ri_monthly_summary.txt")).read()
    actual = {}
    d = cells(cp, sw_set, T19)
    for sp in FES:
        for e in ("large", "small"):
            actual[(sp, e)] = coef(d, e, sp)
            m = re.search(r"actual %s %-5s ([+-]\d+\.\d)%%" % (sp, e), rec)
            if m is None or abs(100 * (np.exp(actual[(sp, e)]) - 1) - float(m.group(1))) > 0.05:
                sys.exit("GATE FAIL at %s %s" % (sp, e))
    say("GATE PASS: January 2019 reproduces e101_25's actual estimates")
    annual = [mi(y, 1) for y in range(2013, 2022) if y != 2019 and lo <= mi(y, 1) - 4 and mi(y, 1) + 4 <= hi]
    rolling = [T for T in range(lo + 4, hi - 3) if not (T - 4 <= T19 <= T + 4)]
    rows, t0 = [], time.time()
    for T in sorted(set(annual) | set(rolling)):
        d = cells(cp, sw_set, T)
        flag = [v for k, v in OTHER.items() if T - 4 <= mi(int(k[:4]), int(k[5:])) <= T + 4]
        cflag = [v for k, v in COURTS.items() if T - 4 <= mi(int(k[:4]), int(k[5:])) <= T + 4]
        r = {"date": lab(T), "annual": T in annual, "other_action_in_span": "; ".join(flag), "court_in_span": "; ".join(cflag)}
        for sp in FES:
            for e in ("large", "small"):
                try:
                    r["%s_%s" % (sp, e)] = coef(d, e, sp)
                except Exception:
                    r["%s_%s" % (sp, e)] = np.nan
        rows.append(r)
        if len(rows) == 5:
            say("  %.1f s per date measured; %d dates" % ((time.time() - t0) / 5, len(set(annual) | set(rolling))))
    df = pd.DataFrame(rows); df.to_csv(os.path.join(OUT, "temporal_placebo.csv"), index=False)
    pc = lambda b: 100 * (np.exp(b) - 1)
    for name, sel in (("annual (January of 2013-2018, 2020, 2021)", df.annual), ("rolling (every month, spans clear of Jan 2019)", df.date.notna()),
                      ("rolling, spans clear of agency actions", df.other_action_in_span == ""),
                      ("rolling, spans clear of every ledger action", (df.other_action_in_span == "") & (df.court_in_span == ""))):
        say(); say(name + ": %d dates" % int(sel.sum()))
        for sp in FES:
            for e in ("large", "small"):
                x = df.loc[sel, "%s_%s" % (sp, e)].dropna().values; a = actual[(sp, e)]
                ge = int((np.abs(x) >= abs(a)).sum())
                say("  %s %-5s actual %+.1f%%  placebo min %+.1f%% max %+.1f%%  largest |placebo| %.1f%%  "
                    "dates with |placebo| >= |actual| %d of %d  p = %.3f"
                    % (sp, e, pc(a), pc(x.min()), pc(x.max()), max(abs(pc(x.min())), abs(pc(x.max()))), ge, len(x), (1 + ge) / (1 + len(x))))
    say(); say("annual dates, percent:")
    for _, r in df[df.annual].iterrows():
        say("  %s  M1 %+.1f / %+.1f   M2 %+.1f / %+.1f  %s" % (r.date, pc(r.M1_large), pc(r.M1_small), pc(r.M2_large), pc(r.M2_small), r.other_action_in_span))
    open(os.path.join(OUT, "temporal_placebo_summary.txt"), "w").write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
