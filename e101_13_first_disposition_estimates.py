#!/usr/bin/env python3
"""
e101_13_first_disposition_estimates.py -- Section 101 paper: does the 2019 examiner
result survive when first-action allowances are in the denominator?

LOCKED DESIGN DECISIONS
  1. Panel: e101_panel_fd_subclass.csv (e101_12). Event: 2019 Revised PEG, 2019-01-07.
     Window, fixed effects, clustering and estimator are e101_06's (Poisson, subclass
     and quarter fixed effects, exposure offset, -8 to +4 quarters, cluster subclass);
     e101_06's own _fit and ev_qindex are imported.
  2. Three outcomes, each by entity size, each arm against control:
       allow   first-action allowances / all first dispositions
       uncond  first dispositions with a s.101 rejection / first dispositions with
               known grounds (n_first_m)         <- the reviewers' outcome
       cond    the same numerator / CTNF-first with known grounds (n_ctnf_m)
               <- the paper's outcome rebuilt from this source, as a cross-check
  3. Also the event-study path of each outcome for the software arm (reference
     quarter -1), and raw shares by year, so pre-trends are visible.
  4. Reads one file, writes two. Needs pyfixest 0.60.0 (offset).
USAGE  python e101_13_first_disposition_estimates.py
OUTPUT e101_fd_estimates.csv, e101_fd_summary.txt
ASCII only.
"""
import importlib.util, os, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("e101_06", os.path.join(HERE, "e101_06_estimate_oa.py"))
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)
EVENT, PRE, POST = "2019-01-07", 8, 4
OUTCOMES = {"allow": ("n_allow", "n_first"), "uncond": ("n_101", "n_first_m"), "cond": ("n_101", "n_ctnf_m")}
ARMS = ["software", "business_method", "life_science", "other_affected"]
out = []


def say(s=""):
    print(s, flush=True); out.append(s)


def main():
    df = pd.read_csv(os.path.join(HERE, "e101_panel_fd_subclass.csv"), dtype={"subclass": str})
    df["q"] = df["oa_period"].map(E.q_index)
    evq = E.ev_qindex(EVENT)
    w = df[(df["q"] >= evq - PRE) & (df["q"] <= evq + POST) & df["entity_size"].isin(["large", "small"])].copy()
    w["rel"] = w["q"] - evq; w["post"] = (w["rel"] >= 0).astype(int)
    say("e101_13: 2019 Revised PEG with first-action allowances in the denominator")
    say("window %s to %s" % (w["oa_period"].min(), w["oa_period"].max()))
    say(); say("raw shares, software vs control, by year (subclass-counted, both entity sizes):")
    say("  year  arm        allow/first   s101/first_m   s101/ctnf_m")
    yr = w.assign(year=w["oa_period"].str[:4])
    for (y, g), d in yr[yr["group"].isin(["software", "control"])].groupby(["year", "group"]):
        say("  %s  %-9s %10.1f%% %13.1f%% %12.1f%%" % (y, g, 100 * d.n_allow.sum() / d.n_first.sum(),
            100 * d.n_101.sum() / d.n_first_m.sum(), 100 * d.n_101.sum() / d.n_ctnf_m.sum()))
    rows = []
    say(); say("difference-in-differences, percent change in the rate [95% CI]:")
    for arm in ARMS:
        a = w[w["group"].isin([arm, "control"])].copy()
        a["treated"] = (a["group"] == arm).astype(int); a["treat_post"] = a["treated"] * a["post"]
        for name, (y, expo) in OUTCOMES.items():
            for ent in ("large", "small"):
                d = a[(a["entity_size"] == ent) & (a[expo] > 0)].copy()
                d["log_expo"] = np.log(d[expo])
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    m = E._fit("%s ~ treat_post | subclass + q" % y, d, "log_expo", {"CRV1": "subclass"})
                t = m.tidy(); b, se = t.loc["treat_post", "Estimate"], t.loc["treat_post", "Std. Error"]
                r = dict(arm=arm, outcome=name, entity=ent, coef=b, se=se,
                         att_pct=100 * (np.exp(b) - 1), lo=100 * (np.exp(b - 1.96 * se) - 1),
                         hi=100 * (np.exp(b + 1.96 * se) - 1), n=len(d), kind="did", rel="")
                rows.append(r)
                say("  %-15s %-6s %-5s %+6.1f%%  [%+6.1f, %+6.1f]   n=%d" % (arm, name, ent, r["att_pct"], r["lo"], r["hi"], r["n"]))
    say(); say("event-study path, software arm, both entity sizes pooled with entity-by-quarter effects (reference quarter -1):")
    a = w[w["group"].isin(["software", "control"])].copy()
    a["treated"] = (a["group"] == "software").astype(int)
    rels = [r for r in range(-PRE, POST + 1) if r != -1]
    for r in rels:
        a["es_%s" % (("m%d" % -r) if r < 0 else ("p%d" % r))] = ((a["rel"] == r) & (a["treated"] == 1)).astype(int)
    terms = [c for c in a.columns if c.startswith("es_")]
    a["eq"] = a["entity_size"] + "_" + a["q"].astype(str); a["se_"] = a["subclass"] + "_" + a["entity_size"]
    for name, (y, expo) in OUTCOMES.items():
        d = a[a[expo] > 0].copy(); d["log_expo"] = np.log(d[expo])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m = E._fit("%s ~ %s | se_ + eq" % (y, " + ".join(terms)), d, "log_expo", {"CRV1": "subclass"})
        t = m.tidy(); line = []
        for r, term in zip(rels, terms):
            b, se = t.loc[term, "Estimate"], t.loc[term, "Std. Error"]
            rows.append(dict(arm="software", outcome=name, entity="pooled", coef=b, se=se, att_pct=100 * (np.exp(b) - 1),
                             lo=100 * (np.exp(b - 1.96 * se) - 1), hi=100 * (np.exp(b + 1.96 * se) - 1), n=len(d), kind="es", rel=r))
            line.append("%+d:%+.1f%s" % (r, 100 * (np.exp(b) - 1), "*" if abs(b / se) > 1.96 else ""))
        say("  %-6s %s" % (name, "  ".join(line)))
    say("  (* marks |t| > 1.96)")
    pd.DataFrame(rows).to_csv(os.path.join(HERE, "e101_fd_estimates.csv"), index=False)
    open(os.path.join(HERE, "e101_fd_summary.txt"), "w").write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
