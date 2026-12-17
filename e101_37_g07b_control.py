#!/usr/bin/env python3
"""
e101_37_g07b_control.py -- how far the headline examiner cells move when G07B joins the
control group (outside review R2, taxonomy; Michael's decision of 2026-12-16 to measure
before deciding on a rerun).

Why: e101_00 credits every subclass a case lists with every patent the case lists. Under
patent-level CPC (Google Patents, read 2026-12-16), none of the seven Secured Mail
Solutions patents carries G07B, so G07B fails the three-patent rule and belongs in the
control group, not in the other-affected arm.

Cells, each estimated twice, as recorded and with G07B relabelled control:
  q8     2019 software s.101, per entity, eight-quarter pre-period, four post quarters
         (e101_06's specification; e101_10's coef)
  path   the pooled event-study path, post-period mean (the HonestDiD target)
  m1/m2  the monthly step, Feb-May 2019 against Sep-Dec 2018 (e101_25's coef)
GATE: the recorded run reproduces e101_oa_estimates.csv (q8) and
e101_check3/ri_monthly_summary.txt (m1, m2). Writes e101_check3/g07b_control.csv.
USAGE  python e101_37_g07b_control.py
ASCII only.
"""
import importlib.util, os, re, sys, tempfile, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
R10 = load("e101_10", "e101_10_randomization_inference.py"); E = R10.E
R25 = load("e101_25", "e101_25_ri_monthly_step.py"); C4 = R25.C4
pc = lambda b: 100 * (np.exp(b) - 1)


def quarterly(panel):
    evq = E.ev_qindex(R10.EVENT); lg = E.make_long(panel, "software", evq, R10.PRE, R10.POST)
    out = {"q8_%s" % e: R10.coef(lg, e) for e in ("large", "small")}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        es = E._fit("n_101 ~ i(rel, treated, ref=-1) | subclass^entity_size + q^entity_size", lg, "log_first", {"CRV1": "subclass"})
    post = [b for t, b in es.coef().items() if "treated" in t and (E._parse_rel(t) or -1) >= 0]
    out["path"] = float(np.mean(post))
    return out


def monthly(cp):
    sw = set(cp.loc[cp.group == "software", "subclass"]); d = R25.cells(cp, sw)
    return {"%s_%s" % (sp.lower(), e): R25.coef(d, e, sp)[0] for sp in R25.FES for e in ("large", "small")}


def main():
    raw = pd.read_csv(os.path.join(HERE, E.PANEL), dtype={"subclass": str, "group": str, "entity_size": str, "oa_period": str})
    assert set(raw.loc[raw.subclass == "G07B", "group"]) == {"other_affected"}
    cm = pd.read_csv(os.path.join(HERE, C4.PANEL), dtype={"subclass": str, "group": str, "entity_size": str, "oa_month": str})
    res = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, relabel in (("recorded", False), ("G07B in control", True)):
            r = raw.copy(); c = cm.copy()
            if relabel:
                r.loc[r.subclass == "G07B", "group"] = "control"; c.loc[c.subclass == "G07B", "group"] = "control"
            r.to_csv(os.path.join(tmp, E.PANEL), index=False); c.to_csv(os.path.join(tmp, C4.PANEL), index=False)
            panel = E.load_panel(tmp, "2024-12")
            res[name] = {**quarterly(panel), **monthly(C4.load(tmp))}
    rec = pd.read_csv(os.path.join(HERE, "e101_oa_estimates.csv"))
    for e in ("large", "small"):
        want = float(rec[(rec.date == R10.EVENT) & (rec.arm == "software") & (rec.ground.astype(str) == "101") & (rec.entity == e)].coef.iloc[0])
        if abs(res["recorded"]["q8_%s" % e] - want) > 1e-8:
            sys.exit("GATE FAIL q8 %s" % e)
    ms = open(os.path.join(HERE, "e101_check3", "ri_monthly_summary.txt")).read()
    for sp in ("M1", "M2"):
        for e in ("large", "small"):
            m = re.search(r"actual %s %-5s ([+-]\d+\.\d)%%" % (sp, e), ms)
            if abs(pc(res["recorded"]["%s_%s" % (sp.lower(), e)]) - float(m.group(1))) > 0.05:
                sys.exit("GATE FAIL %s %s" % (sp, e))
    print("GATE PASS: the recorded run reproduces e101_oa_estimates.csv and e101_25")
    rows = []
    for k in res["recorded"]:
        a, b = pc(res["recorded"][k]), pc(res["G07B in control"][k])
        rows.append({"cell": k, "recorded_pct": a, "g07b_control_pct": b, "change_pts": b - a})
        print("%-10s recorded %+6.2f%%   G07B in control %+6.2f%%   change %+5.2f points" % (k, a, b, b - a))
    pd.DataFrame(rows).to_csv(os.path.join(HERE, "e101_check3", "g07b_control.csv"), index=False)


if __name__ == "__main__":
    main()
