#!/usr/bin/env python3
"""
e101_32_figures_appendix.py -- the Appendix D figures of revision plan R2 that e101_30 does
not draw, in the house style of figstyle.py (black ink, Times-like serif, open markers,
series told apart by line style and marker, no grey, no gridlines, no titles).

Redrawn from e101_07 (which used grey and gridlines), on the same recorded inputs:
  fig_court_eventstudies   six court decisions, software s.101 rate, eight-quarter window,
                           one panel each, 95% intervals      (e101_oa_eventstudy.csv)
  fig_filing_peg           software filing at the 2019 Revised PEG, aggregate and the
                           incumbent cohort, 95% intervals    (e101_eventstudy_coefs.csv,
                                                               e101_incumbent_eventstudy.csv)
  fig_101_vs_103           s.101 and s.103 paths at the 2019 Revised PEG, 95% intervals
                                                              (e101_oa_eventstudy.csv)
New:
  fig_breakdown_windows    breakdown Mbar of every examiner cell on the eight-quarter window
                           and on the complete-data window from 2012, with the range across
                           the 15 constructions of Table B.4.3 at the 2019 guidance
                           (e101_breakdown_bisect.csv, e101_checks_honestdid.csv,
                            e101_courts_honestdid.csv, e101_fd_honestdid.csv,
                            e101_constructions_fullwindow_honestdid.csv)
  fig_filing_levels        software and control filings by filing quarter, 2012 to 2020,
                           indexed to their 2017-2018 mean, and their ratio
                                                              (e101_desc_filings_quarterly.csv)
Writes submission/irle/figures/<stem>.pdf and .png. With --numbered it also writes the
numbered set Figure_1 to Figure_5 (MAIN) and Figure_D1 to Figure_D3 (APPX) in the order the
manuscript first cites them,
which belongs with the manuscript on the review branch.
USAGE  python e101_32_figures_appendix.py [--numbered] [--selftest]
ASCII only.
"""
import os, sys, shutil, csv
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from figstyle import use_style, save, LINE, MARK, INK, WHITE, zero_line  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

OUT = os.path.join(HERE, "submission", "irle", "figures")
# Main-text figures (Figure 1 to Figure 5) and appendix figures (Figure D1 to D3), each in the
# order the manuscript first cites them.
MAIN = ["fig_monthly_step", "fig_levels_2012_2020", "fig_peg_fullwindow", "fig_breakdown_windows",
        "fig_filing_levels"]
APPX = ["fig_court_eventstudies", "fig_filing_peg", "fig_101_vs_103"]
COURTS = [("Bilski", "Bilski (2010)"), ("Mayo", "Mayo (2012)"), ("Myriad", "Myriad (2013)"),
          ("Enfish", "Enfish (2016)"), ("Berkheimer", "Berkheimer (2018)"),
          ("American Axle", "American Axle (2020)")]
CONSTR_EXCLUDE = {"fd_allow"}          # the allowance outcome is not a construction of the rate


def LM(line, mark):
    d = dict(MARK[mark]); d.pop("linestyle", None); d.update(LINE[line]); return d


def qx(s):
    return int(s[:4]) + (int(s[-1]) - 1) / 4


def pct_ci(coef, se):
    return (100 * (np.exp(coef) - 1), 100 * (np.exp(coef - 1.96 * se) - 1),
            100 * (np.exp(coef + 1.96 * se) - 1))


def with_ref(s):
    """Add the omitted reference quarter (rel = -1) at zero."""
    if (s.rel == -1).any():
        return s.sort_values("rel")
    return pd.concat([s, pd.DataFrame({"rel": [-1], "coef": [0.0], "se": [0.0]})]).sort_values("rel")


def es_series(ax, s, off, line, mark, label):
    s = with_ref(s)
    y, lo, hi = pct_ci(s.coef.values, s.se.values)
    x = s.rel.values + off
    ax.vlines(x, lo, hi, colors=INK, linewidth=0.7)
    ax.plot(x, y, label=label, **LM(line, mark))


def event_axes(ax, xlabel):
    zero_line(ax); ax.axvline(-0.5, color=INK, linestyle=":", linewidth=0.7)
    ax.set_xlabel(xlabel); ax.margins(x=0.03)


# ------------------------------------------------------------------ court event studies
def fig_court_eventstudies(d):
    df = pd.read_csv(os.path.join(d, "e101_oa_eventstudy.csv"))
    df = df[(df.arm == "software") & (df.ground.astype(str) == "101")]
    fig, axes = plt.subplots(2, 3, figsize=(6.5, 4.4), sharex=True, sharey=True,
                             gridspec_kw={"hspace": 0.32, "wspace": 0.08})
    for ax, (ev, lab) in zip(axes.flat, COURTS):
        s = df[df.event == ev]
        assert len(s) >= 10, ev
        es_series(ax, s, 0.0, "solid", "circle", None)
        zero_line(ax); ax.axvline(-0.5, color=INK, linestyle=":", linewidth=0.7)
        ax.text(0.03, 0.97, lab, transform=ax.transAxes, va="top", fontsize=9, style="italic",
                bbox=dict(facecolor=WHITE, edgecolor="none", pad=1.5), zorder=5)
        ax.set_xticks([-8, -4, 0, 4])
    for ax in axes[1]:
        ax.set_xlabel("Quarters from decision")
    for ax in axes[:, 0]:
        ax.set_ylabel("Software against\ncontrol (%)")
    return fig


# ------------------------------------------------------------------ filing at the PEG
def fig_filing_peg(d):
    a = pd.read_csv(os.path.join(d, "e101_eventstudy_coefs.csv"))
    a = a[(a.event == "2019 PEG") & (a.arm == "software")]
    i = pd.read_csv(os.path.join(d, "e101_incumbent_eventstudy.csv"))
    i = i[(i.event == "2019 PEG") & (i.arm == "software") & (i.cohort == "incumbent")]
    assert len(a) >= 10 and len(i) >= 10
    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    es_series(ax, a, -0.12, "solid", "circle", "All applicants")
    es_series(ax, i, 0.12, "dashed", "square", "Incumbents (four or more prior filings)")
    event_axes(ax, "Quarters from the 2019 Revised PEG (filing quarter)")
    ax.set_ylabel("Software filings against\ncontrol (%)")
    ax.legend(loc="upper left", handlelength=2.6)
    return fig


# ------------------------------------------------------------------ s.101 against s.103
def fig_101_vs_103(d):
    df = pd.read_csv(os.path.join(d, "e101_oa_eventstudy.csv"))
    b = df[(df.event == "2019 PEG") & (df.arm == "software")]
    s1 = b[b.ground.astype(str) == "101"]; s3 = b[b.ground.astype(str) == "103"]
    assert len(s1) >= 10 and len(s3) >= 10
    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    es_series(ax, s1, -0.12, "solid", "circle", "Section 101 (eligibility)")
    es_series(ax, s3, 0.12, "dashed", "square", "Section 103 (obviousness)")
    event_axes(ax, "Quarters from the 2019 Revised PEG (quarter of first non-final action)")
    ax.set_ylabel("Software rejection rate\nagainst control (%)")
    ax.legend(loc="lower left", handlelength=2.6)
    return fig


# ------------------------------------------------------------------ breakdowns, two windows
def breakdown_data(d):
    """Rows of (label, is_court, eight_quarter, from_2012) with value float, 'NA' or None."""
    bis = {r["date"]: r for r in csv.DictReader(open(os.path.join(d, "e101_breakdown_bisect.csv")))
           if r["margin"] == "oa" and r["arm"] == "software"}
    chk = {r["tag"]: r for r in csv.DictReader(open(os.path.join(d, "e101_checks_honestdid.csv")))}
    crt = {r["tag"]: r for r in csv.DictReader(open(os.path.join(d, "e101_courts_honestdid.csv")))}
    v = lambda r: "NA" if r["status"] != "value" else float(r["breakdown"])
    rows = [("Bilski", True, v(bis["2010-06-28"]), None),
            ("Mayo", True, v(bis["2012-03-20"]), None),
            ("Myriad", True, v(bis["2013-06-13"]), v(crt["myriad_complete"])),
            ("June 2014 instructions", False, v(bis["2014-06-25"]), v(crt["june_complete"])),
            ("December 2014 guidance", False, v(bis["2014-12-16"]), None),
            ("Enfish", True, v(bis["2016-05-12"]), v(crt["enfish_complete"])),
            ("Berkheimer", True, v(bis["2018-02-08"]), v(crt["berkheimer_complete"])),
            ("Berkheimer Memorandum", False, v(chk["berkheimer_memo"]), None),
            ("2019 Revised PEG", False, v(bis["2019-01-07"]), v(chk["peg_full_2012"])),
            ("American Axle", True, v(bis["2020-07-31"]), v(crt["american_complete"])),
            ("2024 AI Update", False, v(bis["2024-07-17"]), None)]
    assert rows[8][2] == v(chk["peg_from_2017Q1"]), "bisection and check file disagree at the PEG"

    def rng(fn):
        h = [r for r in csv.DictReader(open(os.path.join(d, fn)))
             if r["tag"] not in CONSTR_EXCLUDE and r["status"] == "value"]
        b = [float(r["breakdown"]) for r in h]
        return min(b), max(b), len(b)
    return rows, rng("e101_fd_honestdid.csv"), rng("e101_constructions_fullwindow_honestdid.csv")


def fig_breakdown_windows(d):
    rows, r8, r12 = breakdown_data(d)
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    x = np.arange(len(rows))
    for xi, (lab, court, b8, b12) in zip(x, rows):
        for val, off, mk in ((b8, -0.16, "circle"), (b12, 0.16, "square")):
            if val is None:
                continue
            if val == "NA":
                ax.plot([xi + off], [0.0], marker="x", color=INK, markersize=4.5, markeredgewidth=0.9,
                        linestyle="none")
            else:
                ax.plot([xi + off], [val], **MARK[mk])
        if lab == "2019 Revised PEG":
            for (lo, hi, n), off in ((r8, -0.16), (r12, 0.16)):
                ax.vlines(xi + off, lo, hi, colors=INK, linewidth=0.8)
                ax.hlines([lo, hi], xi + off - 0.07, xi + off + 0.07, colors=INK, linewidth=0.8)
    ax.axhline(1.0, **LINE["dashed"])
    ax.text(len(rows) - 0.6, 1.03, r"$\bar{M}$ = 1", ha="right", va="bottom", fontsize=8)
    ax.set_xticks(x); ax.set_xticklabels([r[0] for r in rows], rotation=40, ha="right", fontsize=8)
    for t, r in zip(ax.get_xticklabels(), rows):
        if r[1]:
            t.set_style("italic")
    ax.set_ylim(-0.08, 1.25); ax.set_xlim(-0.6, len(rows) - 0.4)
    ax.set_ylabel(r"Breakdown $\bar{M}$, software" "\nSection 101 rate")
    handles = [Line2D([0], [0], label="Eight-quarter pre-period", **MARK["circle"]),
               Line2D([0], [0], label="Complete-data window from 2012", **MARK["square"]),
               Line2D([0], [0], marker="x", color=INK, linestyle="none", markersize=4.5,
                      markeredgewidth=0.9, label="Interval includes zero at " r"$\bar{M}$ = 0"),
               ax.errorbar([np.nan], [np.nan], yerr=[[0.1], [0.1]], fmt="none", ecolor=INK, elinewidth=0.8,
                           capsize=3, label="Range over %d constructions of the rate" % r8[2])]
    ax.legend(handles=handles, loc="center left", bbox_to_anchor=(0.0, 0.62), handletextpad=0.4)
    return fig


# ------------------------------------------------------------------ filing levels
FILING_EVENTS = [("Alice", qx("2014Q2")), ("Berkheimer", qx("2018Q1")), ("2019 Revised PEG", qx("2019Q1"))]


def filing_levels(d):
    f = pd.read_csv(os.path.join(d, "e101_desc_filings_quarterly.csv"))
    f = f[f.arm.isin(["software", "control"])].groupby(["period", "arm"]).n_filings.sum().unstack()
    f = f[(f.index >= "2012Q1") & (f.index <= "2020Q4")].copy()
    f["x"] = [qx(p) for p in f.index]
    base = f[(f.index >= "2017Q1") & (f.index <= "2018Q4")]
    f["sw_idx"] = 100 * f.software / base.software.mean()
    f["ct_idx"] = 100 * f.control / base.control.mean()
    f["ratio"] = f.software / f.control
    return f


def n_control_filing(d):
    """Control subclasses with a filing in 2012 to 2020 (the window drawn)."""
    p = pd.read_csv(os.path.join(d, "e101_panel_subclass.csv"))
    q = p[(p.group == "control") & (p.period >= "2012-01") & (p.period <= "2020-12") & (p.n_filings > 0)]
    return q.subclass.nunique()


def fig_filing_levels(d):
    f = filing_levels(d)
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(6.5, 5.0), sharex=True, gridspec_kw={"hspace": 0.12})
    a1.plot(f.x, f.sw_idx, label="Software (7 subclasses)", **LM("solid", "circle"))
    a1.plot(f.x, f.ct_idx, label="Control (%d subclasses)" % n_control_filing(d), **LM("dashed", "square"))
    a1.set_ylabel("Filings per quarter,\n2017 to 2018 mean = 100")
    a1.legend(loc="lower right", handlelength=2.6)
    a2.plot(f.x, f.ratio, **LINE["solid"]); a2.plot(f.x, f.ratio, **MARK["circle"])
    a2.set_ylabel("Software filings divided\nby control filings")
    a2.set_xlabel("Filing quarter"); a2.set_xticks(range(2012, 2021)); a2.margins(x=0.02)
    lo1, hi1 = a1.get_ylim(); a1.set_ylim(lo1, hi1 + 0.14 * (hi1 - lo1))
    for ax in (a1, a2):
        lo, hi = ax.get_ylim()
        for lab, xx in FILING_EVENTS:
            ax.axvline(xx, color=INK, linestyle=":", linewidth=0.7)
            if ax is a1:
                left = lab == "Berkheimer"
                ax.text(xx - 0.06 if left else xx + 0.06, hi, lab, ha="right" if left else "left", va="top", fontsize=8,
                        style="italic" if lab in ("Alice", "Berkheimer") else "normal")
        ax.set_ylim(lo, hi)
    for ax, l in ((a1, "a"), (a2, "b")):
        ax.text(-0.13, 1.02, l, transform=ax.transAxes, fontweight="bold", fontsize=10)
    return fig


def write_filing_records(d):
    """e101_six_checks/filing_levels.csv (quarterly, application counts by arm) and
    filing_levels_by_year.csv (yearly ratio; G06N against control, from the subclass panel,
    which counts an application once in each subclass it carries)."""
    f = filing_levels(d)
    f[["software", "control", "ratio"]].to_csv(os.path.join(d, "e101_six_checks", "filing_levels.csv"))
    y = f.groupby(f.index.str[:4])[["software", "control"]].sum()
    y["ratio"] = y.software / y.control
    p = pd.read_csv(os.path.join(d, "e101_panel_subclass.csv"))
    p = p[p.group.isin(["software", "control"])]
    p = p[(p.period >= "2012-01") & (p.period <= "2020-12")]
    p["year"] = p.period.str[:4]
    g6 = p[p.subclass == "G06N"].groupby("year").n_filings.sum()
    swp = p[p.group == "software"].groupby("year").n_filings.sum()
    swx = p[(p.group == "software") & (p.subclass != "G06N")].groupby("year").n_filings.sum()
    ctp = p[p.group == "control"].groupby("year").n_filings.sum()
    y["g06n"] = g6; y["g06n_share_sw_subclass_sum"] = g6 / swp
    y["ratio_subclass_sum"] = swp / ctp; y["ratio_subclass_sum_no_g06n"] = swx / ctp
    y["control_subclass_sum"] = ctp
    y.to_csv(os.path.join(d, "e101_six_checks", "filing_levels_by_year.csv"))
    print(y.round(4))


DRAW = {"fig_court_eventstudies": fig_court_eventstudies, "fig_breakdown_windows": fig_breakdown_windows,
        "fig_filing_peg": fig_filing_peg, "fig_filing_levels": fig_filing_levels,
        "fig_101_vs_103": fig_101_vs_103}


def main(argv):
    if "--selftest" in argv:
        rows, r8, r12 = breakdown_data(HERE)
        assert r8[2] == 15 and r12[2] == 15, (r8, r12)
        print("breakdown rows:", rows); print("construction ranges:", r8, r12)
        f = filing_levels(HERE); print(f[["software", "control", "ratio"]].round(2).tail(10))
        print("selftest PASS"); return 0
    use_style(); os.makedirs(OUT, exist_ok=True)
    write_filing_records(HERE)
    for stem, fn in DRAW.items():
        print("wrote", save(fn(HERE), stem, OUT))
    if "--numbered" in argv:
        for old in os.listdir(OUT):
            if old.startswith("Figure_"):
                os.remove(os.path.join(OUT, old))
        for prefix, stems in (("Figure_", MAIN), ("Figure_D", APPX)):
            for k, stem in enumerate(stems, 1):
                for ext in ("pdf", "png"):
                    src = os.path.join(OUT, "%s.%s" % (stem, ext))
                    assert os.path.exists(src), src
                    shutil.copyfile(src, os.path.join(OUT, "%s%d.%s" % (prefix, k, ext)))
                print("%s%d <- %s" % (prefix, k, stem))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
