#!/usr/bin/env python3
"""
e101_40_zerofill_aggregate.py -- aggregate filing estimates with the absent cells set to zero

PURPOSE
  The filing panel (e101_panel_subclass.csv) records a subclass-by-entity-by-quarter cell
  only when an application falls in it. Appendix B.5 reports how many cells are absent and
  how far the aggregate filing estimates move when those cells enter as zeros. Those figures
  were first computed during the first outside review and kept only in its triage note; this
  script recomputes them from the panel so they have a source in the pipeline.

LOCKED DESIGN DECISIONS
  1. The grid is every subclass of the panel, with its group, by both entity sizes, by every
     quarter from the first to the last quarter of the file; a grid cell with no row is
     absent. Counts are reported for the whole file and by group.
  2. Absent cells enter as zero filings in a copy of the panel written to a temporary folder;
     e101_03_estimate.py then runs there unchanged (pre 8, post 4, until 2024-12).
  3. GATE: the same run on the unfilled panel must reproduce e101_estimates.csv to 1e-8
     in each coefficient, or the script stops.
  4. Writes e101_check3/zerofill_aggregate.csv (one row per estimate: recorded and
     zero-filled percent effect and interval, change in percentage points, whether the
     interval changes sign status) and e101_check3/zerofill_aggregate_summary.txt.

USAGE  python e101_40_zerofill_aggregate.py
ASCII only.
"""
import contextlib, importlib.util, io, os, shutil, sys, tempfile, time
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
s = importlib.util.spec_from_file_location("e101_03", os.path.join(HERE, "e101_03_estimate.py"))
E3 = importlib.util.module_from_spec(s); s.loader.exec_module(E3)
KEY = ["event", "arm", "entity"]


def grid_absent(raw):
    raw = raw.copy()
    raw["q"] = raw["period"].map(E3.q_index)
    have = raw.groupby(["subclass", "group", "entity_size", "q"], as_index=False)["n_filings"].sum()
    subs = have[["subclass", "group"]].drop_duplicates()
    qs = pd.DataFrame({"q": range(int(have.q.min()), int(have.q.max()) + 1)})
    ents = pd.DataFrame({"entity_size": ["large", "small"]})
    g = subs.merge(ents, how="cross").merge(qs, how="cross")
    g = g.merge(have, how="left", on=["subclass", "group", "entity_size", "q"])
    return g[g.n_filings.isna()].drop(columns="n_filings")


def run_in(tmp, panel):
    panel.to_csv(os.path.join(tmp, E3.PANEL), index=False)
    t0 = time.time()
    with contextlib.redirect_stdout(io.StringIO()):
        E3.run(tmp, 8, 4, "2024-12")
    return pd.read_csv(os.path.join(tmp, E3.OUT_EST)), time.time() - t0


def main():
    raw = pd.read_csv(os.path.join(HERE, E3.PANEL), dtype={"subclass": str, "group": str, "entity_size": str, "period": str})
    miss = grid_absent(raw)
    by = miss.groupby("group").size().to_dict()
    rec = pd.read_csv(os.path.join(HERE, E3.OUT_EST))
    with tempfile.TemporaryDirectory() as tmp:
        base, sec = run_in(tmp, raw)
        print("unfilled run: %d estimates in %.0f s" % (len(base), sec), flush=True)
        a = rec.set_index(KEY).coef; b = base.set_index(KEY).coef.reindex(a.index)
        if b.isna().any() or (a - b).abs().max() > 1e-8:
            sys.exit("GATE FAIL: the unfilled run does not reproduce e101_estimates.csv (max diff %s)" % (a - b).abs().max())
        print("GATE PASS: the unfilled run reproduces e101_estimates.csv (%d estimates)" % len(a), flush=True)
        q = miss["q"]
        zeros = miss.assign(period=["%04d-%02d" % (v // 4, 3 * (v % 4) + 1) for v in q], n_filings=0).drop(columns="q")
        zf, sec = run_in(tmp, pd.concat([raw, zeros[raw.columns]], ignore_index=True))
        print("zero-filled run in %.0f s" % sec, flush=True)
    m = rec.merge(zf, on=KEY, suffixes=("_rec", "_zf"))
    st = lambda lo, hi: (lo > 0).astype(int) - (hi < 0).astype(int)
    m["change_pp"] = m.att_pct_zf - m.att_pct_rec
    m["status_changed"] = st(m.lo_pct_rec, m.hi_pct_rec) != st(m.lo_pct_zf, m.hi_pct_zf)
    keep = KEY + ["att_pct_rec", "lo_pct_rec", "hi_pct_rec", "att_pct_zf", "lo_pct_zf", "hi_pct_zf", "change_pp", "status_changed"]
    m[keep].to_csv(os.path.join(HERE, "e101_check3", "zerofill_aggregate.csv"), index=False)
    L = ["e101_40 zero-filled aggregate filing estimates",
         "absent cells: %d (%s)" % (len(miss), ", ".join("%s %d" % kv for kv in sorted(by.items()))),
         "absent software cells by quarter index: %s" % sorted(miss[miss.group == "software"].q.unique().tolist()),
         "estimates compared: %d" % len(m),
         "largest change: %.2f percentage points" % m.change_pp.abs().max(),
         "intervals that change sign status: %d" % int(m.status_changed.sum())]
    open(os.path.join(HERE, "e101_check3", "zerofill_aggregate_summary.txt"), "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
