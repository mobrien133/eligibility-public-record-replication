#!/usr/bin/env python3
"""
e101_28_constructions_fullwindow.py -- revision plan R2, step 3: every construction
of Table B.4.3 on the full lead window, so the sensitivity table has each construction
on each window.

LOCKED DESIGN DECISIONS (2026-12-15)
  1. The fifteen constructions are rebuilt exactly as e101_14, e101_16 and e101_19 build
     them (their own modules and helpers are imported; the taxonomy variants are
     rebuilt by e101_16's taxonomy(), which calls e101_00's rule):
       loo_none, loo_<SUB> x7            e101_14 (b)
       fd_uncond, fd_cond, fd_allow      e101_14 (a), PatEx transaction panel
       tax_frozen, tax_strict_control,
       tax_frozen_strict                 e101_16
       primary_cpc, primary_strict       e101_19
  2. Each construction is estimated twice with e101_06's event-study specification:
       paper window (-8 to +4): GATE, must equal the betahat on file in
         e101_honestdid_fd/ to 1e-6, construction by construction;
       full window (2012Q1 to 2020Q1, -28 to +4): exported to
         e101_honestdid_fullwindow/ (same tags) for e101_29 (PC).
  3. Nothing of record is overwritten: e101_14, e101_16 and e101_19 are imported, not
     run, and their text outputs are not written.
  4. Writes e101_honestdid_fullwindow/ and e101_check2_constructions.txt.
USAGE  python e101_28_constructions_fullwindow.py   (pyfixest 0.60.0)
ASCII only.
"""
import importlib.util, json, os, sys, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
X = load("e101_14", "e101_14_export_fd_honestdid.py"); E = X.E
M16 = load("e101_16", "e101_16_taxonomy_robustness.py")
M19 = load("e101_19", "e101_19_primary_cpc_estimates.py")
OUT = "e101_honestdid_fullwindow"; FILED = "e101_honestdid_fd"
EVQ = E.ev_qindex("2019-01-07"); FULL = EVQ - 2012 * 4
CLV = {"CRV1": "subclass"}
log_lines = []


def say(s=""):
    print(s, flush=True); log_lines.append(s)


def es_path(long, y):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        es = E._fit("%s ~ i(rel, treated, ref=-1) | subclass^entity_size + q^entity_size" % y, long, "log_first", CLV)
    terms = [t for t in es.coef().index if E._parse_rel(t) is not None and "treated" in t]
    rels = [E._parse_rel(t) for t in terms]; o = np.argsort(rels)
    terms = [terms[i] for i in o]; rels = [rels[i] for i in o]
    names = list(es._coefnames); idx = [names.index(t) for t in terms]
    return np.array(rels), np.array([es.coef()[t] for t in terms]), np.asarray(es._vcov)[np.ix_(idx, idx)]


def window_fd(fd, pre, y, expo):
    w = fd[(fd["q"] >= EVQ - pre) & (fd["q"] <= EVQ + 4)].copy()
    w["treated"] = (w["group"] == "software").astype(int); w["rel"] = w["q"] - EVQ
    d = w[w[expo] > 0].copy(); d["log_first"] = np.log(d[expo]); return d


def builders():
    panel = E.load_panel(HERE, "2024-12")
    subs = sorted(panel.loc[panel["group"] == "software", "subclass"].unique())
    b = {"loo_none": ("n_101", lambda pre: E.make_long(panel, "software", EVQ, pre, 4))}
    for s in subs:
        b["loo_%s" % s] = ("n_101", lambda pre, s=s: E.make_long(panel[panel["subclass"] != s], "software", EVQ, pre, 4))
    fd = pd.read_csv(os.path.join(HERE, "e101_panel_fd_subclass.csv"), dtype={"subclass": str})
    fd["q"] = fd["oa_period"].map(E.q_index)
    fd = fd[fd["entity_size"].isin(["large", "small"]) & fd["group"].isin(["software", "control"])]
    for tag, y, expo in (("fd_uncond", "n_101", "n_first_m"), ("fd_allow", "n_allow", "n_first"),
                         ("fd_cond", "n_101", "n_ctnf_m")):
        b[tag] = (y, lambda pre, y=y, expo=expo: window_fd(fd, pre, y, expo))
    # taxonomy variants, as e101_16
    T = M16.T
    cases = T.read_cases(os.path.join(HERE, "ieg_sme_crt_decisions.xlsx"))
    dates = pd.to_datetime([c["date"] for c in cases], errors="coerce")
    record = json.load(open(os.path.join(HERE, "e101_affected_cpc.json")))
    frozen = M16.taxonomy([c for c, d in zip(cases, dates) if pd.notna(d) and d < M16.CUT])
    arms = ("software", "business_method", "life_science", "other_affected")
    any_all = {s for c in cases for s in c["subclasses"]}
    any_pre = {s for c, d in zip(cases, dates) if pd.notna(d) and d < M16.CUT for s in c["subclasses"]}
    def variant(tax, touched):
        gm = {s: a for a in arms for s in tax[a]}
        p = panel.copy(); p["group"] = p["subclass"].map(lambda s: gm.get(s, "control"))
        if touched is not None:
            p = p[~((p["group"] == "control") & p["subclass"].isin(touched))]
        return p
    for tag, p in (("tax_frozen", variant(frozen, None)), ("tax_strict_control", variant(record, any_all)),
                   ("tax_frozen_strict", variant(frozen, any_pre))):
        b[tag] = ("n_101", lambda pre, p=p: E.make_long(p, "software", EVQ, pre, 4))
    # primary subclass, as e101_19
    old = E.PANEL; E.PANEL = "e101_panel_oa_subclass_primary.csv"
    pp = E.load_panel(HERE, "2024-12"); E.PANEL = old
    b["primary_cpc"] = ("n_101", lambda pre: E.make_long(pp, "software", EVQ, pre, 4))
    pps = pp[~((pp["group"] == "control") & pp["subclass"].isin(M19.LIT))]
    b["primary_strict"] = ("n_101", lambda pre: E.make_long(pps, "software", EVQ, pre, 4))
    return b


def main():
    os.makedirs(os.path.join(HERE, OUT), exist_ok=True)
    b = builders()
    say("%d constructions" % len(b))
    ok = True
    for tag, (y, mk) in b.items():
        r8, b8, _ = es_path(mk(8), y)
        ref = pd.read_csv(os.path.join(HERE, FILED, "betahat_%s.csv" % tag))
        d = np.abs(b8 - ref["beta"].values).max() if len(b8) == len(ref) else np.inf
        ok &= d < 1e-6
        rf, bf, Vf = es_path(mk(FULL), y)
        pd.DataFrame({"rel": rf, "beta": bf}).to_csv(os.path.join(HERE, OUT, "betahat_%s.csv" % tag), index=False)
        pd.DataFrame(Vf).to_csv(os.path.join(HERE, OUT, "sigma_%s.csv" % tag), index=False)
        say("%-20s paper-window gate |diff| %.1e; full window %d leads, post mean %+.1f%% (paper window %+.1f%%)"
            % (tag, d, int((rf < 0).sum()), 100 * (np.exp(bf[rf >= 0].mean()) - 1), 100 * (np.exp(b8[r8 >= 0].mean()) - 1)))
    if not ok:
        say("GATE FAIL: at least one paper-window path differs from the export on file")
        open(os.path.join(HERE, "e101_check2_constructions.txt"), "w").write("\n".join(log_lines) + "\n")
        sys.exit(1)
    say("GATE PASS: every paper-window path equals its export on file")
    open(os.path.join(HERE, "e101_check2_constructions.txt"), "w").write("\n".join(log_lines) + "\n")


if __name__ == "__main__":
    main()
