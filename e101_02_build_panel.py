#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_02_build_panel.py
======================

Build the estimation panels for the §101 eligibility landscape paper from the
enriched application files (e101_apps_enriched_YYYY.csv) and the affected-CPC
sets (e101_affected_cpc.json).

--------------------------------------------------------------------------
DESIGN DECISIONS (locked)
--------------------------------------------------------------------------
1. SAMPLE. Nonprovisional utility applications only. Provisionals (series
   60-63), designs (29), reissues/reexams (90-96), plant, and PCT international
   applications (non-numeric app_num) are dropped by series code. Continuations
   are kept (they are utility). Filter is on the spine app_num series code.

2. TREATMENT = PER-ARM INDICATORS, not a single mutually-exclusive label. An
   application carries an independent 0/1 for each affected arm it touches:
       arm_software, arm_business, arm_life, arm_other
   (membership = any of the app's CPC subclasses is in that arm's set). This is
   deliberate: a G06F+G06Q application is genuinely both software and business
   method, and the cross-art placebo matrix compares each arm to the clean
   control separately, so the arms must be allowed to overlap.

3. CONTROL = clean, never-§101-litigated arts. control = 1 iff the app has at
   least one CPC subclass AND none of its subclasses is in ANY affected set
   (software UNION business UNION life UNION other). Applications with no CPC
   (cpc_missing) are 'unclassified': counted in totals but in neither the
   treated arms nor the control, so they never contaminate the comparison.
   other_affected is §101-affected, so it is EXCLUDED from control but is not a
   headline treated arm; it is walled off.

4. MARGINS.
   (a) Filing (demand): application counts by arm/control x entity x filing
       month. Ready full-span 2001-2026.
   (b) Allowance (a cost-side proxy): granted (grant_date present) over total by
       arm/control x entity x filing cohort. NOTE: this is a filing-cohort grant
       rate, downward-biased for recent cohorts still in prosecution; trim the
       recent boundary in estimation. The sharper first-action §101 rejection
       rate awaits the office-action layer and is not built here.

5. ENTITY = small (+micro) vs large, taken from entity_size in the enriched file
   (already collapsed, AIA-consistent).

6. EVENTS. An events reference (e101_events.csv) is emitted for the estimation
   step: the five implementing-guidance dates as TREATMENT and the court
   decision dates as PLACEBO, per the hypothesis that guidance, not the court
   decision, moves behavior. Events are overlaid at estimation, not here.

CONVENTIONS: locked docstring; auto-locate inputs; stream per year to bound
memory; resumable (skip if outputs exist unless --force); self-test mode;
results written to disk and a run log.

Usage
-----
    python e101_02_build_panel.py --selftest
    python e101_02_build_panel.py --build
    python e101_02_build_panel.py --build --freq quarter --force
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
DROP_SERIES = {"29", "60", "61", "62", "63", "90", "91", "92", "93", "94", "95", "96"}

OUT_FILINGS = "e101_panel_filings.csv"
OUT_ALLOW = "e101_panel_allowance.csv"
OUT_EVENTS = "e101_events.csv"
RUN_LOG = "e101_panel_build_log.txt"

# Event ledger: guidance = treatment, court decision = placebo.
EVENTS = [
    # date,        kind,       label,                 predicted
    ("2010-06-28", "court",    "Bilski v. Kappos",              "null"),
    ("2012-03-20", "court",    "Mayo v. Prometheus",            "null"),
    ("2013-06-13", "court",    "Myriad",                        "null"),
    ("2014-06-19", "court",    "Alice v. CLS Bank",             "null"),
    ("2014-12-16", "guidance", "2014 Interim Eligibility Guid.", "tighten"),
    ("2015-07-30", "guidance", "July 2015 Update",              "minor"),
    ("2016-05-06", "guidance", "May 2016 Update",               "loosen_minor"),
    ("2016-05-12", "court",    "Enfish",                        "null"),
    ("2016-09-13", "court",    "McRO",                          "null"),
    ("2018-02-08", "court",    "Berkheimer",                    "null"),
    ("2019-01-07", "guidance", "2019 Revised PEG",              "loosen_major"),
    ("2019-10-17", "guidance", "October 2019 PEG Update",       "minor"),
    ("2020-07-31", "court",    "American Axle",                 "null"),
    ("2024-07-17", "guidance", "2024 AI Guidance Update",       "null"),
]

ARMS = ["software", "business", "life", "other"]


def log(m): print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


# ==========================================================================
# tagging
# ==========================================================================

def load_affected(data_dir: str) -> dict[str, set]:
    with open(os.path.join(data_dir, AFFECTED_JSON), encoding="utf-8") as fh:
        d = json.load(fh)
    sets = {
        "software": set(d.get("software", [])),
        "business": set(d.get("business_method", [])),
        "life": set(d.get("life_science", [])),
        "other": set(d.get("other_affected", [])),
    }
    sets["all"] = set().union(*sets.values())
    return sets


def is_utility_nonprov(app_num: str) -> bool:
    """Keep numeric utility/continuation series; drop provisional, design,
    reissue/reexam, and non-numeric (PCT/other) application numbers."""
    raw = (app_num or "").strip()
    if not raw or not raw[0].isdigit():      # PCT (PCTUS...), RE..., etc.
        return False
    d = re.sub(r"\D", "", raw)
    if len(d) < 7:
        return False
    series = d.zfill(8)[:2]
    return series not in DROP_SERIES


def arm_flags(cpc_all: str, cpc_missing: str, sets: dict[str, set]) -> dict[str, int]:
    subs = {s for s in (cpc_all or "").split(";") if s}
    missing = str(cpc_missing).strip() in ("1", "1.0", "True", "true")
    f = {f"arm_{a}": int(bool(subs & sets[a])) for a in ARMS}
    affected = bool(subs & sets["all"])
    f["control"] = int((not affected) and (not missing) and bool(subs))
    f["unclassified"] = int(missing or not subs)
    return f


def period(filing_date: str, freq: str) -> str:
    d = (filing_date or "").strip()
    if len(d) < 7:
        return ""
    if freq == "quarter":
        y, m = d[:4], int(d[5:7])
        return f"{y}Q{(m - 1) // 3 + 1}"
    return d[:7]      # YYYY-MM


# ==========================================================================
# build
# ==========================================================================

def build(data_dir: str, freq: str, force: bool) -> None:
    for out in (OUT_FILINGS, OUT_ALLOW):
        if os.path.exists(os.path.join(data_dir, out)) and not force:
            log(f"{out} exists; use --force to rebuild"); return

    sets = load_affected(data_dir)
    log("affected sets: " + ", ".join(f"{a}={len(sets[a])}" for a in ARMS))

    files = sorted(glob.glob(os.path.join(data_dir, ENRICHED_GLOB)))
    if not files:
        log(f"no enriched files ({ENRICHED_GLOB})"); return

    # filing cells: (period, entity) -> counts;  allowance: (period, entity, group) -> [granted, total]
    fil = defaultdict(lambda: defaultdict(int))
    allow = defaultdict(lambda: [0, 0])
    n_read = n_kept = 0

    for path in files:
        with open(path, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                n_read += 1
                app = row.get("app_num", "")
                if not is_utility_nonprov(app):
                    continue
                per = period(row.get("filing_date", ""), freq)
                if not per:
                    continue
                ent = (row.get("entity_size") or "unknown").strip() or "unknown"
                fl = arm_flags(row.get("cpc_all", ""), row.get("cpc_missing", ""), sets)
                granted = 1 if (row.get("grant_date") or "").strip() else 0
                n_kept += 1

                cell = fil[(per, ent)]
                cell["n_total"] += 1
                for a in ARMS:
                    cell[f"n_{a}"] += fl[f"arm_{a}"]
                cell["n_control"] += fl["control"]
                cell["n_unclassified"] += fl["unclassified"]

                for a in ARMS:
                    if fl[f"arm_{a}"]:
                        g = allow[(per, ent, a)]; g[0] += granted; g[1] += 1
                if fl["control"]:
                    g = allow[(per, ent, "control")]; g[0] += granted; g[1] += 1
        log(f"read {os.path.basename(path)} (kept {n_kept:,}/{n_read:,})")

    # write filing panel (wide)
    fcols = (["period", "entity_size", "n_total"]
             + [f"n_{a}" for a in ARMS] + ["n_control", "n_unclassified"])
    with open(os.path.join(data_dir, OUT_FILINGS), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(fcols)
        for (per, ent) in sorted(fil):
            c = fil[(per, ent)]
            w.writerow([per, ent, c["n_total"]] + [c[f"n_{a}"] for a in ARMS]
                       + [c["n_control"], c["n_unclassified"]])

    # write allowance panel (long)
    with open(os.path.join(data_dir, OUT_ALLOW), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(["period", "entity_size", "group", "n_granted", "n_total"])
        for (per, ent, grp) in sorted(allow):
            g = allow[(per, ent, grp)]
            w.writerow([per, ent, grp, g[0], g[1]])

    with open(os.path.join(data_dir, OUT_EVENTS), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(["date", "kind", "label", "predicted"])
        w.writerows(EVENTS)

    summary = (f"kept {n_kept:,} of {n_read:,} rows; "
               f"{len(fil):,} filing cells; {len(allow):,} allowance cells; freq={freq}")
    log(summary)
    with open(os.path.join(data_dir, RUN_LOG), "a", encoding="utf-8") as fh:
        fh.write(f"{datetime.now():%Y-%m-%d %H:%M}  {summary}\n")
    log(f"wrote {OUT_FILINGS}, {OUT_ALLOW}, {OUT_EVENTS}")


# ==========================================================================
# selftest
# ==========================================================================

def selftest() -> int:
    ok = True
    def ck(c, m):
        nonlocal ok; ok = ok and c; print(("  PASS " if c else "  FAIL ") + m)

    ck(is_utility_nonprov("09848026"), "utility 09 kept")
    ck(not is_utility_nonprov("62854800"), "provisional 62 dropped")
    ck(not is_utility_nonprov("29123456"), "design 29 dropped")
    ck(not is_utility_nonprov("PCTUS2019012274"), "PCT dropped")
    ck(is_utility_nonprov("16401179"), "utility 16 kept")

    S = {"software": {"G06F", "H04L"}, "business": {"G06Q"},
         "life": {"C07K"}, "other": {"G10L"}}
    S["all"] = set().union(*S.values())
    f1 = arm_flags("G06F;G06Q", "0", S)   # both software and business
    ck(f1["arm_software"] == 1 and f1["arm_business"] == 1, "per-arm overlap software+business")
    ck(f1["control"] == 0, "affected app not control")
    f2 = arm_flags("F16H;B23K", "0", S)   # mechanical, never affected
    ck(f2["control"] == 1 and f2["arm_software"] == 0, "clean control")
    f3 = arm_flags("", "1", S)            # no CPC
    ck(f3["unclassified"] == 1 and f3["control"] == 0, "unclassified not control")

    ck(period("2019-05-02", "month") == "2019-05", "month period")
    ck(period("2019-05-02", "quarter") == "2019Q2", "quarter period")
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=os.getcwd())
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--freq", choices=["month", "quarter"], default="month")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.build:
        build(a.data_dir, a.freq, a.force); return 0
    ap.print_help(); return 0


if __name__ == "__main__":
    sys.exit(main())
