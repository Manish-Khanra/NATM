#!/usr/bin/env python
"""Ambiguity-averse vs risk-neutral, per sector: deviation from the AN mean.

Subtracts the common 0->100% conversion trend so only the RN-vs-AA difference
remains. Per sector: a reference band = the ambiguity-neutral spread (min-max around
its own mean), and the two worst-case criteria as lines. Reads directly off the
y=0 line: AA above 0 = converts faster than the AN cases; below 0 = holds back.
Writes docs/paper/results_41f_aa_vs_rn_deviation.{png,pdf}.
"""
import os, re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE if os.path.isdir(os.path.join(HERE, "data")) else os.path.dirname(HERE)
OUT = os.path.join(ROOT, "data", "output")
PAPER = os.path.join(ROOT, "docs", "paper")

sns.set_theme(context="paper", style="whitegrid", font="serif")
plt.rcParams.update({"font.family": "serif",
    "font.serif": ["DejaVu Serif", "Times New Roman", "Nimbus Roman No9 L", "STIXGeneral"],
    "mathtext.fontset": "dejavuserif", "axes.titleweight": "bold", "grid.color": "#ebebeb"})

def fam(t): return re.sub(r"_(long|medium|short|deepsea|regional)$", "", str(t))

RN = ["aktuellepolitiken", "fokusstrom", "fokush2", "technologiemix", "hohenachfrage", "nachfrageniedrig"]
WC = [("Worst-case mean", "worstcasemean-risk-averse", "#E8711A", "-"),
      ("Worst-case ES", "worstcasetailrisk-risk-averse", "#C0152F", "--")]
SECTORS = [("Passenger aviation", "baseline-passenger-transition", "aviation", "aircraft_count", "kerosene",
            "AA front-loads: ahead of the\nAN cases while converting"),
           ("Air cargo", "baseline-cargo-transition", "aviation", "aircraft_count", "kerosene_freight",
            "AA holds back at 2045\n(thin H₂/drop-in margin),\nthen catches up"),
           ("Maritime cargo", "baseline-maritime-cargo-transition", "maritime", "vessel_count", "marine_diesel",
            "AA ≈ AN: menu economics\ndecisive, criterion irrelevant")]


def alt(prefix, sp, stock, folder, foss):
    d = pd.read_csv(f"{OUT}/{prefix}-{folder}/{sp}_technology.csv")
    d["f"] = d.current_technology.map(fam)
    tot = d.groupby("year")[stock].sum()
    f = d[d.f == foss].groupby("year")[stock].sum().reindex(tot.index).fillna(0.0)
    return 100.0 * (1 - f / tot)


fig, axes = plt.subplots(1, 3, figsize=(15.0, 4.8), sharey=True)
for ax, (title, prefix, sp, stock, foss, note) in zip(axes, SECTORS):
    rn = pd.DataFrame({v: alt(prefix, sp, stock, f"{v}-risk-neutral", foss) for v in RN})
    m = rn.mean(axis=1)
    yrs = rn.index.astype(int)
    ax.axhline(0, color="#2A78D6", lw=1.6, zorder=3)
    ax.fill_between(yrs, rn.min(axis=1) - m, rn.max(axis=1) - m, color="#2A78D6", alpha=0.16, lw=0,
                    label="Ambiguity-neutral spread (6 pathways)")
    for lab, folder, col, ls in WC:
        ax.plot(yrs, alt(prefix, sp, stock, folder, foss) - m, color=col, lw=2.0, ls=ls,
                marker="o", ms=3.5, markevery=5, label=lab, zorder=4)
    ax.set_title(title)
    ax.set_xlim(2025, 2050); ax.margins(x=0)
    ax.grid(axis="x", visible=False)
    ax.set_xlabel("Year"); ax.set_xticks([2025, 2035, 2045])
    ax.text(0.03, 0.03, note, transform=ax.transAxes, fontsize=8.3, va="bottom", ha="left",
            color="#333", style="italic")
    ax.text(0.97, 0.97, "faster↑", transform=ax.transAxes, fontsize=8, va="top", ha="right", color="#888")
    ax.text(0.97, 0.03, "slower↓", transform=ax.transAxes, fontsize=8, va="bottom", ha="right", color="#888")
axes[0].set_ylabel("Alternative-share deviation from\nambiguity-neutral mean (percentage points)")
axes[0].set_ylim(-12, 9)
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=3, frameon=False, fontsize=9.5, bbox_to_anchor=(0.5, -0.04))
fig.suptitle("How the robust criterion departs from the ambiguity-neutral cases, by sector",
             fontsize=13.5, fontweight="bold", y=1.0)
fig.tight_layout(rect=(0, 0.06, 1, 0.97))
for ext in ("png", "pdf"):
    fig.savefig(f"{PAPER}/results_41f_aa_vs_rn_deviation.{ext}",
                bbox_inches="tight", dpi=150 if ext == "png" else None)
plt.close(fig)
print("wrote results_41f_aa_vs_rn_deviation")
