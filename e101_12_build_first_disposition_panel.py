#!/usr/bin/env python3
"""
e101_12_build_first_disposition_panel.py -- Section 101 paper, outside review R1
point B and R2/R3 "condition of publication": is the examiner result an artifact of
conditioning on a first NON-FINAL action?

LOCKED DESIGN DECISIONS
  1. The paper's examiner outcome (e101_05) counts only applications whose first
     action is a non-final rejection (CTNF). An application allowed on first action
     is outside the denominator. Frumkin et al. (2024, sec. 4.1) instead define the
     first office action as the earliest of a non-final rejection, final rejection,
     Ex Parte Quayle action or notice of allowance. This script builds that
     denominator.
  2. Source of dispositions: the PatEx transactions file (application_number,
     event_code, recorded_date; coverage through 2023-06-11). Codes:
       CTNF   non-final rejection          CTFR   final rejection
       CTEQ   Ex Parte Quayle action       N/=. and MN/=.  notice of allowance
     The first substantive disposition is the earliest of these by recorded date.
     On a same-day tie the order is CTNF, CTFR, CTEQ, allowance. Restrictions and
     other non-merits actions are not dispositions.
  3. Rejection grounds come from the same office-action extract e101_05 uses, by
     the same rule (first CTNF quarter, flags OR-ed within it). Where the first
     disposition is a CTNF the grounds attach; otherwise they are zero.
  4. Everything else is e101_05: nonprovisional utility applications, every CPC
     subclass an application carries, arms from e101_affected_cpc.json, time axis
     is the quarter of the action. Functions are imported from e101_05 so the two
     cannot drift.
  5. Quarters kept: 2007Q1 through 2023Q1 (the last full quarter of transactions).
  6. Output has e101_05's columns, with n_first redefined as ALL first
     dispositions, plus n_ctnf, n_allow, n_cteq, n_ctfr. So e101_06 runs on it
     unchanged, and the allowance share can be modelled with the same estimator.
  6a. Not every CTNF in the transactions file is in the office-action extract (the
     first run found 14.7 percent missing). For those the grounds are unknown, not
     zero. n_ctnf_m counts CTNF-first applications found in the extract, and
     n_first_m = n_first minus the unmatched ones. Rates of rejection grounds must use
     n_first_m; the allowance share uses n_first. The match rate is reported by arm
     and year so a differential match rate would be visible.
  7. Validation printed and saved: code counts; first-action allowance share by
     year; the share of allowance-first applications that were granted (a check on
     the meaning of the allowance codes); CTNF-first counts against e101_05's panel.
  8. Reads only. Writes two files into --out-dir and nothing else.
USAGE (PowerShell, from the repository root E:\\Github\\Dissertation)
  python e101_12_build_first_disposition_panel.py --selftest
  python e101_12_build_first_disposition_panel.py --build `
      --data-dir "E:\\Storage\\Google Drive\\Dissertation" `
      --oa-path "E:\\Storage\\Google Drive\\SNHU\\ECO 625\\Software\\oa_allrej_2007_2025.csv"
OUTPUT
  e101_panel_fd_subclass.csv, e101_panel_fd_validation.txt
ASCII only.
"""
import argparse, csv, glob, importlib.util, os, sys, tempfile, time
from collections import defaultdict
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("e101_05", os.path.join(HERE, "e101_05_build_oa_panel.py"))
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)

TX_DEFAULT = os.path.join("Essay 3", "transactions-005.csv")
CODES = {"CTNF": 0, "CTFR": 1, "CTEQ": 2, "N/=.": 3, "MN/=.": 3}   # column in the per-app record
NAMES = ["ctnf", "ctfr", "cteq", "allow"]
WATCH = ["CTNF", "MCTNF", "CTFR", "MCTFR", "CTEQ", "MCTEQ", "N/=.", "MN/=.", "NOA", "CNTA", "CTRS", "MCTRS"]
Q_MIN, Q_MAX = 2007 * 4, 2023 * 4          # 2007Q1 .. 2023Q1
OUT, VAL = "e101_panel_fd_subclass.csv", "e101_panel_fd_validation.txt"
LINES = []


def say(m=""):
    print(m, flush=True); LINES.append(m)


def read_transactions(tx_path, chunk):
    """Return DataFrame indexed by application number (int), earliest yyyymmdd per disposition kind."""
    t0 = time.time(); size = os.path.getsize(tx_path)
    say("transactions: %s (%.1f GB)" % (tx_path, size / 1e9))
    counts = defaultdict(int); keep = []; rows = 0
    rd = pd.read_csv(tx_path, usecols=["application_number", "event_code", "recorded_date"],
                     dtype=str, chunksize=chunk, na_filter=False, encoding="utf-8",
                     encoding_errors="replace", on_bad_lines="skip")
    for i, c in enumerate(rd):
        rows += len(c)
        vc = c.loc[c["event_code"].isin(WATCH), "event_code"].value_counts()
        for k, v in vc.items():
            counts[k] += int(v)
        c = c[c["event_code"].isin(CODES)]
        d = pd.to_numeric(c["recorded_date"].str.replace("-", "", regex=False).str[:8], errors="coerce")
        c = c.assign(d=d)[(d >= 20010101) & (d <= 20231231)]
        c = c.assign(kind=c["event_code"].map(CODES).astype("int8"),
                     app=pd.to_numeric(c["application_number"].str.replace(r"\D", "", regex=True), errors="coerce"))
        c = c[c["app"].notna() & (c["app"] > 0)].astype({"app": "int64"})   # integers keep memory small
        keep.append(c[["app", "kind", "d"]].groupby(["app", "kind"], as_index=False)["d"].min())
        if i == 0 or (i + 1) % 20 == 0:
            el = time.time() - t0
            say("  %d million rows, %.0f s (%.1f million rows per minute)" % (rows / 1e6, el, rows / 1e6 / max(el, 1) * 60))
    say("transaction rows read: {:,}".format(rows))
    say("event-code counts (watch list):")
    for k in WATCH:
        say("  %-6s %s" % (k, "{:,}".format(counts.get(k, 0))))
    allk = pd.concat(keep, ignore_index=True).groupby(["app", "kind"], as_index=False)["d"].min()
    wide = allk.pivot(index="app", columns="kind", values="d")
    for k in range(4):
        if k not in wide.columns:
            wide[k] = float("nan")
    wide = wide[[0, 1, 2, 3]].fillna(99999999).astype("int64")
    return wide


def first_disposition(wide):
    """app -> (quarter index, kind 0..3). Ties resolved in column order."""
    dmin = wide.min(axis=1)
    kind = wide.eq(dmin, axis=0).values.argmax(axis=1)      # first column equal to the minimum
    y = dmin // 10000; m = (dmin // 100) % 100
    q = y * 4 + (m - 1) // 3
    return dict(zip(wide.index, zip(q.astype(int), kind.astype(int))))


def read_grounds(oa_path):
    """e101_05's rule: first CTNF quarter, flags OR-ed within it. app -> [q, 101, 102, 103, 112]."""
    with open(oa_path, encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    ai, di, ri = B._find(header, B.APP_KEYS), B._find(header, B.DATE_KEYS), B._find(header, B.R101_KEYS)
    ci = B._find(header, B.DOCCODE_KEYS)
    oi = {col: header.index(col) for col in B.OTHER_REJ if col in header}
    if None in (ai, di, ri):
        sys.exit("could not detect office-action columns; run e101_05 --probe")
    first = {}
    with open(oa_path, encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh); next(rd)
        for row in rd:
            if len(row) <= max(ai, di, ri):
                continue
            if ci is not None and row[ci].strip().upper() not in B.FIRST_ACTION_CODES:
                continue
            app = B.norm_app(row[ai]); q = B._q(row[di])
            if not app or q is None:
                continue
            flags = [1 if B._truthy(row[ri]) else 0]
            for col in B.OTHER_REJ:
                j = oi.get(col)
                flags.append(1 if (j is not None and B._truthy(row[j])) else 0)
            cur = first.get(app)
            if cur is None or q < cur[0]:
                first[app] = [q] + flags
            elif q == cur[0]:
                for k, f in enumerate(flags):
                    if f:
                        cur[1 + k] = 1
    say("office-action extract: first CTNF grounds for {:,} applications".format(len(first)))
    return first


def build(data_dir, tx_path, oa_path, out_dir, chunk):
    t0 = time.time()
    if not os.path.exists(tx_path):
        sys.exit("transactions file not found: %s" % tx_path)
    if not os.path.exists(oa_path):
        sys.exit("office-action extract not found: %s" % oa_path)
    enr = sorted(glob.glob(os.path.join(data_dir, B.ENRICHED_GLOB)))
    if not enr:
        sys.exit("no %s in %s" % (B.ENRICHED_GLOB, data_dir))
    gm = B.load_group_map(data_dir)
    fd = first_disposition(read_transactions(tx_path, chunk))
    say("applications with a first substantive disposition: {:,}".format(len(fd)))
    grounds = read_grounds(oa_path)

    cells = defaultdict(lambda: [0] * 10)  # n_first n_101 n_102 n_103 n_112 n_ctnf n_allow n_cteq n_ctfr n_ctnf_m
    match = defaultdict(lambda: [0, 0])    # (arm, year) -> [CTNF-first subclass-counted, matched]
    by_year = defaultdict(lambda: [0, 0, 0, 0])                 # year -> counts by kind (applications)
    allow_first = allow_first_granted = ctnf_first = ctnf_unmatched = ctnf_qdiff = 0
    kind_col = {0: 5, 3: 6, 2: 7, 1: 8}
    for path in enr:
        with open(path, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                raw = r.get("app_num", "")
                app = B.norm_app(raw)
                if not app or not B.is_utility_nonprov(raw):
                    continue
                f = fd.get(int(app))
                if f is None:
                    continue
                q, kind = f
                if not (Q_MIN <= q <= Q_MAX):
                    continue
                subs = [s for s in (r.get("cpc_all") or "").split(";") if s]
                if not subs:
                    continue
                by_year[q // 4][kind] += 1
                flags = [0, 0, 0, 0]; matched = 0
                if kind == 0:
                    ctnf_first += 1
                    g = grounds.get(app)
                    if g is None:
                        ctnf_unmatched += 1
                    else:
                        flags = g[1:]; matched = 1
                        if g[0] != q:
                            ctnf_qdiff += 1
                elif kind == 3:
                    allow_first += 1
                    if (r.get("grant_date") or "").strip():
                        allow_first_granted += 1
                ent = (r.get("entity_size") or "unknown").strip() or "unknown"
                for sc in subs:
                    c = cells[(sc, gm.get(sc, "control"), ent, q)]
                    c[0] += 1
                    for k in range(4):
                        c[1 + k] += flags[k]
                    c[kind_col[kind]] += 1
                    c[9] += matched
                    if kind == 0:
                        mm = match[(gm.get(sc, "control"), q // 4)]; mm[0] += 1; mm[1] += matched
        say("joined %s" % os.path.basename(path))

    out_path = os.path.join(out_dir, OUT)
    with open(out_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["subclass", "group", "entity_size", "oa_period", "n_first", "n_101", "n_102",
                    "n_103", "n_112", "n_ctnf", "n_allow", "n_cteq", "n_ctfr", "n_ctnf_m", "n_first_m"])
        for key in sorted(cells):
            sc, g, ent, q = key
            c = cells[key]
            w.writerow([sc, g, ent, B.q_label(q)] + c + [c[0] - c[5] + c[9]])
    say("wrote %s: %s cells" % (OUT, "{:,}".format(len(cells))))

    say(); say("VALIDATION")
    say("first dispositions by year of action (applications, counted once):")
    say("  year     total     CTNF    allow   Quayle    final   allow share")
    for y in sorted(by_year):
        a = by_year[y]; tot = sum(a)
        say("  %d %9d %8d %8d %8d %8d   %5.1f%%" % (y, tot, a[0], a[3], a[2], a[1], 100.0 * a[3] / max(tot, 1)))
    say("allowance-first applications: {:,}; with a grant date: {:,} ({:.1f}%)".format(
        allow_first, allow_first_granted, 100.0 * allow_first_granted / max(allow_first, 1)))
    say("  (a low share here would mean N/=. and MN/=. are not notices of allowance)")
    say("CTNF-first applications: {:,}; not in the office-action extract: {:,} ({:.1f}%); "
        "extract quarter differs from transactions quarter: {:,} ({:.1f}%)".format(
            ctnf_first, ctnf_unmatched, 100.0 * ctnf_unmatched / max(ctnf_first, 1),
            ctnf_qdiff, 100.0 * ctnf_qdiff / max(ctnf_first, 1)))
    say("share of CTNF-first found in the office-action extract, by arm and year of action:")
    arms = ["software", "business_method", "life_science", "other_affected", "control"]
    say("  year " + " ".join("%15s" % a for a in arms))
    for y in sorted({k[1] for k in match}):
        say("  %d " % y + " ".join("%14.1f%%" % (100.0 * match[(a, y)][1] / max(match[(a, y)][0], 1)) for a in arms))
    old = os.path.join(data_dir, B.OUT)
    if os.path.exists(old):
        o = pd.read_csv(old); n = pd.read_csv(out_path)
        for lab in ("2017Q1", "2018Q1", "2019Q1", "2020Q1"):
            a = int(o.loc[o["oa_period"] == lab, "n_first"].sum()); b = int(n.loc[n["oa_period"] == lab, "n_ctnf"].sum())
            say("  %s first CTNF, subclass-counted: e101_05 panel %d, this panel %d (ratio %.3f)" % (lab, a, b, b / max(a, 1)))
    say("FINISHED in %.0f minutes" % ((time.time() - t0) / 60))
    with open(os.path.join(out_dir, VAL), "w", encoding="utf-8") as fh:
        fh.write("\n".join(LINES) + "\n")


def selftest():
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "Essay 3"))
    tx = os.path.join(d, TX_DEFAULT)
    with open(tx, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["application_number", "event_code", "recorded_date"])
        w.writerows([
            ["16000001", "CTNF", "2019-03-10"], ["16000001", "MN/=.", "2019-09-01"],   # A: CTNF first, 101
            ["16000002", "N/=.", "2019-02-01"], ["16000002", "MN/=.", "2019-02-03"],   # B: allowed first
            ["16000003", "CTRS", "2019-01-05"], ["16000003", "CTEQ", "2019-02-20"],    # C: Quayle first
            ["16000004", "CTNF", "2018-11-01"], ["16000004", "CTFR", "2019-03-01"],    # D: CTNF first, 2018Q4
            ["16000005", "DOCK", "2019-01-01"],                                        # E: no disposition
            ["16000006", "N/=.", "0121-08-18"],                                        # F: bad date only
            ["62000001", "N/=.", "2019-02-01"],                                        # G: provisional, dropped
            ["16000007", "CTNF", "2019-02-02"],                                        # H: CTNF first, not in extract
        ])
    oa = os.path.join(d, "oa.csv")
    with open(oa, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["patentApplicationNumber", "legacyDocumentCodeIdentifier", "hasrej101", "hasrej102",
                    "hasrej103", "hasrej112", "submissionDate"])
        w.writerows([["16000001", "CTNF", "1", "0", "1", "0", "2019-03-10"],
                     ["16000004", "CTNF", "0", "0", "1", "0", "2018-11-01"]])
    with open(os.path.join(d, "e101_apps_enriched_2019.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["app_num", "grant_date", "entity_size", "cpc_all"])
        w.writerows([["16000001", "", "large", "G06F;B01D"], ["16000002", "2019-06-01", "large", "G06F"],
                     ["16000003", "2019-07-01", "small", "B01D"], ["16000004", "", "large", "G06F"],
                     ["16000005", "", "large", "G06F"], ["16000006", "", "large", "G06F"],
                     ["62000001", "", "large", "G06F"], ["16000007", "", "small", "G06F"]])
    import json
    with open(os.path.join(d, B.AFFECTED_JSON), "w") as fh:
        json.dump({"software": ["G06F"], "business_method": [], "life_science": [], "other_affected": []}, fh)
    build(d, tx, oa, d, 3)
    p = pd.read_csv(os.path.join(d, OUT)).set_index(["subclass", "entity_size", "oa_period"])
    g = p.loc[("G06F", "large", "2019Q1")]
    assert (g.n_first, g.n_101, g.n_103, g.n_ctnf, g.n_allow) == (2, 1, 1, 1, 1), g.to_dict()
    assert (g.n_ctnf_m, g.n_first_m) == (1, 2)
    assert p.loc[("B01D", "large", "2019Q1")].n_first == 1 and p.loc[("B01D", "small", "2019Q1")].n_cteq == 1
    h = p.loc[("G06F", "large", "2018Q4")]
    assert (h.n_first, h.n_ctnf, h.n_101, h.n_ctfr) == (1, 1, 0, 0)
    k = p.loc[("G06F", "small", "2019Q1")]
    assert (k.n_first, k.n_ctnf, k.n_ctnf_m, k.n_first_m, k.n_101) == (1, 1, 0, 0, 0)
    assert int(p.n_first.sum()) == 6 and p.reset_index().group.eq("software").sum() == 3
    print("SELFTEST PASS")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--build", action="store_true"); g.add_argument("--selftest", action="store_true")
    ap.add_argument("--data-dir", default="."); ap.add_argument("--tx-path", default=None)
    ap.add_argument("--oa-path", default=None); ap.add_argument("--out-dir", default=HERE)
    ap.add_argument("--chunk", type=int, default=5_000_000)
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    tx = a.tx_path or os.path.join(a.data_dir, TX_DEFAULT)
    oa = a.oa_path or B._find_oa(a.data_dir, None) or ""
    build(a.data_dir, tx, oa, a.out_dir, a.chunk)


if __name__ == "__main__":
    main()
