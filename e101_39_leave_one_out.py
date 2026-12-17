#!/usr/bin/env python3
"""
e101_39_leave_one_out.py -- the 2019 quarterly estimate with each software subclass dropped (Table B.4.1)

PURPOSE
  Table B.4.1 drops each of the seven software subclasses in turn and re-estimates the
  eight-quarter 2019 Revised PEG cell for large and small entities. Those numbers were first
  computed during the first outside review and saved as
  reviews/e101/R1_check_leave_one_subclass_out.csv, which no pipeline script wrote. This
  script recomputes them from the subclass panel so the table has a source in the pipeline.

LOCKED DESIGN DECISIONS
  1. Estimator and sample are those of the 2019 cell in e101_10 (e101_06's panel and long
     format, eight pre-quarters and four post, offset log(first actions), subclass and
     quarter fixed effects by entity size, CRV1 clustered on subclass).
  2. Dropping a subclass removes it from the panel; the control group is unchanged.
  3. GATE: the full software arm must reproduce e101_oa_estimates.csv to 1e-8 in log points,
     and each dropped-subclass estimate and interval must equal the review file to 0.01
     points. The script stops on FAIL and writes nothing.
  4. Writes e101_check3/leave_one_out.csv (dropped, entity, att_pct, lo_pct, hi_pct).

USAGE  python e101_39_leave_one_out.py
ASCII only.
"""
import csv, importlib.util, os, sys, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
R10 = load("e101_10", "e101_10_randomization_inference.py"); E = R10.E
pc = lambda b: 100 * (np.exp(b) - 1)
REVIEW = os.path.join(HERE, "reviews", "e101", "R1_check_leave_one_subclass_out.csv")


def cell(long, entity):
    d = long[long["entity_size"] == entity]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = E._fit("n_101 ~ treat_post | subclass + q", d, "log_first", {"CRV1": "subclass"})
    b, se = float(m.coef()["treat_post"]), float(m.se()["treat_post"])
    lo, hi = [float(x) for x in m.confint().loc["treat_post"]]
    return b, pc(b), pc(lo), pc(hi)


def main():
    panel = E.load_panel(HERE, "2024-12")
    evq = E.ev_qindex(R10.EVENT)
    sw = sorted(set(panel.loc[panel.group == "software", "subclass"]))
    assert len(sw) == 7, sw
    rec = pd.read_csv(os.path.join(HERE, "e101_oa_estimates.csv"))
    full = E.make_long(panel, "software", evq, R10.PRE, R10.POST)
    for e in ("large", "small"):
        want = float(rec[(rec.date == R10.EVENT) & (rec.arm == "software") & (rec.ground.astype(str) == "101") & (rec.entity == e)].coef.iloc[0])
        if abs(cell(full, e)[0] - want) > 1e-8:
            sys.exit("GATE FAIL: the full arm does not reproduce e101_oa_estimates.csv (%s)" % e)
    out = []
    for k in sw:
        lg = E.make_long(panel[panel.subclass != k], "software", evq, R10.PRE, R10.POST)
        for e in ("large", "small"):
            _, a, lo, hi = cell(lg, e)
            out.append({"dropped": k, "entity": e, "att_pct": a, "lo_pct": lo, "hi_pct": hi})
            print("%s dropped  %-5s %+6.2f%%  [%+6.2f, %+6.2f]" % (k, e, a, lo, hi))
    if os.path.exists(REVIEW):
        ref = {r["dropped"]: r for r in csv.DictReader(open(REVIEW, encoding="utf-8"))}
        for r in out:
            s = "l" if r["entity"] == "large" else "s"
            want = (float(ref[r["dropped"]][r["entity"]]), float(ref[r["dropped"]]["lo_" + s]), float(ref[r["dropped"]]["hi_" + s]))
            got = (r["att_pct"], r["lo_pct"], r["hi_pct"])
            if max(abs(a - b) for a, b in zip(got, want)) > 0.01:
                sys.exit("GATE FAIL: %s %s %s against the review file %s" % (r["dropped"], r["entity"], got, want))
        print("GATE PASS: full arm reproduces e101_oa_estimates.csv; all 14 cells equal the review file to 0.01 points")
    else:
        print("GATE PASS (full arm); the review file is not present, so the second comparison is skipped")
    pd.DataFrame(out).to_csv(os.path.join(HERE, "e101_check3", "leave_one_out.csv"), index=False)
    print("wrote e101_check3/leave_one_out.csv")


if __name__ == "__main__":
    main()
