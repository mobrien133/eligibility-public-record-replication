#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pass3_estimates_e101.py -- Pass 3, the estimates test, on the three section 101 estimators.

WHAT THIS DECIDES. pass3_audit.py (2026-10-26) placed the event studies in
e101_03_estimate.py line 167, e101_04_incumbent.py line 239 and
e101_06_estimate_oa.py line 153 in its third class. All three fit

    <outcome> ~ i(rel, treated, ref=-1) | subclass^entity_size + q^entity_size

with no bare `treated` term. Whether the absorbed keys span `treated` is a fact
about the data: `treated` is (group == arm), and if group is constant within
subclass then subclass^entity_size spans it exactly as the grouping key spans
the KSR tier. This script settles it on the data, by the test REVISION_PROTOCOL.md
Pass 3 prescribes, for every (event x arm [x cohort] [x ground]) cell the three
estimators actually fit.

THREE CHECKS PER CELL.
  control    the legacy ref=-1 fit must reproduce the recorded coefficients in
             e101_eventstudy_coefs.csv, e101_incumbent_eventstudy.csv or
             e101_oa_eventstudy.csv to 1e-6, so every number below is measured on
             the sample the estimator saw. Named in advance, reported first.
  spanning   the number of subclasses carrying more than one group, which is the
             only way spanning can fail here and is exact; and the residual sd of
             `treated` after absorbing the formula's own fixed effects, which is
             supporting evidence and reads at the demeaner's tolerance (1e-11 to
             1e-8 on the real panels, 0.17 or more when not spanned), never at
             zero. The first run of this instrument used a 1e-10 cutoff on the sd
             and reported 157 spanned cells as not spanned; B.4's lesson about
             tolerances tighter than the solver, applied to itself.
  identity   beta_k(ref=r') - beta_k(ref=r) + beta_r'(ref=r) = 0 for every k, from
             ref -1 to -2 and to the pre-period tau with the largest |beta|. The
             statistic is the max absolute residual, not "the shift is constant":
             a zero shift is constant, and a zero shift is exactly what the
             defective form produces (B.4).

A FOURTH CHECK, e101_06 ONLY. _fit passes offset= to fepois and on TypeError falls
back to adding log_first as a regressor. pyfixest 0.50.1 has no offset argument
(checked in the wheel), so on that version every e101_06 estimate carries a free
coefficient on log_first rather than an exposure offset constrained to 1. The record
reports which path ran and the fitted log_first coefficient per cell. That is a
Pass 2 provenance finding about the section 101 OA estimates and is reported here
because this is the instrument that sees it; it does not bear on the Pass 3 verdict.

If the identity fails anywhere, that cell is re-fit with the protocol's fix
(`treated +` main effect) so the record carries the corrected numbers.

THE SAMPLE IS EACH SCRIPT'S OWN. The three estimators are imported from disk and
their own load_panel / make_long / pass1 / pass2 functions are called with their
own defaults (pre 8, post 4, until 2024-12, threshold 4), and the cell guards
(a treated subclass exists, treat_post is nonzero) are the estimators' own.
e101_04 builds its cells from the enriched year files in two passes; that
rebuild is run once here and cached as e101_incumbent_cells.csv beside the
record, with the control check guarding against a stale cache.

SELF-TEST (--selftest) runs each estimator's own self-test fixture into a
temporary directory, then runs this instrument on it and asserts the control
reproduces, every cell is spanned, and the identity holds; then plants the
defect (treated varying within subclass over time, with a level gap) on the
e101_03 fixture and asserts NOT spanned and identity FAILS while the constancy
statistic passes; and checks the control parser on all three record formats.

OUTPUT (beside --data-dir unless --out is given; nothing else on disk is touched):
  pass3_e101_record.txt        the streaming log, overwritten each run
  pass3_e101_cells.csv         one row per cell: control diff, spanning sd,
                               identity residuals, verdict

USAGE (PowerShell, single line, from the Dissertation root where the three
estimators and their panels live):
  python pass3_estimates_e101.py --selftest
  python pass3_estimates_e101.py
  python pass3_estimates_e101.py --which 03,06
  python pass3_estimates_e101.py --data-dir "E:\\Storage\\Google Drive\\Dissertation"
"""
from __future__ import annotations
import argparse, datetime, glob, importlib.util, os, re, sys, warnings
import numpy as np, pandas as pd

TOL_IDENTITY = 1e-6
TOL_CONTROL = 1e-6
SPAN_TOL = 1e-6            # residual sd of treated after demeaning; the alternating-projections
                           # demeaner converges to a tolerance, not to zero, so a spanned treated
                           # reads 1e-11 to 1e-8 on a 20,000-row panel and 0.17 to 0.5 when not spanned.
                           # The exact criterion is the multi-group count, which is structural.
MIN_INFORMATIVE = 1e-3
FE = "subclass^entity_size + q^entity_size"

SCRIPTS = {"03": "e101_03_estimate.py", "04": "e101_04_incumbent.py", "06": "e101_06_estimate_oa.py"}
RECORDS = {"03": "e101_eventstudy_coefs.csv", "04": "e101_incumbent_eventstudy.csv", "06": "e101_oa_eventstudy.csv"}

# ---------------------------------------------------------------- helpers

def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def parse_terms(index):
    out = {}
    for term in index:
        if "treated" not in term:
            continue
        m = re.search(r"rel::(-?\d+)(?::|$)", term) or re.search(r"\[T\.(-?\d+)(?:\.0)?\]", term)
        if m:
            out[int(m.group(1))] = term
    return out

def fit_es(outcome, data, ref, offcol=None, mainfx=False, fitter=None):
    """fitter, when given, is the estimator's own fit function (e101_06._fit), so the
    offset reaches pyfixest by whatever path that script uses on the installed
    version: _fit tries offset= and falls back to adding log_first as a regressor
    on TypeError. The path taken is reported in the record (see offset_path),
    because a free coefficient on log_first is not an exposure offset."""
    import pyfixest as pf
    fml = f"{outcome} ~ " + ("treated + " if mainfx else "") + f"i(rel, treated, ref={ref}) | {FE}"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if fitter is not None:
            m = fitter(fml, data, offcol, {"CRV1": "subclass"})
            if m is None:
                raise RuntimeError("estimator's own _fit returned None")
        else:
            m = pf.fepois(fml, data=data, vcov={"CRV1": "subclass"})
    co, se = m.coef(), m.se()
    t = parse_terms(co.index)
    out = {k: float(co[v]) for k, v in t.items()}, {k: float(se[v]) for k, v in t.items()}
    fit_es.last_offset_path = None if offcol is None else ("regressor fallback" if offcol in list(co.index) else "offset")
    fit_es.last_offset_coef = float(co[offcol]) if (offcol is not None and offcol in list(co.index)) else None
    return out

def identity(c_old, c_new, new_ref):
    ks = sorted(set(c_old) & set(c_new))
    b = c_old[new_ref]
    shift = np.array([c_new[k] - c_old[k] for k in ks])
    return float(np.abs(shift + b).max()), float(np.ptp(shift)), b, len(ks)

def spanning(data):
    import pyfixest as pf
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = pf.feols(f"treated ~ 1 | {FE}", data=data)
    r = np.asarray(m.resid())
    multi = int((data.groupby("subclass")["treated"].nunique() > 1).sum())
    return float(r.std()), multi, int(data["subclass"].nunique())

def control_diff(record, keyvals, coef):
    """Max |recorded - refit| over shared rel, or None when the cell is not on record."""
    if record is None:
        return None
    sub = record
    for col, val in keyvals.items():
        sub = sub[sub[col].astype(str) == str(val)]
    if sub.empty:
        return None
    rec = dict(zip(sub["rel"].astype(int), sub["coef"].astype(float)))
    ks = set(rec) & set(coef)
    if not ks:
        return None
    return max(abs(rec[k] - coef[k]) for k in ks)

# ---------------------------------------------------------------- cell enumeration, one per estimator

def cells_03(mod, data_dir, args):
    panel = mod.load_panel(data_dir, args.until)
    for date, kind, label, pred in mod.ANALYSIS_EVENTS:
        ev_q = mod.ev_qindex(date)
        for arm in mod.ARMS:
            long = mod.make_long(panel, arm, ev_q, args.pre, args.post)
            n_tr = long.loc[long.treated == 1, "subclass"].nunique()
            if n_tr == 0 or long["treat_post"].sum() == 0:
                continue
            yield {"event": label, "arm": mod.ARM_SHORT[arm]}, "n", None, long

def cells_06(mod, data_dir, args):
    panel = mod.load_panel(data_dir, args.until)
    for date, kind, label, pred in mod.ANALYSIS_EVENTS:
        ev_q = mod.ev_qindex(date)
        for arm in mod.ARMS:
            long = mod.make_long(panel, arm, ev_q, args.pre, args.post)
            n_tr = long.loc[long.treated == 1, "subclass"].nunique()
            if n_tr == 0 or long["treat_post"].sum() == 0:
                continue
            for ground in ("n_101", "n_103"):
                yield {"event": label, "arm": mod.ARM_SHORT[arm], "ground": ground[2:]}, ground, "log_first", long

def cells_04(mod, data_dir, args, outdir, log):
    cache = os.path.join(outdir, "e101_incumbent_cells.csv")
    if os.path.exists(cache) and not args.rebuild_cells:
        st = os.stat(cache)
        log(f"  e101_04 cells: loaded from cache {cache} ({st.st_size:,} bytes, "
            f"{datetime.datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M}); pass --rebuild-cells to rebuild")
        df = pd.read_csv(cache, dtype={"subclass": str, "group": str, "entity_size": str, "cohort": str, "event": str})
    else:
        files = sorted(glob.glob(os.path.join(data_dir, mod.ENRICHED_GLOB)))
        if not files:
            log(f"  e101_04: no enriched files ({mod.ENRICHED_GLOB}) in {data_dir}; skipped"); return
        gm = mod.load_group_map(data_dir)
        until_q = mod.ev_qindex(args.until) if args.until else None
        log(f"  e101_04 cells: rebuilding from {len(files)} enriched files (pass 1 and pass 2 of the estimator)...")
        hist = mod.pass1_assignee_history(files)
        cells = mod.pass2_cells(files, hist, gm, args.threshold, until_q)
        df = mod.cells_to_df(cells)
        df.to_csv(cache, index=False)
        log(f"  e101_04 cells: {len(df):,} rows, cached to {cache}")
    PRE, POST = mod.PRE, mod.POST
    for date, kind, lbl, pred in mod.ANALYSIS_EVENTS:
        ev_q = mod.ev_qindex(date)
        for cohort in ("incumbent", "entrant"):
            sub_ev = df[(df.event == lbl) & (df.cohort == cohort)]
            if sub_ev.empty:
                continue
            for arm in mod.ARMS:
                keep = sub_ev[sub_ev.group.isin([arm, "control"])].copy()
                keep = keep[(keep.q >= ev_q - PRE) & (keep.q <= ev_q + POST)]
                if keep.empty:
                    continue
                keep["treated"] = (keep.group == arm).astype(int)
                keep["rel"] = keep.q - ev_q
                keep["post"] = (keep.rel >= 0).astype(int)
                keep["treat_post"] = keep.treated * keep.post
                if keep.loc[keep.treated == 1, "subclass"].nunique() == 0 or keep.treat_post.sum() == 0:
                    continue
                yield {"event": lbl, "cohort": cohort, "arm": mod.ARM_SHORT[arm]}, "n", None, keep

# ---------------------------------------------------------------- the test on one cell

def test_cell(key, outcome, offcol, data, record, log, fitter=None):
    row = dict(key)
    row["rows"] = len(data)
    sd, multi, nsub = spanning(data)
    row["span_sd"] = sd; row["multi_group_subclasses"] = multi; row["subclasses"] = nsub
    row["spanned"] = (multi == 0) and (sd < SPAN_TOL)
    try:
        c0, s0 = fit_es(outcome, data, -1, offcol, fitter=fitter)
        row["offset_path"] = fit_es.last_offset_path
        row["log_first_coef"] = fit_es.last_offset_coef
    except Exception as e:
        row["verdict"] = f"fit failed: {type(e).__name__}"; row["control_maxdiff"] = None
        log(f"  {key}: legacy fit FAILED {type(e).__name__}"); return row
    row["control_maxdiff"] = control_diff(record, key, c0)
    pre = [k for k in c0 if k < -1]
    row["pre_periods"] = len(pre)
    others = [k for k in c0 if k != -1]
    if not others:
        row["verdict"] = "no other period to re-reference to"; log(f"  {key}: {row['verdict']}"); return row
    first = -2 if -2 in c0 else min(others, key=lambda k: abs(k + 1))
    big = max(pre, key=lambda k: abs(c0[k])) if pre else max(others, key=lambda k: abs(c0[k]))
    refs = [first] if big == first else [first, big]
    worst = 0.0; spreads = []
    for r in refs:
        try:
            c1, _ = fit_es(outcome, data, r, offcol, fitter=fitter)
        except Exception as e:
            row[f"refit_error_ref{r}"] = f"{type(e).__name__}: {str(e)[:80]}"; continue
        mx, spread, b, nk = identity(c0, c1, r)
        tag = 'a' if r == first else 'b'
        row[f"ref_{tag}"] = r
        row[f"resid_ref{tag}"] = mx
        row[f"required_shift_{tag}"] = -b
        worst = max(worst, mx); spreads.append(spread)
    row["identity_max_resid"] = worst
    row["shift_spread_max"] = max(spreads) if spreads else None
    holds = worst < TOL_IDENTITY
    spanned = (multi == 0) and (sd < SPAN_TOL)
    row["verdict"] = "clear" if (holds and spanned) else ("DEFECT" if not holds else f"identity holds, not spanned ({multi} multi-group subclasses)")
    if not holds:
        try:
            cm, _ = fit_es(outcome, data, -1, offcol, mainfx=True, fitter=fitter)
            cm2, _ = fit_es(outcome, data, -2, offcol, mainfx=True, fitter=fitter)
            row["mainfx_resid"] = identity(cm, cm2, -2)[0]
        except Exception as e:
            row["mainfx_resid"] = None
    ctl = row["control_maxdiff"]
    ctl_s = "not on record" if ctl is None else (f"control {ctl:.1e}" + ("" if ctl < TOL_CONTROL else " CONTROL FAILS"))
    if not spreads:
        row["verdict"] = "re-reference fits failed"
        log(f"  {' / '.join(str(v) for v in key.values()):48s} {ctl_s:26s} span sd {sd:.1e}  RE-REFERENCE FITS FAILED: "
            f"{[v for k, v in row.items() if k.startswith('refit_error')]}")
        return row
    log(f"  {' / '.join(str(v) for v in key.values()):48s} {ctl_s:26s} span sd {sd:.1e} ({multi} multi-group of {nsub}) "
        f"identity {worst:.1e} spread {row['shift_spread_max']:.1e}  {row['verdict']}")
    return row

# ---------------------------------------------------------------- the run

def run(args):
    data_dir = os.path.abspath(args.data_dir)
    sdir = os.path.abspath(args.scripts_dir or data_dir)
    outdir = os.path.abspath(args.out or data_dir)
    os.makedirs(outdir, exist_ok=True)
    rec = open(os.path.join(outdir, "pass3_e101_record.txt"), "w", encoding="utf-8")
    def log(m=""):
        print(m, flush=True); rec.write(m + "\n")
    import pyfixest as pf
    log(f"pass3_estimates_e101.py  run {datetime.datetime.now():%Y-%m-%d %H:%M}")
    log(f"data dir : {data_dir}")
    log(f"pyfixest : {pf.__version__}   pre {args.pre} post {args.post} until {args.until} threshold {args.threshold}")
    rows = []
    for which in args.which.split(","):
        which = which.strip()
        path = os.path.join(sdir, SCRIPTS[which])
        if not os.path.exists(path):
            log(f"\n== {SCRIPTS[which]}: not found at {path}; skipped"); continue
        mod = load_module(path, f"e101_{which}")
        rpath = os.path.join(data_dir, RECORDS[which])
        record = pd.read_csv(rpath) if os.path.exists(rpath) else None
        log(f"\n== {SCRIPTS[which]} ({os.path.getsize(path):,} bytes); record "
            f"{RECORDS[which]} {'found, ' + str(len(record)) + ' rows' if record is not None else 'NOT FOUND (no control)'}")
        if which == "03": gen = cells_03(mod, data_dir, args)
        elif which == "06": gen = cells_06(mod, data_dir, args)
        else: gen = cells_04(mod, data_dir, args, outdir, log)
        n = 0
        for key, outcome, offcol, data in gen:
            row = test_cell(key, outcome, offcol, data, record, log, fitter=(mod._fit if which == "06" else None))
            row["script"] = SCRIPTS[which]; rows.append(row); n += 1
        log(f"   {n} cells")
    df = pd.DataFrame(rows)
    path = os.path.join(outdir, "pass3_e101_cells.csv")
    df.to_csv(path, index=False, float_format="%.6g")
    log(f"\ncells -> {path}")
    log("\nVERDICT")
    for s, g in df.groupby("script", sort=False):
        v = g["verdict"].value_counts().to_dict()
        ctl = g["control_maxdiff"].dropna()
        ctl_s = f"control: {len(ctl)} of {len(g)} cells on record, max diff {ctl.max():.1e}" if len(ctl) else "control: no cells on record"
        log(f"  {s:24s} {v}   {ctl_s}   max identity resid {g['identity_max_resid'].max():.1e}   max span sd {g['span_sd'].max():.1e}")
        if "offset_path" in g and g["offset_path"].notna().any():
            paths = g["offset_path"].dropna().unique().tolist()
            log(f"  {'':24s} offset path on this pyfixest: {paths}")
            if "regressor fallback" in paths:
                cf = g["log_first_coef"].dropna()
                log(f"  {'':24s} NOTE: fepois on pyfixest {pf.__version__} rejected offset= as _fit calls it (0.50.1 has no offset")
                log(f"  {'':24s} argument at all; later versions take a column name, not an array), so _fit fell back to log_first")
                log(f"  {'':24s} as a free regressor. An exposure offset constrains that coefficient to 1; fitted it ranges "
                    f"{cf.min():.3f} to {cf.max():.3f} (median {cf.median():.3f}) across these cells. Pass 2 finding, not Pass 3.")
    if "required_shift_a" in df:
        uninf = df[(df["required_shift_a"].abs() < MIN_INFORMATIVE) & (df.get("required_shift_b", pd.Series(0, index=df.index)).abs().fillna(0) < MIN_INFORMATIVE)]
        log(f"  cells whose required shift is below {MIN_INFORMATIVE} at both references (identity could not have failed there): {len(uninf)} of {len(df)}")
    bad = df[df["verdict"] != "clear"]
    if bad.empty:
        log("\n  All cells clear: treated is spanned by subclass^entity_size in every cell and the")
        log("  re-referencing identity is exact. The three formulas are normalizations as written.")
        log("  Record in Part C as Pass 3 estimates half, closed.")
    else:
        log(f"\n  {len(bad)} cells are not clear; see the table. A DEFECT verdict voids that cell's")
        log("  event-study path and HonestDiD export; mainfx_resid gives the corrected form's identity.")
    rec.close()

# ---------------------------------------------------------------- self-test

def selftest(scripts_dir):
    import tempfile, io, contextlib
    n = 0
    def ok(c, m):
        nonlocal n; n += 1
        if not c: raise AssertionError(m)
        print("  ok ", m)

    class A: pass
    a = A(); a.pre, a.post, a.until, a.threshold, a.rebuild_cells = 8, 4, None, 4, False
    quiet = lambda: contextlib.redirect_stdout(io.StringIO())

    # 1. the control parser on all three record formats
    rec = pd.DataFrame({"event": ["E", "E"], "arm": ["software", "software"], "cohort": ["incumbent"] * 2,
                        "ground": [101, 101], "rel": [-3, 2], "coef": [0.1, 0.2]})
    ok(abs(control_diff(rec, {"event": "E", "arm": "software", "ground": "101"}, {-3: 0.1, 2: 0.25}) - 0.05) < 1e-12, "control parser: ground as int on record matches str key")
    ok(control_diff(rec, {"event": "X", "arm": "software"}, {-3: 0.1}) is None, "control parser: unrecorded cell is None, not zero")
    ok(parse_terms(["rel::-3:treated", "C(rel, contr.treatment(base=-1))[T.2]:treated", "treated", "rel::1"]) ==
       {-3: "rel::-3:treated", 2: "C(rel, contr.treatment(base=-1))[T.2]:treated"}, "term parser: both conventions, bare terms and non-treated interactions ignored")

    # 2. each estimator's own fixture: control reproduces, spanned, identity holds
    for which, cellgen in (("03", cells_03), ("06", cells_06), ("04", None)):
        mod = load_module(os.path.join(scripts_dir, SCRIPTS[which]), f"st_{which}")
        td = tempfile.mkdtemp()
        with quiet():
            rc = mod.selftest(td)
        ok(rc == 0, f"{SCRIPTS[which]}: its own self-test passes in {td}")
        record = pd.read_csv(os.path.join(td, RECORDS[which]))
        saved = mod.ANALYSIS_EVENTS
        if which == "03":
            mod.ANALYSIS_EVENTS = [("2019-01-07", "guidance", "2019 PEG", "cost_event"), ("2017-05-12", "court", "Placebo", "null")]
        else:
            mod.ANALYSIS_EVENTS = [("2019-01-07", "guidance", "2019 PEG", "cost_event")]
        logs = []
        if which == "04":
            a.rebuild_cells = True
            gen = cells_04(mod, td, a, td, logs.append)
        else:
            gen = cellgen(mod, td, a)
        rows = [test_cell(k, o, off, d, record, logs.append, fitter=(mod._fit if which == "06" else None)) for k, o, off, d in gen]
        mod.ANALYSIS_EVENTS = saved
        ok(len(rows) >= 1, f"{SCRIPTS[which]}: {len(rows)} cells enumerated")
        ctl = [r["control_maxdiff"] for r in rows]
        ok(all(c is not None and c < TOL_CONTROL for c in ctl), f"{SCRIPTS[which]}: control reproduces every recorded cell (max {max(ctl):.1e})")
        ok(all(r["spanned"] and r["multi_group_subclasses"] == 0 for r in rows), f"{SCRIPTS[which]}: treated spanned in every cell (0 multi-group subclasses, max sd {max(r['span_sd'] for r in rows):.1e})")
        ok(all(r["identity_max_resid"] < TOL_IDENTITY for r in rows), f"{SCRIPTS[which]}: identity holds in every cell (max {max(r['identity_max_resid'] for r in rows):.1e})")
        inf = [r for r in rows if max(abs(r.get("required_shift_a", 0)), abs(r.get("required_shift_b", 0))) > MIN_INFORMATIVE]
        ok(len(inf) >= 1, f"{SCRIPTS[which]}: {len(inf)} of {len(rows)} cells have a nonzero required shift, so the identity could have failed there "
           f"(a flat placebo fixture cell cannot be informative)")
        ok(all(r["verdict"] == "clear" for r in rows), f"{SCRIPTS[which]}: every cell clear")
        if which == "04":
            ok(os.path.exists(os.path.join(td, "e101_incumbent_cells.csv")), "e101_04: cell cache written")

    # 3. the defect, planted on the e101_03 fixture: treated varies within subclass over time
    mod = load_module(os.path.join(scripts_dir, SCRIPTS["03"]), "st_03b")
    td = tempfile.mkdtemp()
    with quiet():
        mod.selftest(td)
    panel = mod.load_panel(td, None)
    long = mod.make_long(panel, "software", mod.ev_qindex("2019-01-07"), 8, 4)
    rng = np.random.default_rng(2)
    bad = long.copy()
    bad["treated"] = ((bad["subclass"].str.startswith("S")) & (bad["q"] % 3 != 0)).astype(int)
    bad["n"] = (bad["n"] * np.where(bad["treated"] == 1, 2.0, 1.0) * rng.uniform(0.95, 1.05, len(bad))).round().astype(int)
    r = test_cell({"event": "planted", "arm": "software"}, "n", None, bad, None, lambda m: None)
    ok(r["span_sd"] > 0.1 and not r["spanned"] and r["multi_group_subclasses"] > 0, f"planted defect: NOT spanned (sd {r['span_sd']:.3f}, {r['multi_group_subclasses']} multi-group subclasses)")
    ok(r["identity_max_resid"] > 0.3, f"planted defect: identity FAILS (resid {r['identity_max_resid']:.3f}, planted gap log 2 = 0.693)")
    ok(r["shift_spread_max"] < 0.05 * r["identity_max_resid"],
       f"planted defect: the constancy statistic would NOT catch it (spread {r['shift_spread_max']:.1e} against a residual of {r['identity_max_resid']:.3f})")
    ok(r["verdict"] == "DEFECT", "planted defect: verdict DEFECT")
    ok(r["mainfx_resid"] is not None and r["mainfx_resid"] < 1e-8, f"planted defect: the main-effect fix restores the identity ({r['mainfx_resid']:.1e})")
    print(f"SELFTEST PASSED: {n} assertions")

# ---------------------------------------------------------------- main

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=os.getcwd(), help="where the panels and records live (default: cwd)")
    ap.add_argument("--scripts-dir", default=None, help="where the three estimators live (default: data dir)")
    ap.add_argument("--out", default=None, help="output directory (default: data dir)")
    ap.add_argument("--which", default="03,04,06")
    ap.add_argument("--pre", type=int, default=8)
    ap.add_argument("--post", type=int, default=4)
    ap.add_argument("--until", default="2024-12")
    ap.add_argument("--threshold", type=int, default=4, help="e101_04 incumbent threshold")
    ap.add_argument("--rebuild-cells", action="store_true", help="ignore the e101_04 cell cache")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest(os.path.abspath(a.scripts_dir or os.path.dirname(os.path.abspath(__file__))))
    else:
        run(a)
