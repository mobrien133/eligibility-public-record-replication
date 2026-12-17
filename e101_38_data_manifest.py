#!/usr/bin/env python3
"""
e101_38_data_manifest.py  -  manifest of the input data and the software (replication deposit)

PURPOSE
  Write e101_data_manifest.txt: for each raw input of the Section 101 pipeline, the file
  name, size in bytes, modification date and SHA-256, and the versions of Python, the
  Python packages and (if Rscript is on the PATH) R and HonestDiD. A reader who obtains
  the inputs can compare checksums before rebuilding the panels.

INPUTS (read only)
  --data-dir   the folder holding the OPLA decisions chart (ieg_sme_crt_decisions*.xlsx),
               the per-year application spine (e2_apps_fw_*.csv), the Google Patents
               exports (bq-cpc-*.json, bq-results-*.json), the enriched files
               (e101_apps_enriched_*.csv) and Essay 3\\transactions-005.csv (PatEx)
  --oa-path    the office-action extract oa_allrej_2007_2025.csv

LOCKED DESIGN DECISIONS
  1. Inputs are only read; the one file written is e101_data_manifest.txt beside this
     script, plus a resume state e101_data_manifest_state.json (not deposited).
  2. Self-test first: the hashing routine is checked against a known digest.
  3. Resumable: a file already hashed, with the same size and modification time, is not
     hashed again (delete the state file to force it).
  4. Time is measured, not guessed: the rate is printed after the first 2 GB of each file.
  5. Gate: one decisions chart, one office-action extract, one transactions file, and 26
     spine files and 26 enriched files (2001 to 2026). PASS or FAIL is written. The spine
     glob takes only the year files that e101_01 reads (find_years), not
     e2_apps_fw_no_filing_date.csv, which the first run counted by mistake.
  6. R is found on the PATH or, failing that, as the newest R folder under Program Files.

USAGE (single line each, from the repository root):
  python e101_38_data_manifest.py --selftest
  python e101_38_data_manifest.py --data-dir "E:\\Storage\\Google Drive\\Dissertation" --oa-path "E:\\Storage\\Google Drive\\SNHU\\ECO 625\\Software\\oa_allrej_2007_2025.csv"
ASCII only.
"""
import argparse, datetime as dt, glob, hashlib, json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "e101_data_manifest.txt")
STATE = os.path.join(HERE, "e101_data_manifest_state.json")
CHUNK = 16 * 1024 * 1024
YEARS = 26
GROUPS = [("decisions chart (OPLA)", "ieg_sme_crt_decisions*.xlsx", 1),
          ("application spine", "e2_apps_fw_[12][0-9][0-9][0-9].csv", YEARS),
          ("Google Patents CPC export", "bq-cpc-*.json", None),
          ("Google Patents assignee export", "bq-results-*.json", None),
          ("enriched applications", "e101_apps_enriched_*.csv", YEARS),
          ("PatEx transactions", os.path.join("Essay 3", "transactions-005.csv"), 1)]


def sha256(path, progress=True):
    h, n, t0, told = hashlib.sha256(), 0, time.time(), False
    with open(path, "rb") as fh:
        while True:
            b = fh.read(CHUNK)
            if not b:
                break
            h.update(b)
            n += len(b)
            if progress and not told and n >= 2 * 1024 ** 3:
                rate = n / (time.time() - t0)
                left = (os.path.getsize(path) - n) / rate
                print("    %.0f MB/s measured; about %.1f minutes left for this file" % (rate / 1e6, left / 60), flush=True)
                told = True
    return h.hexdigest()


def selftest():
    import tempfile
    p = os.path.join(tempfile.mkdtemp(), "t.csv")
    with open(p, "wb") as fh:
        fh.write(b"a,b\n1,2\n")
    assert sha256(p, progress=False) == hashlib.sha256(b"a,b\n1,2\n").hexdigest(), "hash wrong"
    assert hashlib.sha256(b"abc").hexdigest().startswith("ba7816bf8f01cfea"), "sha256 not standard"
    print("SELF-TEST PASS")


def versions():
    out = ["python %s" % sys.version.split()[0]]
    for m in ("numpy", "pandas", "pyfixest", "openpyxl", "matplotlib"):
        try:
            mod = __import__(m)
            out.append("%s %s" % (m, getattr(mod, "__version__", "version not exposed")))
        except Exception as e:
            out.append("%s not importable (%s)" % (m, type(e).__name__))
    rs = shutil.which("Rscript") or next(iter(sorted(glob.glob(r"C:\Program Files\R\R-*\bin\Rscript.exe"), reverse=True)), "Rscript")
    try:
        r = subprocess.run([rs, "-e", "cat(R.version.string, '; HonestDiD ', as.character(packageVersion('HonestDiD')), sep='')"],
                           capture_output=True, text=True, timeout=120)
        out.append(r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "R: Rscript ran but reported nothing (%s)" % r.stderr.strip()[:80])
    except Exception as e:
        out.append("R: Rscript not found on PATH (%s); record the R and HonestDiD versions by hand" % type(e).__name__)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--data-dir")
    ap.add_argument("--oa-path")
    a = ap.parse_args()
    selftest()
    if a.selftest:
        return
    if not (a.data_dir and a.oa_path):
        raise SystemExit("give --data-dir and --oa-path")
    files, gate = [], []
    for label, pat, want in GROUPS:
        hits = sorted(glob.glob(os.path.join(a.data_dir, pat)))
        files += [(label, p) for p in hits]
        if want is not None:
            gate.append("%s: %d file(s), %d expected: %s" % (label, len(hits), want, "PASS" if len(hits) == want else "FAIL"))
        else:
            gate.append("%s: %d file(s): %s" % (label, len(hits), "PASS" if hits else "FAIL"))
    ok = os.path.isfile(a.oa_path)
    files.append(("office-action extract", a.oa_path))
    gate.append("office-action extract: %s" % ("PASS" if ok else "FAIL (not found)"))
    total = sum(os.path.getsize(p) for _, p in files if os.path.isfile(p))
    print("%d files, %.1f GB in all" % (len(files), total / 1e9), flush=True)
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    rows = []
    for label, p in files:
        if not os.path.isfile(p):
            continue
        st = os.stat(p)
        key = "%s|%d|%d" % (os.path.basename(p), st.st_size, int(st.st_mtime))
        if key not in state:
            print("hashing %s (%.2f GB)" % (os.path.basename(p), st.st_size / 1e9), flush=True)
            t0 = time.time()
            state[key] = {"sha256": sha256(p), "seconds": round(time.time() - t0)}
            json.dump(state, open(STATE, "w"), indent=1)
        rows.append((label, os.path.basename(p), st.st_size, dt.date.fromtimestamp(st.st_mtime).isoformat(), state[key]["sha256"]))
    allpass = all("FAIL" not in g for g in gate)
    L = ["e101_38_data_manifest.py  written %s" % dt.datetime.now().isoformat(timespec="seconds"), "",
         "INPUT FILES (group; name; bytes; modified; SHA-256)"]
    L += ["  %s; %s; %d; %s; %s" % r for r in rows]
    L += ["", "GATE"] + ["  " + g for g in gate] + ["  overall: %s" % ("PASS" if allpass else "FAIL"), "", "SOFTWARE"]
    L += ["  " + v for v in versions()]
    open(OUT, "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")
    print("\n".join(L))
    print("wrote e101_data_manifest.txt")
    if not allpass:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
