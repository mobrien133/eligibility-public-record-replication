#!/usr/bin/env python3
"""
e101_22_build_cohort_month_panel.py -- check 4 of the KSR checks for the Section
101 paper (clock and exposure). Runs on the PC: it needs the enriched yearly files
and the office-action extract.

WHY. The examiner outcome is dated at the first non-final action, so the clock
that assigns an application to a period is the examiner's queue. If the software
and control arms differ in the time from filing to first action, or if the
claims filed after Alice were drafted differently, the applications reaching a
first action in 2019 differ from those reaching one in 2018 for reasons other
than the guidance. This panel lets the estimate be taken within filing cohorts
and by month around January 2019.

LOCKED DESIGN DECISIONS
  1. Outcome rule is e101_05's: an application's first CTNF quarter, with the
     s.101, 102, 103 and 112 flags OR-ed over the CTNF actions in that quarter.
     The month added is the earliest CTNF month within that quarter. Nothing
     about the outcome changes; only two keys are added.
  2. Keys: subclass, group, entity_size, oa_month (YYYY-MM), filing_year.
     filing_year comes from filing_date in the enriched files. Every subclass an
     application carries, as in e101_05.
  3. First actions from 2012-01 to 2021-12 only (the extract is complete from
     2012; the 2019 window and its full lead window end in 2020Q1).
  4. GATE before writing: summed to subclass x entity x quarter, the panel must
     equal e101_panel_oa_subclass.csv (the panel of record, in this folder) in
     n_first and n_101 for every cell from 2012Q1 to 2021Q4. Any difference
     stops the script and nothing is written.
  5. Reads only from --data-dir and --oa-path. Writes only
     e101_panel_oa_cohort_month.csv.gz into --out-dir (default: this folder).
     Refuses to overwrite it without --force. The rate of the extract read is
     printed every 5 million rows with an estimate of the time left.
USAGE (PowerShell, repository root)
  python e101_22_build_cohort_month_panel.py --selftest
  python e101_22_build_cohort_month_panel.py --data-dir "E:\\Storage\\Google Drive\\Dissertation" --oa-path "E:\\Storage\\Google Drive\\SNHU\\ECO 625\\Software\\oa_allrej_2007_2025.csv"
ASCII only.
"""
import argparse, csv, glob, gzip, importlib.util, os, re, sys, tempfile, time
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("e101_05", os.path.join(HERE, "e101_05_build_oa_panel.py"))
B = importlib.util.module_from_spec(_s); _s.loader.exec_module(B)
csv.field_size_limit(10 ** 7)

OUT = "e101_panel_oa_cohort_month.csv.gz"
RECORD = "e101_panel_oa_subclass.csv"
M_LO, M_HI = 2012 * 12, 2021 * 12 + 11          # month index y*12 + (m-1)


def log(m):
    print(time.strftime("[%H:%M:%S] ") + m, flush=True)


def _ym(datestr):
    d = re.sub(r"\D", "", str(datestr or ""))
    if len(d) < 6:
        return None
    y, m = int(d[:4]), int(d[4:6])
    if not (1990 <= y <= 2035 and 1 <= m <= 12):
        return None
    return y * 12 + m - 1


def read_first(oa_path):
    """app -> [quarter, month, f101, f102, f103, f112] under e101_05's rule."""
    size = os.path.getsize(oa_path)
    with open(oa_path, encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    ai, di, ri = B._find(header, B.APP_KEYS), B._find(header, B.DATE_KEYS), B._find(header, B.R101_KEYS)
    ci = B._find(header, B.DOCCODE_KEYS)
    oi = {col: header.index(col) for col in B.OTHER_REJ if col in header}
    if None in (ai, di, ri):
        sys.exit("could not detect office-action columns; run e101_05 --probe")
    first = {}; n = 0; t0 = time.time()
    with open(oa_path, encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh); next(rd)
        for row in rd:
            n += 1
            if n % 5_000_000 == 0:
                done = fh.buffer.tell() / size if hasattr(fh, "buffer") else 0
                el = time.time() - t0
                log("  extract rows {:,}: {:,.0f} rows/s, about {:.0f} min left".format(
                    n, n / el, el * (1 - done) / max(done, 1e-9) / 60 if done else float("nan")))
            if len(row) <= max(ai, di, ri):
                continue
            if ci is not None and row[ci].strip().upper() not in B.FIRST_ACTION_CODES:
                continue
            app = B.norm_app(row[ai]); q = B._q(row[di]); mo = _ym(row[di])
            if not app or q is None or mo is None:
                continue
            flags = [1 if B._truthy(row[ri]) else 0]
            for col in B.OTHER_REJ:
                j = oi.get(col)
                flags.append(1 if (j is not None and B._truthy(row[j])) else 0)
            cur = first.get(app)
            if cur is None or q < cur[0]:
                first[app] = [q, mo] + flags
            elif q == cur[0]:
                cur[1] = min(cur[1], mo)
                for k, f in enumerate(flags):
                    if f:
                        cur[2 + k] = 1
    log("extract read: {:,} rows in {:.1f} min; first CTNF for {:,} applications".format(
        n, (time.time() - t0) / 60, len(first)))
    return first


def build_cells(data_dir, first):
    gm = B.load_group_map(data_dir)
    cells = defaultdict(lambda: [0, 0, 0, 0, 0]); n_app = n_nofd = 0
    files = sorted(glob.glob(os.path.join(data_dir, B.ENRICHED_GLOB)))
    if not files:
        sys.exit("no %s in %s" % (B.ENRICHED_GLOB, data_dir))
    t0 = time.time()
    for i, path in enumerate(files, 1):
        with open(path, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                raw = r.get("app_num", ""); app = B.norm_app(raw)
                if not app or not B.is_utility_nonprov(raw):
                    continue
                fa = first.get(app)
                if fa is None or not (M_LO <= fa[1] <= M_HI):
                    continue
                subs = [s for s in (r.get("cpc_all") or "").split(";") if s]
                if not subs:
                    continue
                fd = re.sub(r"\D", "", r.get("filing_date") or "")
                fy = int(fd[:4]) if len(fd) >= 4 else 0
                if fy == 0:
                    n_nofd += 1
                ent = (r.get("entity_size") or "unknown").strip() or "unknown"
                n_app += 1
                for sc in subs:
                    c = cells[(sc, gm.get(sc, "control"), ent, fa[1], fy)]
                    c[0] += 1
                    for k, f in enumerate(fa[2:]):
                        c[1 + k] += f
        el = time.time() - t0
        log("  joined {} ({}/{}), {:.1f} min so far, about {:.1f} min left".format(
            os.path.basename(path), i, len(files), el / 60, el / i * (len(files) - i) / 60))
    log("applications with a first CTNF in 2012-2021: {:,}; with no filing date: {:,}".format(n_app, n_nofd))
    return cells


def gate(cells, record_path):
    rec = {}
    with open(record_path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            y, qq = r["oa_period"].split("Q"); qi = int(y) * 4 + int(qq) - 1
            if 2012 * 4 <= qi <= 2021 * 4 + 3:
                k = (r["subclass"], r["entity_size"], qi)
                a = rec.setdefault(k, [0, 0]); a[0] += int(r["n_first"]); a[1] += int(r["n_101"])
    mine = {}
    for (sc, g, ent, mo, fy), c in cells.items():
        k = (sc, ent, (mo // 12) * 4 + (mo % 12) // 3)
        a = mine.setdefault(k, [0, 0]); a[0] += c[0]; a[1] += c[1]
    keys = set(rec) | set(mine)
    bad = [k for k in keys if rec.get(k, [0, 0]) != mine.get(k, [0, 0])]
    log("GATE: {:,} subclass-entity-quarter cells compared, {:,} differ".format(len(keys), len(bad)))
    for k in sorted(bad)[:10]:
        log("   {}: record {} built {}".format(k, rec.get(k), mine.get(k)))
    return not bad


def write(cells, out_path):
    with gzip.open(out_path, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["subclass", "group", "entity_size", "oa_month", "filing_year",
                    "n_first", "n_101", "n_102", "n_103", "n_112"])
        for k in sorted(cells):
            sc, g, ent, mo, fy = k
            w.writerow([sc, g, ent, "%d-%02d" % (mo // 12, mo % 12 + 1), fy] + cells[k])
    log("wrote {} ({:,} cells, {:.1f} MB)".format(out_path, len(cells), os.path.getsize(out_path) / 1e6))


def run(data_dir, oa_path, out_dir, force):
    out_path = os.path.join(out_dir, OUT)
    if os.path.exists(out_path) and not force:
        sys.exit("%s exists; pass --force to rebuild" % out_path)
    record = os.path.join(HERE, RECORD)
    if not os.path.exists(record):
        sys.exit("panel of record %s not found; run git pull" % record)
    if not os.path.exists(oa_path):
        sys.exit("office-action extract not found: %s" % oa_path)
    t0 = time.time()
    cells = build_cells(data_dir, read_first(oa_path))
    if not gate(cells, record):
        sys.exit("GATE FAIL: the panel does not sum to the panel of record; nothing written. Paste this output.")
    log("GATE PASS")
    write(cells, out_path)
    log("total {:.1f} min".format((time.time() - t0) / 60))


def selftest():
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "oa.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["patentApplicationNumber", "legacyDocumentCodeIdentifier",
                    "hasrej101", "hasrej102", "hasrej103", "hasrej112", "submissionDate"])
        w.writerow(["16000001", "CTNF", "0", "0", "0", "0", "2019-02-20"])   # A: Feb and Jan in 2019Q1:
        w.writerow(["16000001", "CTNF", "1", "0", "0", "0", "2019-01-15"])   #    month Jan, 101 OR-ed
        w.writerow(["16000002", "CTNF", "1", "0", "0", "0", "2018-12-03"])   # B: 2018Q4 first,
        w.writerow(["16000002", "CTNF", "0", "0", "0", "0", "2019-01-10"])   #    later quarter ignored
        w.writerow(["16000003", "CTFR", "1", "0", "0", "0", "2018-11-01"])   # C: CTFR ignored
        w.writerow(["16000003", "CTNF", "0", "0", "1", "0", "2019-03-30"])
        w.writerow(["16000004", "CTNF", "1", "0", "0", "0", "2011-06-01"])   # D: before 2012, out
    with open(os.path.join(d, "e101_apps_enriched_2017.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["app_num", "filing_date", "entity_size", "cpc_all"])
        for app, fd, cpc in [("16000001", "2017-05-01", "G06F;H04L"), ("16000002", "2016-02-01", "G06F"),
                             ("16000003", "2017-09-09", "F16H"), ("16000004", "2009-01-01", "G06F")]:
            w.writerow([app, fd, "large", cpc])
    import json
    with open(os.path.join(d, B.AFFECTED_JSON), "w") as fh:
        json.dump({"software": ["G06F", "H04L"]}, fh)
    first = read_first(os.path.join(d, "oa.csv"))
    cells = build_cells(d, first)
    ok = True
    def ck(c, m):
        nonlocal ok; ok &= bool(c); print(("  PASS " if c else "  FAIL ") + m)
    ck(cells.get(("G06F", "software", "large", 2019 * 12 + 0, 2017)) == [1, 1, 0, 0, 0], "A: Jan 2019, 101 OR-ed, filed 2017")
    ck(cells.get(("H04L", "software", "large", 2019 * 12 + 0, 2017)) == [1, 1, 0, 0, 0], "A: second subclass")
    ck(cells.get(("G06F", "software", "large", 2018 * 12 + 11, 2016)) == [1, 1, 0, 0, 0], "B: Dec 2018 only")
    ck(cells.get(("F16H", "control", "large", 2019 * 12 + 2, 2017)) == [1, 0, 0, 1, 0], "C: CTFR ignored, Mar 2019")
    ck(not any(k[3] < M_LO for k in cells), "D: pre-2012 action left out")
    rec = os.path.join(d, "rec.csv")
    with open(rec, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["subclass", "group", "entity_size", "oa_period", "n_first", "n_101"])
        w.writerow(["G06F", "software", "large", "2019Q1", 1, 1]); w.writerow(["H04L", "software", "large", "2019Q1", 1, 1])
        w.writerow(["G06F", "software", "large", "2018Q4", 1, 1]); w.writerow(["F16H", "control", "large", "2019Q1", 1, 0])
    ck(gate(cells, rec), "gate passes on a matching record")
    with open(rec, "a", newline="") as fh:
        csv.writer(fh).writerow(["G06F", "software", "large", "2020Q1", 1, 0])
    ck(not gate(cells, rec), "gate fails on a planted mismatch")
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--data-dir", default=r"E:\Storage\Google Drive\Dissertation")
    ap.add_argument("--oa-path", default=r"E:\Storage\Google Drive\SNHU\ECO 625\Software\oa_allrej_2007_2025.csv")
    ap.add_argument("--out-dir", default=HERE)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    run(a.data_dir, a.oa_path, a.out_dir, a.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
