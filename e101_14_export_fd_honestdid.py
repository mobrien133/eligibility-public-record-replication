#!/usr/bin/env python3
"""
e101_14_export_fd_honestdid.py -- export event-study paths for the sensitivity analysis
of (a) the first-disposition outcomes and (b) the leave-one-software-subclass-out
versions of the paper's 2019 examiner estimate (outside review R3, sections 4.1, 4.3).

LOCKED DESIGN DECISIONS
  1. The event-study specification is e101_06's, unchanged:
       y ~ i(rel, treated, ref=-1) | subclass^entity_size + q^entity_size,
     Poisson, exposure offset, cluster subclass, window -8 to +4, event 2019-01-07,
     software against control. e101_06's _fit and _parse_rel are imported and the
     export mirrors its _export_hd (betahat_<tag>.csv with rel and beta, sigma_<tag>.csv).
  2. Cells written to e101_honestdid_fd/:
       fd_uncond   s.101 rejections / first dispositions with known grounds
       fd_allow    first-action allowances / all first dispositions
       fd_cond     s.101 rejections / CTNF-first with known grounds (cross-check)
       loo_none    the paper's outcome from e101_panel_oa_subclass.csv, nothing dropped
       loo_<SUB>   the same with software subclass <SUB> dropped (seven cells)
  3. Validation: loo_none must reproduce the betahat already on file for the
     cornerstone (e101_honestdid_oa/betahat_2019-01-07_software.csv) to 1e-6, or the
     script stops. That ties the new cells to the estimator of record.
  4. No silent failure: any fit or export error stops the script.
USAGE  python e101_14_export_fd_honestdid.py      (needs pyfixest 0.60.0)
OUTPUT e101_honestdid_fd/betahat_*.csv, sigma_*.csv
ASCII only.
"""
import importlib.util, os, sys, warnings
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("e101_06", os.path.join(HERE, "e101_06_estimate_oa.py"))
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)
EVENT, PRE, POST, OUTDIR = "2019-01-07", 8, 4, "e101_honestdid_fd"


def path(long, y, tag):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        es = E._fit("%s ~ i(rel, treated, ref=-1) | subclass^entity_size + q^entity_size" % y,
                    long, "log_first", {"CRV1": "subclass"})
    if es is None:
        sys.exit("fit failed for %s" % tag)
    t = es.tidy(); terms, rels = [], []
    for term in t.index:
        r = E._parse_rel(term)
        if r is not None and "treated" in term:
            terms.append(term); rels.append(r)
    order = np.argsort(rels); terms = [terms[i] for i in order]; rels = [rels[i] for i in order]
    if rels != [r for r in range(-PRE, POST + 1) if r != -1]:
        sys.exit("unexpected relative periods for %s: %s" % (tag, rels))
    names = list(es._coefnames); V = np.asarray(es._vcov); idx = [names.index(x) for x in terms]
    beta = np.array([es.coef()[x] for x in terms]); sigma = V[np.ix_(idx, idx)]
    os.makedirs(os.path.join(HERE, OUTDIR), exist_ok=True)
    pd.DataFrame({"rel": rels, "beta": beta}).to_csv(os.path.join(HERE, OUTDIR, "betahat_%s.csv" % tag), index=False)
    pd.DataFrame(sigma).to_csv(os.path.join(HERE, OUTDIR, "sigma_%s.csv" % tag), index=False)
    post = beta[[i for i, r in enumerate(rels) if r >= 0]].mean()
    print("  %-12s post-period average %+.1f%%" % (tag, 100 * (np.exp(post) - 1)), flush=True)
    return beta


def main():
    evq = E.ev_qindex(EVENT)
    # (b) leave-one-out on the paper's panel
    panel = E.load_panel(HERE, "2024-12")
    subs = sorted(panel.loc[panel["group"] == "software", "subclass"].unique())
    assert len(subs) == 7, subs
    b0 = path(E.make_long(panel, "software", evq, PRE, POST), "n_101", "loo_none")
    ref = pd.read_csv(os.path.join(HERE, "e101_honestdid_oa", "betahat_2019-01-07_software.csv"))["beta"].values
    if not np.allclose(b0, ref, atol=1e-6):
        sys.exit("VALIDATION FAIL: loo_none does not reproduce the cornerstone betahat (max diff %.2e)" % np.abs(b0 - ref).max())
    print("VALIDATION PASS: loo_none reproduces the cornerstone betahat on file", flush=True)
    for s in subs:
        path(E.make_long(panel[panel["subclass"] != s], "software", evq, PRE, POST), "n_101", "loo_%s" % s)
    # (a) first-disposition outcomes
    fd = pd.read_csv(os.path.join(HERE, "e101_panel_fd_subclass.csv"), dtype={"subclass": str})
    fd["q"] = fd["oa_period"].map(E.q_index)
    fd = fd[fd["entity_size"].isin(["large", "small"]) & fd["group"].isin(["software", "control"])]
    w = fd[(fd["q"] >= evq - PRE) & (fd["q"] <= evq + POST)].copy()
    w["treated"] = (w["group"] == "software").astype(int); w["rel"] = w["q"] - evq
    for tag, y, expo in (("fd_uncond", "n_101", "n_first_m"), ("fd_allow", "n_allow", "n_first"),
                         ("fd_cond", "n_101", "n_ctnf_m")):
        d = w[w[expo] > 0].copy(); d["log_first"] = np.log(d[expo])
        path(d, y, tag)
    print("wrote %s" % OUTDIR)


if __name__ == "__main__":
    main()
