#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_05_build_oa_panel.py
=========================

Build the EXAMINER-margin panel: the first-action §101 rejection rate by CPC
subclass x entity x office-action quarter, from the Essay-1 office-action
extract (oa_allrej_2007_2025.csv) joined to the enriched CPC/entity data. This
is the dependent variable the whole design has been pointing at - guidance is
predicted to move it (the agency shifts the examiner's cost of performance),
court decisions are predicted not to.

--------------------------------------------------------------------------
DESIGN DECISIONS (locked)
--------------------------------------------------------------------------
1. OUTCOME = first-action §101 rejection. For each application, the FIRST office
   action (earliest mail date) and whether it carried a §101 rejection. This is
   the Frumkin/Toole-Pairolero outcome and the direct cost-of-performance
   measure, not allowance.
2. TIME AXIS = office-action quarter (when the examiner acted), NOT filing
   quarter. The examiner responds to guidance in force at examination; the event
   windows are defined on the OA date.
3. UNIT = CPC subclass (from cpc_all in the enriched files), tagged to arm or
   control via e101_affected_cpc.json - same structure as the filing panel, so
   e101_03's estimator runs on it with an exposure offset.
4. SAMPLE = nonprovisional utility, assignee not required (this is an examiner
   outcome, not a firm outcome).
5. Output long: subclass, group, entity_size, oa_period, n_first (first actions),
   n_101 (first actions with a §101 rejection). The rate is n_101 / n_first;
   the estimator models n_101 with offset log(n_first).

The oa_allrej column names are auto-detected (app number / mail date / §101
flag); --probe reports what it found so you confirm before --build.

Usage
-----
    python e101_05_build_oa_panel.py --probe   [--oa-path PATH]
    python e101_05_build_oa_panel.py --selftest
    python e101_05_build_oa_panel.py --build   [--oa-path PATH --force]
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime

ENRICHED_GLOB = "e101_apps_enriched_*.csv"
AFFECTED_JSON = "e101_affected_cpc.json"
OA_GLOB = "oa_allrej*.csv"
DROP_SERIES = {"29", "60", "61", "62", "63", "90", "91", "92", "93", "94", "95", "96"}
OUT = "e101_panel_oa_subclass.csv"

# fuzzy header detection (lowercased substring match)
APP_KEYS  = ["patentapplicationnumber", "app_num", "app_id", "application_number",
             "appnum", "application_id", "app_no"]
DATE_KEYS = ["submissiondate", "mail_date", "mailing_date", "oa_date", "action_date",
             "maildate", "mail_dt"]
R101_KEYS = ["hasrej101", "rej_101", "rejection_101", "rej101", "section_101", "sec101",
             "is_101", "101_rejection", "reject_101", "r101"]
DOCCODE_KEYS = ["legacydocumentcodeidentifier", "documentcode", "doc_code"]
# other §-rejection flags -> placebo outcomes (Alice should not move these)
OTHER_REJ = {"hasrej102": "n_102", "hasrej103": "n_103", "hasrej112": "n_112"}
FIRST_ACTION_CODES = {"CTNF"}      # non-final first office action
csv.field_size_limit(10 ** 7)


def log(m): print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def is_utility_nonprov(app_num: str) -> bool:
    raw = re.sub(r"\D", "", str(app_num or ""))
    return len(raw) >= 7 and raw.zfill(8)[:2] not in DROP_SERIES


def norm_app(app_num: str) -> str:
    d = re.sub(r"\D", "", str(app_num or ""))
    if len(d) == 12 and 1980 <= int(d[:4]) <= 2035:
        d = d[4:]
    return d.lstrip("0") or ""


def _find(header, keys):
    low = [h.strip().lower() for h in header]
    for k in keys:
        for j, h in enumerate(low):
            if k == h:
                return j
    for k in keys:                     # fall back to substring
        for j, h in enumerate(low):
            if k in h:
                return j
    return None


def _find_oa(data_dir, oa_path):
    if oa_path and os.path.exists(oa_path):
        return oa_path
    hits = glob.glob(os.path.join(data_dir, OA_GLOB))
    # prefer the 2007-2025 full span if present
    hits.sort(key=lambda p: ("2007_2025" not in p, len(p)))
    return hits[0] if hits else None


def _truthy(v):
    s = str(v).strip().lower()
    return s in ("1", "1.0", "true", "t", "yes", "y")


def _q(datestr):
    d = re.sub(r"\D", "", str(datestr or ""))
    if len(d) < 6:
        return None
    y, m = int(d[:4]), int(d[4:6])
    if not (1990 <= y <= 2035 and 1 <= m <= 12):
        return None
    return y * 4 + (m - 1) // 3


def q_label(qi):
    return f"{qi // 4}Q{qi % 4 + 1}"


# ==========================================================================
# probe
# ==========================================================================

def probe(data_dir, oa_path):
    oa = _find_oa(data_dir, oa_path)
    if not oa:
        log(f"no OA file found ({OA_GLOB}); pass --oa-path"); return
    log(f"OA file: {oa}  ({os.path.getsize(oa)/1e6:.0f} MB)")
    with open(oa, encoding="utf-8", newline="") as fh:
        r = csv.reader(fh)
        header = next(r)
        rows = [next(r, None) for _ in range(3)]
    print("header:", header)
    ai, di, ri = _find(header, APP_KEYS), _find(header, DATE_KEYS), _find(header, R101_KEYS)
    print(f"[detect] app_num col   -> {header[ai] if ai is not None else 'NOT FOUND'}")
    print(f"[detect] mail_date col -> {header[di] if di is not None else 'NOT FOUND'}")
    print(f"[detect] §101 flag col -> {header[ri] if ri is not None else 'NOT FOUND'}")
    for row in rows:
        if row:
            print("  row:", row[:min(len(row), 12)])
    print("\nIf any column is NOT FOUND, tell me the real header name and I'll set it.")


# ==========================================================================
# build
# ==========================================================================

def load_group_map(data_dir):
    with open(os.path.join(data_dir, AFFECTED_JSON), encoding="utf-8") as fh:
        d = json.load(fh)
    gm = {}
    for key in ("software", "business_method", "life_science", "other_affected"):
        for sc in d.get(key, []):
            gm[sc] = key
    return gm


def build(data_dir, oa_path, force):
    out_path = os.path.join(data_dir, OUT)
    if os.path.exists(out_path) and not force:
        log(f"{OUT} exists; use --force"); return
    oa = _find_oa(data_dir, oa_path)
    if not oa:
        log("no OA file; pass --oa-path"); return
    gm = load_group_map(data_dir)

    # --- pass A: first office action + §101 flag per app ---
    with open(oa, encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    ai, di, ri = _find(header, APP_KEYS), _find(header, DATE_KEYS), _find(header, R101_KEYS)
    ci = _find(header, DOCCODE_KEYS)
    oi = {col: header.index(col) for col in OTHER_REJ if col in header}
    if None in (ai, di, ri):
        log(f"could not detect columns (app={ai}, date={di}, 101={ri}); run --probe"); return
    log(f"OA columns: app='{header[ai]}' date='{header[di]}' 101='{header[ri]}' "
        f"doccode={'yes' if ci is not None else 'no'} other={list(oi)}")

    # first non-final office action (CTNF) per app, §-rejection flags at that action
    other_cols = list(OTHER_REJ)          # hasrej102, hasrej103, hasrej112
    first = {}   # app -> [min_q, f101, f102, f103, f112]
    n = 0
    with open(oa, encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh); next(rd)
        for row in rd:
            n += 1
            if n % 5_000_000 == 0:
                log(f"  OA rows {n:,}")
            if len(row) <= max(ai, di, ri):
                continue
            if ci is not None and row[ci].strip().upper() not in FIRST_ACTION_CODES:
                continue                        # only first non-final actions on the merits
            app = norm_app(row[ai]); q = _q(row[di])
            if not app or q is None:
                continue
            flags = [1 if _truthy(row[ri]) else 0]
            for col in other_cols:
                j = oi.get(col)
                flags.append(1 if (j is not None and _truthy(row[j])) else 0)
            cur = first.get(app)
            if cur is None or q < cur[0]:
                first[app] = [q] + flags
            elif q == cur[0]:
                for k, f in enumerate(flags):
                    if f:
                        cur[1 + k] = 1
    log(f"first office action (CTNF) for {len(first):,} apps")

    # --- pass B: join enriched (cpc, entity), aggregate ---
    cells = defaultdict(lambda: [0, 0, 0, 0, 0])   # n_first, n_101, n_102, n_103, n_112
    sub_group = {}
    for path in sorted(glob.glob(os.path.join(data_dir, ENRICHED_GLOB))):
        with open(path, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                app = norm_app(r.get("app_num", ""))
                if not app or not is_utility_nonprov(r.get("app_num", "")):
                    continue
                fa = first.get(app)
                if fa is None:
                    continue
                subs = [s for s in (r.get("cpc_all") or "").split(";") if s]
                if not subs:
                    continue
                ent = (r.get("entity_size") or "unknown").strip() or "unknown"
                oa_q, flags = fa[0], fa[1:]         # [101, 102, 103, 112]
                for sc in subs:
                    g = gm.get(sc, "control")
                    c = cells[(sc, g, ent, oa_q)]
                    c[0] += 1
                    for k, f in enumerate(flags):
                        c[1 + k] += f
                    sub_group[sc] = g
        log(f"joined {os.path.basename(path)}")

    with open(out_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["subclass", "group", "entity_size", "oa_period",
                    "n_first", "n_101", "n_102", "n_103", "n_112"])
        for (sc, g, ent, q) in sorted(cells):
            c = cells[(sc, g, ent, q)]
            w.writerow([sc, g, ent, q_label(q)] + c)
    n_ctrl = sum(v == "control" for v in sub_group.values())
    log(f"wrote {OUT}: {len(cells):,} cells, {len(sub_group)} subclasses "
        f"({n_ctrl} control), joined-and-examined apps only")


# ==========================================================================
# selftest
# ==========================================================================

def selftest(data_dir):
    # synthetic oa_allrej (per-rejection rows) + enriched; verify first-action
    # detection, §101 OR at first action, join, and rate aggregation.
    with open(os.path.join(data_dir, "oa_allrej_2007_2025.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["patentApplicationNumber", "legacyDocumentCodeIdentifier",
                    "hasrej101", "hasrej102", "hasrej103", "hasrej112", "submissionDate"])
        w.writerow(["16000001", "CTNF", "1", "0", "0", "0", "2015-03-10"])   # A: first CTNF 101
        w.writerow(["16000001", "CTFR", "0", "0", "0", "0", "2016-01-10"])   #    later final, ignored
        w.writerow(["16000002", "CTNF", "0", "0", "0", "0", "2015-06-10"])   # B: two same-date CTNF,
        w.writerow(["16000002", "CTNF", "1", "0", "0", "0", "2015-06-10"])   #    OR -> 101
        w.writerow(["16000003", "CTNF", "0", "0", "1", "0", "2015-03-20"])   # C: control, 103 not 101
        w.writerow(["16000004", "CTFR", "1", "0", "0", "0", "2015-01-01"])   # D: early CTFR ignored,
        w.writerow(["16000004", "CTNF", "0", "0", "0", "0", "2015-08-01"])   #    first CTNF is Aug, no 101
    with open(os.path.join(data_dir, "e101_apps_enriched_2015.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["app_num", "customer", "ebd", "filing_date", "grant_date", "status",
                    "entity_raw", "entity_size", "is_cont", "cpc_primary", "cpc_all",
                    "is_software", "cpc_missing", "assignee_key", "assignee_norm", "assignee_missing"])
        for app, cpc in [("16000001", "G06F"), ("16000002", "G06F"),
                         ("16000003", "F16H"), ("16000004", "G06F")]:
            w.writerow([app, "", "", "2014-01-01", "", "150", "large", "large", "0",
                        cpc, cpc, "0", "0", "X", "X", "0"])
    with open(os.path.join(data_dir, AFFECTED_JSON), "w") as fh:
        json.dump({"software": ["G06F"], "business_method": [], "life_science": [],
                   "other_affected": []}, fh)

    build(data_dir, None, force=True)
    rows = list(csv.DictReader(open(os.path.join(data_dir, OUT))))
    ok = True
    def ck(c, m):
        nonlocal ok; ok = ok and c; print(("  PASS " if c else "  FAIL ") + m)
    gf = {(r["subclass"], r["oa_period"]): r for r in rows}
    a = gf.get(("G06F", "2015Q1"))
    ck(a and a["n_first"] == "1" and a["n_101"] == "1", f"A: first CTNF 101 -> 2015Q1 ({a})")
    b = gf.get(("G06F", "2015Q2"))
    ck(b and b["n_101"] == "1", f"B: same-date CTNF 101 OR ({b})")
    c = gf.get(("F16H", "2015Q1"))
    ck(c and c["n_101"] == "0" and c["n_103"] == "1", f"C: control, 103 not 101 ({c})")
    d = gf.get(("G06F", "2015Q3"))
    ck(d and d["n_first"] == "1" and d["n_101"] == "0",
       f"D: early CTFR ignored, first CTNF is Aug ({d})")
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=os.getcwd())
    ap.add_argument("--oa-path", default=None, help="path to oa_allrej_2007_2025.csv")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        import tempfile
        return selftest(tempfile.mkdtemp())
    if a.probe:
        probe(a.data_dir, a.oa_path); return 0
    if a.build:
        build(a.data_dir, a.oa_path, a.force); return 0
    ap.print_help(); return 0


if __name__ == "__main__":
    sys.exit(main())