#!/usr/bin/env python3
"""
e101_16_taxonomy_robustness.py -- Section 101 paper, outside review R3 section 4.4:
does the 2019 examiner result depend on (a) litigation decided AFTER the 2019 guidance
entering the treatment taxonomy, or (b) lightly litigated subclasses sitting in the
control group?

LOCKED DESIGN DECISIONS
  1. Taxonomy rule is e101_00's, unchanged: its own read_cases and build are called,
     with the case list filtered first. Nothing in the repository root is overwritten;
     alternative taxonomies are written to a temporary folder.
  2. Variants of the 2019 Revised PEG software estimate (paper's panel
     e101_panel_oa_subclass.csv, e101_06's specification and _fit):
       baseline        the taxonomy of record
       frozen          taxonomy from decisions dated before 2019-01-07 only
       strict_control  taxonomy of record, with every control subclass that appears
                       in ANY chart decision removed from the control group
       frozen_strict   both
     A subclass's arm is a function of the subclass, so the panel is re-labelled, not
     rebuilt.
  3. Reports per-entity estimates and exports the pooled event-study path of each
     variant to e101_honestdid_fd/ (tags tax_*), by e101_14's routine, for the
     sensitivity analysis.
USAGE  python e101_16_taxonomy_robustness.py     (needs pyfixest 0.60.0)
OUTPUT e101_taxonomy_robustness.txt, e101_honestdid_fd/betahat_tax_*.csv, sigma_tax_*.csv
ASCII only.
"""
import importlib.util, json, os, re, shutil, tempfile, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
T = load("e101_00", "e101_00_build_affected_cpc.py")
X = load("e101_14", "e101_14_export_fd_honestdid.py")
E = X.E
CUT = pd.Timestamp("2019-01-07"); out = []


def say(s=""):
    print(s, flush=True); out.append(s)


def taxonomy(cases):
    d = tempfile.mkdtemp()
    shutil.copy(os.path.join(HERE, "ieg_sme_crt_decisions.xlsx"), d)
    orig = T.read_cases
    T.read_cases = lambda path: cases
    try:
        T.build(d, 3)
    finally:
        T.read_cases = orig
    return json.load(open(os.path.join(d, T.OUT_JSON)))


def main():
    cases = T.read_cases(os.path.join(HERE, "ieg_sme_crt_decisions.xlsx"))
    dates = pd.to_datetime([c["date"] for c in cases], errors="coerce")
    say("chart cases: %d; undated: %d; decided before 2019-01-07: %d; on or after: %d" % (
        len(cases), int(dates.isna().sum()), int((dates < CUT).sum()), int((dates >= CUT).sum())))
    if dates.isna().any():
        say("  undated cases are kept in the frozen taxonomy only if listed here: none are kept")
    record = json.load(open(os.path.join(HERE, "e101_affected_cpc.json")))
    base = taxonomy(cases)
    arms = ("software", "business_method", "life_science", "other_affected")
    assert all(base[a] == record[a] for a in arms), "rebuilt taxonomy differs from the taxonomy of record"
    say("rebuilt taxonomy reproduces e101_affected_cpc.json")
    frozen = taxonomy([c for c, d in zip(cases, dates) if pd.notna(d) and d < CUT])
    for a in arms:
        say("  %-16s record %s" % (a, record[a]))
        if frozen[a] != record[a]:
            say("  %-16s FROZEN %s" % ("", frozen[a]))
    any_all = {s for c in cases for s in c["subclasses"]}
    any_pre = {s for c, d in zip(cases, dates) if pd.notna(d) and d < CUT for s in c["subclasses"]}

    panel = E.load_panel(HERE, "2024-12")
    evq = E.ev_qindex("2019-01-07")
    present = set(panel["subclass"])
    def variant(tax, touched):
        gm = {s: a for a in arms for s in tax[a]}
        p = panel.copy(); p["group"] = p["subclass"].map(lambda s: gm.get(s, "control"))
        if touched is not None:
            p = p[~((p["group"] == "control") & p["subclass"].isin(touched))]
        return p
    variants = {"baseline": variant(record, None), "frozen": variant(frozen, None),
                "strict_control": variant(record, any_all), "frozen_strict": variant(frozen, any_pre)}
    lit_ctrl = sorted((any_all - set(record["all_affected_subclasses"])) & present)
    say("control subclasses that appear in at least one chart decision (below the 3-patent threshold): %d" % len(lit_ctrl))
    say("  " + " ".join(lit_ctrl))
    say()
    say("2019 Revised PEG, software s.101 rate, percent change [95% CI]:")
    for name, p in variants.items():
        long = E.make_long(p, "software", evq, 8, 4)
        nt = long.loc[long.treated == 1, "subclass"].nunique(); nc = long.loc[long.treated == 0, "subclass"].nunique()
        res = []
        for ent in ("large", "small"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m = E._fit("n_101 ~ treat_post | subclass + q", long[long.entity_size == ent], "log_first", {"CRV1": "subclass"})
            a, lo, hi, _, _ = E._att(m, "treat_post"); res.append("%s %+.1f%% [%+.1f, %+.1f]" % (ent, a, lo, hi))
        say("  %-15s treated %d, control %d:  %s" % (name, nt, nc, "   ".join(res)))
        if name != "baseline":
            X.path(long, "n_101", "tax_%s" % name)
    open(os.path.join(HERE, "e101_taxonomy_robustness.txt"), "w").write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
