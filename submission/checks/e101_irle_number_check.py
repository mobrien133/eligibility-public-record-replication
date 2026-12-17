"""e101_irle_number_check.py

Checks submission/Eligibility_Manuscript_STYLED.md (revision plan R2, check 6 of the
KSR checks) before every push of an edit set, on the pattern of
submission/checks/ksr_jlea_number_check.py.

  1. REGISTRY: every number the revised paper quotes from the six checks and steps 1 to 3
     of plan R2, derived here from its output file and formatted as the manuscript
     writes it (U+2212 minus, signed percent to one decimal, breakdowns to two decimals).
     `--registry` prints it; edit sets copy from it, never from memory.
  2. LEDGER: (phrase, registry value or literal) pairs. Each phrase must appear in the
     manuscript and must contain its derived value. Edit sets add the entries for the
     sections they touch; an entry is never added by hand-typing a number.
  3. COVERAGE: every decimal number, every integer of four or more digits and every
     number followed by "percent" or "%" must sit inside a ledger phrase or match an
     exemption (citations, dates, classification codes). Reported, and a failure once
     `--strict` is passed (from edit set D on, when every section has its ledger).
  4. HOUSE STYLE: no em-dash or en-dash, no curly quotes, no ASCII hyphen as a minus,
     CRLF line endings; paragraph sentence counts reported.
Run from the repository root:
  python submission\\checks\\e101_irle_number_check.py --registry
  python submission\\checks\\e101_irle_number_check.py            (ledger + style; coverage reported)
  python submission\\checks\\e101_irle_number_check.py --strict   (coverage fails)
ASCII only in this file except MINUS.
"""
import csv, math, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MS = os.path.join(ROOT, "submission", "Eligibility_Manuscript_STYLED.md")
MINUS = "−"


def rows(*p):
    with open(os.path.join(ROOT, *p), newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def txt(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


def pct(x, sign=True, nd=1):
    """Signed percent, one decimal, U+2212 for minus."""
    x = float(x); s = ("%." + str(nd) + "f") % abs(x)
    if s.strip("0.") == "":
        return s
    return (MINUS if x < 0 else ("+" if sign else "")) + s


def ci(lo, hi):
    return "[%s, %s]" % (pct(lo), pct(hi))


def bd(x):
    return "NA" if x in ("", "NA", None) else "%.2f" % float(x)


R = {}  # registry: key -> formatted string


def reg(key, val):
    assert key not in R, "duplicate registry key " + key
    R[key] = val


# ---- record of the paper's estimator (unchanged numbers the revision keeps) ----------
for r in rows("e101_oa_estimates.csv"):
    if r["event"] == "2019 PEG" and r["arm"] == "software" and r["ground"] == "101" and r["entity"] in ("large", "small"):
        reg("oa.peg.%s" % r["entity"], "%s%% %s" % (pct(r["att_pct"]), ci(r["lo_pct"], r["hi_pct"])))
for r in rows("e101_estimates.csv"):
    if r["event"] == "2019 PEG" and r["arm"] == "software" and r["entity"] in ("large", "small"):
        reg("filing.peg.paper.%s" % r["entity"], "%s%% %s" % (pct(r["att_pct"]), ci(r["lo_pct"], r["hi_pct"])))

# ---- check 1: levels ------------------------------------------------------------------
lv = {(r["quarter"], r["entity"]): r for r in rows("e101_six_checks", "levels.csv")}
g = lambda q, k: float(lv[(q, "both")][k])
for q in ("2017Q1", "2018Q1", "2018Q4", "2019Q1"):
    reg("lv.sw.%s" % q, "%.1f" % (100 * g(q, "sw_rate")))
    reg("lv.ct.%s" % q, "%.1f" % (100 * g(q, "ct_rate")))
post_q = ["2019Q1", "2019Q2", "2019Q3", "2019Q4", "2020Q1"]
ctp = sum(g(q, "ct_rate") for q in post_q) / 5; swp = sum(g(q, "sw_rate") for q in post_q) / 5
reg("lv.ct.post_mean", "%.1f" % (100 * ctp))
reg("lv.ct.change", pct(100 * (ctp / g("2018Q4", "ct_rate") - 1)))
reg("lv.sw.post_mean", "%.1f" % (100 * swp))
reg("lv.sw.change", pct(100 * (swp / g("2018Q4", "sw_rate") - 1)))
def qrange(a, b):
    ya, qa = int(a[:4]), int(a[-1]); yb, qb = int(b[:4]), int(b[-1]); out = []
    while (ya, qa) <= (yb, qb):
        out.append("%dQ%d" % (ya, qa)); qa += 1
        if qa == 5:
            ya, qa = ya + 1, 1
    return out
for k, (a, b) in {"B1": ("2012Q1", "2014Q1"), "B2": ("2014Q3", "2016Q4"), "B3": ("2017Q1", "2018Q4"),
                  "post": ("2019Q1", "2020Q1")}.items():
    qs = qrange(a, b)
    reg("lv.ratio.%s" % k, "%.2f" % (sum(g(q, "ratio") for q in qs) / len(qs)))

# ---- check 2: full window and baselines ----------------------------------------------
fw = rows("e101_six_checks", "fullwindow_eventstudy.csv")
c = {int(r["rel"]): float(r["coef"]) for r in fw}
c[-1] = 0.0
moves = [abs(c[r] - c[r - 1]) for r in range(-27, 0)]
reg("fw.step_2019Q1", "%.3f" % abs(c[0]))
reg("fw.largest_prior_move", "%.3f" % max(moves))
att = {int(r["rel"]): float(r["att_pct"]) for r in fw}
b2 = [att[r] for r in range(-18, -8)]
reg("fw.leads_B2_range", "%s and %s" % (pct(max(b2)), pct(min(b2))))
reg("fw.post_range", "%s and %s" % (pct(max(att[r] for r in range(0, 5))), pct(min(att[r] for r in range(0, 5)))))
for r in rows("e101_six_checks", "baselines.csv"):
    m = "did" if r["method"] == "two-period DiD" else "path"
    reg("bl.%s.%s.%s" % (r["baseline"], m, r["entity"]), "%s %s" % (pct(r["att_pct"]), ci(r["lo_pct"], r["hi_pct"])))
pt = txt("e101_six_checks", "pretrend_tests.txt")
reg("pt.full", re.search(r"Full window.*?p from chi2 = (\S+)", pt).group(1))
reg("pt.paper", re.search(r"Paper's 8-quarter path.*?p = (\S+)", pt).group(1))
for r in rows("e101_six_checks", "berkheimer.csv"):
    if r["entity"] in ("large", "small"):
        reg("berk.%s.%s" % (r["cell"], r["entity"]), "%s %s" % (pct(r["att_pct"]), ci(r["lo_pct"], r["hi_pct"])))

# ---- check 5 and steps 2 and 3: sensitivity analysis ----------------------------------
def hd(prefix, *path):
    for r in rows(*path):
        reg("%s.%s" % (prefix, r["tag"]), "est %s%%, breakdown %s, interval %s" % (
            pct(r["att_pct"]), bd(r["breakdown"]), "[%s%%, %s%%]" % (pct(r["lb_pct_M1"]), pct(r["ub_pct_M1"]))))
hd("hd.checks", "e101_checks_honestdid.csv")
hd("hd.courts", "e101_courts_honestdid.csv")
hd("hd.fullwin", "e101_constructions_fullwindow_honestdid.csv")
hd("hd.paperwin", "e101_fd_honestdid.csv")

# ---- check 4: clock and exposure ------------------------------------------------------
lag = {r["quarter"]: r for r in rows("e101_check4", "lag_by_quarter.csv")}
def lagmean(a, b, col):
    qs = qrange(a, b); return "%.2f" % (sum(float(lag[q][col]) for q in qs) / len(qs))
reg("lag.pre.sw", lagmean("2017Q1", "2018Q4", "software")); reg("lag.pre.ct", lagmean("2017Q1", "2018Q4", "control"))
reg("lag.post.sw", lagmean("2019Q1", "2020Q1", "software")); reg("lag.post.ct", lagmean("2019Q1", "2020Q1", "control"))
SPEC = {"A paper": "A", "B + filing-year-by-arm FE": "B", "C filed 2016 or earlier": "C",
        "D first action 1 calendar year after filing": "D1", "D first action 2 calendar years after filing": "D2",
        "B2 2019Q1-Q2": "B2early", "B2 2019Q3-2020Q1": "B2late"}
for r in rows("e101_check4", "estimates.csv"):
    w = "paper" if r["window"].startswith("paper") else "full"
    reg("c4.%s.%s.%s" % (w, SPEC[r["spec"]], r["entity"]), "%s %s" % (pct(r["att_pct"]), ci(r["lo_pct"], r["hi_pct"])))
for r in rows("e101_check4", "monthly_eventstudy.csv"):
    s = "m1" if r["spec"] == "months" else "m2"
    reg("mon.%s.%s" % (s, r["month"]), pct(r["att_pct"]))

# ---- check 3: placebo assignment --------------------------------------------------------
def ri(path, pre):
    for line in txt(*path).splitlines():
        m = re.match(r"(\S+) (large|small)\s+draws (\d+) failed \d+\s+placebo 2\.5%\.\.97\.5%: (\S+)% \.\. (\S+)%\s+actual (\S+)%\s+exceed (\d+)\s+p = ([\d.]+)", line)
        if m:
            st, e, n, lo, hi, a, ex, p4 = m.groups()
            p = (1 + int(ex)) / (1 + int(n))   # from the counts: the printed p is already rounded
            assert abs(p - float(p4)) < 6e-5
            reg("%s.%s.%s" % (pre, st, e), "%s%%, p = %.3f, placebo %s%% to %s%%" % (
                pct(a), p, pct(lo), pct(hi)))
ri(("e101_check3", "ri_summary.txt"), "ri")
ri(("e101_check3", "ri_monthly_summary.txt"), "rim")

# ---- step 2: courts and filing on complete-data windows ---------------------------------
for r in rows("e101_check2_courts", "estimates.csv"):
    w = "paper" if r["window"].startswith("paper") else "complete"
    key = "ct.%s.%s.%s.%s" % (r["margin"], re.sub(r"\W+", "_", r["event"]).strip("_").lower(), w, r["entity"])
    reg(key, "%s %s" % (pct(r["att_pct"]), ci(r["lo_pct"], r["hi_pct"])))

# ---- edit set B: Section 5.1 sources ----------------------------------------------------
for k in ("B1", "B2", "B3"):
    qs = qrange(*{"B1": ("2012Q1", "2014Q1"), "B2": ("2014Q3", "2016Q4"), "B3": ("2017Q1", "2018Q4")}[k])
    base = sum(g(q, "ratio") for q in qs) / len(qs)
    postm = sum(g(q, "ratio") for q in qrange("2019Q1", "2020Q1")) / 5
    reg("lv.ratio_change.%s" % k, pct(100 * (postm / base - 1)))
for r in rows("e101_check4", "cohort_rates.csv"):
    reg("cr.%s.%s.%s" % (r["group"], r["filing_year"], r["half"]), "%.1f" % float(r["rate_pct"]))
mix = {}
for r in rows("e101_check4", "cohort_mix.csv"):
    mix.setdefault(r["quarter"], {})[int(r["filing_year"])] = float(r["share_pct"])
reg("mix.2017Q1.2015_2016", "%.0f" % (mix["2017Q1"].get(2015, 0) + mix["2017Q1"].get(2016, 0)))
reg("mix.2020Q1.2018_2019", "%.0f" % (mix["2020Q1"].get(2018, 0) + mix["2020Q1"].get(2019, 0)))
for line in txt("e101_check3", "ri_monthly_summary.txt").splitlines():
    m = re.match(r"actual (M\d) (large|small) (\S+)% \(clustered 95% CI (\S+) \.\. (\S+)\)", line)
    if m:
        reg("rimci.%s.%s" % (m.group(1), m.group(2)), "%s%% (95%% CI %s)" % (pct(m.group(3)), ci(m.group(4), m.group(5))))
for r in rows("e101_check4", "window_end_2019Q3.csv"):
    reg("wend.%s" % r["entity"], pct(r["att_pct"]))
def _loo():
    piv = {}
    for r in rows("e101_check3", "leave_one_out.csv"):
        d = piv.setdefault(r["dropped"], {"dropped": r["dropped"]}); s_ = "l" if r["entity"] == "large" else "s"
        d[r["entity"]], d["lo_" + s_], d["hi_" + s_] = r["att_pct"], r["lo_pct"], r["hi_pct"]
    return list(piv.values())
loo = _loo()
reg("loo.large.range", "%s and %s" % (pct(max(float(r["large"]) for r in loo)), pct(min(float(r["large"]) for r in loo))))
reg("loo.small.range", "%s and %s" % (pct(max(float(r["small"]) for r in loo)), pct(min(float(r["small"]) for r in loo))))
pr = txt("e101_primary_cpc_estimates.txt")
m = re.search(r"primary subclass only .*?large (\S+)% \[.*?small (\S+)% \[", pr)
reg("primary.large", pct(m.group(1))); reg("primary.small", pct(m.group(2)))
for r in rows("e101_fd_estimates.csv"):
    if r.get("arm", list(r.values())[0]) == "software" and list(r.values())[-2] == "did":
        v = list(r.values())
        reg("fd.%s.%s" % (v[1], v[2]), "%s%% (%s)" % (pct(v[5]), ci(v[6], v[7])))
fs = txt("e101_fd_summary.txt")
reg("fd.share.2018", re.search(r"2018\s+software\s+([\d.]+)%", fs).group(1))
reg("fd.share.2019", re.search(r"2019\s+software\s+([\d.]+)%", fs).group(1))
pk = txt("e101_ri_peg_summary.txt")
reg("size.median_control", re.search(r"all controls median (\d+)", pk).group(1))
reg("size.median_software", "{:,}".format(int(re.search(r"software median (\d+)", pk).group(1))))
_sz = {}
for r in rows("e101_panel_oa_subclass.csv"):
    if r["group"] == "software" and "2017Q1" <= r["oa_period"] <= "2018Q4":
        _sz[r["subclass"]] = _sz.get(r["subclass"], 0) + int(r["n_first"])
sizes = list(_sz.values())  # pre-period first actions of each software subclass, eight-quarter window
reg("size.min_software", "{:,}".format(min(sizes))); reg("size.max_software", "{:,}".format(max(sizes)))
for line in (txt("e101_ri_fullctrl_summary_size_floor_top25_top50.txt") + txt("e101_ri_fullctrl_summary_top100_top200_top400.txt")).splitlines():
    m = re.match(r"(\S+)\s+(large|small)\s+draws (\d+).*?placebo 2\.5%\.\.97\.5%: (\S+)% \.\. (\S+)%\s+exceed (\d+)", line)
    if m:
        pool, e, n, lo, hi, ex = m.groups()
        reg("pool.%s.%s" % (pool, e), "%s%% to %s%%, p = %.3f" % (pct(lo), pct(hi), (1 + int(ex)) / (1 + int(n))))
for line in pk.splitlines():
    m = re.match(r"all_controls\s+(large|small)\s+draws (\d+).*?placebo 2\.5%\.\.97\.5%: (\S+)% \.\. (\S+)%.*?>= \|actual\|: (\d+)", line)
    if m:
        e, n, lo, hi, ex = m.groups()
        reg("pool.all.%s" % e, "%s%% to %s%%, p = %.3f" % (pct(lo), pct(hi), (1 + int(ex)) / (1 + int(n))))
bb = [float(r["breakdown"]) for r in rows("e101_breakdown_bisect.csv") if r.get("margin", list(r.values())[0]) == "oa"
      and r["arm"] == "software" and r["breakdown"] not in ("", "NA") and not r["date"].startswith("2019-01-07")]
reg("bd.other_software_max", "%.2f" % max(bb))

# ---- edit set C: court cells of record --------------------------------------------------
for r in rows("e101_oa_estimates.csv"):
    if r["arm"] == "software" and r["ground"] == "101" and r["entity"] in ("large", "small") and r["event"] != "2019 PEG":
        reg("oa.%s.%s" % (re.sub(r"\W+", "_", r["event"]).strip("_").lower(), r["entity"]), pct(r["att_pct"]))
COURT_DATES = ("2010-06-28", "2012-03-20", "2013-06-13", "2016-05-12", "2018-02-08", "2020-07-31")
cb = [float(r["breakdown"]) for r in rows("e101_breakdown_bisect.csv") if r["margin"] == "oa" and r["arm"] == "software"
      and r["date"] in COURT_DATES and r["breakdown"] not in ("", "NA")]
reg("bd.court_paper_max", "%.2f" % max(cb))
reg("bd.june2014_paper", "%.2f" % float([r for r in rows("e101_breakdown_bisect.csv") if r["margin"] == "oa"
                                        and r["arm"] == "software" and r["date"] == "2014-06-25"][0]["breakdown"]))

# ---- robust intervals of record (e101_09) -------------------------------------------------
for r in rows("e101_robust_intervals.csv"):
    if r["Mbar"] == "1" and r["lb_pct"] not in ("", "NA"):
        reg("ri9.%s.%s" % (r["margin"], r["tag"]), "%s to %s" % (pct(r["lb_pct"]), pct(r["ub_pct"])))


def num(key, i=0):
    """i-th number (with sign) in a registry string."""
    return re.findall(r"[+\u2212]?\d+(?:\.\d+)?", R[key])[i]


def fnum(x):
    return float(x.replace("\u2212", "-"))


def absn(key, i=0):
    return num(key, i).lstrip("+\u2212")


def bds(prefix, tags):
    v = [float(num(prefix + "." + t, 1)) for t in tags]
    return "%.2f" % min(v), "%.2f" % max(v)


CONSTR = ["loo_none", "fd_uncond", "fd_cond", "loo_G06F", "loo_G06K", "loo_G06N", "loo_G06T", "loo_H04L",
          "loo_H04M", "loo_H04W", "tax_frozen", "tax_strict_control", "tax_frozen_strict", "primary_cpc", "primary_strict"]
assert len(CONSTR) == 15
d_abs = [float(absn("c4.paper.%s.%s" % (d, e))) for d in ("D1", "D2") for e in ("large", "small")]

# ---- LEDGER: filled by the edit sets of plan R2 -------------------------------------------
LEDGER = [
    # edit set A: abstract and Section 1
    ("between near zero and about 30 percent", "about %d percent" % (5 * round(max(d_abs) / 5))),
    ("by 25.0 percent for large entities and 28.4 percent for small",
     "by %s percent for large entities and %s percent for small" % (absn("rim.M1.large"), absn("rim.M1.small"))),
    ("by 17.7 and 20.8 percent when applications are compared within their filing cohort",
     "by %s and %s percent" % (absn("rim.M2.large"), absn("rim.M2.small"))),
    ("with probability 0.002 and 0.007 in the first comparison and 0.028 and 0.060 in the second",
     "with probability %s and %s in the first comparison and %s and %s in the second" % tuple(
         num(k, 1) for k in ("rim.M1.large", "rim.M1.small", "rim.M2.large", "rim.M2.small"))),
    ("The control technologies fell too, by 19.8 percent", "by %s percent" % absn("lv.ct.change")),
    ("the single figure of 22.6 and 24.9 percent", "%s and %s percent" % (absn("oa.peg.large"), absn("oa.peg.small"))),
    ("between 0.92 and 1.08 on an eight-quarter pre-period and between 0.65 and 0.90 on the full record from 2012",
     "between %s and %s on an eight-quarter pre-period and between %s and %s on" % (bds("hd.paperwin", CONSTR) + bds("hd.fullwin", CONSTR))),
    ("runs from \u221220.5 to +32.1 percent on an eight-quarter pre-period and from \u221225.2 to +47.1 percent on the full record",
     "from %s percent on an eight-quarter pre-period and from %s to %s percent" % (
         R["ri9.filing.2019-01-07_software"], num("hd.courts.filing_peg_full_2012", 2), num("hd.courts.filing_peg_full_2012", 3))),
]
EXEMPT = [
    r"the 25 percent reduction that Toole and Pairolero \(2020\) report",   # cited figure
]
# ---- edit set B: Sections 4 and 5.1, Appendix B.4 tables -------------------------------
def pp(key):                     # "-5.4% for large ... ([-11.1, +0.8])" style pieces from "x [lo, hi]" entries
    v = re.findall(r"[+−]?\d+\.\d", R[key]); return v[0], v[1], v[2]
def est_ci(key):
    a, lo, hi = pp(key); return "%s%%" % a, "[%s, %s]" % (lo, hi)
m1 = lambda mth: R["mon.m1.2019-%02d" % mth].lstrip("−+")
mar_may = [float(m1(k)) for k in (3, 4, 5)]
pre11 = [fnum(R["mon.m1.2018-%02d" % k]) for k in range(1, 12)]
assert float(R["pt.paper"]) < 0.001 and float(R["pt.full"]) < 0.001
assert max(abs(fnum(num("hd.fullwin." + t, 0)) - fnum(num("hd.paperwin." + t, 0))) for t in CONSTR) < 0.5
court_bd = [float(num("hd.courts." + t, 1)) for t in ("myriad_paper", "myriad_complete", "american_complete", "june_complete")]
assert max(court_bd + [float(R["bd.other_software_max"])] ) <= 0.34 and max(court_bd) <= 0.25
x = lambda key, i=0: absn(key, i)
LEDGER += [
    ("1.43 and 1.39 years over 2017 and 2018 and 1.38 and 1.42 years",
     "%s and %s years over 2017 and 2018 and %s and %s years" % (R["lag.pre.sw"], R["lag.pre.ct"], R["lag.post.sw"], R["lag.post.ct"])),
    ("fell from 38.0 percent in the fourth quarter of 2018 to 25.6 percent in the first quarter of 2019",
     "from %s percent in the fourth quarter of 2018 to %s percent" % (R["lv.sw.2018Q4"], R["lv.sw.2019Q1"])),
    ("from 12.9 percent to an average of 10.3 percent over the five quarters that follow, a fall of 19.8 percent against 38.5 percent in software",
     "from %s percent to an average of %s percent over the five quarters that follow, a fall of %s percent against %s percent" % (
         R["lv.ct.2018Q4"], R["lv.ct.post_mean"], x("lv.ct.change"), x("lv.sw.change"))),
    ("from 34.5 percent in the first quarter of 2017 to 44.5 percent a year later",
     "from %s percent in the first quarter of 2017 to %s percent" % (R["lv.sw.2017Q1"], R["lv.sw.2018Q1"])),
    ("averages 2.26 over the five quarters from the guidance, against 2.85 from 2012 through the first quarter of 2014, 2.58 from the third quarter of 2014 through 2016, and 2.93 over 2017 and 2018",
     "averages %s over the five quarters from the guidance, against %s from 2012 through the first quarter of 2014, %s from the third quarter of 2014 through 2016, and %s over" % (
         R["lv.ratio.post"], R["lv.ratio.B1"], R["lv.ratio.B2"], R["lv.ratio.B3"])),
    ("fell by 22.8 percent, against the quarters before *Alice* by 20.5 percent, and against the quarters after *Alice* and before the 2017 rise by 12.2 percent",
     "fell by %s percent, against the quarters before *Alice* by %s percent, and against the quarters after *Alice* and before the 2017 rise by %s percent" % (
         x("lv.ratio_change.B3"), x("lv.ratio_change.B1"), x("lv.ratio_change.B2"))),
    ("10.2 percent lower in January 2019, 19.8 percent lower in February, and between 22.5 and 25.7 percent lower from March through May",
     "%s percent lower in January 2019, %s percent lower in February, and between %.1f and %.1f percent" % (m1(1), m1(2), min(mar_may), max(mar_may))),
    ("sit between 1.8 and 16.6 percent higher", "between %.1f and %.1f percent higher" % (min(pre11), max(pre11))),
    ("the rate fell by 25.0% for large entities (95% CI [−29.8, −19.9]) and 28.4% for small ([−34.5, −21.8])",
     "fell by %s for large entities (95%% CI %s) and %s for small (%s)" % (
         est_ci("rimci.M1.large")[0].lstrip("−"), est_ci("rimci.M1.large")[1], est_ci("rimci.M1.small")[0].lstrip("−"), est_ci("rimci.M1.small")[1])),
    ("move that far with probability 0.002 and 0.007 (Table B.4.6)", "probability %s and %s" % (num("rim.M1.large", 1), num("rim.M1.small", 1))),
    ("fell by 22.6% for large entities (95% CI [−27.5, −17.3]) and 24.9% for small ([−29.8, −19.7])",
     "fell by %s for large entities (95%% CI %s) and %s for small (%s)" % (
         est_ci("oa.peg.large")[0].lstrip("−"), est_ci("oa.peg.large")[1], est_ci("oa.peg.small")[0].lstrip("−"), est_ci("oa.peg.small")[1])),
    ("−12.7% and −5.3% against the third quarter of 2014 through 2016, −23.0% and −9.4% against 2012 through the first quarter of 2014, and −19.0% and −15.0% against the whole record",
     "%s%% and %s%% against the third quarter of 2014 through 2016, %s%% and %s%% against 2012 through the first quarter of 2014, and %s%% and %s%% against" % tuple(
         num("bl.%s.did.%s" % (b, e)) for b in ("B2", "B1", "BA") for e in ("large", "small"))),
    ("0.235 in log points, is the largest one-quarter move in the record, nearly three times the largest earlier one of 0.082",
     "%s in log points, is the largest one-quarter move in the record, nearly three times the largest earlier one of %s" % (R["fw.step_2019Q1"], R["fw.largest_prior_move"])),
    ("between −20.9 and −25.1 percent relative to the last quarter", "between %s percent" % R["fw.post_range"]),
    ("between −9.8 and −17.4 percent, than to the quarter", "between %s percent" % R["fw.leads_B2_range"]),
    ("(p < 0.001 on each)", "(p < 0.001 on each)"),
    ("those filed in 2014 were rejected under §101 at 74.6 percent, those filed in 2017 at 33.2 percent, and those filed in 2018 at 26.9 percent",
     "at %s percent, those filed in 2017 at %s percent, and those filed in 2018 at %s percent" % (
         R["cr.software.2014.2018H2"], R["cr.software.2017.2018H2"], R["cr.software.2018.2018H2"])),
    ("came 80 percent from 2015 and 2016 filings in the first quarter of 2017 and 87 percent from 2018 and 2019 filings",
     "came %s percent from 2015 and 2016 filings in the first quarter of 2017 and %s percent" % (R["mix.2017Q1.2015_2016"], R["mix.2020Q1.2018_2019"])),
    ("falls to −5.4% for large entities ([−11.1, +0.8]) and −4.2% for small ([−12.7, +5.1])",
     "falls to %s for large entities (%s) and %s for small (%s)" % (est_ci("c4.paper.B.large") + est_ci("c4.paper.B.small"))),
    ("(−9.7% and −11.3%) and absent after it (+1.2% and +4.8%)",
     "(%s%% and %s%%) and absent after it (%s%% and %s%%)" % (num("c4.paper.B2early.large"), num("c4.paper.B2early.small"), num("c4.paper.B2late.large"), num("c4.paper.B2late.small"))),
    ("it is −27.9% and −31.9% for applications acted on in the calendar year after filing and −19.9% and −19.6%",
     "it is %s%% and %s%% for applications acted on in the calendar year after filing and %s%% and %s%%" % (
         num("c4.paper.D1.large"), num("c4.paper.D1.small"), num("c4.paper.D2.large"), num("c4.paper.D2.small"))),
    ("falls by 17.7% for large entities ([−22.5, −12.7]) and 20.8% for small ([−27.7, −13.2])",
     "falls by %s for large entities (%s) and %s for small (%s)" % (
         est_ci("rimci.M2.large")[0].lstrip("−"), est_ci("rimci.M2.large")[1], est_ci("rimci.M2.small")[0].lstrip("−"), est_ci("rimci.M2.small")[1])),
    ("with placebo probabilities of 0.028 and 0.060", "of %s and %s" % (num("rim.M2.large", 1), num("rim.M2.small", 1))),
    ("to −4.3 and −3.1 percent in November and December 2019", "to %s and %s percent" % (R["mon.m2.2019-11"], R["mon.m2.2019-12"])),
    ("breaks down at M̄ = 1.06, and at M̄ = 1 the robust interval for the post-period average runs from −43.1% to −1.4% around an estimate of −23.6%",
     "breaks down at M̄ = %s, and at M̄ = 1 the robust interval for the post-period average runs from %s%% to %s%% around an estimate of %s%%" % (
         num("hd.checks.peg_from_2017Q1", 1), num("hd.checks.peg_from_2017Q1", 2), num("hd.checks.peg_from_2017Q1", 3), num("hd.checks.peg_from_2017Q1", 0))),
    ("gives 1.04, and opening it in 2012 gives 0.79, with an interval at M̄ = 1 of −45.3% to +6.9%",
     "gives %s, and opening it in 2012 gives %s, with an interval at M̄ = 1 of %s%% to %s%%" % (
         num("hd.checks.peg_from_2014Q3", 1), num("hd.checks.peg_full_2012", 1), num("hd.checks.peg_full_2012", 2), num("hd.checks.peg_full_2012", 3))),
    ("has a breakdown above 0.34", "above %s" % R["bd.other_software_max"]),
    ("the breakdown lies between 0.92 and 1.08 on the eight-quarter window, the low end when each application is assigned to its primary subclass alone",
     "between %s and %s on the eight-quarter window, the low end when" % bds("hd.paperwin", CONSTR)
     if min(float(num("hd.paperwin.primary_cpc", 1)), float(num("hd.paperwin.primary_strict", 1))) == float(bds("hd.paperwin", CONSTR)[0]) else "FAILS"),
    ("and between 0.65 and 0.90 on the full record. The quarterly effect", "between %s and %s on the full" % bds("hd.fullwin", CONSTR)),
    ("between −21.8% and −23.5% and the small-entity estimate between −23.7% and −26.0%",
     "between %s%% and %s%% and the small-entity estimate between %s%% and %s%%" % tuple(R["loo.large.range"].split(" and ") + R["loo.small.range"].split(" and "))),
    ("gives −22.6% and −24.7% (Appendix B.4)", "gives %s%% and %s%%" % (R["wend.large"], R["wend.small"])),
    ("falls 24.2% for large entities ([−29.3, −18.7]) and 26.9% for small ([−32.0, −21.4]), with a breakdown of 1.06 on the eight-quarter window and 0.90 on the full record",
     "falls %s for large entities (%s) and %s for small (%s), with a breakdown of %s on the eight-quarter window and %s on" % (
         est_ci("fd.uncond.large")[0].lstrip("−"), est_ci("fd.uncond.large")[1], est_ci("fd.uncond.small")[0].lstrip("−"), est_ci("fd.uncond.small")[1],
         num("hd.paperwin.fd_uncond", 1), num("hd.fullwin.fd_uncond", 1))),
    ("rising from 11.0% of software first dispositions in 2018 to 13.4% in 2019, an increase relative to control of 12.9% for large entities ([+8.5, +17.5]) and 19.8% for small ([+15.3, +24.5])",
     "rising from %s%% of software first dispositions in 2018 to %s%% in 2019, an increase relative to control of %s for large entities (%s) and %s for small (%s)" % (
         R["fd.share.2018"], R["fd.share.2019"], est_ci("fd.allow.large")[0].lstrip("+"), est_ci("fd.allow.large")[1],
         est_ci("fd.allow.small")[0].lstrip("+"), est_ci("fd.allow.small")[1])),
    ("breaks down at M̄ = 0.51 on the eight-quarter window and 0.34 on the full record", "M̄ = %s on the eight-quarter window and %s on" % (
         num("hd.paperwin.fd_allow", 1), num("hd.fullwin.fd_allow", 1))),
    ("the smallest has 7,949 pre-period first actions and the median control subclass has 589",
     "the smallest has %s pre-period first actions and the median control subclass has %s" % (R["size.min_software"], R["size.median_control"])),
    ("the two-sided p-value is 0.012 for large entities and 0.025 for small",
     "p-value is %s for large entities and %s for small" % (num("pool.size_floor.large", 2), num("pool.size_floor.small", 2))),
    ("is 0.18 and 0.14 when all 854", "is %.2f and %.2f when all 854" % (fnum(num("pool.all.large", 2)), fnum(num("pool.all.small", 2)))),
    ("re-estimates the model of §4.5 on 2,000 sets", "2,000 sets"),
]
# ---- edit set C: Sections 5.2 to 6 ------------------------------------------------------
court_complete = [t for t in ("myriad_complete", "american_complete", "enfish_complete", "berkheimer_complete")]
ccb = [float(num("hd.courts." + t, 1)) for t in court_complete if "breakdown NA" not in R["hd.courts." + t]]
hdi = lambda key: "%s%% to %s%%" % (num(key, 2 if "breakdown NA" not in R[key] else 1), num(key, 3 if "breakdown NA" not in R[key] else 2))
LEDGER += [
    ("break down at M̄ = 0.21 or below or return no bound on the eight-quarter window", "M̄ = %s or below" % R["bd.court_paper_max"]),
    ("break down at 0.25 or below or return no bound, so", "at %.2f or below" % max(ccb)),
    ("its estimate of −13.7% for large entities measures", "of %s%% for large" % R["oa.american_axle.large"]),
    ("the estimate is −6.1% for large entities and +1.1% for small", "is %s%% for large entities and %s%% for small" % (
        num("ct.examiner.american_axle.complete.large"), num("ct.examiner.american_axle.complete.small"))),
    ("path averages −0.9% after the decision and returns no bound", "averages %s%% after" % num("hd.courts.berkheimer_complete")),
    ("the intervals run from −26.6% to +16.1% at *Myriad*, −27.0% to +40.0% at *Enfish*, −24.2% to +31.0% at *Berkheimer*, and −23.1% to +19.4% at *American Axle*",
     "run from %s at *Myriad*, %s at *Enfish*, %s at *Berkheimer*, and %s at *American Axle*" % tuple(
         hdi("hd.courts." + t) for t in ("myriad_complete", "enfish_complete", "berkheimer_complete", "american_complete"))),
    ("survives to M̄ = 1.06 on the eight-quarter window and shows a monthly step", "M̄ = %s on" % num("hd.checks.peg_from_2017Q1", 1)),
    ("breaks down at M̄ = 0.25 or below on either window", "M̄ = %.2f or below" % max(ccb + [float(R["bd.court_paper_max"])])),
    ("from −25.2% to +47.1% with a breakdown of 0.02 when the pre-period begins in 2012", "from %s%% to %s%% with a breakdown of %s" % (
        num("hd.courts.filing_peg_full_2012", 2), num("hd.courts.filing_peg_full_2012", 3), num("hd.courts.filing_peg_full_2012", 1))),
    ("breaks down at M̄ = 0.02, or 0.22 on a window that begins in 2012", "M̄ = %s, or %s on" % (R["bd.june2014_paper"], num("hd.courts.june_complete", 1))),
    ("rises by 7.1% for large entities and 10.3% for small relative to the mean", "by %s%% for large entities and %s%% for small" % (
        absn("berk.berkheimer_memo.large"), absn("berk.berkheimer_memo.small"))),
    ("its event-study path averages −4.1% after the memorandum", "averages %s%% after" % num("hd.checks.berkheimer_memo")),
    ("the path breaks down at M̄ = 0.16", "M̄ = %s" % num("hd.checks.berkheimer_memo", 1)),
    ("the breakdown lies between 0.92 and 1.08 across constructions measured on eight quarters and between 0.65 and 0.90 on the record from 2012",
     "between %s and %s across constructions measured on eight quarters and between %s and %s on" % (bds("hd.paperwin", CONSTR) + bds("hd.fullwin", CONSTR))),
]

# ---- edit set D: appendices, figures, and coverage of every remaining table --------------
EXEMPT += [
    r"(?m)^## References[\s\S]*",                                                  # reference list
    r"\b\d+ (?:U\.S\.|F\.(?:2d|3d|4th)|Fed\. Reg\.|FR|S\. Ct\.) \d+",               # reporter and register citations
    r"\b(?:19|20)\d\d-\d\d-\d\d\b", r"\b(?:19|20)\d\d(?:Q[1-4]|H[12])?\b",           # dates, years, quarters, halves
    r"\b[A-H]\d\d[A-Z]\b",                                                          # CPC subclasses
    r"(?:§|#{2,3} |Table |Tables |Figure |Figures |Appendix |B\.)[A-D]?\.?\d+(?:\.\d+)*",   # section, table, figure refs
    r"\b[\w./]+\.(?:py|R|csv|txt|md|gz)\b", r"\bfig\w+",                             # file and figure names
    r"95% (?:CI|confidence)", r"2\.5% to 97\.5%",                                     # interval labels
    r"\b(?:20)?\d\d percent equivalence margin",
]
# filing levels (e101_32 records)
fl = {r["period"]: r for r in rows("e101_six_checks", "filing_levels.csv")}
fy = {r["period"]: r for r in rows("e101_six_checks", "filing_levels_by_year.csv")}
for y in ("2014", "2015", "2016", "2017", "2018", "2019", "2020"):
    reg("fl.year.%s" % y, "%.2f" % float(fy[y]["ratio"]))
reg("fl.year.2014_2017", "between %.2f and %.2f" % (min(float(fy[y]["ratio"]) for y in ("2014", "2015", "2016", "2017")),
                                                    max(float(fy[y]["ratio"]) for y in ("2014", "2015", "2016", "2017"))))
qr = [float(fl[q]["ratio"]) for q in sorted(fl) if "2013Q1" <= q <= "2017Q4"]
reg("fl.q.2013_2017", "between %.2f and %.2f" % (min(qr), max(qr)))
assert float(fl["2018Q2"]["ratio"]) > float(fl["2018Q1"]["ratio"]) < float(fl["2017Q4"]["ratio"])   # the turn is in 2018Q2
reg("fl.g06n_growth", "%.0f%%" % (100 * (float(fy["2020"]["g06n"]) / float(fy["2017"]["g06n"]) - 1)))
reg("fl.control_growth", "%.1f%%" % (100 * (float(fy["2020"]["control_subclass_sum"]) / float(fy["2017"]["control_subclass_sum"]) - 1)))
# month-by-filing-year panel (e101_22), checked against the quarterly panel
import gzip
cm = list(csv.DictReader(gzip.open(os.path.join(ROOT, "e101_panel_oa_cohort_month.csv.gz"), "rt", encoding="utf-8")))
reg("cm.cells", "{:,}".format(len(cm)))
agg = {}
for r in cm:
    m = int(r["oa_month"][5:7]); k = (r["subclass"], r["group"], r["entity_size"], "%sQ%d" % (r["oa_month"][:4], (m - 1) // 3 + 1))
    a = agg.setdefault(k, [0, 0]); a[0] += int(r["n_first"]); a[1] += int(r["n_101"])
lo_q, hi_q = min(k[3] for k in agg), max(k[3] for k in agg)
qp = {(r["subclass"], r["group"], r["entity_size"], r["oa_period"]): [int(r["n_first"]), int(r["n_101"])]
      for r in rows("e101_panel_oa_subclass.csv") if lo_q <= r["oa_period"] <= hi_q}
assert qp == agg, "month-by-filing-year panel does not sum to the quarterly panel"
reg("cm.qcells", "{:,}".format(len(qp)))
cm = agg = qp = None
# offset: the free elasticity of record (Pass 2, pass3_e101_record.txt)
m = re.search(r"fitted it ranges (\d\.\d+) to (\d\.\d+)", txt("pass3_e101_record.txt"))
reg("off.range", "from %.2f to %.2f" % (float(m.group(1)), float(m.group(2))))
# filing breakdowns at the 2019 guidance, aggregate and incumbent cohort
fb = [float(r["breakdown"]) for r in rows("e101_breakdown_bisect.csv") if r["date"] == "2019-01-07"
      and ((r["margin"] == "filing" and r["arm"] == "software") or (r["margin"] == "incumbent" and r["arm"] == "software_incumbent"))]
reg("bd.filing_peg_max", "%.2f" % max(fb))
# Appendix B tables rebuilt from their files; every row is ledgered whole
BIS = {(r["margin"], r["date"], r["arm"]): r for r in rows("e101_breakdown_bisect.csv")}
def bdc(margin, date, arm):
    r = BIS.get((margin, date, arm))
    return "n.r." if r is None else ("NA" if r["status"] != "value" else "%.2f" % float(r["breakdown"]))
OAE = {(r["date"], r["ground"], r["entity"]): r for r in rows("e101_oa_estimates.csv") if r["arm"] == "software"}
TB = []
for d, lab in (("2019-01-07", "2019 Revised PEG"), ("2014-06-25", "2014 tightening (Jun instr.)")):
    r = OAE[(d, "103", "large")]; TB.append("| %s | %s%% | %s |" % (lab, pct(r["att_pct"]), ci(r["lo_pct"], r["hi_pct"])))
FEV = [("2010-06-28", "*Bilski*", "court"), ("2012-03-20", "*Mayo*", "court"), ("2013-06-13", "*Myriad*", "court"),
       ("2014-06-19", "*Alice*", "court"), ("2014-12-16", "2014 to 2016 guidance (pooled, Dec 2014)", "guidance"),
       ("2016-05-12", "*Enfish*", "court"), ("2016-09-13", "*McRO*", "court"), ("2018-02-08", "*Berkheimer*", "court"),
       ("2019-01-07", "**2019 Revised PEG**", "guidance"), ("2020-07-31", "*American Axle*", "court"),
       ("2024-07-17", "2024 AI Update", "guidance")]
AGG = {(r["date"], r["arm"]): r for r in rows("e101_honestdid_results.csv")}
INC = {(r["date"], r["arm"], r["cohort"]): r for r in rows("e101_incumbent_honestdid_results.csv")}
fc = lambda r: "n.r." if r is None else "%s%% [%s, %s]" % (pct(r["att_pct"]), pct(r["orig_lb"]), pct(r["orig_ub"]))
for d, lab, kind in FEV:
    TB.append("| %s | %s | %s | %s | %s | %s / %s / %s | not identified |" % (
        lab, kind, fc(AGG.get((d, "software"))), fc(INC.get((d, "software", "incumbent"))), fc(INC.get((d, "software", "entrant"))),
        bdc("filing", d, "software"), bdc("incumbent", d, "software_incumbent"), bdc("incumbent", d, "software_entrant")))
    TB.append("| %s | %s |" % (lab, " | ".join("%s / %s / %s" % (bdc("filing", d, a), bdc("incumbent", d, a + "_incumbent"),
                                                                 bdc("incumbent", d, a + "_entrant")) for a in ("business", "life", "other"))))
for r in loo:
    TB.append("| %s | %s%% | %s | %s%% | %s |" % (r["dropped"], pct(r["large"]), ci(r["lo_l"], r["hi_l"]), pct(r["small"]), ci(r["lo_s"], r["hi_s"])))
psz = dict(re.findall(r"pool (\S+)\s+(\d+) subclasses", txt("e101_ri_fullctrl_summary_size_floor_top25_top50.txt") +
                      txt("e101_ri_fullctrl_summary_top100_top200_top400.txt")))
psz["all"] = str(len({r["subclass"] for r in rows("e101_panel_oa_subclass.csv") if r["group"] == "control"}))
reg("n.control_subclasses", psz["all"])
PL = [("size_floor", "At least as large as the smallest software subclass")] + \
     [("top%d" % k, "Largest %d" % k) for k in (25, 50, 100, 200, 400)] + [("all", "All control subclasses")]
for k, lab in PL:
    L, S = R["pool.%s.large" % k].split(", p = "), R["pool.%s.small" % k].split(", p = ")
    TB.append("| %s | %s | %s | %s | %s | %s |" % (lab, psz[k], L[0], L[1], S[0], S[1]))
RI = {(r["margin"], r["date"], r["arm"]): r for r in rows("e101_robust_intervals.csv")}
ric = lambda k: "n.r." if k not in RI else "%s%% [%s%%, %s%%]" % (pct(RI[k]["att_pct"]), pct(RI[k]["lb_pct"]), pct(RI[k]["ub_pct"]))
for (de, df, lab) in (("2010-06-28", "2010-06-28", "*Bilski* (2010)"), ("2012-03-20", "2012-03-20", "*Mayo* (2012)"),
                      ("2013-06-13", "2013-06-13", "*Myriad* (2013)"),
                      ("2014-06-25", "2014-06-19", "*Alice* (filing) and June 2014 instructions (examiner)"),
                      ("2014-12-16", "2014-12-16", "December 2014 guidance"), ("2016-05-12", "2016-05-12", "*Enfish* (2016)"),
                      ("2016-09-13", "2016-09-13", "*McRO* (2016)"), ("2018-02-08", "2018-02-08", "*Berkheimer* (2018)"),
                      ("2019-01-07", "2019-01-07", "**2019 Revised PEG**"), ("2020-07-31", "2020-07-31", "*American Axle* (2020)"),
                      ("2024-07-17", "2024-07-17", "2024 AI Update")):
    TB.append("| %s | %s | %s |" % (lab, ric(("oa", de, "software")), ric(("filing", df, "software"))))
LEDGER += [(row, row) for row in TB]
LEDGER += [
    ("ran between 0.23 and 0.25 times control filings in each year from 2014 through 2017, then rose to 0.24 in 2018, 0.26 in 2019, and 0.27 in 2020",
     "ran %s times control filings in each year from 2014 through 2017, then rose to %s in 2018, %s in 2019, and %s in 2020" % (
         R["fl.year.2014_2017"], R["fl.year.2018"], R["fl.year.2019"], R["fl.year.2020"])),
    ("grew by 182% from 2017 to 2020, against 0.8% in control", "grew by %s from 2017 to 2020, against %s in control" % (
        R["fl.g06n_growth"], R["fl.control_growth"])),
    ("The ratio lies between 0.22 and 0.25 from 2013 through 2017", "lies %s from 2013" % R["fl.q.2013_2017"]),
    ("in 463,586 subclass-by-entity-by-filing-year-by-month cells", "in %s subclass" % R["cm.cells"]),
    ("reproduces each of the 50,431 cells of the quarterly panel", "each of the %s cells" % R["cm.qcells"]),
    ("that coefficient ranges from 0.93 to 1.12 across the event-study cells", "ranges %s across" % R["off.range"]),
    ("both break down at M̄ = 0.03 or below", "M̄ = %s or below" % R["bd.filing_peg_max"]),
    ("Each path breaks down at M̄ = 0.21 or below or returns no bound", "M̄ = %s or below" % R["bd.court_paper_max"]),
    ("0.92 to 1.08 on eight quarters and 0.65 to 0.90 from 2012", "%s to %s on eight quarters and %s to %s from 2012" % (
        bds("hd.paperwin", CONSTR) + bds("hd.fullwin", CONSTR))),
    ("every other cell breaks down at M̄ = 0.34 or below", "M̄ = %s or below" % R["bd.other_software_max"]),
    ("Table B.2 gives the §103 estimate, +1.4% for large entities", "estimate, %s%% for large" % pct(OAE[("2019-01-07", "103", "large")]["att_pct"])),
]
# ---- edit set D, part 2: prose coverage ---------------------------------------------------
EXEMPT += [
    r"within 10 percent of zero", r"the 10 percent margin", r"I chose 10 percent because", r"10 percent of zero on both",
    r"a tolerance of 0\.01", r"exceed M̄ = 0\.5\b", r"a change of 20(?:%| percent) or more",
    r"Section \d\.\d", r"the 25% reduction that Toole and Pairolero",
    r"find declines of about 30 percent in software and in business methods beside a decline of about 30 percent in all applications",  # Kesan and Wang (2020)
    r"95% interval",
    r"estimate that the decision reduced favorable eligibility determinations by 31 percent",
]
half = lambda x: int(float(x) + 0.5)
mil = lambda n: "%.1f million" % (int(n.replace(",", "")) / 1e6)
m = re.search(r"kept ([\d,]+) of ([\d,]+) rows", txt("e101_panel_build_log.txt"))
reg("n.filing", m.group(1)); reg("n.records", m.group(2))
val = txt("e101_panel_fd_validation.txt")
reg("n.oa_apps", re.search(r"first CTNF grounds for ([\d,]+) applications", val).group(1))
QP = rows("e101_panel_oa_subclass.csv")
reg("n.oa_cells", "{:,}".format(len(QP))); reg("n.oa_subclasses", str(len({r["subclass"] for r in QP}))); QP = None
cov = {int(y): [float(x) for x in re.findall(r"([\d.]+)%", vs)]
       for y, vs in re.findall(r"^\s+(20\d\d)((?:\s+[\d.]+%){5})\s*$", val.split("share of CTNF-first found")[1], re.M)}
assert len(cov) == 17 and all(len(v) == 5 for v in cov.values())
g = lambda ys: [x for y in ys for x in cov[y]]
reg("val.0708", "between %d and %d percent" % (half(min(g([2007, 2008]))), half(max(g([2007, 2008])))))
reg("val.09", "%d to %d percent" % (half(min(g([2009]))), half(max(g([2009])))))
reg("val.10", "%d to %d percent" % (half(min(g([2010]))), half(max(g([2010])))))
reg("val.11", "%d to %d percent" % (half(min(g([2011]))), half(max(g([2011])))))
reg("val.12on", "%.1f percent" % min(g([y for y in cov if y >= 2012])))
# enrichment coverage, last full build (the one the panels of 2026-07-04 use)
enr = txt("e101_build_enrichment_log.txt").split("=== build")[-1]
assert "cpc_keys=20,123,619" in enr
cc = {int(y): (float(c), float(a)) for y, c, a in re.findall(r"(20\d\d): rows=[\d,]+ cpc_matched=[\d,]+ \(([\d.]+)%\).*?assignee_matched=[\d,]+ \(([\d.]+)%\)", enr)}
reg("cov.cpc_2012_2024", "between %d and %d percent" % (half(min(cc[y][0] for y in range(2012, 2025))), half(max(cc[y][0] for y in range(2012, 2025)))))
reg("cov.cpc_pre2012", "between %d and %d percent" % (half(min(cc[y][0] for y in range(2001, 2012))), half(max(cc[y][0] for y in range(2001, 2012)))))
assert min(cc, key=lambda y: cc[y][0] if y < 2012 else 99) in (2009, 2010) and cc[2025][0] < cc[2024][0]
reg("cov.asg", "%d to %d percent" % (half(min(cc[y][1] for y in range(2005, 2025))), half(max(cc[y][1] for y in range(2005, 2025)))))
# aggregate zero-fill, from e101_40_zerofill_aggregate.py
zfs = txt("e101_check3", "zerofill_aggregate_summary.txt")
_zc = dict((k, int(v)) for k, v in re.findall(r"(\w+) (\d+)", re.search(r"absent cells: \d+ \((.*)\)", zfs).group(1)))
reg("rec.zf.absent", "{:,}".format(int(re.search(r"absent cells: (\d+)", zfs).group(1))))
reg("rec.zf.control", "{:,}".format(_zc["control"])); reg("rec.zf.software", str(_zc["software"]))
reg("rec.zf.n_est", re.search(r"estimates compared: (\d+)", zfs).group(1))
reg("rec.zf.max_pp", re.search(r"largest change: ([\d.]+)", zfs).group(1))
assert re.search(r"intervals that change sign status: 1\b", zfs)
# cohort zero-fill, from its output files
ZE = {(r["event"], r["cohort"], r["arm"], r["entity"]): r for r in rows("e101_cohort_zerofill", "e101_incumbent_estimates.csv")}
OE = {(r["event"], r["cohort"], r["arm"], r["entity"]): r for r in rows("e101_incumbent_estimates.csv")}
assert set(ZE) == set(OE)
reg("zf.coh.n", str(len(OE)))
reg("zf.coh.max_pp", "%.2f" % max(abs(float(ZE[k]["att_pct"]) - float(OE[k]["att_pct"])) for k in OE))
reg("zf.coh.max_pp1", "%.1f" % max(abs(float(ZE[k]["att_pct"]) - float(OE[k]["att_pct"])) for k in OE))
st = lambda r: (float(r["lo_pct"]) > 0) - (float(r["hi_pct"]) < 0)
assert all(st(ZE[k]) == st(OE[k]) for k in OE), "a cohort interval changed status"
ZS = {(r["event"], r["cohort"], r["arm"], r["rel"]): float(r["coef"]) for r in rows("e101_cohort_zerofill", "e101_incumbent_eventstudy.csv")}
OS = {(r["event"], r["cohort"], r["arm"], r["rel"]): float(r["coef"]) for r in rows("e101_incumbent_eventstudy.csv")}
reg("zf.coh.max_coef", "%.4f" % max(abs(ZS[k] - OS[k]) for k in OS))
# robust-interval cells
RIF = [r for r in rows("e101_robust_intervals.csv") if r["margin"] == "filing"]
RIC = [r for r in rows("e101_robust_intervals.csv") if r["margin"] == "incumbent"]
RIO = [r for r in rows("e101_robust_intervals.csv") if r["margin"] == "oa"]
reg("ri.n_filing", str(len(RIF))); reg("ri.n_cohort", str(len(RIC))); reg("ri.n_oa", str(len(RIO)))
wide = [r for r in RIF if float(r["lb_pct"]) <= -20 and float(r["ub_pct"]) >= 20]
reg("ri.filing_wide20", str(len(wide)))
assert abs(len(wide) / len(RIF) - 0.75) < 0.01                                                     # "three-quarters"
tight = min(RIF, key=lambda r: float(r["ub_pct"]) - float(r["lb_pct"]))
assert tight["tag"] == "2024-07-17_software"
reg("ri.filing_tight", "%s%% to %s%%" % (pct(tight["lb_pct"]), pct(tight["ub_pct"])))
assert not any(-10 <= float(r["lb_pct"]) and float(r["ub_pct"]) <= 10 for r in RIF + RIC)
assert [r["tag"] for r in RIO if r["excludes_zero"] == "TRUE"] == ["2019-01-07_software"]
assert [r["tag"] for r in RIO if -10 <= float(r["lb_pct"]) and float(r["ub_pct"]) <= 10] == ["2024-07-17_business"]
# filing breakdowns
fbd = [(float(r["breakdown"]), r) for r in rows("e101_breakdown_bisect.csv") if r["margin"] in ("filing", "incumbent") and r["status"] == "value"]
reg("bd.filing_max", "%.2f" % max(b for b, _ in fbd)); reg("bd.filing_n_over_half", str(sum(b > 0.5 for b, _ in fbd)))
assert sum(b > 0.5 for b, _ in fbd) == 4
reg("n.draws", "{:,}".format(int(re.search(r"draws (\d+)", txt("e101_ri_fullctrl_summary_size_floor_top25_top50.txt")).group(1))))
o3 = lambda d, g, e: OAE[(d, g, e)]
FDA = re.match(r"est (\S+), breakdown (\S+), interval \[(\S+), (\S+)\]", R["hd.paperwin.fd_allow"]).groups()
LEDGER += [
    ("from an office-action record of 5.2 million examined applications and applicant filing from 9.1 million utility applications",
     "record of %s examined applications and applicant filing from %s utility" % (mil(R["n.oa_apps"]), mil(R["n.filing"]))),
    ("The filing panel holds 9.1 million utility applications of 12.7 million records", "holds %s utility applications of %s records" % (mil(R["n.filing"]), mil(R["n.records"]))),
    ("and the examiner panel holds the 5.2 million applications", "holds the %s applications" % mil(R["n.oa_apps"])),
    ("it holds between 1 and 12 percent of first non-final actions dated 2007 and 2008, 22 to 34 percent of those dated 2009, 56 to 69 percent for 2010, 89 to 94 percent for 2011, and at least 99.8 percent from 2012 on",
     "holds %s of first non-final actions dated 2007 and 2008, %s of those dated 2009, %s for 2010, %s for 2011, and at least %s from 2012" % (
         R["val.0708"], R["val.09"], R["val.10"], R["val.11"], R["val.12on"])),
    ("so 58,871 empty cells are absent rather than zero; filling them with zeros moves no aggregate filing estimate by more than 0.13 percentage points",
     "so %s empty cells are absent rather than zero; filling them with zeros moves no aggregate filing estimate by more than %s percentage" % (R["rec.zf.absent"], R["rec.zf.max_pp"])),
    ("I re-estimate the model on 2,000 sets of seven control subclasses", "on %s sets" % R["n.draws"]),
    ("the two-sided p-value is 0.012 for large entities and 0.025 for small", "is %s for large entities and %s for small" % (
        R["pool.size_floor.large"].split("p = ")[1], R["pool.size_floor.small"].split("p = ")[1])),
    ("it stays below 0.05 for both entity sizes in pools of the 25, 50, 100, and 200 largest control subclasses",
     "below 0.05" if all(float(R["pool.%s.%s" % (k, e)].split("p = ")[1]) < 0.05 for k in ("top25", "top50", "top100", "top200") for e in ("large", "small")) else "FAILS"),
    ("appears to raise the rate by 38.0% in a window", "by %s%% in" % R["oa.bilski.large"].lstrip("+")),
    ("appear to lower it by roughly 14%", "roughly %d%%" % half(-(fnum(R["oa.myriad.large"]) + fnum(R["oa.american_axle.large"])) / 2)),
    ("the software interval runs from −34.4% to +28.6% at *Myriad*, from −20.8% to +26.8% at *Enfish*, and from −28.7% to +21.4% at *Berkheimer*",
     "from %s%% at *Myriad*, from %s%% at *Enfish*, and from %s%% at *Berkheimer*" % tuple(
         R["ri9.oa.%s_software" % d].replace(" to ", "% to ") for d in ("2013-06-13", "2016-05-12", "2018-02-08"))),
    ("the largest breakdown anywhere on the filing margin is M̄ = 0.85 (Figure D.2", "M̄ = %s (Figure" % R["bd.filing_max"]),
    ("the robust interval for software filing runs from −20.5% to +32.1% at the 2019 Revised PEG", "from %s%% at the 2019" % R["ri9.filing.2019-01-07_software"].replace(" to ", "% to ")),
    ("and from −19.6% to +50.7% at *Alice*", "from %s%% at *Alice*" % R["ri9.filing.2014-06-19_software"].replace(" to ", "% to ")),
    ("None of the 44 aggregate filing cells has an interval inside the 10 percent margin that §4.6 sets, and 33 of them admit",
     "None of the %s aggregate filing cells has an interval inside the 10 percent margin that §4.6 sets, and %s of them" % (R["ri.n_filing"], R["ri.filing_wide20"])),
    ("the tightest, software at the 2024 update, runs from −8.9% to +13.4%", "runs from %s" % R["ri.filing_tight"]),
    ("the software arm breaks down at M̄ = 0.03 among incumbents and 0.19 among entrants; the only",
     "M̄ = %s among incumbents and %s among entrants; the only" % (bdc("incumbent", "2019-01-07", "software_incumbent"), bdc("incumbent", "2019-01-07", "software_entrant"))),
    ("none of the 64 lies within 10 percent of zero", "none of the %s lies" % R["ri.n_cohort"]),
    ("changes no cohort estimate by more than 1.5 percentage points", "more than %s percentage" % R["zf.coh.max_pp1"]),
    ("The §103 rate rises 1.4% for large entities at the 2019 Revised PEG ([+0.2, +2.6])", "rises %s%% for large entities at the 2019 Revised PEG (%s)" % (
        pct(o3("2019-01-07", "103", "large")["att_pct"]).lstrip("+"), ci(o3("2019-01-07", "103", "large")["lo_pct"], o3("2019-01-07", "103", "large")["hi_pct"]))),
    ("it does not move at the 2014 tightening (+0.5%, [−1.3, +2.3])", "tightening (%s%%, %s)" % (pct(o3("2014-06-25", "103", "large")["att_pct"]),
        ci(o3("2014-06-25", "103", "large")["lo_pct"], o3("2014-06-25", "103", "large")["hi_pct"]))),
    ("the June estimate is negative (−11.6% large, −6.9% small)", "(%s%% large, %s%% small)" % (R["oa.2014_tightening_jun_instr.large"], R["oa.2014_tightening_jun_instr.small"])),
    ("raises the business-method §101 rate by 31.8% and breaks down at M̄ = 0.91", "by %s%% and breaks down at M̄ = %s" % (
        BIS[("oa", "2014-06-25", "business")]["att_pct"], bdc("oa", "2014-06-25", "business"))),
    ("the software §112 rate falls 5.6% for large entities at the 2019 Revised PEG ([−8.5, −2.6])", "falls %s%% for large entities at the 2019 Revised PEG (%s)" % (
        pct(o3("2019-01-07", "112", "large")["att_pct"]).lstrip(MINUS), ci(o3("2019-01-07", "112", "large")["lo_pct"], o3("2019-01-07", "112", "large")["hi_pct"]))),
    ("at three-quarters of the aggregate cells the interval admits", "three-quarters" if abs(int(R["ri.filing_wide20"]) / int(R["ri.n_filing"]) - 0.75) < 0.01 else "FAILS"),
    ("The filing panel comprises 9,110,292 utility nonprovisional applications of 12,691,227 total records", "comprises %s utility nonprovisional applications of %s total" % (R["n.filing"], R["n.records"])),
    ("The examiner panel comprises the 5,212,547 applications", "comprises the %s applications" % R["n.oa_apps"]),
    ("aggregated to 82,385 subclass-by-entity-by-office-action-quarter cells across 873 subclasses", "aggregated to %s subclass-by-entity-by-office-action-quarter cells across %s subclasses" % (
        R["n.oa_cells"], R["n.oa_subclasses"])),
    ("lies between 69 and 72 percent for filing years 2012 through 2024 and between 56 and 71 percent before", "lies %s for filing years 2012 through 2024 and %s before" % (
        R["cov.cpc_2012_2024"], R["cov.cpc_pre2012"])),
    ("begins at filing year 2005 and runs 60 to 77 percent", "and runs %s" % R["cov.asg"]),
    ("The largest breakdown anywhere on the filing margin is M̄ = 0.85, and four cells exceed 0.5", "M̄ = %s, and four cells" % R["bd.filing_max"]),
    ("Two are the business arm at the 2024 AI Update (aggregate −9.1%, M̄ = 0.54, and incumbent −12.6%, M̄ = 0.68)",
     "(aggregate %s%%, M̄ = %s, and incumbent %s%%, M̄ = %s)" % (pct(AGG[("2024-07-17", "business")]["att_pct"]), bdc("filing", "2024-07-17", "business"),
                                                           pct(INC[("2024-07-17", "business", "incumbent")]["att_pct"]), bdc("incumbent", "2024-07-17", "business_incumbent"))),
    ("the entrant software arm at that same 2024 event (+13.7%, M̄ = 0.85)", "(%s%%, M̄ = %s)" % (pct(INC[("2024-07-17", "software", "entrant")]["att_pct"]),
                                                                                         bdc("incumbent", "2024-07-17", "software_entrant"))),
    ("the entrant software arm at *American Axle* (+15.0%, M̄ = 0.53)", "(%s%%, M̄ = %s)" % (pct(INC[("2020-07-31", "software", "entrant")]["att_pct"]),
                                                                                      bdc("incumbent", "2020-07-31", "software_entrant"))),
    ("the software arm breaks down at M̄ = 0.02 in the aggregate, 0.03 among incumbents and 0.19 among entrants, so",
     "M̄ = %s in the aggregate, %s among incumbents and %s among entrants, so" % (bdc("filing", "2019-01-07", "software"),
                                                                                 bdc("incumbent", "2019-01-07", "software_incumbent"), bdc("incumbent", "2019-01-07", "software_entrant"))),
    ("The full-sample estimates are −22.6% and −24.9%", "are %s and %s" % (R["oa.peg.large"].split()[0], R["oa.peg.small"].split()[0])),
    ("gives −22.6% for large entities and −24.7% for small", "gives %s%% for large entities and %s%% for small" % (R["wend.large"], R["wend.small"])),
    ("have between 7,949 and 122,658 pre-period first actions, with a median of 23,881", "between %s and %s pre-period first actions, with a median of %s" % (
        R["size.min_software"], R["size.max_software"], R["size.median_software"])),
    ("the smallest has 7,949 pre-period first actions", "has %s pre-period" % R["size.min_software"]),
    ("rises by +16.4% in the pooled path, breaks down at M̄ = 0.51, and has a robust interval at M̄ = 1 of −13.8% to +60.2%",
     "rises by %s in the pooled path, breaks down at M̄ = %s, and has a robust interval at M̄ = 1 of %s to %s" % FDA),
    ("it rises by +16.2%, breaks down at M̄ = 0.34, and has an interval of −24.4% to +78.1%",
     "rises by %s, breaks down at M̄ = %s, and has an interval of %s to %s" % re.match(r"est (\S+), breakdown (\S+), interval \[(\S+), (\S+)\]", R["hd.fullwin.fd_allow"]).groups()),
    ("Seven control subclasses drawn 2,000 times", "drawn %s times" % R["n.draws"]),
    ("one of the 40 examiner cells excludes zero", "one of the %s examiner" % R["ri.n_oa"]),
    ("the business arm at the 2024 AI Update (−5.9% to +9.1%)", "(%s%%)" % R["ri9.oa.2024-07-17_business"].replace(" to ", "% to ")),
    ("None of the 44 aggregate filing cells and none of the 64 incumbent and entrant cells", "None of the %s aggregate filing cells and none of the %s" % (R["ri.n_filing"], R["ri.n_cohort"])),
    ("In the whole file 58,871 such cells are absent, 58,807 of them in the control group and 26 in the software arm",
     "file %s such cells are absent, %s of them in the control group and %s in" % (R["rec.zf.absent"], R["rec.zf.control"], R["rec.zf.software"])),
    ("Re-estimating the 132 aggregate filing estimates with those cells set to zero changes no estimate by more than 0.13 percentage points",
     "the %s aggregate filing estimates with those cells set to zero changes no estimate by more than %s percentage" % (R["rec.zf.n_est"], R["rec.zf.max_pp"])),
    ("Re-estimating the 128 incumbent and entrant estimates on a zero-filled panel changes no estimate by more than 1.46 percentage points",
     "the %s incumbent and entrant estimates on a zero-filled panel changes no estimate by more than %s percentage" % (R["zf.coh.n"], R["zf.coh.max_pp"])),
    ("moves no event-study coefficient by more than 0.0063", "more than %s" % R["zf.coh.max_coef"]),
]
_full = {e: float(OAE[("2019-01-07", "101", e)]["att_pct"]) for e in ("large", "small")}
reg("loo.maxdiff", "%.1f" % max(abs(float(r[e]) - _full[e]) for r in loo for e in ("large", "small")))
LEDGER += [("no single subclass moves the estimate by more than 1.2 points", "more than %s points" % R["loo.maxdiff"])]

# ---- edit set F (review R2): temporal placebo, monthly sensitivity, G07B ------------------
def tp_sections():
    out, cur = {}, None
    for line in txt("e101_check3", "temporal_placebo_summary.txt").splitlines():
        m = re.match(r"(annual|rolling \(every month|rolling, spans clear of agency actions|rolling, spans clear of every ledger action).*: (\d+) dates", line)
        if m:
            cur = {"annual": "annual", "rolling (every month": "all", "rolling, spans clear of agency actions": "agency"}.get(m.group(1), "clear"); out[cur] = {"n": m.group(2)}; continue
        m = re.match(r"\s+(M[12]) (large|small) actual \S+\s+placebo min \S+ max \S+\s+largest \|placebo\| ([\d.]+)%\s+dates with \|placebo\| >= \|actual\| (\d+) of (\d+)\s+p = ([\d.]+)", line)
        if m and cur:
            out[cur][(m.group(1), m.group(2))] = (m.group(3), m.group(4), m.group(6))
    return out
TP = tp_sections()
assert TP["all"]["n"] == "103" and TP["agency"]["n"] == "48" and TP["clear"]["n"] == "25", TP.keys()
TPC = rows("e101_check3", "temporal_placebo.csv")
_tp_big = max(TPC, key=lambda r: abs(float(r["M2_small"])))
_tp_big_pct = "%+.1f" % (100 * (math.exp(float(_tp_big["M2_small"])) - 1))
_month = {"06": "June"}
HM = {r["tag"]: r for r in rows("e101_monthly_honestdid.csv")}
SD = {r["tag"]: r for r in rows("e101_monthly_sd_honestdid.csv")}
_hm = lambda t, k: HM["monthly_%s_febmay" % t][k]
_sd = lambda t, k: SD["monthly_%s_febmay" % t][k]
_p1 = lambda x: pct(x)
_ci = lambda lo, hi: "%s%% to %s%%" % (pct(lo), pct(hi))
_cb = lambda lo, hi: "[%s%%, %s%%]" % (pct(lo), pct(hi))
MES = {}
for r in rows("e101_check4", "monthly_eventstudy.csv"):
    MES.setdefault(r["spec"], {})[int(r["rel_month"])] = float(r["coef"])
def lead_changes(spec):
    x = dict(MES[spec]); x[-1] = 0.0
    lead = [x[k] for k in sorted(x) if k <= -1]
    d1 = [b - a for a, b in zip(lead, lead[1:])]; d2 = [b - a for a, b in zip(d1, d1[1:])]
    return max(abs(v) for v in d1), max(abs(v) for v in d2)
_l1, _l2 = lead_changes("months"), lead_changes("months + filing-year-by-arm FE")
G7 = {r["cell"]: r for r in rows("e101_check3", "g07b_control.csv")}
_g7max = max(abs(float(r["change_pts"])) for r in G7.values())
_tpv = lambda sec, m, e: TP[sec][(m, e)]
def _row(label, a, b):
    return "| %s | %s | %s |" % (label, a, b)
def _tpcell(sec, m, e):
    v, k, pv = _tpv(sec, m, e)
    return "%s%% (%s date%s as far; p = %s)" % (v, k, "" if k == "1" else "s", pv)
LEDGER += [
    ("a step that the same comparison at 103 other months never matches", "at %s other months never" % TP["all"]["n"]
     if all(_tpv("all", "M1", e)[1] == "0" for e in ("large", "small")) else "FAILS"),
    ("The same comparison centered on each of 103 other months from 2012 through 2021 never moves as far in the first specification",
     "each of %s other months" % TP["all"]["n"] if all(_tpv("all", "M1", e)[1] == "0" for e in ("large", "small")) else "FAILS"),
    ("the monthly step breaks down at 0.48 in the paper's specification and 0.43 within filing cohorts",
     "breaks down at %s in the paper's specification and %s within" % (_hm("m1", "breakdown"), _hm("m2", "breakdown"))),
    ("where the largest placebo step is 11.1 percent for large entities and 15.7 percent for small, so the guidance ranks first of 104 dates (p = 0.010)",
     "step is %s percent for large entities and %s percent for small, so the guidance ranks first of %d dates (p = %s)" % (
         _tpv("all", "M1", "large")[0], _tpv("all", "M1", "small")[0], int(TP["all"]["n"]) + 1, _tpv("all", "M1", "large")[2])),
    ("as it does among the 48 dates whose spans avoid every agency action of the ledger (p = 0.020) and the 25 that also avoid every court decision (p = 0.038)",
     "among the %s dates whose spans avoid every agency action of the ledger (p = %s) and the %s that also avoid every court decision (p = %s)" % (
         TP["agency"]["n"], _tpv("agency", "M1", "large")[2], TP["clear"]["n"], _tpv("clear", "M1", "large")[2])
     if all(_tpv(k, "M1", e)[1] == "0" for k in ("agency", "clear") for e in ("large", "small")) else "FAILS"),
    ("no other January moves more than 7.1 percent for large entities or 8.7 percent for small",
     "more than %s percent for large entities or %s percent for small" % (_tpv("annual", "M1", "large")[0], _tpv("annual", "M1", "small")[0])
     if TP["annual"]["n"] == "8" else "FAILS"),
    ("the eight January dates cannot fall below 0.111", "cannot fall below %.3f" % (1 / (1 + int(TP["annual"]["n"])))),
    ("Within filing cohorts one date, June 2019, moves further than the small-entity step, by +26.8 percent",
     "one date, %s %s, moves further than the small-entity step, by %s percent" % (_month[_tp_big["date"][5:]], _tp_big["date"][:4], _tp_big_pct)
     if _tpv("all", "M2", "small")[1] == "1" else "FAILS"),
    ("changes no headline estimate by more than 0.10 points (Appendix A.2)", "more than %.2f points" % (math.ceil(_g7max * 100) / 100)),
    ("changes no headline examiner estimate by more than 0.10 points, and the quarterly estimates stay −22.6% and −24.9%",
     "more than %.2f points, and the quarterly estimates stay %s%% and %s%%" % (math.ceil(_g7max * 100) / 100,
         pct(G7["q8_large"]["g07b_control_pct"]), pct(G7["q8_small"]["g07b_control_pct"]))),
    ("returns −23.4% in the paper's specification and −19.4% within filing cohorts, the relative-magnitudes breakdown is 0.48 and 0.43, with robust intervals at M̄ = 1 of −56.1% to +29.8% and −50.4% to +28.3%",
     "returns %s%% in the paper's specification and %s%% within filing cohorts, the relative-magnitudes breakdown is %s and %s, with robust intervals at M̄ = 1 of %s and %s" % (
         pct(_hm("m1", "att_pct")), pct(_hm("m2", "att_pct")), _hm("m1", "breakdown"), _hm("m2", "breakdown"),
         _ci(_hm("m1", "lb_pct_M1"), _hm("m1", "ub_pct_M1")), _ci(_hm("m2", "lb_pct_M1"), _hm("m2", "ub_pct_M1")))),
    ("breaks down at 0.011 and 0.012 log points per month, under a tenth of the largest such change among the 2018 leads, 0.150 and 0.137",
     "breaks down at %s and %s log points per month, under a tenth of the largest such change among the 2018 leads, %.3f and %.3f" % (
         _sd("m1", "breakdown_M"), _sd("m2", "breakdown_M"), float(_sd("m1", "benchmark_M")), float(_sd("m2", "benchmark_M")))
     if max(float(_sd(t, "breakdown_ratio")) for t in ("m1", "m2")) < 0.1 and abs(_l1[1] - float(_sd("m1", "benchmark_M"))) < 5e-4
        and abs(_l2[1] - float(_sd("m2", "benchmark_M"))) < 5e-4 else "FAILS"),
    ("the monthly step withstands under half of a pre-trend-sized violation", "under half" if max(float(_hm(t, "breakdown")) for t in ("m1", "m2")) < 0.5 else "FAILS"),
    (_row("Monthly step, large entities", R["rim.M1.large"].split(",")[0], R["rim.M2.large"].split(",")[0]),
     _row("Monthly step, large entities", R["rim.M1.large"].split(",")[0], R["rim.M2.large"].split(",")[0])),
    (_row("Monthly step, small entities", R["rim.M1.small"].split(",")[0], R["rim.M2.small"].split(",")[0]),
     _row("Monthly step, small entities", R["rim.M1.small"].split(",")[0], R["rim.M2.small"].split(",")[0])),
]
for _sec, _lab in (("annual", "8 January dates"), ("all", "103 dates"), ("agency", "48 dates clear of agency actions"), ("clear", "25 dates clear of every ledger action")):
    for _e in ("large", "small"):
        _r = _row("Largest placebo step, %s, %s entities" % (_lab, _e), _tpcell(_sec, "M1", _e), _tpcell(_sec, "M2", _e))
        LEDGER.append((_r, _r))
for _lab, _a, _b in (("Sensitivity target, February to May 2019", pct(_hm("m1", "att_pct")) + "%", pct(_hm("m2", "att_pct")) + "%"),
                     ("Relative magnitudes: breakdown M̄", _hm("m1", "breakdown"), _hm("m2", "breakdown")),
                     ("Relative magnitudes: interval at M̄ = 1", _cb(_hm("m1", "lb_pct_M1"), _hm("m1", "ub_pct_M1")), _cb(_hm("m2", "lb_pct_M1"), _hm("m2", "ub_pct_M1"))),
                     ("Smoothness: breakdown M", _sd("m1", "breakdown_M"), _sd("m2", "breakdown_M")),
                     ("Smoothness: benchmark", "%.3f" % float(_sd("m1", "benchmark_M")), "%.3f" % float(_sd("m2", "benchmark_M"))),
                     ("Smoothness: interval at the benchmark", _cb(_sd("m1", "lb_pct_bench"), _sd("m1", "ub_pct_bench")), _cb(_sd("m2", "lb_pct_bench"), _sd("m2", "ub_pct_bench")))):
    _r = _row(_lab, _a, _b); LEDGER.append((_r, _r))
EXEMPT += [r"O'Brien 2026[ab]", r"U\.S\. Patent \d,\d{3},\d{3}"]
EXEMPT += [r"version 1\.0\.0 \(https://doi\.org/10\.5281/zenodo\.25319796\)"]  # the deposit (edit set H)
_sd = _ilu_spec = None

import importlib.util as _ilu
_sp = _ilu.spec_from_file_location("e101_irle_tables", os.path.join(ROOT, "submission", "checks", "e101_irle_tables.py"))
_ET = _ilu.module_from_spec(_sp); _sp.loader.exec_module(_ET)
for _rows in _ET.tables().values():
    LEDGER += [(row, row) for row in _rows[2:]]



def main(argv):
    if "--registry" in argv:
        for k in sorted(R):
            print("%-48s %s" % (k, R[k]))
        print("registry entries: %d" % len(R))
        return 0
    raw = open(MS, "rb").read()
    fails, notes = [], []
    if raw.count(b"\r\n") != raw.count(b"\n"):
        fails.append("line endings are not all CRLF")
    s = raw.decode("utf-8").replace("\r\n", "\n")
    for ch, name in [("—", "em-dash"), ("–", "en-dash"), ("“", "curly quote"),
                     ("”", "curly quote"), ("’", "curly apostrophe")]:
        if ch in s:
            fails.append("%s present (%d)" % (name, s.count(ch)))
    if re.search(r"(?<![\w.\-])-\d", s):
        fails.append("ASCII hyphen used as a minus sign")
    masked = s
    for phrase, derived in sorted(LEDGER, key=lambda t: -len(t[0])):
        val = R.get(derived, derived)
        if phrase not in s:
            fails.append("ledger phrase missing from manuscript: " + phrase)
        elif val not in phrase:
            fails.append("MISMATCH: manuscript says '%s'; file of record gives '%s'" % (phrase, val))
        masked = masked.replace(phrase, " ")
    for pat in EXEMPT:
        masked = re.sub(pat, " ", masked, flags=re.M)
    left = re.findall(r"[+−]?\d[\d,]*\.\d+|\d{1,3}(?:,\d{3})+|\d{4,}|\d+(?=%| percent)", masked)
    msg = "numbers with no ledger entry: %d distinct" % len(set(left))
    if "--show" in argv:
        for t in sorted(set(left)):
            for mm in re.finditer(re.escape(t), masked):
                print("UNLEDGERED %-10s ...%s..." % (t, masked[max(0, mm.start() - 70):mm.end() + 30].replace("\n", " ")))
                break
    (fails if ("--strict" in argv and left) else notes).append(msg + ("" if "--strict" in argv else " (reported; --strict fails)"))
    ABBR = (r"(?:et al|e\.g|i\.e|U\.S|U\.S\.C|v|Fed|Cir|No|Inc|Co|Corp|Mfg|Am|Jan|Feb|Mar|Apr|Aug|Sept|Oct|Nov|Dec|Pub|"
            r"Stat|pp|Reg|Supp|Ass'n|Int'l|Prop|Rev|J|L|Ct|Sec|Jr|Dr|St|vs|cf|Fig)")
    def nsent(p):
        t = re.sub(r"\b(%s)\." % ABBR, lambda m: m.group(0).replace(".", "\x00"), p)
        t = re.sub(r"(?<=\d)\.(?=\d)", "\x00", t)
        t = re.sub(r"\.(?=py\b|R\b|csv\b|txt\b|md\b|gz\b)", "\x00", t)
        return len([x for x in re.split(r"(?<=[.?!])[*\")\]]*\s+(?=[A-Z*§\"(\d])", t) if x.strip()])
    long_short, sec, top = 0, "", ""
    for p in s.split("\n\n"):
        if p.startswith("#"):
            sec = p.split("\n")[0]
            if sec.startswith("## "):
                top = sec
            continue
        if (not p.strip() or sec in ("## Abstract", "## References") or top == "## Declarations" or sec.startswith(("### Scholarly", "### Cases", "### Federal"))
                or p.startswith(("|", "**Table", "**Figure", "Figure ", "<!--", "Michael O'Brien"))):
            continue
        if not 3 <= nsent(p) <= 5:
            long_short += 1
            if "--show" in argv:
                print("PARAGRAPH %d sentences: %s..." % (nsent(p), p[:150]))
    notes.append("paragraphs outside 3 to 5 sentences, abstract, declarations and references aside: %d" % long_short)
    print("words: %d   registry: %d   ledger: %d" % (len(re.findall(r"\S+", s)), len(R), len(LEDGER)))
    for n in notes:
        print("NOTE  " + n)
    for f in fails:
        print("FAIL  " + f)
    print("RESULT: " + ("FAIL" if fails else "PASS"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
