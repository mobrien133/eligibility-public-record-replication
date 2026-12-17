#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
e2_08_build_portfolio_oldshare.py -- portfolio baseline old-share, for the Item 7 entity gradient
=================================================================================================
Item 7 separates SALIENCE (informational/attentional) from ADVANCEABLE-INVENTORY (exposure) as the
driver of the entity-size gradient in the 2025 CAF continuation response. The separating variable is
each portfolio's pre-CAF baseline OLD-SHARE: the fraction of the firm's live applications that are
surcharge-exposed (family age >= 6 yr). If the size gradient survives holding old-share fixed, the
channel is salience; if it vanishes once small and large firms are matched on old-share, it is pure
exposure. continuations.csv carries no firm identifier, so this builder supplies one.

PORTFOLIO KEY (decided by e2_probe_portfolio_key.py, not assumed)
-----------------------------------------------------------------
Correspondence customer number: 86% filled, ~12 apps/key, 16k distinct portfolios in the probe --
a clean firm proxy with NO name harmonization. assignee_name (25% filled) and applicant_name (49%,
15.5% normalization collapse) were both rejected. Extractor is the probe's validated k_customer_corr.

BASELINE OLD-SHARE (a fixed PRE-period firm characteristic, so it is not endogenous to the response)
----------------------------------------------------------------------------------------------------
For reference date R (default 2024-06-30, before the Nov-2024 fee NPRM, so pre-anticipation):
  pending_at_R(app) = filing_date <= R AND (grant_date empty OR grant_date > R)
  old_at_R(app)     = family_age(R) = (R - EBD)/365.25 >= 6.0
  portfolio old_share = (# pending old apps) / (# pending apps), over the firm's whole app universe.
EBD = min(effectiveFilingDate, earliest CON/DIV/CIP parentApplicationFilingDate) -- identical to
rce_10; confirm against the e2 family_age ingest. This requires the FULL app universe per firm, so
the build parses every record, not only continuations.

PENDENCY CAVEAT (flagged, and made refinable)
---------------------------------------------
Disposition here is grant_date only; abandonment dates are not modeled, so apps abandoned before R
are over-counted as pending. Abandonment rises with age, so this could inflate old_share somewhat;
because both bands abandon, the bias on the SHARE is second order, but to allow a clean refinement
the per-app table emits applicationStatusCode -- once its terminal-status codes are known, pendency
can be tightened WITHOUT re-parsing. The diagnostic prints the status_code distribution for that.

OUTPUTS (--indir, default ./e2_out)
-----------------------------------
  e2_apps_fw_<year>.csv / .stats.json    per-year app universe (resume unit)
  e2_portfolio_oldshare.csv              customer_number, n_pending, n_old, old_share, size_pending
  e2_cont_oldshare.csv                   app_num -> customer_number, portfolio_old_share  (continuations only)
  e2_oldshare_diagnostic.txt             distribution; small-vs-large old-share means (the key check)

USAGE
  python e2_08_build_portfolio_oldshare.py --selftest
  python e2_08_build_portfolio_oldshare.py --workers 8
  python e2_08_build_portfolio_oldshare.py --assemble-only --ref 2024-06-30

Environment: Python 3.13, numpy; pandas for assembly. Run locally against DISS_BULK_ROOT and the
synced ./e2_out/continuations.csv. Resumable: a finished year-file (its .stats.json) is skipped.
"""
from __future__ import annotations
import argparse, os, sys, glob, json, zipfile, csv, datetime as _dt, collections, re
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np

BULK = os.environ.get("DISS_BULK_ROOT", r"E:\Storage\Google Drive\Dissertation\bulk")
OUT_LOG = "e2_build_oldshare_log.txt"
CONT_TYPES = {"CON", "DIV", "CIP"}
SURCHARGE_THRESHOLD = 6.0
DEFAULT_REF = "2024-06-30"


class Tee:
    def __init__(self, p): self.path = p
    def __call__(self, *a):
        s = " ".join(str(x) for x in a)
        try: sys.stdout.write(s + "\n"); sys.stdout.flush()
        except Exception: pass
        try:
            with open(self.path, "a", encoding="utf-8") as fh: fh.write(s + "\n")
        except Exception: pass
    def rule(self, t=""):
        self("\n" + "=" * 78)
        if t: self(t); self("-" * 78)


# ---- parser (verbatim from rce_06 / rce_10) ----
def stream_records(fileobj, must_contain, limit=None, max_obj_bytes=64_000_000):
    data=b""; pos=0; depth=0; obj_start=None; in_str=False; count=0; CH=1<<22
    def fill():
        nonlocal data,pos,obj_start
        chunk=fileobj.read(CH)
        if not chunk: return False
        if isinstance(chunk,str): chunk=chunk.encode("utf-8","replace")
        keep=obj_start if obj_start is not None else pos
        if keep>0:
            data=data[keep:]; pos-=keep
            if obj_start is not None: obj_start-=keep
        data+=chunk; return True
    while True:
        if pos>=len(data):
            if not fill(): break
            continue
        if obj_start is None:
            i=data.find(b"{",pos)
            if i==-1: pos=len(data); continue
            obj_start=i; depth=1; pos=i+1; in_str=False; continue
        if in_str:
            r=data.find(b'"',pos)
            if r==-1: pos=len(data); continue
            b=r-1; nb=0
            while b>=0 and data[b]==0x5C: nb+=1; b-=1
            in_str=(nb%2==1); pos=r+1; continue
        q=data.find(b'"',pos); seg_end=q if q!=-1 else len(data); closed=False
        while pos<seg_end:
            o=data.find(b"{",pos,seg_end); c=data.find(b"}",pos,seg_end)
            if o==-1 and c==-1: pos=seg_end; break
            if c==-1 or (o!=-1 and o<c): depth+=1; pos=o+1
            else:
                depth-=1; pos=c+1
                if depth==0:
                    raw=data[obj_start:c+1]
                    if (not must_contain) or any(m in raw for m in must_contain):
                        try: yield json.loads(raw.decode("utf-8","replace"))
                        except Exception: pass
                    count+=1; obj_start=None; closed=True
                    if limit and count>=limit: return
                    break
        if closed: continue
        if q==-1: pos=len(data); continue
        in_str=True; pos=q+1
        if obj_start is not None and (len(data)-obj_start)>max_obj_bytes:
            obj_start=None; depth=0; in_str=False


def _meta(rec): return rec.get("applicationMetaData", {}) or {}

def parse_date(s):
    try: return _dt.date.fromisoformat(str(s)[:10])
    except Exception: return None

def norm_entity(s):
    t = str(s or "").lower()
    if "micro" in t: return "small"            # e2 folds micro into small
    if "small" in t: return "small"
    if "undiscount" in t or "regular" in t: return "large"
    return "unknown"

def customer_corr(rec):
    """Correspondence customer number -- the validated portfolio key (probe k_customer_corr)."""
    m = _meta(rec)
    for path in (m.get("correspondenceAddressBag"), rec.get("correspondenceAddressBag")):
        if isinstance(path, dict): path = [path]
        if isinstance(path, list):
            for el in path:
                if isinstance(el, dict):
                    v = el.get("customerNumberText") or el.get("customerNumber")
                    if v not in (None, "", []): return str(v).strip()
    v = m.get("customerNumber") or m.get("customerNumberText")
    return str(v).strip() if v else None

def earliest_benefit_date(rec, meta):
    cands = []
    eff = parse_date(meta.get("effectiveFilingDate"))
    if eff: cands.append(eff)
    for p in (rec.get("parentContinuityBag") or []):
        if not isinstance(p, dict): continue
        if str(p.get("claimParentageTypeCode", "")).strip().upper() in CONT_TYPES:
            pd_ = parse_date(p.get("parentApplicationFilingDate"))
            if pd_: cands.append(pd_)
    return min(cands) if cands else None


APP_FIELDS = ["app_num", "customer", "ebd", "filing_date", "grant_date", "status", "entity", "is_cont"]

def process_record(rec):
    meta = _meta(rec)
    app = str(rec.get("applicationNumberText") or "").strip()
    if not app: return None
    ebd = earliest_benefit_date(rec, meta)
    fd = parse_date(meta.get("filingDate")) or parse_date(meta.get("effectiveFilingDate"))
    gd = parse_date(meta.get("grantDate"))
    typ = str(meta.get("applicationTypeCategory") or meta.get("applicationTypeCode") or "").strip().upper()
    is_cont = int(any(t in typ for t in CONT_TYPES) or bool(rec.get("parentContinuityBag")))
    return {
        "app_num": app, "customer": customer_corr(rec) or "",
        "ebd": ebd.isoformat() if ebd else "",
        "filing_date": fd.isoformat() if fd else "",
        "grant_date": gd.isoformat() if gd else "",
        "status": str(meta.get("applicationStatusCode") or "").strip(),
        "entity": norm_entity((meta.get("entityStatusData") or {}).get("businessEntityStatusCategory")),
        "is_cont": is_cont,
    }


def process_member_core(zip_path, member_name, year, limit, verbose=False):
    st_path = "e2_apps_fw_{}.stats.json".format(year)
    if os.path.exists(st_path) and not limit:
        return {"year": year, "skipped": True}
    out_path = "e2_apps_fw_{}.csv".format(year)
    n_parsed = n_rows = n_cust = 0
    zf = zipfile.ZipFile(zip_path)
    try:
        member = next(m for m in zf.infolist() if m.filename == member_name)
        with open(out_path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=APP_FIELDS); w.writeheader()
            with zf.open(member) as raw:
                for rec in stream_records(raw, None, limit=limit):
                    n_parsed += 1
                    row = process_record(rec)
                    if row:
                        w.writerow(row); n_rows += 1; n_cust += (row["customer"] != "")
                    if verbose and n_parsed % 50000 == 0:
                        sys.stdout.write("\r  [{}] parsed {:,}...".format(year, n_parsed)); sys.stdout.flush()
    finally:
        zf.close()
    stats = {"year": year, "n_parsed": n_parsed, "n_rows": n_rows, "n_with_customer": n_cust}
    with open(st_path, "w", encoding="utf-8") as fh: json.dump(stats, fh)
    return stats


def assemble(log, indir, ref_date):
    import pandas as pd
    R = _dt.date.fromisoformat(ref_date)
    csvs = sorted(glob.glob("e2_apps_fw_*.csv"))
    frames = [pd.read_csv(c, dtype=str) for c in csvs if os.path.getsize(c) > 0]
    if not frames:
        log("*** no per-year app files ***"); return
    apps = pd.concat(frames, ignore_index=True)
    log.rule("PORTFOLIO OLD-SHARE @ R = {}".format(ref_date))
    log("app universe: {:,} rows; with customer number: {:.1%}".format(
        len(apps), (apps["customer"] != "").mean()))

    ebd = pd.to_datetime(apps["ebd"], errors="coerce")
    fd  = pd.to_datetime(apps["filing_date"], errors="coerce")
    gd  = pd.to_datetime(apps["grant_date"], errors="coerce")
    Rts = pd.Timestamp(R)
    pending = (fd <= Rts) & (gd.isna() | (gd > Rts))          # grant-only disposition (flagged)
    age_R = (Rts - ebd).dt.days / 365.25
    old = age_R >= SURCHARGE_THRESHOLD
    a = apps.assign(pending=pending.fillna(False), old=(old & pending).fillna(False))
    a = a[(a["customer"] != "") & a["pending"]]

    g = a.groupby("customer").agg(n_pending=("pending", "size"),
                                   n_old=("old", "sum")).reset_index()
    g["old_share"] = g["n_old"] / g["n_pending"]
    g.to_csv(os.path.join(indir, "e2_portfolio_oldshare.csv"), index=False)
    log("portfolios with >=1 pending app at R: {:,}".format(len(g)))
    log("  old_share quantiles: " + ", ".join(
        "{}={:.3f}".format(q, g["old_share"].quantile(q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)))
    log("  apps/portfolio (pending): mean {:.1f} median {:.0f}".format(
        g["n_pending"].mean(), g["n_pending"].median()))

    # join portfolio old_share onto the firm's CONTINUATION apps, restricted to continuations.csv
    src = os.path.join(indir, "continuations.csv")
    cont_keys = None
    if os.path.exists(src):
        ck = pd.read_csv(src, usecols=["app_num"], dtype=str)["app_num"].astype(str)
        cont_keys = set(ck)
        log("continuations.csv app_num set: {:,}".format(len(cont_keys)))
    appmap = apps[["app_num", "customer"]].copy()
    appmap = appmap[appmap["customer"] != ""]
    if cont_keys is not None:
        appmap = appmap[appmap["app_num"].astype(str).isin(cont_keys)]
    appmap = appmap.merge(g[["customer", "old_share", "n_pending"]], on="customer", how="left")
    appmap = appmap.rename(columns={"old_share": "portfolio_old_share",
                                    "n_pending": "portfolio_n_pending"})
    appmap.to_csv(os.path.join(indir, "e2_cont_oldshare.csv"), index=False)
    log("continuation->old_share map: {:,} rows ({:.1%} matched to a portfolio old_share)".format(
        len(appmap), appmap["portfolio_old_share"].notna().mean()))

    # THE KEY DIAGNOSTIC: do small and large entities differ in baseline old_share?
    diag = []
    diag.append("PORTFOLIO OLD-SHARE DIAGNOSTIC @ R={}".format(ref_date))
    diag.append("portfolios={:,}  apps={:,}  with-customer={:.1%}".format(
        len(g), len(apps), (apps['customer'] != '').mean()))
    ent = apps[apps["customer"] != ""][["customer", "entity"]].drop_duplicates("customer")
    gm = g.merge(ent, on="customer", how="left")
    for e in ["large", "small"]:
        s = gm[gm["entity"] == e]["old_share"]
        if len(s):
            diag.append("  {:<6} portfolios={:>7,}  mean old_share={:.3f}  median={:.3f}".format(
                e, len(s), s.mean(), s.median()))
    diag.append("  => if small and large differ here, matching on old_share is necessary and the")
    diag.append("     gradient test is well-posed; if they barely differ, exposure cannot explain")
    diag.append("     much of the gradient and salience is the leading reading even before the DiD.")
    diag.append("\nstatus_code distribution (top 15; to refine pendency without re-parsing):")
    vc = apps["status"].value_counts().head(15)
    for code, n in vc.items():
        diag.append("  {:<8} {:>10,}".format(code if code else "(blank)", int(n)))
    txt = "\n".join(diag)
    with open(os.path.join(indir, "e2_oldshare_diagnostic.txt"), "w", encoding="utf-8") as fh:
        fh.write(txt + "\n")
    log("\n" + txt)
    log("\nNext: e2_09_entity_gradient.py joins e2_cont_oldshare.csv to continuations.csv and")
    log("estimates treated:post:small within old_share strata (salience vs exposure).")


def selftest(log):
    log.rule("SELF-TEST: per-app extraction + old-share logic")
    ok = True
    recA = {"applicationNumberText": "18000001",
            "applicationMetaData": {"effectiveFilingDate": "2016-01-01", "filingDate": "2016-01-01",
                "correspondenceAddressBag": [{"customerNumberText": "26384"}],
                "entityStatusData": {"businessEntityStatusCategory": "Small"},
                "applicationStatusCode": "150"},
            "parentContinuityBag": [{"claimParentageTypeCode": "CON",
                                     "parentApplicationFilingDate": "2016-01-01"}]}
    rA = process_record(recA)
    ok &= rA["customer"] == "26384" and rA["entity"] == "small" and rA["is_cont"] == 1
    # old-share arithmetic at R=2024-06-30: family age ~8.5y -> old; pending (no grant)
    R = _dt.date(2024, 6, 30)
    age = (R - _dt.date.fromisoformat(rA["ebd"])).days / 365.25
    ok &= age >= 6.0
    recB = {"applicationNumberText": "18000002",
            "applicationMetaData": {"effectiveFilingDate": "2022-01-01", "filingDate": "2022-01-01",
                "grantDate": "2023-01-01",
                "entityStatusData": {"businessEntityStatusCategory": "Undiscounted"}}}
    rB = process_record(recB)
    ok &= rB["entity"] == "large" and rB["customer"] == ""  # granted 2023 -> not pending at 2024-06
    log("  recA: customer={} entity={} is_cont={} age@R={:.1f}".format(
        rA["customer"], rA["entity"], rA["is_cont"], age))
    log("  recB: entity={} customer='{}' grant={}".format(rB["entity"], rB["customer"], rB["grant_date"]))
    log("  self-test:", "PASS" if ok else "*** FAIL ***")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bulk", default=BULK)
    ap.add_argument("--indir", default="./e2_out")
    ap.add_argument("--ref", default=DEFAULT_REF, help="baseline reference date (pre-anticipation)")
    ap.add_argument("--years", nargs="*", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=min(4, max(1, (os.cpu_count() or 2) - 1)))
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--assemble-only", action="store_true")
    args = ap.parse_args()

    log = Tee(OUT_LOG)
    log.rule("PORTFOLIO OLD-SHARE BUILD -- {}".format(_dt.datetime.now().isoformat(timespec="seconds")))
    log("ref={} bulk={} indir={} workers={}".format(args.ref, args.bulk, args.indir, args.workers))
    if not selftest(log):
        log("*** self-test failed; aborting ***"); sys.exit(1)
    if args.selftest:
        return

    if not args.assemble_only:
        zips = sorted(glob.glob(os.path.join(args.bulk, "**", "*.zip"), recursive=True))
        if not zips:
            log("*** no zips under {} ***".format(args.bulk)); sys.exit(1)
        jobs = []
        for z in zips:
            with zipfile.ZipFile(z) as zf:
                for m in sorted(zf.infolist(), key=lambda m: m.filename):
                    if not m.filename.lower().endswith(".json"): continue
                    year = os.path.splitext(os.path.basename(m.filename))[0]
                    if args.years and year not in args.years: continue
                    if os.path.exists("e2_apps_fw_{}.stats.json".format(year)) and not args.limit:
                        log("  [{}] done -> skip".format(year)); continue
                    jobs.append((z, m.filename, year))
        log("\nyear-files: {}".format([j[2] for j in jobs]))
        if args.workers <= 1 or len(jobs) <= 1:
            for (z, mname, year) in jobs:
                log.rule("YEAR {}".format(year))
                st = process_member_core(z, mname, year, args.limit, verbose=True)
                log("\n  [{}] {:,} parsed, {:,} rows, {:,} with customer".format(
                    year, st.get("n_parsed", 0), st.get("n_rows", 0), st.get("n_with_customer", 0)))
        else:
            log("\nrunning {} year-files across {} workers...".format(len(jobs), args.workers))
            with ProcessPoolExecutor(max_workers=args.workers) as ex:
                futs = {ex.submit(process_member_core, z, mname, year, args.limit, False): year
                        for (z, mname, year) in jobs}
                done = 0
                for fut in as_completed(futs):
                    year = futs[fut]; done += 1
                    st = fut.result()
                    log("  [{}/{}] {} done: {:,} parsed, {:,} rows".format(
                        done, len(jobs), year, st.get("n_parsed", 0), st.get("n_rows", 0)))

    assemble(log, args.indir, args.ref)
    log.rule("DONE")


if __name__ == "__main__":
    main()
