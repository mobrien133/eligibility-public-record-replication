#!/usr/bin/env python3
"""
e101_18_pc_builds.py -- two builds that need the enriched yearly files on the PC
(Section 101 paper; outside review R3 sections 4.4 and 4.5; Windows queue W2, W3).

LOCKED DESIGN DECISIONS
  A. --primary: the examiner panel with each application assigned to its PRIMARY CPC
     subclass only (cpc_primary), instead of every subclass it carries. Everything
     else is e101_05: first CTNF from the office-action extract (read by e101_12's
     read_grounds, which mirrors e101_05), utility nonprovisional, arms from
     e101_affected_cpc.json, quarter of the action. An application then enters one
     subclass, so it cannot sit in a treated and a control cluster at once.
     Output: e101_panel_oa_subclass_primary.csv (e101_05's columns).
  B. --cohort: the incumbent and entrant filing estimates on a ZERO-FILLED cell
     panel. e101_04's own pass1, pass2 and estimate are called; between pass2 and
     estimate the cells are completed: for each event and cohort, every
     subclass-by-entity pair that has at least one filing in the window gets a row
     for every quarter of the window, with zero where it had none. Nothing of
     record is overwritten: estimates and sensitivity inputs go to the folder
     e101_cohort_zerofill/ inside --out-dir. Runs under the PC's pyfixest (the
     filing estimator of record), as e101_04 does.
  C. Reads only from --data-dir. Writes only into --out-dir (default: this folder).
USAGE (PowerShell, repository root)
  python e101_18_pc_builds.py --selftest
  python e101_18_pc_builds.py --primary --cohort `
      --data-dir "E:\\Storage\\Google Drive\\Dissertation" `
      --oa-path "E:\\Storage\\Google Drive\\SNHU\\ECO 625\\Software\\oa_allrej_2007_2025.csv"
ASCII only.
"""
import argparse, csv, glob, importlib.util, os, sys, tempfile, time
from collections import defaultdict
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
F = load("e101_12", "e101_12_build_first_disposition_panel.py")
B = F.B
OUT_PRIMARY = "e101_panel_oa_subclass_primary.csv"; ZF_DIR = "e101_cohort_zerofill"


def log(m):
    print(time.strftime("[%H:%M:%S] ") + m, flush=True)


def build_primary(data_dir, oa_path, out_dir):
    gm = B.load_group_map(data_dir)
    first = F.read_grounds(oa_path)
    cells = defaultdict(lambda: [0, 0, 0, 0, 0]); n_app = n_noprim = n_multi = 0
    for path in sorted(glob.glob(os.path.join(data_dir, B.ENRICHED_GLOB))):
        with open(path, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                raw = r.get("app_num", ""); app = B.norm_app(raw)
                if not app or not B.is_utility_nonprov(raw):
                    continue
                fa = first.get(app)
                if fa is None:
                    continue
                subs = [s for s in (r.get("cpc_all") or "").split(";") if s]
                if not subs:
                    continue                      # same sample as e101_05
                sc = (r.get("cpc_primary") or "").strip()
                if not sc:
                    n_noprim += 1; continue
                n_app += 1; n_multi += (len(subs) > 1)
                ent = (r.get("entity_size") or "unknown").strip() or "unknown"
                c = cells[(sc, gm.get(sc, "control"), ent, fa[0])]
                c[0] += 1
                for k, f in enumerate(fa[1:]):
                    c[1 + k] += f
        log("joined %s" % os.path.basename(path))
    with open(os.path.join(out_dir, OUT_PRIMARY), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["subclass", "group", "entity_size", "oa_period", "n_first", "n_101", "n_102", "n_103", "n_112"])
        for key in sorted(cells):
            sc, g, ent, q = key
            w.writerow([sc, g, ent, B.q_label(q)] + cells[key])
    log("wrote %s: %d cells; %d applications, of which %d (%.1f%%) carry more than one subclass; "
        "%d in e101_05's sample had no primary subclass and are dropped"
        % (OUT_PRIMARY, len(cells), n_app, n_multi, 100.0 * n_multi / max(n_app, 1), n_noprim))


def zero_fill(cells, windows, until_q):
    """cells: (event, cohort, subclass, group, entity, q) -> n.  Returns completed dict and count added."""
    units = defaultdict(set)
    for (ev, co, sc, g, ent, q) in cells:
        units[(ev, co)].add((sc, g, ent))
    full = dict(cells); added = 0
    for (ev, co), us in units.items():
        lo, hi = windows[ev]
        if until_q is not None:
            hi = min(hi, until_q)
        for (sc, g, ent) in us:
            for q in range(lo, hi + 1):
                k = (ev, co, sc, g, ent, q)
                if k not in full:
                    full[k] = 0; added += 1
    return full, added


def build_cohort(data_dir, out_dir, threshold, until):
    I = load("e101_04", "e101_04_incumbent.py")
    files = sorted(glob.glob(os.path.join(data_dir, I.ENRICHED_GLOB)))
    gm = I.load_group_map(data_dir); until_q = I.ev_qindex(until) if until else None
    log("pass 1: assignee histories"); hist = I.pass1_assignee_history(files)
    log("pass 2: cells"); cells = I.pass2_cells(files, hist, gm, threshold, until_q)
    windows = {lbl: (I.ev_qindex(date) - I.PRE, I.ev_qindex(date) + I.POST) for date, _, lbl, _ in I.ANALYSIS_EVENTS}
    full, added = zero_fill(cells, windows, until_q)
    log("cells with filings: %d; zero cells added: %d (%.1f%% of the completed panel)"
        % (len(cells), added, 100.0 * added / max(len(full), 1)))
    df = I.cells_to_df(full)
    zc = df[df.n == 0].groupby(["event", "cohort", "group"]).size().unstack(fill_value=0)
    log("zero cells added by event, cohort and arm:\n" + zc.to_string())
    zdir = os.path.join(out_dir, ZF_DIR); os.makedirs(zdir, exist_ok=True)
    log("estimating on the zero-filled panel")
    est_rows, es_rows = I.estimate(df, zdir, threshold)
    pd.DataFrame(est_rows).to_csv(os.path.join(zdir, I.OUT_EST), index=False)
    pd.DataFrame(es_rows).to_csv(os.path.join(zdir, I.OUT_ES), index=False)
    zc.to_csv(os.path.join(zdir, "zero_cells_added.csv"))
    log("wrote %s/ (%s, %s, %s/)" % (ZF_DIR, I.OUT_EST, I.OUT_ES, I.HD_DIR))


def selftest():
    cells = {("E", "incumbent", "G06F", "software", "large", 10): 3, ("E", "incumbent", "G06F", "software", "large", 12): 1,
             ("E", "entrant", "B01D", "control", "small", 11): 2}
    full, added = zero_fill(cells, {"E": (9, 13)}, 12)
    assert added == 2 + 3 and len(full) == 8 and full[("E", "incumbent", "G06F", "software", "large", 11)] == 0
    assert ("E", "incumbent", "G06F", "software", "large", 13) not in full        # beyond until_q
    assert sum(full.values()) == 6
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "oa.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["patentApplicationNumber", "legacyDocumentCodeIdentifier", "hasrej101", "hasrej102", "hasrej103", "hasrej112", "submissionDate"])
        w.writerows([["16000001", "CTNF", "1", "0", "0", "0", "2019-03-10"], ["16000002", "CTNF", "0", "0", "1", "0", "2019-03-11"]])
    with open(os.path.join(d, "e101_apps_enriched_2019.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["app_num", "entity_size", "cpc_primary", "cpc_all"])
        w.writerows([["16000001", "large", "B01D", "B01D;G06F"], ["16000002", "large", "G06F", "G06F"], ["16000003", "large", "G06F", "G06F"]])
    import json
    json.dump({"software": ["G06F"]}, open(os.path.join(d, B.AFFECTED_JSON), "w"))
    build_primary(d, os.path.join(d, "oa.csv"), d)
    p = pd.read_csv(os.path.join(d, OUT_PRIMARY)).set_index("subclass")
    assert len(p) == 2 and p.loc["B01D", "n_101"] == 1 and p.loc["B01D", "group"] == "control"
    assert p.loc["G06F", "n_first"] == 1 and p.loc["G06F", "n_101"] == 0 and p.loc["G06F", "n_103"] == 1
    print("SELFTEST PASS")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true"); ap.add_argument("--primary", action="store_true")
    ap.add_argument("--cohort", action="store_true")
    ap.add_argument("--data-dir", default="."); ap.add_argument("--oa-path", default=None)
    ap.add_argument("--out-dir", default=HERE); ap.add_argument("--threshold", type=int, default=4)
    ap.add_argument("--until", default="2024-12")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not (a.primary or a.cohort):
        sys.exit("choose --primary and/or --cohort")
    t0 = time.time()
    if a.primary:
        oa = a.oa_path or B._find_oa(a.data_dir, None)
        if not oa or not os.path.exists(oa):
            sys.exit("office-action extract not found; pass --oa-path")
        build_primary(a.data_dir, oa, a.out_dir)
    if a.cohort:
        build_cohort(a.data_dir, a.out_dir, a.threshold, a.until)
    log("FINISHED in %.0f minutes" % ((time.time() - t0) / 60))


if __name__ == "__main__":
    main()
