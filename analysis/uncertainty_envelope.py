#!/usr/bin/env python
"""Where uncertainty bites: risk-neutral RANGE vs ambiguity-averse criteria.

Instead of 8 near-identical composition panels, show per sector the alternative
(non-fossil) fleet share over time as:
  - the risk-neutral envelope (min-max band across the 6 RN pathways) + AN mean,
  - the two ambiguity-averse criteria (worst-case mean, worst-case ES) as lines.
Thin band = robust to belief; wide band = uncertainty matters; the AA lines show
how the robust criterion differs from the AN cases.
Writes docs/paper/results_41e_uncertainty_envelope.{png,pdf}.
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

RN = [("AN–ExPol", "aktuellepolitiken-risk-neutral"), ("AN–Elec", "fokusstrom-risk-neutral"),
      ("AN–H₂", "fokush2-risk-neutral"), ("AN–Mix", "technologiemix-risk-neutral"),
      ("AN–HighDem", "hohenachfrage-risk-neutral"), ("AN–LowDem", "nachfrageniedrig-risk-neutral")]
WC = [("Worst-case mean", "worstcasemean-risk-averse", "#E8711A", "-"),
      ("Worst-case ES", "worstcasetailrisk-risk-averse", "#C0152F", "--")]
SECTORS = [("Passenger aviation", "baseline-passenger-transition", "aviation", "aircraft_count", "kerosene"),
           ("Air cargo", "baseline-cargo-transition", "aviation", "aircraft_count", "kerosene_freight"),
           ("Maritime cargo", "baseline-maritime-cargo-transition", "maritime", "vessel_count", "marine_diesel")]


def alt_share(prefix, sp, stock, folder, fossil):
    d = pd.read_csv(f"{OUT}/{prefix}-{folder}/{sp}_technology.csv")
    d["f"] = d.current_technology.map(fam)
    tot = d.groupby("year")[stock].sum()
    foss = d[d.f == fossil].groupby("year")[stock].sum().reindex(tot.index).fillna(0.0)
    return 100.0 * (1 - foss / tot)


fig, axes = plt.subplots(1, 3, figsize=(15.0, 4.6))
for ax, (title, prefix, sp, stock, fossil) in zip(axes, SECTORS):
    rn = pd.DataFrame({lab: alt_share(prefix, sp, stock, folder, fossil) for lab, folder in RN})
    yrs = rn.index.astype(int)
    lo, hi, mean = rn.min(axis=1), rn.max(axis=1), rn.mean(axis=1)
    ax.fill_between(yrs, lo, hi, color="#2A78D6", alpha=0.18, lw=0, label="Ambiguity-neutral range (6 pathways)")
    ax.plot(yrs, mean, color="#2A78D6", lw=2.0, label="Ambiguity-neutral mean")
    for lab, folder, col, ls in WC:
        ax.plot(yrs, alt_share(prefix, sp, stock, folder, fossil),
                color=col, lw=1.8, ls=ls, marker="o", ms=3, markevery=5, label=lab)
    span = hi.max() - lo.min()
    ax.annotate(f"max AN spread: {(hi - lo).max():.0f} pp",
                xy=(0.5, 0.045), xycoords="axes fraction", ha="center", fontsize=8.5,
                color="#444", style="italic")
    ax.set_title(title)
    ax.set_xlim(2025, 2050); ax.set_ylim(0, 100); ax.margins(0)
    ax.grid(axis="x", visible=False)
    ax.set_xlabel("Year")
    ax.set_xticks([2025, 2030, 2035, 2040, 2045, 2050])
    ax.set_xticklabels(["2025", "", "2035", "", "2045", ""], fontsize=8.5)
axes[0].set_ylabel("Alternative (non-fossil) fleet share, %")
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=4, frameon=False, fontsize=9.5, bbox_to_anchor=(0.5, -0.03))
fig.suptitle("Implications of uncertainty for investment: ambiguity-neutral range vs ambiguity-averse criteria",
             fontsize=13.5, fontweight="bold", y=1.0)
fig.tight_layout(rect=(0, 0.06, 1, 0.98))
for ext in ("png", "pdf"):
    fig.savefig(f"{PAPER}/results_41e_uncertainty_envelope.{ext}",
                bbox_inches="tight", dpi=150 if ext == "png" else None)
plt.close(fig)
print("wrote results_41e_uncertainty_envelope")
# print the numbers that the figure is meant to make visible
for title, prefix, sp, stock, fossil in SECTORS:
    rn = pd.DataFrame({lab: alt_share(prefix, sp, stock, folder, fossil) for lab, folder in RN})
    wcm = alt_share(prefix, sp, stock, "worstcasemean-risk-averse", fossil)
    print(f"{title:18s} 2045: RN range {rn.loc[2045].min():.1f}-{rn.loc[2045].max():.1f}%  "
          f"(spread {rn.loc[2045].max()-rn.loc[2045].min():.1f}pp)  WC-mean {wcm.loc[2045]:.1f}%")
