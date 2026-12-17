#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_26_court_filing_checks.py
==============================

Step 2 of the revision plan R2: checks 1 and 2 (levels, full lead window) applied to
the court decisions and the June 2014 instructions on the examiner margin, and to the
2019 Revised PEG on the filing margin, so Sections 5.2 and 5.3 rest on the same
windows as Section 5.1. Cloud; reads the panels in the repository.

--------------------------------------------------------------------------
DESIGN DECISIONS (locked 2026-12-15, before estimation)
--------------------------------------------------------------------------
1. Window rule for the "complete" cells, examiner margin:
   - leads run from 2012Q1, the first quarter the office-action extract is complete,
     but never reach back across the 2019 Revised PEG step: an event after 2019Q1
     takes its leads from 2019Q1;
   - the post-period ends before the next agency action the paper estimates
     (2014Q2 June instructions, 2014Q4 Interim Guidance, 2018Q2 Berkheimer
     Memorandum, 2019Q1 Revised PEG, 2024Q3 AI update), at most four quarters
     after the event quarter.
   Cells:
     Myriad (2013-06-13)            leads 2012Q1-2013Q1 (5), post 2013Q2-2014Q1 (4)
     June 2014 instructions         leads 2012Q1-2014Q1 (9), post 2014Q2-2014Q3 (2)
     Enfish (2016-05-12)            leads 2012Q1-2016Q1 (17), post 2016Q2-2017Q2 (5)
     Berkheimer decision and Memo   leads 2012Q1-2017Q4 (24), post 2018Q1-2018Q4 (4)
     American Axle (2020-07-31)     leads 2019Q1-2020Q2 (6), post 2020Q3-2021Q3 (5)
   Mayo (2012Q1) and Bilski (2010Q2) have no lead quarter with a complete extract;
   they are reported as not estimable on complete data.
2. The paper's window (-8 to +4) is re-estimated for each event as the GATE: the
   software per-entity estimates must equal e101_oa_estimates.csv to 1e-6, and the
   Myriad path must equal e101_honestdid_oa/betahat_2013-06-13_software.csv (it is
   the validation cell for e101_27's sensitivity run).
3. Specification is e101_06's (Poisson, offset log first actions, subclass and
   quarter fixed effects by entity; pooled event study with subclass^entity and
   quarter^entity, reference -1), software arm, clustered on subclass.
4. Filing margin, 2019 Revised PEG, software arm, e101_03's specification (Poisson
   on filing counts, no offset): the paper's window (GATE against e101_estimates.csv
   to 1e-6) and a full window from 2012Q1; levels of software and control filings by
   quarter 2012-2020. Filing is dated at filing, so the cohort identity of check 4
   does not arise.
5. Exports for HonestDiD go to e101_honestdid_checks2/ for e101_27 (PC).
Outputs: e101_check2_courts/ (estimates.csv, filing_levels.csv, run_log.txt).
"""
from __future__ import annotations

import importlib.util
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import e101_06_estimate_oa as e6  # noqa: E402
_s = importlib.util.spec_from_file_location("e101_03", os.path.join(HERE, "e101_03_estimate.py"))
e3 = importlib.util.module_from_spec(_s); _s.loader.exec_module(e3)
_s = importlib.util.spec_from_file_location("e101_20", os.path.join(HERE, "e101_20_six_checks.py"))
e20 = importlib.util.module_from_spec(_s); _s.loader.exec_module(e20)

OUT = os.path.join(HERE, "e101_check2_courts")
HD = "e101_honestdid_checks2"
CLV = {"CRV1": "subclass"}
qi = e20.qi
_LOG = []


def log(m):
    line = f"[{datetime.now():%H:%M:%S}] {m}"
    print(line, flush=True); _LOG.append(line)


# label, date, record label in e101_oa_estimates.csv, complete-window (lead start, post quarters)
CELLS = [
    ("Myriad", "2013-06-13", "Myriad", ("2012Q1", 3)),
    ("June 2014 instructions", "2014-06-25", "2014 tightening (Jun instr.)", ("2012Q1", 1)),
    ("Enfish", "2016-05-12", "Enfish", ("2012Q1", 4)),
    ("Berkheimer decision and Memorandum", "2018-02-08", "Berkheimer", ("2012Q1", 3)),
    ("American Axle", "2020-07-31", "American Axle", ("2019Q1", 4)),
]


def export(tag, rels, beta, V):
    d = os.path.join(HERE, HD); os.makedirs(d, exist_ok=True)
    pd.DataFrame({"rel": rels, "beta": beta}).to_csv(os.path.join(d, f"betahat_{tag}.csv"), index=False)
    pd.DataFrame(V).to_csv(os.path.join(d, f"sigma_{tag}.csv"), index=False)


def main():
    os.makedirs(OUT, exist_ok=True)
    panel = e6.load_panel(HERE, "2024-12")
    rec = pd.read_csv(os.path.join(HERE, e6.OUT_EST))
    rec = rec[(rec.arm == "software") & (rec.ground.astype(str) == "101")]
    rows = []
    gate = True
    for label, date, rlab, (lead_from, post) in CELLS:
        evq = e6.ev_qindex(date)
        # paper's window (gate)
        lp = e6.make_long(panel, "software", evq, 8, 4)
        for ent in ("large", "small"):
            (att, lo, hi, b, se), _ = e20.did(lp, ent, set(lp.q))
            r0 = rec[(rec.event == rlab) & (rec.entity == ent)]
            d = abs(b - r0.coef.iloc[0]) if len(r0) else np.inf
            gate &= d < 1e-6
            log(f"gate {label} {ent}: |coef - record| {d:.1e}")
            rows.append({"margin": "examiner", "event": label, "window": "paper (-8 to +4)", "entity": ent,
                         "att_pct": att, "lo_pct": lo, "hi_pct": hi, "coef": b, "se": se})
        if label == "Myriad":
            rp, bp, Vp, _ = e20.path(lp)
            ref = pd.read_csv(os.path.join(HERE, "e101_honestdid_oa", "betahat_2013-06-13_software.csv"))
            d = np.abs(bp - ref.beta.values).max(); gate &= d < 1e-6
            log(f"gate Myriad path vs recorded export: max |diff| {d:.1e}")
            export("myriad_paper", rp, bp, Vp)
        # complete-data window
        pre = evq - qi(lead_from)
        lc = e6.make_long(panel, "software", evq, pre, post)
        for ent in ("large", "small"):
            (att, lo, hi, b, se), _ = e20.did(lc, ent, set(lc.q))
            rows.append({"margin": "examiner", "event": label,
                         "window": f"complete ({e20.ql(evq - pre)} to {e20.ql(evq + post)})", "entity": ent,
                         "att_pct": att, "lo_pct": lo, "hi_pct": hi, "coef": b, "se": se})
        rc, bc, Vc, _ = e20.path(lc)
        tag = label.split()[0].lower() + "_complete"
        export(tag, rc, bc, Vc)
        st, k = e20.wald(bc[rc < 0], Vc[np.ix_(rc < 0, rc < 0)])
        from scipy.stats import chi2
        log(f"{label} complete window: {pre} leads, {post + 1} post; leads jointly zero p = {chi2.sf(st, k):.2e}; "
            f"post mean {100 * (np.exp(bc[rc >= 0].mean()) - 1):+.1f}%")
    if not gate:
        raise SystemExit("GATE FAIL (examiner): paper windows do not reproduce the record")
    log("GATE PASS (examiner)")

    # filing margin
    fp = e3.load_panel(HERE, "2024-12")
    frec = pd.read_csv(os.path.join(HERE, e3.OUT_EST))
    frec = frec[(frec.event == "2019 PEG") & (frec.arm == "software")]
    evq = e3.ev_qindex("2019-01-07")
    for win, pre in [("paper (-8 to +4)", 8), ("full (2012Q1 to 2020Q1)", evq - qi("2012Q1"))]:
        lf = e3.make_long(fp, "software", evq, pre, 4)
        for ent in ("large", "small"):
            sub = lf[lf.entity_size == ent]
            import pyfixest as pf
            m = pf.fepois("n ~ treat_post | subclass + q", data=sub, vcov=CLV)
            att, lo, hi, b, se = e3._att(m, "treat_post")
            if win.startswith("paper"):
                d = abs(b - frec[frec.entity == ent].coef.iloc[0])
                log(f"gate filing {ent}: |coef - record| {d:.1e}")
                if d > 1e-6:
                    raise SystemExit("GATE FAIL (filing)")
            rows.append({"margin": "filing", "event": "2019 PEG", "window": win, "entity": ent,
                         "att_pct": att, "lo_pct": lo, "hi_pct": hi, "coef": b, "se": se})
        if not win.startswith("paper"):
            es = pf.fepois("n ~ i(rel, treated, ref=-1) | subclass^entity_size + q^entity_size", data=lf, vcov=CLV)
            names = [t for t in es.coef().index if e3._parse_rel(t) is not None and "treated" in t]
            rels = [e3._parse_rel(t) for t in names]; o = np.argsort(rels)
            names = [names[i] for i in o]; rels = [rels[i] for i in o]
            allc = list(es._coefnames); idx = [allc.index(t) for t in names]
            beta = np.array([es.coef()[t] for t in names]); V = np.asarray(es._vcov)[np.ix_(idx, idx)]
            export("filing_peg_full_2012", np.array(rels), beta, V)
            pd.DataFrame({"rel": rels, "coef": beta, "se": np.sqrt(np.diag(V))}).to_csv(
                os.path.join(OUT, "filing_fullwindow_eventstudy.csv"), index=False)
    log("GATE PASS (filing)")
    lv = fp[fp.group.isin(["software", "control"]) & (fp.q >= qi("2012Q1")) & (fp.q <= qi("2020Q4"))]
    lv = lv.groupby(["q", "group"]).n_filings.sum().unstack("group")
    lv.index = [e20.ql(q) for q in lv.index]
    lv["software_index"] = 100 * lv.software / lv.software.loc["2018Q4"]
    lv["control_index"] = 100 * lv.control / lv.control.loc["2018Q4"]
    lv["ratio"] = lv.software / lv.control
    lv.to_csv(os.path.join(OUT, "filing_levels.csv"), index_label="quarter")
    est = pd.DataFrame(rows); est.to_csv(os.path.join(OUT, "estimates.csv"), index=False)
    for r in rows:
        log(f"  {r['margin']:8s} {r['event']:36s} {r['window']:30s} {r['entity']:5s} "
            f"{r['att_pct']:+6.1f}% [{r['lo_pct']:+.1f}, {r['hi_pct']:+.1f}]")
    with open(os.path.join(OUT, "run_log.txt"), "w") as fh:
        import pyfixest
        fh.write(f"pyfixest {pyfixest.__version__}, pandas {pd.__version__}\n" + "\n".join(_LOG) + "\n")


if __name__ == "__main__":
    main()
