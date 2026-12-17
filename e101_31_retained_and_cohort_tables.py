#!/usr/bin/env python3
"""
e101_31_retained_and_cohort_tables.py -- files of record for numbers Section 5.1 quotes
that had none (found while writing edit set B of plan R2, 2026-12-16).

LOCKED DESIGN DECISIONS
  1. Window ending at 2019Q3: the paper's per-entity estimate (e101_06 specification,
     software, eight leads) with the post-period cut to 2019Q1-2019Q3, before the
     October 2019 update. The manuscript has quoted -22.6% and -24.7% without a file;
     this script is now its source. The full post-period must reproduce the record to
     1e-6 first (gate).
  2. Filing-cohort rates (check 4): software and control s.101 rate by filing year
     (2014 to 2019) and half-year of first action (2018H1 to 2019H2), with counts, from
     e101_panel_oa_cohort_month.csv.gz.
  3. Filing-cohort mix: share of software first actions by filing year in each quarter,
     2017Q1 to 2020Q1.
Outputs: e101_check4/window_end_2019Q3.csv, cohort_rates.csv, cohort_mix.csv.
"""
import importlib.util, os, sys
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import e101_06_estimate_oa as e6  # noqa: E402
spec = importlib.util.spec_from_file_location("e101_23", os.path.join(HERE, "e101_23_check4_clock.py"))
c4 = importlib.util.module_from_spec(spec); spec.loader.exec_module(c4)
OUT = os.path.join(HERE, "e101_check4")


def main():
    panel = e6.load_panel(HERE, "2024-12"); evq = e6.ev_qindex("2019-01-07")
    rec = pd.read_csv(os.path.join(HERE, e6.OUT_EST))
    rec = rec[(rec.event == "2019 PEG") & (rec.arm == "software") & (rec.ground.astype(str) == "101")]
    rows = []
    for post in (4, 2):
        lg = e6.make_long(panel, "software", evq, 8, post)
        for ent in ("large", "small"):
            m = e6._fit("n_101 ~ treat_post | subclass + q", lg[lg.entity_size == ent], "log_first", {"CRV1": "subclass"})
            att, lo, hi, b, se = e6._att(m, "treat_post")
            if post == 4:
                d = abs(b - rec[rec.entity == ent].coef.iloc[0])
                if d > 1e-6:
                    sys.exit("GATE FAIL: full post-period does not reproduce the record")
            else:
                rows.append({"entity": ent, "post_end": "2019Q3", "att_pct": att, "lo_pct": lo, "hi_pct": hi, "coef": b, "se": se})
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "window_end_2019Q3.csv"), index=False)
    print("GATE PASS; window ending 2019Q3:", [(r["entity"], round(r["att_pct"], 1)) for r in rows])

    d = c4.load(HERE)
    d["half"] = d.oa_month.str[:4] + np.where(d.oa_month.str[5:7].astype(int) <= 6, "H1", "H2")
    x = d[d.half.isin(["2018H1", "2018H2", "2019H1", "2019H2"]) & d.filing_year.between(2014, 2019)]
    g = x.groupby(["group", "filing_year", "half"])[["n_101", "n_first"]].sum().reset_index()
    g["rate_pct"] = 100 * g.n_101 / g.n_first
    g.to_csv(os.path.join(OUT, "cohort_rates.csv"), index=False)
    sw = d[(d.treated == 1) & (d.q >= 2017 * 4) & (d.q <= 2020 * 4)]
    t = sw.groupby(["q", "filing_year"]).n_first.sum().reset_index()
    t["share_pct"] = 100 * t.n_first / t.groupby("q").n_first.transform("sum")
    t["quarter"] = t.q.map(lambda q: "%dQ%d" % (q // 4, q % 4 + 1))
    t[["quarter", "filing_year", "n_first", "share_pct"]].to_csv(os.path.join(OUT, "cohort_mix.csv"), index=False)
    print("wrote cohort_rates.csv (%d rows), cohort_mix.csv (%d rows)" % (len(g), len(t)))


if __name__ == "__main__":
    main()
