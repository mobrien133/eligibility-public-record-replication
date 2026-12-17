#!/usr/bin/env python3
"""
e101_irle_tables.py -- the rows of Tables B.1 and B.4.3 to B.4.6, built from the output files.

The number checker (e101_irle_number_check.py) ledgers every row these functions return,
so each table row in the manuscript must equal a row built here from the files of record.
Moved here unchanged from the edit scripts that first wrote the tables, so the checker
no longer imports edit scripts. Reads only; writes nothing.
"""
import csv, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
M = "\u2212"


def rd(*p):
    return list(csv.DictReader(open(os.path.join(ROOT, *p), encoding="utf-8")))


def pc(x, nd=1):
    v = float(x)
    return (M if round(v, nd) < 0 else "+") + ("%." + str(nd) + "f") % abs(v)


def ci(a, b):
    return "[%s, %s]" % (pc(a), pc(b))


B1_EVENTS = [("2010-06-28", "*Bilski* (2010)", "court"), ("2012-03-20", "*Mayo* (2012)", "court"),
             ("2013-06-13", "*Myriad* (2013)", "court"), ("2014-06-25", "2014 tightening (Jun instr.)", "guidance"),
             ("2014-12-16", "2014 IEG (Dec, robustness)", "guidance"), ("2016-05-12", "*Enfish* (2016)", "court"),
             ("2018-02-08", "*Berkheimer* (2018)", "court"), ("memo", "Berkheimer Memorandum (2018)", "guidance"),
             ("2019-01-07", "**2019 Revised PEG**", "guidance"), ("2020-07-31", "*American Axle* (2020)", "court"),
             ("2024-07-17", "2024 AI Update", "guidance")]
FROM_2012 = {"2013-06-13": ("courts", "myriad_complete"), "2014-06-25": ("courts", "june_complete"),
             "2016-05-12": ("courts", "enfish_complete"), "2018-02-08": ("courts", "berkheimer_complete"),
             "memo": ("courts", "berkheimer_complete"), "2019-01-07": ("checks", "peg_full_2012"),
             "2020-07-31": ("courts", "american_complete")}


def table_b1():
    est = {(r["date"], r["entity"]): r for r in rd("e101_oa_estimates.csv")
           if r["arm"] == "software" and r["ground"] == "101"}
    for r in rd("e101_six_checks", "berkheimer.csv"):
        if r["cell"] == "berkheimer_memo" and r["entity"] in ("large", "small"):
            est[("memo", r["entity"])] = r
    bis = {r["date"]: r for r in rd("e101_breakdown_bisect.csv") if r["margin"] == "oa" and r["arm"] == "software"}
    hd = {"courts": {r["tag"]: r for r in rd("e101_courts_honestdid.csv")},
          "checks": {r["tag"]: r for r in rd("e101_checks_honestdid.csv")}}
    bis["memo"] = hd["checks"]["berkheimer_memo"]
    assert bis["2019-01-07"]["breakdown"] == hd["checks"]["peg_from_2017Q1"]["breakdown"]
    b = lambda r: "NA" if r["status"] != "value" else "%.2f" % float(r["breakdown"])
    t = ["| Event | Type | ATT large | 95% CI large | ATT small | 95% CI small | Breakdown M̄, eight quarters | Breakdown M̄, from 2012 |",
         "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for d, lab, kind in B1_EVENTS:
        L, S = est[(d, "large")], est[(d, "small")]
        f12 = b(hd[FROM_2012[d][0]][FROM_2012[d][1]]) if d in FROM_2012 else "n.r."
        t.append("| %s | %s | %s%% | %s | %s%% | %s | %s | %s |" % (
            lab, kind, pc(L["att_pct"]), ci(L["lo_pct"], L["hi_pct"]), pc(S["att_pct"]), ci(S["lo_pct"], S["hi_pct"]),
            b(bis[d]), f12))
    return t




def tables_b4():
    """Rows of Tables B.4.3 to B.4.6, built from the output files; the checker ledgers every row."""
    import csv
    rd = lambda *p: list(csv.DictReader(open(os.path.join(ROOT, *p), encoding="utf-8")))
    pc = lambda x, sign=True: ((M if float(x) < 0 else ("+" if sign else "")) + "%.1f" % abs(float(x)))
    # B.4.3: both windows
    pw = {r["tag"]: r for r in rd("e101_fd_honestdid.csv")}
    fw = {r["tag"]: r for r in rd("e101_constructions_fullwindow_honestdid.csv")}
    lab = [("loo_none", "Main construction"), ("fd_uncond", "All first dispositions as the denominator"),
           ("fd_cond", "First non-final actions, rebuilt from the transaction record")] + \
          [("loo_%s" % k, "%s dropped" % k) for k in ("G06F", "G06K", "G06N", "G06T", "H04L", "H04M", "H04W")] + \
          [("tax_frozen", "Taxonomy from decisions before January 7, 2019"),
           ("tax_strict_control", "19 lightly litigated subclasses removed from the control group"),
           ("tax_frozen_strict", "Both of the two preceding"), ("primary_cpc", "Each application in its primary subclass only"),
           ("primary_strict", "Primary subclass only, 19 subclasses removed from the control group")]
    iv = lambda r: "[%s%%, %s%%]" % (pc(r["lb_pct_M1"]), pc(r["ub_pct_M1"]))
    t = ["| Construction | Estimate, eight quarters | Breakdown M̄ | Robust interval at M̄ = 1 | Estimate, from 2012 | Breakdown M̄ | Robust interval at M̄ = 1 |",
         "| --- | --- | --- | --- | --- | --- | --- |"]
    for k, l in lab:
        a, b = pw[k], fw[k]
        t.append("| %s | %s%% | %.2f | %s | %s%% | %.2f | %s |" % (l, pc(a["att_pct"]), float(a["breakdown"]), iv(a),
                                                                  pc(b["att_pct"]), float(b["breakdown"]), iv(b)))
    # B.4.4 baselines, B.4.5 clock, B.4.6 placebo
    bl = {(r["baseline"], r["method"], r["entity"]): r for r in rd("e101_six_checks", "baselines.csv")}
    ce = lambda r: "%s%% [%s, %s]" % (pc(r["att_pct"]), pc(r["lo_pct"]), pc(r["hi_pct"]))
    names = {"B1": "2012Q1 to 2014Q1, before *Alice*", "B2": "2014Q3 to 2016Q4, after *Alice*",
             "B3": "2017Q1 to 2018Q4, the eight-quarter window", "BA": "2012Q1 to 2018Q4, all"}
    t4 = ["| Pre-period baseline | Large entities | Small entities | Pooled path, post mean minus baseline mean |", "| --- | --- | --- | --- |"]
    for k in ("B1", "B2", "B3", "BA"):
        t4.append("| %s | %s | %s | %s |" % (names[k], ce(bl[(k, "two-period DiD", "large")]), ce(bl[(k, "two-period DiD", "small")]),
                                            ce(bl[(k, "full-window path, post mean minus baseline mean", "both")])))
    c4 = {(r["window"], r["spec"], r["entity"]): r for r in rd("e101_check4", "estimates.csv")}
    specs = [("A paper", "As in §4.5"), ("B + filing-year-by-arm FE", "Filing-year-by-arm fixed effects"),
             ("B2 2019Q1-Q2", "Same, effect in 2019Q1 and 2019Q2"), ("B2 2019Q3-2020Q1", "Same, effect from 2019Q3 to 2020Q1"),
             ("D first action 1 calendar year after filing", "First action in the calendar year after filing"),
             ("D first action 2 calendar years after filing", "First action two calendar years after filing"),
             ("C filed 2016 or earlier", "Applications filed in 2016 or earlier")]
    t5 = ["| Specification, eight-quarter window | Large entities | Small entities |", "| --- | --- | --- |"]
    for k, l in specs:
        t5.append("| %s | %s | %s |" % (l, ce(c4[("paper 2017Q1", k, "large")]), ce(c4[("paper 2017Q1", k, "small")])))
    cr = {(r["group"], r["filing_year"], r["half"]): float(r["rate_pct"]) for r in rd("e101_check4", "cohort_rates.csv")}
    t5b = ["| Filing year | Software, 2018H1 | 2018H2 | 2019H1 | 2019H2 | Control, 2018H1 | 2018H2 | 2019H1 | 2019H2 |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for fy in ("2014", "2015", "2016", "2017", "2018"):
        t5b.append("| %s | %s |" % (fy, " | ".join("%.1f" % cr[(g, fy, h)] for g in ("software", "control")
                                                   for h in ("2018H1", "2018H2", "2019H1", "2019H2"))))
    import re
    def ri(path):
        out = {}
        for line in open(os.path.join(ROOT, *path), encoding="utf-8"):
            m = re.match(r"(\S+) (large|small)\s+draws (\d+) failed \d+\s+placebo 2\.5%\.\.97\.5%: (\S+)% \.\. (\S+)%\s+actual (\S+)%\s+exceed (\d+)", line)
            if m:
                st, e, n, lo, hi, act, ex = m.groups()
                out[(st, e)] = "%s%% (p = %.3f; placebo %s%% to %s%%)" % (pc(act), (1 + int(ex)) / (1 + int(n)), pc(lo), pc(hi))
        return out
    r1 = ri(("e101_check3", "ri_summary.txt")); r2 = ri(("e101_check3", "ri_monthly_summary.txt"))
    t6 = ["| Statistic | Large entities | Small entities |", "| --- | --- | --- |",
          "| Quarterly estimate, eight-quarter window | %s | %s |" % (r1[("S1", "large")], r1[("S1", "small")]),
          "| Quarterly estimate, pre-period from 2012 | %s | %s |" % (r1[("S2", "large")], r1[("S2", "small")]),
          "| Within filing cohort, 2019Q1 and 2019Q2 | %s | %s |" % (r1[("S3", "large")], r1[("S3", "small")]),
          "| Monthly step, Sep to Dec 2018 against Feb to May 2019 | %s | %s |" % (r2[("M1", "large")], r2[("M1", "small")]),
          "| Monthly step within filing cohort | %s | %s |" % (r2[("M2", "large")], r2[("M2", "small")])]
    return {"t": t, "t4": t4, "t5": t5, "t5b": t5b, "t6": t6}


def tables():
    """Rows the checker ledgers (header and rule excluded there)."""
    t = {"B.1": table_b1()}
    t.update(tables_b4())
    return t
