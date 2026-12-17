#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
figstyle.py -- the canonical india-ink figure style for the dissertation
========================================================================
One style block, imported by every figure script, so all figures are visually identical and
print-clean. Encodes the house spec: black india ink on white, a Times-like serif face, no color
and no grayscale fills, distinctions carried by line style / marker shape / hatching (never by
shade), thin clean rules, unfilled markers, no gridlines, minimal spines, and vector PDF output
that survives photocopying. This module is also the fix for the older figures that came out with
color or the wrong font: point them at `use_style()` and re-render.

USAGE
  from figstyle import use_style, save, INK, new_axes
  use_style()                         # call once at import time in each figure script
  fig, ax = new_axes(width=5.5, height=3.4)
  ax.plot(x, y, **LINE.solid)         # black solid; see LINE / MARK dictionaries
  save(fig, "figure_6_4")             # writes figure_6_4.pdf (+ .png at 300 dpi for drafts)

Everything is black (INK). Use the LINE and MARK style dictionaries to differentiate series without
color. Serif face resolves to Times New Roman where installed, then Times, then a serif fallback;
mathtext is set to a matching serif so axis math looks consistent in print.
"""
from __future__ import annotations
import matplotlib
matplotlib.use("Agg")                 # headless; no display needed to write files
import matplotlib.pyplot as plt

INK = "#000000"
WHITE = "#ffffff"

# Differentiate series by STYLE, never by color. All entries are black.
LINE = {
    "solid":   dict(color=INK, linestyle="-",  linewidth=1.0),
    "dashed":  dict(color=INK, linestyle="--", linewidth=1.0),
    "dotted":  dict(color=INK, linestyle=":",  linewidth=1.0),
    "dashdot": dict(color=INK, linestyle="-.", linewidth=1.0),
    "hair":    dict(color=INK, linestyle="-",  linewidth=0.6),   # zero lines, references
}
# Unfilled (open) markers, distinguished by shape. markerfacecolor white = hollow on paper.
MARK = {
    "circle":   dict(marker="o", markerfacecolor=WHITE, markeredgecolor=INK, markersize=4, markeredgewidth=0.9, linestyle="none"),
    "square":   dict(marker="s", markerfacecolor=WHITE, markeredgecolor=INK, markersize=4, markeredgewidth=0.9, linestyle="none"),
    "triangle": dict(marker="^", markerfacecolor=WHITE, markeredgecolor=INK, markersize=4.5, markeredgewidth=0.9, linestyle="none"),
    "diamond":  dict(marker="D", markerfacecolor=WHITE, markeredgecolor=INK, markersize=3.5, markeredgewidth=0.9, linestyle="none"),
    "filled":   dict(marker="o", markerfacecolor=INK,   markeredgecolor=INK, markersize=3.5, markeredgewidth=0.9, linestyle="none"),
}
# Hatches for bars/areas (no fills): distinguish by pattern, edges black, faces white.
BAR = dict(facecolor=WHITE, edgecolor=INK, linewidth=0.8)
HATCH = ["", "///", "...", "\\\\\\", "xxx", "---"]


def use_style():
    """Apply the india-ink rcParams globally. Call once per figure script."""
    plt.rcParams.update({
        # --- serif, Times-like, one family throughout ---
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "Nimbus Roman", "Liberation Serif",
                       "DejaVu Serif", "serif"],
        "mathtext.fontset": "custom",
        "mathtext.rm": "Times New Roman",
        "mathtext.it": "Times New Roman:italic",
        "mathtext.bf": "Times New Roman:bold",
        "font.size": 10,
        "axes.titlesize": 10, "axes.labelsize": 10,
        "xtick.labelsize": 9, "ytick.labelsize": 9, "legend.fontsize": 9,
        # --- black on white, no color ---
        "text.color": INK, "axes.edgecolor": INK, "axes.labelcolor": INK,
        "xtick.color": INK, "ytick.color": INK,
        "figure.facecolor": WHITE, "axes.facecolor": WHITE, "savefig.facecolor": WHITE,
        # --- thin clean rules, no grid, minimal spines (top/right off) ---
        "axes.grid": False,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.linewidth": 0.8,
        "xtick.direction": "out", "ytick.direction": "out",
        "xtick.major.width": 0.8, "ytick.major.width": 0.8,
        "xtick.major.size": 3.5, "ytick.major.size": 3.5,
        "legend.frameon": False,          # no box around legends
        "lines.solid_capstyle": "round",
        # --- vector-first output; embed fonts so print/photocopy is faithful ---
        "savefig.dpi": 300, "figure.dpi": 120,
        "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
        "pdf.fonttype": 42, "ps.fonttype": 42,   # embed TrueType, not curves
    })


def new_axes(width=5.5, height=3.4, **kw):
    fig, ax = plt.subplots(figsize=(width, height), **kw)
    return fig, ax


def zero_line(ax, y=0.0):
    """Thin black reference line at y (used for event studies)."""
    ax.axhline(y, **LINE["hair"])


def save(fig, stem, outdir=".", png=True):
    """Write <stem>.pdf (vector, primary) and, for drafts, <stem>.png at 300 dpi. Returns paths."""
    import os
    pdf = os.path.join(outdir, stem + ".pdf")
    fig.savefig(pdf)                      # vector PDF, the deliverable
    out = [pdf]
    if png:
        png_path = os.path.join(outdir, stem + ".png")
        fig.savefig(png_path, dpi=300)
        out.append(png_path)
    plt.close(fig)
    return out


if __name__ == "__main__":
    # self-check: render a tiny two-series figure so the style is visible without any data.
    use_style()
    fig, ax = new_axes(4.5, 3.0)
    xs = list(range(-4, 5))
    ax.plot(xs, [abs(x) * 0.1 for x in xs], label="series A", **LINE["solid"])
    ax.plot(xs, [0.4 - abs(x) * 0.05 for x in xs], label="series B", **LINE["dashed"])
    ax.plot(xs, [0.2] * len(xs), **MARK["circle"], label="series C")
    zero_line(ax)
    ax.set_xlabel("event time"); ax.set_ylabel("effect (log points)")
    ax.legend(loc="best")
    paths = save(fig, "figstyle_selftest")
    print("wrote:", paths, "-- open the PDF to confirm black-on-white serif with no grid/color.")
