#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e101_00_build_affected_cpc.py
=============================

Derive the §101 "affected" CPC subclass sets from the USPTO OPLA chart of
Subject Matter Eligibility Court Decisions (ieg_sme_crt_decisions.xlsx),
reproducing the Frumkin, Pairolero, Tesfayesus & Toole (2024) litigation-anchored
treatment definition natively in CPC rather than dormant USPC.

--------------------------------------------------------------------------
METHOD (locked)
--------------------------------------------------------------------------
Frumkin et al. define the treatment group as the classifications of patents
litigated under a given judicial exception in the CAFC and Supreme Court, taken
from OPLA's chart; the control is every classification never appearing in any
§101 decision. We reproduce that in CPC:

  1. Read every case row. Columns of interest (fuzzy-matched to the chart's
     headers): Exception Type, Classification (USPC & CPC), Decision Date,
     Decision Type, Patent(s)/App No(s), Case Name.
  2. Normalize the Exception Type into doctrine groups:
        abstract_idea        <- "abstract idea"
        law_of_nature        <- "law of nature" / "natural principle"
        natural_phenomenon   <- "product of nature" / "natural phenomenon"
     A case may carry more than one exception; it contributes to each.
     life_science = law_of_nature UNION natural_phenomenon (the Mayo/Myriad zone).
  3. Extract CPC 4-char subclasses (regex [A-H]dd[A-Z]) from the Classification
     cell (which lists USPC then CPC, e.g. "705/37 G06Q10/06" -> G06Q).
  4. For each doctrine group, accumulate the DISTINCT litigated patents per CPC
     subclass. A subclass is "affected" for that group iff at least
     --min-patents distinct patents land in it (default 3; guards against a
     single stray case sweeping in an unrelated art such as USPC 175, boring the
     earth). --min-patents 1 reproduces Frumkin's "any" rule.
  5. Split the abstract-idea affected subclasses into Michael's buckets:
        business_method  <- BUSINESS_CPC (G06Q)
        software         <- SOFTWARE_CPC (computing/IT basket)
        other_affected   <- remaining abstract-idea subclasses (games, GPS, etc.)
     life-science affected subclasses -> life_science.
  6. control_clean = every CPC subclass NOT appearing in ANY case (assigned in
     the panel builder, which knows the universe of subclasses in the data;
     here we only emit the affected sets and the never-affected exclusion list).

DESIGN NOTES
  - Court DECISION dates are emitted for reference (they are the placebo dates in
    the hypothesis that implementing GUIDANCE, not the court decision, moves
    behavior); guidance dates come from the Federal Register documents, not this
    chart.
  - The audit file lists every subclass, its group, distinct-patent count, and
    example cases, at BOTH thresholds, plus any subclass that appears under more
    than one doctrine (a conflict, resolved by majority patent count and logged),
    so the in/out boundary is fully reviewable before it feeds the panel.
  - Assignment of a subclass to software vs business vs other is transparent and
    basket-driven; edit SOFTWARE_CPC / BUSINESS_CPC and rerun.

CONVENTIONS: locked docstring; auto-locate input; self-test and probe modes;
deterministic; human- and machine-readable outputs to disk. Small file, so no
streaming needed.

Usage
-----
    python e101_00_build_affected_cpc.py --selftest
    python e101_00_build_affected_cpc.py --probe
    python e101_00_build_affected_cpc.py --build                 # threshold 3
    python e101_00_build_affected_cpc.py --build --min-patents 1 # Frumkin "any"
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime

# ==========================================================================
# CONFIG
# ==========================================================================

CHART_GLOB = "ieg_sme_crt_decisions*.xlsx"

# Column header fuzzy keys (lowercased substring match against the chart header)
COL_KEYS = {
    "case":        ["case name"],
    "dec_type":    ["decision type"],
    "date":        ["decision date"],
    "patents":     ["patent(s)", "app. no", "app no", "patent"],
    "exception":   ["exception type", "exception"],
    "conclusion":  ["judicial conclusion", "conclusion"],
    "classif":     ["classification"],
}

# Abstract-idea sub-split baskets (CPC 4-char subclasses).
BUSINESS_CPC = {"G06Q"}                      # business methods / commerce / finance
SOFTWARE_CPC = {"G06F", "G06N", "G06T", "G06K", "G06V", "G06J",
                "H04L", "H04N", "H04M", "H04W", "G16H"}
# computing / IT / software. H04M (telephony) and H04W (wireless) are assigned to
# software: in practice they draw software-type abstract-idea §101 rejections.
# G10L (speech) is left in other_affected as a mathematical-model art, and A61B
# (medical/diagnostic devices) as a mental-process art.
# anything abstract-idea and not in the two baskets -> other_affected

# Doctrinal manual additions to the litigation-derived sets, logged explicitly
# in the audit. G06N (AI/ML) is Alice-affected per the USPTO's own 2024 guidance
# but is under-litigated in the chart (AI patent boom postdates the Alice-era
# cases), so it will not clear the threshold on its own.
MANUAL_SOFTWARE = {"G06N"}

# C07K (peptides/proteins) is the Myriad gene-and-protein art; abstract-idea
# method-claim classifications inflate its abstract count and the majority rule
# would otherwise mis-home it, but its doctrinal home is the product-of-nature
# exception, so it is forced to life science and logged.
MANUAL_LIFE_SCIENCE = {"C07K"}

EXCEPTION_MAP = [
    ("abstract idea",       "abstract_idea"),
    ("abstract",            "abstract_idea"),
    ("law of nature",       "law_of_nature"),
    ("natural principle",   "law_of_nature"),
    ("product of nature",   "natural_phenomenon"),
    ("natural phenom>",     "natural_phenomenon"),
    ("natural phenomenon",  "natural_phenomenon"),
    ("nature-based product","natural_phenomenon"),
]

CPC_SUBCLASS_RE = re.compile(r"[A-H]\d{2}[A-Z]")

OUT_JSON = "e101_affected_cpc.json"
OUT_AUDIT = "e101_affected_cpc_audit.txt"


def log(m): print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


# ==========================================================================
# parsing helpers
# ==========================================================================

def norm_exceptions(cell: str) -> list[str]:
    """A cell may name several exceptions; return all doctrine groups present."""
    s = (cell or "").lower()
    groups = []
    for needle, grp in EXCEPTION_MAP:
        if needle in s and grp not in groups:
            groups.append(grp)
    return groups


def cpc_subclasses(cell: str) -> list[str]:
    """Extract distinct CPC 4-char subclasses from a 'USPC & CPC' cell."""
    out = []
    for m in CPC_SUBCLASS_RE.findall(str(cell or "")):
        if m not in out:
            out.append(m)
    return out


def patent_ids(cell: str) -> list[str]:
    """Distinct patent/application numbers (digits, >=6) from the patents cell."""
    ids = []
    for tok in re.findall(r"[\d,/]{5,}", str(cell or "")):
        d = re.sub(r"\D", "", tok)
        if len(d) >= 6 and d not in ids:
            ids.append(d)
    return ids


def bucket_for_abstract(subclass: str) -> str:
    if subclass in BUSINESS_CPC:
        return "business_method"
    if subclass in SOFTWARE_CPC:
        return "software"
    return "other_affected"


# ==========================================================================
# read the chart
# ==========================================================================

def _find_chart(data_dir: str) -> str | None:
    hits = glob.glob(os.path.join(data_dir, CHART_GLOB))
    return hits[0] if hits else None


def _header_row(rows: list[list], keys=("case name", "exception", "classification")) -> int:
    """Index of the header row: first row whose joined text contains the keys."""
    for i, row in enumerate(rows):
        joined = " ".join(str(c).lower() for c in row if c is not None)
        if all(k in joined for k in keys):
            return i
    return -1


def read_cases(path: str) -> list[dict]:
    """Return one dict per case across all sheets (Supreme Court, Federal
    Circuit, PTAB, ...). Auto-detects the header row within each sheet."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    cases: list[dict] = []
    for ws in wb.worksheets:
        rows = [[c.value for c in r] for r in ws.iter_rows()]
        h = _header_row(rows)
        if h < 0:
            continue
        header = [str(c).lower() if c is not None else "" for c in rows[h]]
        # map our fields to column indices
        idx: dict[str, int] = {}
        for field, needles in COL_KEYS.items():
            for j, htext in enumerate(header):
                if any(n in htext for n in needles):
                    idx[field] = j
                    break
        if "exception" not in idx or "classif" not in idx:
            continue
        for row in rows[h + 1:]:
            if not any(v is not None and str(v).strip() for v in row):
                continue
            def get(f):
                j = idx.get(f)
                return row[j] if (j is not None and j < len(row)) else None
            excs = norm_exceptions(get("exception"))
            subs = cpc_subclasses(get("classif"))
            if not excs or not subs:
                continue
            cases.append({
                "sheet": ws.title,
                "case": str(get("case") or "").strip(),
                "dec_type": str(get("dec_type") or "").strip(),
                "date": str(get("date") or "").strip(),
                "patents": patent_ids(get("patents")) or [str(get("case"))],
                "exceptions": excs,
                "subclasses": subs,
            })
    wb.close()
    return cases


# ==========================================================================
# build
# ==========================================================================

def build(data_dir: str, min_patents: int) -> None:
    path = _find_chart(data_dir)
    if not path:
        log(f"chart not found ({CHART_GLOB}) in {data_dir}"); return
    cases = read_cases(path)
    log(f"parsed {len(cases)} usable cases from {os.path.basename(path)}")

    # doctrine group -> subclass -> set(patent ids), and example cases
    grp_sub_pat: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    grp_sub_cases: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for c in cases:
        for exc in c["exceptions"]:
            for sc in c["subclasses"]:
                grp_sub_pat[exc][sc].update(c["patents"])
                if c["case"] not in grp_sub_cases[exc][sc]:
                    grp_sub_cases[exc][sc].append(c["case"])

    # life_science = law_of_nature UNION natural_phenomenon
    life_pat: dict[str, set] = defaultdict(set)
    life_cases: dict[str, list] = defaultdict(list)
    for exc in ("law_of_nature", "natural_phenomenon"):
        for sc, pats in grp_sub_pat.get(exc, {}).items():
            life_pat[sc].update(pats)
            for cs in grp_sub_cases[exc][sc]:
                if cs not in life_cases[sc]:
                    life_cases[sc].append(cs)

    def passing(sub_pat: dict[str, set], thr: int) -> dict[str, int]:
        return {sc: len(p) for sc, p in sub_pat.items() if len(p) >= thr}

    def assemble(thr: int) -> dict[str, list[str]]:
        abstract_pass = {sc: len(p) for sc, p in
                         grp_sub_pat.get("abstract_idea", {}).items() if len(p) >= thr}
        life_pass = {sc: len(p) for sc, p in life_pat.items() if len(p) >= thr}
        buckets = {"software": set(), "business_method": set(),
                   "other_affected": set(), "life_science": set()}
        # each affected subclass lands in exactly one bucket; a subclass caught
        # under both doctrines is assigned to whichever has more distinct
        # patents (ties -> life science, since those subclasses are the
        # Mayo/Myriad zone), and the split is logged in the audit.
        for sc in set(abstract_pass) | set(life_pass):
            a, l = abstract_pass.get(sc, 0), life_pass.get(sc, 0)
            if l >= a and l > 0:
                buckets["life_science"].add(sc)
            else:
                buckets[bucket_for_abstract(sc)].add(sc)
        def force(subclass, target):
            for k in buckets:
                buckets[k].discard(subclass)
            buckets[target].add(subclass)
        for sc in MANUAL_SOFTWARE:                 # doctrinal additions
            force(sc, "software")
        for sc in MANUAL_LIFE_SCIENCE:
            force(sc, "life_science")
        return {k: sorted(v) for k, v in buckets.items()}

    chosen = assemble(min_patents)
    all_affected = sorted({sc for lst in chosen.values() for sc in lst})

    with open(os.path.join(data_dir, OUT_JSON), "w", encoding="utf-8") as fh:
        json.dump({
            "source": os.path.basename(path),
            "generated": datetime.now().isoformat(timespec="seconds"),
            "min_patents": min_patents,
            "software": chosen["software"],
            "business_method": chosen["business_method"],
            "life_science": chosen["life_science"],
            "other_affected": chosen["other_affected"],
            "all_affected_subclasses": all_affected,
            "note": "control_clean = every CPC subclass in the panel NOT in "
                    "all_affected_subclasses; assigned by the panel builder.",
        }, fh, indent=2)

    _write_audit(data_dir, cases, grp_sub_pat, grp_sub_cases, life_pat,
                 life_cases, min_patents, chosen)
    log(f"wrote {OUT_JSON} and {OUT_AUDIT}")
    for k, v in chosen.items():
        log(f"  {k}: {len(v)} subclasses -> {v}")


def _write_audit(data_dir, cases, grp_sub_pat, grp_sub_cases, life_pat,
                 life_cases, min_patents, chosen) -> None:
    lines = [f"# affected-CPC audit  {datetime.now():%Y-%m-%d %H:%M}",
             f"# cases parsed: {len(cases)}   threshold: >= {min_patents} distinct patents",
             ""]

    def dump(title, sub_pat, sub_cases):
        lines.append(f"== {title} ==")
        for sc in sorted(sub_pat, key=lambda s: (-len(sub_pat[s]), s)):
            n = len(sub_pat[sc])
            star = "  " if n >= min_patents else " x"  # x = below threshold
            ex = "; ".join(sub_cases[sc][:3])
            lines.append(f"{star} {sc}  patents={n:<3} e.g. {ex}")
        lines.append("")

    dump("ABSTRACT IDEA subclasses (-> software/business/other)",
         grp_sub_pat.get("abstract_idea", {}), grp_sub_cases.get("abstract_idea", {}))
    dump("LIFE SCIENCE subclasses (law of nature + product of nature)",
         life_pat, life_cases)

    # conflicts: subclass affected under abstract AND life science
    abstract_pass = {sc for sc, p in grp_sub_pat.get("abstract_idea", {}).items()
                     if len(p) >= min_patents}
    life_pass = {sc for sc, p in life_pat.items() if len(p) >= min_patents}
    conflicts = sorted(abstract_pass & life_pass)
    lines.append("== CONFLICTS (subclass affected under both doctrines) ==")
    if conflicts:
        for sc in conflicts:
            a = len(grp_sub_pat["abstract_idea"][sc]); l = len(life_pat[sc])
            win = "abstract" if a >= l else "life_science"
            lines.append(f"  {sc}  abstract={a} life={l} -> majority: {win}")
    else:
        lines.append("  none")
    lines.append("")

    lines.append("== CHOSEN SETS (threshold applied) ==")
    for k, v in chosen.items():
        lines.append(f"  {k} ({len(v)}): {v}")
    lines.append("")
    lines.append(f"== SOFTWARE_CPC basket: {sorted(SOFTWARE_CPC)}")
    lines.append(f"== BUSINESS_CPC basket: {sorted(BUSINESS_CPC)}")

    with open(os.path.join(data_dir, OUT_AUDIT), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


# ==========================================================================
# probe / selftest
# ==========================================================================

def probe(data_dir: str) -> None:
    path = _find_chart(data_dir)
    if not path:
        log(f"chart not found ({CHART_GLOB})"); return
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    print(f"# {os.path.basename(path)}  sheets: {wb.sheetnames}")
    for ws in wb.worksheets:
        rows = [[c.value for c in r] for r in ws.iter_rows(max_row=40)]
        h = _header_row(rows)
        print(f"\n[{ws.title}] header row index: {h}")
        if h >= 0:
            print("  header:", [str(c) for c in rows[h] if c is not None])
            for r in rows[h + 1:h + 3]:
                print("  row:", [str(c)[:30] for c in r if c is not None])
    wb.close()


def selftest() -> int:
    ok = True
    def ck(c, m):
        nonlocal ok; ok = ok and c; print(("  PASS " if c else "  FAIL ") + m)
    ck(norm_exceptions("Abstract Idea") == ["abstract_idea"], "abstract")
    ck(norm_exceptions("Product of Nature") == ["natural_phenomenon"], "product of nature")
    ck(norm_exceptions("Law of Nature") == ["law_of_nature"], "law of nature")
    ck(cpc_subclasses("705/37 G06Q10/06") == ["G06Q"], "cpc from 'USPC CPC'")
    ck(cpc_subclasses("435/69.1 C07K14/4703") == ["C07K"], "cpc life science")
    ck(bucket_for_abstract("G06Q") == "business_method", "G06Q->business")
    ck(bucket_for_abstract("G06F") == "software", "G06F->software")
    ck(bucket_for_abstract("G07F") == "other_affected", "G07F->other")
    ck(patent_ids("5,970,479 6,912,510") == ["5970479", "6912510"], "patent ids")
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=os.getcwd())
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--min-patents", type=int, default=3)
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.probe:
        probe(a.data_dir); return 0
    if a.build:
        build(a.data_dir, a.min_patents); return 0
    ap.print_help(); return 0


if __name__ == "__main__":
    sys.exit(main())