#!/usr/bin/env python3
"""
e101_30_figures_r2.py -- the three new Section 5.1 figures of revision plan R2, in the
house style of figstyle.py (black ink, Times-like serif, open markers, series told
apart by line style and marker, no grey fills, no titles: captions carry the claim).

Reads only recorded outputs:
  e101_six_checks/levels.csv                 check 1
  e101_six_checks/fullwindow_eventstudy.csv  check 2
  e101_check4/monthly_eventstudy.csv         check 4
Writes submission/irle/figures/<stem>.pdf and .png:
  fig_levels_2012_2020    (a) s.101 rate, software and control; (b) their ratio with the
                          three baselines and the post-period mean
  fig_monthly_step        monthly event study, with and without filing-year-by-arm effects
  fig_peg_fullwindow      quarterly event study from 2012Q1, the paper's lead window marked
Figure numbers are assigned by e101_32 --numbered.
The control count in the legend is computed from e101_panel_oa_subclass.csv for the window drawn.
USAGE  python e101_30_figures_r2.py
ASCII only.
"""
import os, sys
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from figstyle import use_style, save, LINE, MARK, INK, zero_line  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

OUT = os.path.join(HERE, "submission", "irle", "figures")
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def LM(line, mark):
    """One style for a series drawn as line plus markers, so its legend key shows both."""
    d = dict(MARK[mark]); d.pop("linestyle", None); d.update(LINE[line]); return d


def qx(s):
    return int(s[:4]) + (int(s[-1]) - 1) / 4


EVENTS = [("Alice and June 2014 instructions", qx("2014Q2")), ("Berkheimer Memorandum", qx("2018Q2")),
          ("2019 Revised PEG", qx("2019Q1"))]


def mark_events(ax, ytext, labels=True):
    for lab, x in EVENTS:
        ax.axvline(x, color=INK, linestyle=":", linewidth=0.7)
        if labels:
            right = lab.startswith("Berkheimer")
            ax.text(x - 0.06 if right else x + 0.06, ytext, lab.replace(" and ", "\nand ").replace(" Memorandum", "\nMemorandum"),
                    ha="right" if right else "left", va="top", fontsize=8)


def n_control_oa():
    """Control subclasses with a first action in 2012Q1 to 2020Q4 (the window drawn)."""
    oa = pd.read_csv(os.path.join(HERE, "e101_panel_oa_subclass.csv"))
    q = oa[(oa.group == "control") & (oa.oa_period >= "2012Q1") & (oa.oa_period <= "2020Q4") & (oa.n_first > 0)]
    return q.subclass.nunique()


def fig_levels():
    lv = pd.read_csv(os.path.join(HERE, "e101_six_checks", "levels.csv"))
    lv = lv[(lv.entity == "both") & (lv.quarter >= "2012Q1") & (lv.quarter <= "2020Q4")].copy()
    lv["x"] = lv.quarter.map(qx)
    bases = {"2012Q1-2014Q1": ("2012Q1", "2014Q1"), "2014Q3-2016Q4": ("2014Q3", "2016Q4"),
             "2017Q1-2018Q4": ("2017Q1", "2018Q4"), "2019Q1-2020Q1": ("2019Q1", "2020Q1")}
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(6.5, 5.0), sharex=True, gridspec_kw={"hspace": 0.12})
    a1.plot(lv.x, 100 * lv.sw_rate, label="Software (7 subclasses)", **LM("solid", "circle"))
    a1.plot(lv.x, 100 * lv.ct_rate, label="Control (%d subclasses)" % n_control_oa(), **LM("dashed", "square"))
    a1.set_ylim(0, 60); a1.set_yticks(range(0, 51, 10))
    a1.set_ylabel("Section 101 rejections per\nfirst non-final action (%)")
    a1.legend(loc="center left", bbox_to_anchor=(0.0, 0.33), handlelength=2.6)
    mark_events(a1, 59)
    a2.plot(lv.x, lv.ratio, **LINE["solid"]); a2.plot(lv.x, lv.ratio, **MARK["circle"])
    for lab, (a, b) in bases.items():
        s = lv[(lv.x >= qx(a)) & (lv.x <= qx(b))]
        m = s.ratio.mean()
        a2.hlines(m, qx(a), qx(b), colors=INK, linewidth=2.0)
        a2.text((qx(a) + qx(b)) / 2, m - 0.12, "%.2f" % m, ha="center", va="top", fontsize=8)
    mark_events(a2, 0, labels=False)
    a2.set_ylim(1.7, 3.3); a2.set_ylabel("Software rate divided\nby control rate")
    a2.set_xlabel("Quarter of first non-final action"); a2.set_xticks(range(2012, 2021)); a2.margins(x=0.02)
    for ax, l in ((a1, "a"), (a2, "b")):
        ax.text(-0.13, 1.02, l, transform=ax.transAxes, fontweight="bold", fontsize=10)
    return fig


def fig_monthly():
    m = pd.read_csv(os.path.join(HERE, "e101_check4", "monthly_eventstudy.csv"))
    add = pd.DataFrame({"spec": m.spec.unique(), "rel_month": -1, "coef": 0.0, "se": 0.0})
    m = pd.concat([m, add]).sort_values(["spec", "rel_month"])
    fig, ax = plt.subplots(figsize=(6.5, 3.3))
    for name, off, ln, mk, lab in [("months", -0.13, "solid", "filled", "Subclass and month effects"),
                                   ("months + filing-year-by-arm FE", 0.13, "dashed", "square",
                                    "Adding filing-year-by-arm effects")]:
        s = m[m.spec == name]; x = s.rel_month + off
        lo = 100 * (np.exp(s.coef - 1.96 * s.se) - 1); hi = 100 * (np.exp(s.coef + 1.96 * s.se) - 1)
        ax.vlines(x, lo, hi, colors=INK, linewidth=0.7)
        y = 100 * (np.exp(s.coef) - 1)
        ax.plot(x, y, label=lab, **LM(ln, mk))
    zero_line(ax); ax.axvline(-0.5, color=INK, linestyle=":", linewidth=0.7)
    ax.text(-0.3, 26, "2019 Revised PEG, 7 January 2019", fontsize=8, va="top")
    ticks = list(range(-12, 12, 3)); ax.set_xticks(ticks)
    ax.set_xticklabels(["%s %d" % (MON[(t + 12) % 12], 2018 if t < 0 else 2019) for t in ticks])
    ax.set_ylim(-36, 28); ax.margins(x=0.02)
    ax.set_ylabel("Software against control,\nrelative to December 2018 (%)")
    ax.set_xlabel("Month of first non-final action")
    ax.legend(loc="upper right", bbox_to_anchor=(1.0, 0.86), handlelength=2.6)
    return fig


def fig_fullwindow():
    fw = pd.read_csv(os.path.join(HERE, "e101_six_checks", "fullwindow_eventstudy.csv"))
    fw = pd.concat([fw, pd.DataFrame({"rel": [-1], "quarter": ["2018Q4"], "coef": [0.0], "se": [0.0]})]).sort_values("rel")
    fw["x"] = fw.quarter.map(qx)
    fig, ax = plt.subplots(figsize=(6.5, 3.3))
    lo = 100 * (np.exp(fw.coef - 1.96 * fw.se) - 1); hi = 100 * (np.exp(fw.coef + 1.96 * fw.se) - 1)
    ax.vlines(fw.x, lo, hi, colors=INK, linewidth=0.7)
    y = 100 * (np.exp(fw.coef) - 1); pre = fw.rel < 0
    ax.plot(fw.x[pre], y[pre], label="Lead quarters", **MARK["circle"])
    ax.plot(fw.x[~pre], y[~pre], label="2019Q1 to 2020Q1", **MARK["filled"])
    zero_line(ax); mark_events(ax, 14.5)
    a, b = qx("2017Q1") - 0.1, qx("2018Q4") + 0.1
    ax.annotate("", xy=(a, -31), xytext=(b, -31), arrowprops=dict(arrowstyle="|-|", color=INK, lw=0.7, mutation_scale=3))
    ax.text((a + b) / 2, -32.5, "eight-quarter lead window", ha="center", va="top", fontsize=8)
    ax.set_ylim(-36, 15); ax.set_xticks(range(2012, 2021)); ax.margins(x=0.02)
    ax.set_ylabel("Software against control,\nrelative to 2018Q4 (%)")
    ax.set_xlabel("Quarter of first non-final action")
    ax.legend(loc="lower left")
    return fig


def main():
    use_style(); os.makedirs(OUT, exist_ok=True)
    figs = {"fig_levels_2012_2020": fig_levels(), "fig_monthly_step": fig_monthly(),
            "fig_peg_fullwindow": fig_fullwindow()}
    for stem, fig in figs.items():
        print("wrote", save(fig, stem, OUT))


if __name__ == "__main__":
    main()
