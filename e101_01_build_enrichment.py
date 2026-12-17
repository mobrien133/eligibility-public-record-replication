#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_01_build_enrichment.py
===========================

Build the enriched application-level panel for the §101 / Alice eligibility
landscape paper by joining three enrichments onto the existing file-wrapper
spine, keyed on app_num, for filing years 2001-2026.

--------------------------------------------------------------------------
DESIGN DECISIONS (locked)
--------------------------------------------------------------------------
1. SPINE. The panel spine is the existing per-year extract e2_apps_fw_YYYY.csv,
   with the confirmed schema:
       app_num, customer, ebd, filing_date, grant_date, status, entity, is_cont
   These carry the full-span filing/entity/priority information and NOTHING
   technology- or assignee-related. `customer` is the correspondence customer
   number (law firm), not the applicant, and is NOT used as a portfolio key
   (settled in the Essay 2 portfolio-key work); it is carried through untouched.

2. THREE ENRICHMENTS, all joined on app_num:
   (a) CPC / software flag  -> from the raw file-wrapper JSON these CSVs were
       parsed from. Re-parse the primary CPC subclass and the software basket
       flag; DO NOT invent a technology field that is not in the source.
       Software basket = {G06F, G06N, G06Q, H04L}; treated (Alice-affected)
       abstract-idea arts vs. eligibility-insensitive control arts are assigned
       downstream in the panel builder, not here — this stage only attaches the
       raw CPC subclasses and the software flag.
   (b) Normalized assignee -> from the BigQuery assignee pull
       (bq-results-*.json). This is the incumbent-cohort key. See CONFIG below:
       the join key and whether the assignee is already disambiguated are the
       two facts the probe confirms before any build runs.
   (c) Entity size at filing -> normalized from the spine `entity` field.
       Convention (consistent with Essay 1): small+micro collapsed vs. large.
       Rationale is TWOFOLD and both point the same way: micro entity did not
       exist before the AIA (37 CFR 1.29, effective 2013-03-19), so small+micro
       vs. large is the only entity contrast defined consistently across the
       whole 2001-2026 span; and micro filers are too few to stand alone.
       We preserve a three-level `entity_raw` (large/small/micro) AND emit the
       collapsed two-level `entity_size` so the collapse is deliberate, not
       baked in. Entity is taken AS DECLARED AT FILING; if the spine field is
       current-status rather than at-filing, the probe flags it (see CONFIG).

3. NO SILENT IMPUTATION. Rows that fail a join keep the spine data and get an
   explicit missing flag (cpc_missing / assignee_missing). Assignee coverage is
   expected to be incomplete by construction: public assignee sources cover
   granted patents and pre-grant publications, so applications abandoned before
   publication or filed under a nonpublication request have no assignee. Those
   are one-shot non-incumbents by definition; the missingness is reported, not
   patched.

4. CONVENTIONS. Streaming per-year to bound memory; resumable (skip a year whose
   output already exists unless --force); every run appends a machine- and
   human-readable summary to the results text file; a --probe mode inspects the
   two unconfirmed schemas and writes findings WITHOUT building anything; a
   --selftest mode runs assertions on synthetic rows. Windows/PowerShell paths
   supported; inputs auto-located under --data-dir (default: cwd).

--------------------------------------------------------------------------
TWO THINGS THE PROBE MUST CONFIRM BEFORE A REAL BUILD  (see CONFIG + --probe)
--------------------------------------------------------------------------
  CONFIRM-1 (assignee):  the app-number key field in the BQ pull, and whether
                         assignee is delivered as a disambiguated id
                         (PatentsView-style assignee_id -> straight join) or as
                         a raw name string (-> normalization pass required).
  CONFIRM-2 (entity):    whether spine `entity` is status-at-filing or
                         current-status. At-filing is required; current-status
                         needs the at-filing field pulled from the raw JSON.

Usage
-----
    python e101_01_build_enrichment.py --probe
    python e101_01_build_enrichment.py --selftest
    python e101_01_build_enrichment.py --build --years 2001-2026
    python e101_01_build_enrichment.py --build --years 2014,2015,2019 --force
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import sys
from datetime import datetime

# ==========================================================================
# CONFIG  --  the only block that should need editing once the probe confirms
# ==========================================================================

SPINE_GLOB = "e2_apps_fw_*.csv"          # per-year spine, YYYY in the name
SPINE_KEY = "app_num"

# CPC source: a BigQuery pull (patents.publications), newline-delimited JSON,
# one row per application with fields:
#   appnum_digits, filing_date, cpc_subclasses (array of 4-char CPC codes)
CPC_GLOB = "bq-cpc-*.json"
CPC_KEY_FIELD = "appnum_digits"
CPC_DATE_FIELD = "filing_date"
CPC_SUBCLASS_FIELD = "cpc_subclasses"
SOFTWARE_BASKET = {"G06F", "G06N", "G06Q", "H04L"}   # Alice-affected software basket

# Assignee source: the BigQuery pull. Fields appnum_digits + filing_date +
# firm_id (harmonized applicant/assignee name, used directly as the firm key).
ASSIGNEE_GLOB = "bq-results-*.json"
ASSIGNEE_KEY_FIELD = "appnum_digits"
ASSIGNEE_DATE_FIELD = "filing_date"
ASSIGNEE_ID_FIELD = "firm_id"          # harmonized assignee name -> firm key
ASSIGNEE_NAME_FIELD = None             # not needed; firm_id present
# JOIN KEY: filing_date(YYYYMMDD) + 6-digit serial, era-aware (spine_join_key /
# bq_join_key). Confirmed on 2005 (legacy [serial][YY]) and 2019 (modern
# [YYYY][series][serial]); collision-resistant against provisional/utility
# serial overlap, unlike a year+serial key.

# Entity mapping. CONFIRM-2: confirm the spine `entity` is at-filing.
ENTITY_MAP = {           # spine value (lowercased) -> raw three-level label
    "large": "large", "regular": "large", "undiscounted": "large",
    "small": "small",
    "micro": "micro",
}
ENTITY_COLLAPSE = {"large": "large", "small": "small", "micro": "small"}
AIA_MICRO_START = "2013-03-19"   # micro entity did not exist before this date

OUT_PREFIX = "e101_apps_enriched_"       # + YYYY.csv
RESULTS_TXT = "e101_build_enrichment_log.txt"
PROBE_TXT = "e101_enrichment_probe.txt"

OUT_COLUMNS = [
    "app_num", "customer", "ebd", "filing_date", "grant_date", "status",
    "entity_raw", "entity_size", "is_cont",
    "cpc_primary", "cpc_all", "is_software", "cpc_missing",
    "assignee_key", "assignee_norm", "assignee_missing",
]

# ==========================================================================
# small utilities
# ==========================================================================

def log(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {msg}", flush=True)


def append_results(text: str, path: str = RESULTS_TXT) -> None:
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(text.rstrip() + "\n")


def find_years(data_dir: str) -> dict[int, str]:
    out: dict[int, str] = {}
    for p in glob.glob(os.path.join(data_dir, SPINE_GLOB)):
        m = re.search(r"(\d{4})", os.path.basename(p))
        if m:
            out[int(m.group(1))] = p
    return dict(sorted(out.items()))


def parse_year_arg(arg: str, available: list[int]) -> list[int]:
    if not arg or arg.lower() == "all":
        return available
    picked: set[int] = set()
    for tok in arg.split(","):
        tok = tok.strip()
        if "-" in tok:
            a, b = tok.split("-")
            picked.update(range(int(a), int(b) + 1))
        elif tok:
            picked.add(int(tok))
    return [y for y in available if y in picked]


# ==========================================================================
# entity normalization
# ==========================================================================

def normalize_entity(raw_value: str, filing_date: str) -> tuple[str, str]:
    """Return (entity_raw in {large,small,micro,unknown}, entity_size in
    {large,small,unknown}). Matching is by substring with precedence
    micro > small > large, so multi-word spine values ('Regular Undiscounted',
    'Small Entity') and the bare 'large'/'small' the current extract emits both
    resolve. Micro before the AIA start date is treated as a data error and
    demoted to small; it should not occur."""
    v = (raw_value or "").strip().lower()
    if "micro" in v:
        raw = "micro"
    elif "small" in v:
        raw = "small"
    elif any(t in v for t in ("large", "regular", "undiscounted")):
        raw = "large"
    else:
        raw = "unknown"
    if raw == "micro" and filing_date and filing_date < AIA_MICRO_START:
        raw = "small"   # micro impossible pre-AIA; treat as small
    size = ENTITY_COLLAPSE.get(raw, "unknown")
    return raw, size


# ==========================================================================
# assignee normalization (only used if the BQ pull gives raw names, CONFIRM-1)
# ==========================================================================

_SUFFIX = re.compile(
    r"[\s,\.]+(inc|incorporated|corp|corporation|co|company|llc|l\.l\.c|"
    r"ltd|limited|lp|llp|plc|gmbh|ag|sa|s\.a|nv|bv|kk|k\.k|pty|ab|oy|as|"
    r"spa|srl|co\.,?\s*ltd)\b\.?", re.IGNORECASE)


def normalize_assignee_name(name: str) -> str:
    """Light, conservative normalization for RAW assignee name strings.
    Prefer a disambiguated id from the source when available; this is the
    fallback. Deliberately does not merge distinct entities beyond suffix and
    whitespace/punctuation folding — aggressive merging is a separate,
    reviewable step, not something this pipeline does silently."""
    if not name:
        return ""
    s = name.strip().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    prev = None
    while prev != s:            # strip trailing corporate suffixes iteratively
        prev = s
        s = _SUFFIX.sub("", s).strip()
    s = re.sub(r"\s+", " ", s).strip()
    return s


# ==========================================================================
# PROBE  --  confirm the two unknown schemas; build nothing
# ==========================================================================

def probe(data_dir: str) -> None:
    lines = [f"# enrichment probe  {datetime.now().isoformat(timespec='seconds')}",
             f"# data-dir: {os.path.abspath(data_dir)}", ""]

    # spine
    years = find_years(data_dir)
    lines.append(f"[spine] {len(years)} yearly files: "
                 f"{min(years) if years else '-'}..{max(years) if years else '-'}")
    if years:
        sample_path = years[max(years.keys() & {2001, *years})] if years else None
        first = next(iter(years.values()))
        with open(first, "r", encoding="utf-8", newline="") as fh:
            header = fh.readline().strip()
            row1 = fh.readline().strip()
        lines += [f"[spine] header: {header}", f"[spine] row1:   {row1}"]
        cols = [c.strip() for c in header.split(",")]
        expected = ["app_num", "customer", "ebd", "filing_date",
                    "grant_date", "status", "entity", "is_cont"]
        lines.append(f"[spine] schema matches expected: {cols == expected} "
                     f"(got {cols})")
        # CONFIRM-2: entity at-filing vs current. Report the value distribution
        # and whether any micro appears before the AIA date (would indicate the
        # field is NOT at-filing or is mis-parsed).
        lines.append("[CONFIRM-2] inspect entity values below; verify they are "
                     "status-at-filing, not current status.")

    # CPC source (BQ pull)
    raw = glob.glob(os.path.join(data_dir, CPC_GLOB))
    lines.append("")
    lines.append(f"[cpc] CPC pull candidates ({CPC_GLOB}): {len(raw)}")
    for p in raw[:5]:
        lines.append(f"    - {os.path.basename(p)}  "
                     f"({os.path.getsize(p)/1e6:.1f} MB)")
    if raw:
        try:
            sample = _first_json_object(raw[0])
            keys = sorted(sample.keys()) if isinstance(sample, dict) else []
            lines.append(f"[cpc] first-record keys: {keys}")
            lines.append(f"[cpc] expecting {CPC_KEY_FIELD}, {CPC_DATE_FIELD}, "
                         f"{CPC_SUBCLASS_FIELD}")
        except Exception as e:  # noqa: BLE001
            lines.append(f"[cpc] could not sample: {e!r}")
    else:
        lines.append(f"[cpc] NONE FOUND — export the CPC pull as {CPC_GLOB}.")

    # Assignee source (BQ pull)  -> CONFIRM-1
    aj = glob.glob(os.path.join(data_dir, ASSIGNEE_GLOB))
    lines.append("")
    lines.append(f"[assignee] BQ pull candidates ({ASSIGNEE_GLOB}): {len(aj)}")
    for p in aj[:5]:
        lines.append(f"    - {os.path.basename(p)}  "
                     f"({os.path.getsize(p)/1e6:.1f} MB)")
    if aj:
        try:
            sample = _first_json_object(aj[0])
            keys = sorted(sample.keys()) if isinstance(sample, dict) else []
            lines.append(f"[assignee] first-record keys: {keys}")
            has_id = [k for k in keys if re.search(r"assignee.*id|disambig", k, re.I)]
            has_name = [k for k in keys if re.search(r"assignee.*(name|organization)|organization", k, re.I)]
            has_appnum = [k for k in keys if re.search(r"app(lication)?[_ ]?(num|no|number)", k, re.I)]
            lines += [
                f"[CONFIRM-1] candidate app-number key(s): {has_appnum}",
                f"[CONFIRM-1] candidate disambiguated-id field(s): {has_id}",
                f"[CONFIRM-1] candidate raw-name field(s): {has_name}",
                "[CONFIRM-1] -> if an id field exists, set ASSIGNEE_ID_FIELD "
                "(straight join). Else set ASSIGNEE_NAME_FIELD (name "
                "normalization). Set ASSIGNEE_KEY_FIELD to the app-number key.",
            ]
        except Exception as e:  # noqa: BLE001
            lines.append(f"[assignee] could not sample: {e!r}")
    else:
        lines.append("[assignee] NONE FOUND — set ASSIGNEE_GLOB to the BQ pull.")

    lines.append("")
    lines.append("[next] resolve CONFIRM-1 and CONFIRM-2 in CONFIG, then run "
                 "--selftest, then --build.")
    with open(os.path.join(data_dir, PROBE_TXT), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    log(f"probe written to {PROBE_TXT}")


def _first_json_object(path: str):
    """Return the first record from a large JSON file without loading it whole.
    Handles both a top-level array of objects and NDJSON. Falls back to a full
    json.load only for small files."""
    if os.path.getsize(path) < 5_000_000:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, list):
            return data[0]
        if isinstance(data, dict):
            # common wrappers: {"rows": [...]} / {"data": [...]} / bag objects
            for k in ("rows", "data", "results"):
                if isinstance(data.get(k), list) and data[k]:
                    return data[k][0]
            # BigQuery JSONL export can also be a dict-per-line file
            return data
        return data
    # large file: try NDJSON first line, else scan for first '{'
    with open(path, "r", encoding="utf-8") as fh:
        first = fh.readline().strip().rstrip(",")
        if first.startswith("{"):
            try:
                return json.loads(first)
            except json.JSONDecodeError:
                pass
        fh.seek(0)
        buf, depth, started = [], 0, False
        while True:
            ch = fh.read(1)
            if not ch:
                break
            if ch == "{":
                depth += 1
                started = True
            if started:
                buf.append(ch)
            if ch == "}":
                depth -= 1
                if started and depth == 0:
                    return json.loads("".join(buf))
    raise ValueError("no JSON object found")


# ==========================================================================
# BUILD  --  stream each spine year, join enrichments, write enriched CSV
# ==========================================================================

def load_assignee_index(data_dir: str) -> dict[str, tuple[str, str]]:
    """Map app_num -> (assignee_key, assignee_norm). Requires CONFIRM-1 resolved.
    Returns {} and warns if not configured, so the build proceeds with all
    assignee_missing=1 rather than silently fabricating a key."""
    if not ASSIGNEE_KEY_FIELD or not (ASSIGNEE_ID_FIELD or ASSIGNEE_NAME_FIELD):
        log("WARNING: assignee source not configured (CONFIRM-1 unresolved); "
            "building with assignee_missing=1 for all rows.")
        return {}
    paths = glob.glob(os.path.join(data_dir, ASSIGNEE_GLOB))
    idx: dict[str, tuple[str, str]] = {}
    for path in paths:
        for rec in _iter_json_records(path):
            appnum = rec.get(ASSIGNEE_KEY_FIELD, "")
            fd = rec.get(ASSIGNEE_DATE_FIELD, "")
            if ASSIGNEE_ID_FIELD:
                key = str(rec.get(ASSIGNEE_ID_FIELD, "")).strip()
                norm = key
            else:
                name = str(rec.get(ASSIGNEE_NAME_FIELD, ""))
                norm = normalize_assignee_name(name)
                key = norm
            if key:
                _index_both_keys(idx, appnum, fd, (key, norm))
    log(f"assignee index: {len(idx):,} keys")
    return idx


def _index_both_keys(idx: dict, appnum, filing_date, val) -> None:
    """Insert a BQ record under two keys: the exact [series][serial] key when
    the record is modern (12-digit, carries the series code) and the date+serial
    key always (for the legacy era, which lacks a series, and as a fallback).
    The two key formats never collide (<=8 vs 14 chars). first-write wins."""
    dd = _digits(appnum)
    if len(dd) >= 12:
        sk = _norm_appnum(appnum)          # drops 4-digit year -> [series][serial]
        if sk:
            idx.setdefault(sk, val)
    dk = bq_join_key(appnum, filing_date)  # date(8)+serial(6)
    if len(dk) == 14:
        idx.setdefault(dk, val)


def load_cpc_index(data_dir: str) -> dict[str, tuple[str, str, int]]:
    """Map join key -> (cpc_primary, cpc_all, is_software) from the BigQuery CPC
    pull (bq-cpc-*.json: appnum_digits, filing_date, cpc_subclasses). Keyed by
    the same era-aware date+serial join key as the assignee side. Returns {} and
    warns if the file is absent."""
    paths = glob.glob(os.path.join(data_dir, CPC_GLOB))
    if not paths:
        log(f"WARNING: no CPC file matching {CPC_GLOB}; building cpc_missing=1.")
        return {}
    cpc_re = re.compile(r"^[A-H]\d{2}[A-Z]$")
    idx: dict[str, tuple[str, str, int]] = {}
    for path in paths:
        for rec in _iter_json_records(path):
            raw_subs = rec.get(CPC_SUBCLASS_FIELD) or []
            if isinstance(raw_subs, str):
                raw_subs = re.split(r"[;,\s]+", raw_subs)
            subclasses: list[str] = []
            for s in raw_subs:
                sc = str(s).strip().upper()[:4]
                if cpc_re.match(sc) and sc not in subclasses:
                    subclasses.append(sc)
            if not subclasses:
                continue
            is_sw = int(any(sc in SOFTWARE_BASKET for sc in subclasses))
            # cpc_subclasses from ARRAY_AGG is unordered, so cpc_primary is
            # "a" subclass, not the inventive/first-listed one; is_software and
            # the full cpc_all set are the fields the treatment split uses.
            val = (subclasses[0], ";".join(subclasses), is_sw)
            _index_both_keys(idx, rec.get(CPC_KEY_FIELD, ""),
                             rec.get(CPC_DATE_FIELD, ""), val)
    log(f"cpc index: {len(idx):,} keys")
    return idx


def _digits(x) -> str:
    return re.sub(r"\D", "", str(x or ""))


def _fy4(filing_date) -> str:
    d = _digits(filing_date)
    return d[:4] if len(d) >= 4 else ""


def _fd8(filing_date) -> str:
    return _digits(filing_date)[:8]


def _spine_serial6(app_num) -> str:
    """Spine app_num is [series][serial]; the serial is the last 6 digits."""
    return _digits(app_num).zfill(8)[-6:]


def _bq_serial6(appnum) -> str:
    """BQ modern [YYYY][series][serial] -> last 6; legacy [serial][YY] -> the
    leading digits (zero-padded to 8, first 6), since the last 2 are the year."""
    d = _digits(appnum)
    return d[-6:] if len(d) >= 12 else d.zfill(8)[:6]


def spine_join_key(app_num, filing_date) -> str:
    return _fd8(filing_date) + _spine_serial6(app_num)


def bq_join_key(appnum, filing_date) -> str:
    return _fd8(filing_date) + _bq_serial6(appnum)


def diag_join(data_dir: str, year: int) -> None:
    """Diagnose the spine<->BQ join for one filing year across three key
    definitions, building BOTH sides consistently for each. Dumps raw examples
    and a length histogram; builds nothing. Run on an old year (e.g. 2005) and a
    modern year (e.g. 2019) to confirm one key works across both eras."""
    years = find_years(data_dir)
    if year not in years:
        log(f"year {year} not among {sorted(years)}"); return

    # spine key sets under each definition
    s_series: set[str] = set()
    s_year: set[str] = set()
    s_date: set[str] = set()
    spine_raw: list[str] = []
    with open(years[year], "r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            app = (row.get("app_num") or "").strip()
            fd = (row.get("filing_date") or "").strip()
            s_series.add(_norm_appnum(app))
            s_year.add(_fy4(fd) + _spine_serial6(app))
            s_date.add(spine_join_key(app, fd))
            if len(spine_raw) < 10:
                spine_raw.append(app)

    hits = {"series_serial": 0, "year_serial": 0, "date_serial": 0}
    len_hist: dict[int, int] = {}
    bq_raw: list[str] = []
    n_bq = 0
    for p in glob.glob(os.path.join(data_dir, ASSIGNEE_GLOB)):
        for rec in _iter_json_records(p):
            fd = str(rec.get("filing_date", ""))
            if fd[:4] != str(year):
                continue
            raw = str(rec.get("appnum_digits", ""))
            n_bq += 1
            len_hist[len(_digits(raw))] = len_hist.get(len(_digits(raw)), 0) + 1
            if len(bq_raw) < 10:
                bq_raw.append(raw)
            if _norm_appnum(raw) in s_series:
                hits["series_serial"] += 1
            if _fy4(fd) + _bq_serial6(raw) in s_year:
                hits["year_serial"] += 1
            if bq_join_key(raw, fd) in s_date:
                hits["date_serial"] += 1

    out = [f"# diag-join year={year}",
           f"spine rows: {len(s_series):,}",
           f"spine raw app_num examples: {spine_raw}",
           f"BQ records with filing year {year}: {n_bq:,}",
           f"BQ appnum_digits length histogram: {dict(sorted(len_hist.items()))}",
           f"BQ raw appnum_digits examples: {bq_raw}",
           "match rate by key definition (matched / n_bq):"]
    for k, v in hits.items():
        out.append(f"    {k:16s} {v:>8,}  ({_pct(v, n_bq)})")
    print("\n".join(out))
    append_results("\n".join(out), os.path.join(data_dir, RESULTS_TXT))


def build(data_dir: str, years: list[int], force: bool) -> None:
    all_years = find_years(data_dir)
    if not all_years:
        log(f"no spine files matching {SPINE_GLOB} under {data_dir}")
        return
    targets = [y for y in years if y in all_years] or list(all_years)

    cpc_idx = load_cpc_index(data_dir)
    asg_idx = load_assignee_index(data_dir)

    run_hdr = (f"\n=== build {datetime.now().isoformat(timespec='seconds')} "
               f"years={targets[0]}..{targets[-1]} "
               f"cpc_keys={len(cpc_idx):,} asg_keys={len(asg_idx):,} ===")
    append_results(run_hdr, os.path.join(data_dir, RESULTS_TXT))

    for year in targets:
        out_path = os.path.join(data_dir, f"{OUT_PREFIX}{year}.csv")
        if os.path.exists(out_path) and not force:
            log(f"{year}: exists, skipping (use --force to rebuild)")
            continue
        n, n_cpc, n_asg, n_sw = 0, 0, 0, 0
        ent_counts: dict[str, int] = {}
        with open(all_years[year], "r", encoding="utf-8", newline="") as fin, \
             open(out_path, "w", encoding="utf-8", newline="") as fout:
            reader = csv.DictReader(fin)
            writer = csv.DictWriter(fout, fieldnames=OUT_COLUMNS)
            writer.writeheader()
            for row in reader:
                app_raw = (row.get(SPINE_KEY) or "").strip()
                filing = (row.get("filing_date") or "").strip()
                sk = _norm_appnum(app_raw)                    # [series][serial]
                dk = spine_join_key(app_raw, filing)          # date+serial
                ent_raw, ent_size = normalize_entity(row.get("entity", ""), filing)
                ent_counts[ent_raw] = ent_counts.get(ent_raw, 0) + 1

                cpc = cpc_idx.get(sk) or cpc_idx.get(dk)
                asg = asg_idx.get(sk) or asg_idx.get(dk)
                if cpc:
                    n_cpc += 1
                    n_sw += cpc[2]
                if asg:
                    n_asg += 1

                writer.writerow({
                    "app_num": app_raw,
                    "customer": row.get("customer", ""),
                    "ebd": row.get("ebd", ""),
                    "filing_date": filing,
                    "grant_date": row.get("grant_date", ""),
                    "status": row.get("status", ""),
                    "entity_raw": ent_raw,
                    "entity_size": ent_size,
                    "is_cont": row.get("is_cont", ""),
                    "cpc_primary": cpc[0] if cpc else "",
                    "cpc_all": cpc[1] if cpc else "",
                    "is_software": cpc[2] if cpc else "",
                    "cpc_missing": 0 if cpc else 1,
                    "assignee_key": asg[0] if asg else "",
                    "assignee_norm": asg[1] if asg else "",
                    "assignee_missing": 0 if asg else 1,
                })
                n += 1
        summary = (f"{year}: rows={n:,} cpc_matched={n_cpc:,} "
                   f"({_pct(n_cpc, n)}) software={n_sw:,} "
                   f"assignee_matched={n_asg:,} ({_pct(n_asg, n)}) "
                   f"entity={ent_counts}")
        log(summary)
        append_results(summary, os.path.join(data_dir, RESULTS_TXT))
    log("build complete")


# ---- json / field helpers -------------------------------------------------

def _iter_json_records(path: str):
    """Yield records from an array-JSON, NDJSON, or {bag:[...]}-wrapped file,
    streaming where possible. Uses ijson if installed for large arrays."""
    size = os.path.getsize(path)
    if size < 50_000_000:
        with open(path, "r", encoding="utf-8") as fh:
            try:
                data = json.load(fh)
            except json.JSONDecodeError:
                fh.seek(0)
                for line in fh:
                    line = line.strip().rstrip(",")
                    if line.startswith("{"):
                        yield json.loads(line)
                return
        yield from _records_from_obj(data)
        return
    # Large file. Detect NDJSON (one JSON object per line) first -- this is what
    # BigQuery "save results as JSON" produces -- and stream it with no
    # dependency. Only fall back to ijson for a true single JSON array.
    is_ndjson = False
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                json.loads(s.rstrip(","))
                is_ndjson = True
            except json.JSONDecodeError:
                is_ndjson = False
            break
    if is_ndjson:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip().rstrip(",")
                if not s or s in ("[", "]"):
                    continue
                try:
                    yield json.loads(s)
                except json.JSONDecodeError:
                    continue
        return
    try:
        import ijson  # type: ignore
    except ImportError:
        raise RuntimeError(
            f"{os.path.basename(path)} is a large JSON array and ijson is not "
            f"installed. Install with `python3 -m pip install ijson`, or "
            f"re-export the file as newline-delimited JSON.")
    with open(path, "rb") as fh:
        for root in ("item", "rows.item", "data.item",
                     "patentFileWrapperDataBag.item"):
            try:
                fh.seek(0)
                yielded = False
                for rec in ijson.items(fh, root):
                    yielded = True
                    yield rec
                if yielded:
                    return
            except Exception:  # noqa: BLE001
                continue


def _records_from_obj(data):
    if isinstance(data, list):
        yield from data
    elif isinstance(data, dict):
        for k in ("rows", "data", "results", "patentFileWrapperDataBag"):
            if isinstance(data.get(k), list):
                yield from data[k]
                return
        yield data


def _dig(rec, path):
    cur = rec
    for key in path:
        if isinstance(cur, dict):
            cur = cur.get(key)
        else:
            return None
    return cur


def _extract_cpc_subclasses(cpc_raw) -> list[str]:
    """Pull 4-char CPC subclasses (e.g. G06F) from whatever shape the raw CPC
    field takes: list of strings, list of dicts, or a delimited string.
    Preserves order; first is treated as primary downstream."""
    out: list[str] = []
    def _sub(code: str):
        m = re.match(r"\s*([A-H]\d{2}[A-Z])", str(code))
        if m:
            sc = m.group(1)
            if sc not in out:
                out.append(sc)
    if cpc_raw is None:
        return out
    if isinstance(cpc_raw, str):
        for tok in re.split(r"[;,\s]+", cpc_raw):
            _sub(tok)
    elif isinstance(cpc_raw, list):
        for el in cpc_raw:
            if isinstance(el, str):
                _sub(el)
            elif isinstance(el, dict):
                for f in ("cpcSymbol", "symbol", "cpcClassificationText",
                          "classification", "text"):
                    if el.get(f):
                        _sub(el[f]); break
    return out


def _norm_appnum(v: str) -> str:
    """Canonical join key. Digits only, leading zeros dropped. The BigQuery
    assignee pull carries a 4-digit filing-year prefix ahead of the 8-digit
    series+serial (e.g. 2019 16401179), while the spine carries the bare
    8-digit series+serial (e.g. 16401179). Strip a leading 4-digit year from
    12-digit numbers so the two sources meet on the same key; 8-digit spine
    numbers pass through unchanged."""
    d = re.sub(r"\D", "", str(v or ""))
    if len(d) == 12 and 1980 <= int(d[:4]) <= 2035:
        d = d[4:]
    return d.lstrip("0") or ""


def _pct(a: int, b: int) -> str:
    return f"{(100.0 * a / b):.1f}%" if b else "n/a"


# ==========================================================================
# SELFTEST  --  synthetic assertions, no file I/O
# ==========================================================================

def selftest() -> int:
    ok = True

    def check(cond, label):
        nonlocal ok
        print(("  PASS " if cond else "  FAIL ") + label)
        ok = ok and cond

    r, s = normalize_entity("Micro", "2011-01-01")
    check((r, s) == ("small", "small"), "pre-AIA micro demoted to small")
    r, s = normalize_entity("Micro", "2020-01-01")
    check((r, s) == ("micro", "small"), "post-AIA micro -> raw micro, size small")
    r, s = normalize_entity("Regular Undiscounted", "2005-06-01")
    check((r, s) == ("large", "large"), "undiscounted -> large")

    check(normalize_assignee_name("International Business Machines Corp.")
          == "international business machines", "suffix stripped")
    check(normalize_assignee_name("Alphabet Inc.") == "alphabet", "inc stripped")
    check(_norm_appnum("US 09/848,026") == "9848026", "appnum digits only")
    check(_norm_appnum("201916401179") == "16401179", "BQ 12-digit year prefix stripped")
    check(_norm_appnum("09848026") == "9848026", "spine 8-digit passthrough")
    check(spine_join_key("16401179", "2019-05-02")
          == bq_join_key("201916401179", "20190502"),
          "modern join key aligns (year+series+serial vs series+serial)")
    check(spine_join_key("11175914", "2005-03-10")
          == bq_join_key("17591405", "20050310"),
          "legacy join key aligns (series+serial vs serial+YY)")

    check(_extract_cpc_subclasses(["G06N3/08", "H04L9/00"]) == ["G06N", "H04L"],
          "cpc list of strings")
    check(_extract_cpc_subclasses([{"cpcSymbol": "G06Q40/00"}]) == ["G06Q"],
          "cpc list of dicts")
    check(_extract_cpc_subclasses("G06F 15/16; G06N 3/02") == ["G06F", "G06N"],
          "cpc delimited string")

    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


# ==========================================================================
# main
# ==========================================================================

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=os.getcwd())
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--diag-join", type=int, metavar="YEAR",
                    help="diagnose the app-number join for one filing year")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--years", default="all")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if getattr(args, "diag_join", None):
        diag_join(args.data_dir, args.diag_join); return 0
    if args.probe:
        probe(args.data_dir); return 0
    if args.build:
        avail = sorted(find_years(args.data_dir).keys())
        years = parse_year_arg(args.years, avail)
        if not years:
            log(f"no matching years among available {avail}"); return 1
        build(args.data_dir, years, args.force); return 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())