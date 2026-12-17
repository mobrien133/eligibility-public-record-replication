#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_02b_build_panel_subclass.py
================================

Build the SUBCLASS-level filing panel: one filing count per CPC subclass x
entity x month, each subclass tagged to an affected arm or to the clean control.
This is the unit structure Frumkin, Pairolero, Tesfayesus & Toole (2024) use
(their treatment is 33 USPC classes vs 382 control classes); it replaces the
arm-aggregated panel for ESTIMATION, because a two-group (arm vs control) panel
is saturated and yields degenerate standard errors. The arm-level panel from
e101_02 remains for descriptives.

--------------------------------------------------------------------------
DESIGN DECISIONS (locked)
--------------------------------------------------------------------------
1. UNIT = CPC 4-char subclass. Each application contributes +1 to every subclass
   it carries (an app with G06F and G06Q counts once in G06F and once in G06Q);
   this is consistent across subclasses and matches per-arm indicators - a
   subclass belongs to exactly one arm or to control, so no double counting
   within a group.
2. GROUP per subclass: software / business_method / life_science / other_affected
   from e101_affected_cpc.json; every other subclass that appears in the data is
   'control' (never §101-litigated). other_affected is kept (walled off, not a
   headline arm, and NOT control).
3. SAMPLE: nonprovisional utility only, same series-code filter as e101_02.
4. Output long: subclass, group, entity_size, period(YYYY-MM), n_filings. The
   estimator collapses to quarter and windows around events.

CONVENTIONS: locked docstring; auto-locate; stream per year; self-test; resumable.

Usage
-----
    python e101_02b_build_panel_subclass.py --selftest
    python e101_02b_build_panel_subclass.py --build [--force]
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
OUT = "e101_panel_subclass.csv"
RUN_LOG = "e101_panel_subclass_log.txt"


def log(m): print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def load_group_map(data_dir: str) -> dict[str, str]:
    with open(os.path.join(data_dir, AFFECTED_JSON), encoding="utf-8") as fh:
        d = json.load(fh)
    gm = {}
    for grp, key in [("software", "software"), ("business_method", "business_method"),
                     ("life_science", "life_science"), ("other_affected", "other_affected")]:
        for sc in d.get(key, []):
            gm[sc] = grp
    return gm


def is_utility_nonprov(app_num: str) -> bool:
    raw = (app_num or "").strip()
    if not raw or not raw[0].isdigit():
        return False
    d = re.sub(r"\D", "", raw)
    if len(d) < 7:
        return False
    return d.zfill(8)[:2] not in DROP_SERIES


def build(data_dir: str, force: bool) -> None:
    out_path = os.path.join(data_dir, OUT)
    if os.path.exists(out_path) and not force:
        log(f"{OUT} exists; use --force"); return
    gm = load_group_map(data_dir)
    log(f"affected subclasses: {len(gm)} "
        f"({sum(v == 'software' for v in gm.values())} software, "
        f"{sum(v == 'life_science' for v in gm.values())} life, ...)")

    files = sorted(glob.glob(os.path.join(data_dir, ENRICHED_GLOB)))
    if not files:
        log(f"no enriched files ({ENRICHED_GLOB})"); return

    # (subclass, entity, period) -> count ; and subclass -> group
    cells: dict[tuple, int] = defaultdict(int)
    sub_group: dict[str, str] = {}
    n_read = n_kept = 0
    for path in files:
        with open(path, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                n_read += 1
                if not is_utility_nonprov(row.get("app_num", "")):
                    continue
                fd = (row.get("filing_date") or "").strip()
                if len(fd) < 7:
                    continue
                per = fd[:7]
                ent = (row.get("entity_size") or "unknown").strip() or "unknown"
                subs = {s for s in (row.get("cpc_all") or "").split(";") if s}
                if not subs:
                    continue
                n_kept += 1
                for sc in subs:
                    cells[(sc, ent, per)] += 1
                    if sc not in sub_group:
                        sub_group[sc] = gm.get(sc, "control")
        log(f"read {os.path.basename(path)} (running kept {n_kept:,}/{n_read:,})")

    with open(out_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["subclass", "group", "entity_size", "period", "n_filings"])
        for (sc, ent, per) in sorted(cells):
            w.writerow([sc, sub_group[sc], ent, per, cells[(sc, ent, per)]])

    n_sub = len(sub_group)
    n_ctrl = sum(v == "control" for v in sub_group.values())
    summary = (f"kept {n_kept:,}/{n_read:,} apps; {len(cells):,} cells; "
               f"{n_sub} subclasses ({n_ctrl} control, {n_sub - n_ctrl} affected)")
    log(summary)
    with open(os.path.join(data_dir, RUN_LOG), "a", encoding="utf-8") as fh:
        fh.write(f"{datetime.now():%Y-%m-%d %H:%M}  {summary}\n")
    log(f"wrote {OUT}")


def selftest() -> int:
    ok = True
    def ck(c, m):
        nonlocal ok; ok = ok and c; print(("  PASS " if c else "  FAIL ") + m)
    ck(is_utility_nonprov("16401179"), "utility kept")
    ck(not is_utility_nonprov("62854800"), "provisional dropped")
    ck(not is_utility_nonprov("PCTUS2019012274"), "PCT dropped")
    gm = {"G06F": "software", "G06Q": "business_method"}
    ck(gm.get("G06F", "control") == "software", "affected mapped")
    ck(gm.get("F16H", "control") == "control", "unaffected -> control")
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=os.getcwd())
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.build:
        build(a.data_dir, a.force); return 0
    ap.print_help(); return 0


if __name__ == "__main__":
    sys.exit(main())
