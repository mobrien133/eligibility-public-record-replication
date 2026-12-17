#!/usr/bin/env python3
"""
e101_19_primary_cpc_estimates.py -- the 2019 Revised PEG software estimate on the
primary-CPC examiner panel (outside review R3, section 4.4).

LOCKED DESIGN DECISIONS
  1. Panel: e101_panel_oa_subclass_primary.csv (e101_18 --primary): each application in
     its primary subclass only. Specification, window and _fit are e101_06's.
  2. Reports the per-entity estimates beside the all-subclass panel's, the number of
     treated and control subclasses, and first-action counts, and exports the pooled
     event-study path to e101_honestdid_fd/ (tag primary_cpc) by e101_14's routine.
  3. Also the strict-control variant on this panel (tag primary_strict), since the
     taxonomy check found 19 lightly litigated subclasses in the control group.
USAGE  python e101_19_primary_cpc_estimates.py     (needs pyfixest 0.60.0)
OUTPUT e101_primary_cpc_estimates.txt, e101_honestdid_fd/*primary*.csv
ASCII only.
"""
import importlib.util, os, warnings
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
X = load("e101_14", "e101_14_export_fd_honestdid.py"); E = X.E
out = []
LIT = "A45D B29C B60K C05F C06Q C07D C11C C12N D21F E21B F16F G01J G01P G07C G09B G09F H01Q H04N H05K".split()


def say(s=""):
    print(s, flush=True); out.append(s)


def est(panel, name, tag):
    evq = E.ev_qindex("2019-01-07")
    long = E.make_long(panel, "software", evq, 8, 4)
    res = []
    for ent in ("large", "small"):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m = E._fit("n_101 ~ treat_post | subclass + q", long[long.entity_size == ent], "log_first", {"CRV1": "subclass"})
        a, lo, hi, _, _ = E._att(m, "treat_post"); res.append("%s %+.1f%% [%+.1f, %+.1f]" % (ent, a, lo, hi))
    say("  %-28s treated %d, control %d, first actions in window %d (software %d):  %s" % (
        name, long.loc[long.treated == 1, "subclass"].nunique(), long.loc[long.treated == 0, "subclass"].nunique(),
        int(long.n_first.sum()), int(long.loc[long.treated == 1, "n_first"].sum()), "   ".join(res)))
    if tag:
        X.path(long, "n_101", tag)


def main():
    old = E.PANEL
    say("2019 Revised PEG, software s.101 rate, percent change [95% CI]:")
    est(E.load_panel(HERE, "2024-12"), "all subclasses (of record)", None)
    E.PANEL = "e101_panel_oa_subclass_primary.csv"
    p = E.load_panel(HERE, "2024-12"); E.PANEL = old
    est(p, "primary subclass only", "primary_cpc")
    est(p[~((p["group"] == "control") & p["subclass"].isin(LIT))], "primary, strict control", "primary_strict")
    open(os.path.join(HERE, "e101_primary_cpc_estimates.txt"), "w").write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
