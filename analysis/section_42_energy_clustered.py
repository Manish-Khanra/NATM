#!/usr/bin/env python
"""Transport final energy by carrier, case and year (parallels the industry figure).

Layout: 3 sector-rows (passenger, air cargo, maritime) x 4 year-columns
(2030/35/40/45); each cell = the 8 behavioural cases as horizontal stacked bars,
stacked by energy carrier. Writes docs/paper/results_42e_energy_by_carrier_case_year.{png,pdf}.
"""
import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import seaborn as sns

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE if os.path.isdir(os.path.join(HERE, "data")) else os.path.dirname(HERE)
OUT = os.path.join(ROOT, "data", "output")
PAPER = os.path.join(ROOT, "docs", "paper")

sns.set_theme(context="paper", style="whitegrid", font="serif")
plt.rcParams.update({"font.family": "serif",
    "font.serif": ["DejaVu Serif", "Times New Roman", "Nimbus Roman No9 L", "STIXGeneral"],
    "mathtext.fontset": "dejavuserif", "axes.titleweight": "bold", "grid.color": "#ebebeb"})

# industry-figure case order, top -> bottom
CASES = [("AN\u2013Mix", "technologiemix-risk-neutral"), ("AN\u2013Elec", "fokusstrom-risk-neutral"),
         ("AN\u2013H\u2082", "fokush2-risk-neutral"), ("AN\u2013LowDem", "nachfrageniedrig-risk-neutral"),
         ("AN\u2013HighDem", "hohenachfrage-risk-neutral"), ("AN\u2013ExPol", "aktuellepolitiken-risk-neutral"),
         ("Worst-case mean", "worstcasemean-risk-averse"), ("Worst-case ES", "worstcasetailrisk-risk-averse")]
YEARS = [2030, 2035, 2040, 2045]
PAL = {"Kerosene": "#8A8A8A", "HEFA SAF": "#1BA784", "E-kerosene (PtL)": "#2A78D6", "Hydrogen": "#D6537F",
       "Marine diesel": "#8A8A8A", "LNG": "#C4A000", "Methanol": "#7E57C2",
       "On-board electricity": "#17A2B8", "Biofuel": "#6BB745"}
AV_CARR = ["Kerosene", "HEFA SAF", "E-kerosene (PtL)", "Hydrogen"]
MA_CARR = ["Marine diesel", "LNG", "Methanol", "Biofuel", "On-board electricity"]
SECTORS = [("Passenger aviation", "baseline-passenger-transition", "aviation", AV_CARR),
           ("Air cargo", "baseline-cargo-transition", "aviation", AV_CARR),
           ("Maritime cargo", "baseline-maritime-cargo-transition", "maritime", MA_CARR)]


def energy_by_carrier(prefix, sp, folder, year):
    d = pd.read_csv(f"{OUT}/{prefix}-{folder}/{sp}_energy_emissions.csv")
    d = d[d.year == year]
    p, s = d.primary_energy_consumption, d.secondary_energy_consumption
    pc, sc = d.primary_energy_carrier, d.secondary_energy_carrier
    if sp == "aviation":
        return {"Kerosene": p.where(pc == "kerosene", 0).sum() / 1e9,
                "HEFA SAF": s.sum() / 1e9,
                "E-kerosene (PtL)": d.esaf_energy_consumption.sum() / 1e9,
                "Hydrogen": p.where(pc == "hydrogen", 0).sum() / 1e9}
    return {"Marine diesel": (p.where(pc == "marine_diesel", 0) + s.where(sc == "marine_diesel", 0)).sum() / 1e9,
            "LNG": p.where(pc == "lng", 0).sum() / 1e9,
            "Methanol": p.where(pc == "methanol", 0).sum() / 1e9,
            "Biofuel": s.where(sc == "biofuel", 0).sum() / 1e9,
            "On-board electricity": s.where(sc == "electricity", 0).sum() / 1e9}


fig = plt.figure(figsize=(15.5, 9.2))
gs = gridspec.GridSpec(3, 4, figure=fig, wspace=0.12, hspace=0.30,
                       left=0.11, right=0.985, top=0.90, bottom=0.11)
y = np.arange(len(CASES))
labels_top = [lab for lab, _ in CASES]
for ri, (sname, prefix, sp, carriers) in enumerate(SECTORS):
    xmax = 0
    cell = {}
    for yr in YEARS:
        rows = {lab: energy_by_carrier(prefix, sp, folder, yr) for lab, folder in CASES}
        cell[yr] = rows
        xmax = max(xmax, max(sum(r.values()) for r in rows.values()))
    xmax *= 1.08
    for ci, yr in enumerate(YEARS):
        ax = fig.add_subplot(gs[ri, ci])
        left = np.zeros(len(CASES))
        for c in carriers:
            vals = np.array([cell[yr][lab][c] for lab, _ in CASES])
            if vals.max() <= 1e-6:
                continue
            ax.barh(y, vals, left=left, color=PAL[c], height=0.74, edgecolor="white", linewidth=0.4)
            left += vals
        ax.set_xlim(0, xmax); ax.set_ylim(-0.6, len(CASES) - 0.4); ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
        if ri == 0:
            ax.set_title(str(yr), fontsize=12)
        if ci == 0:
            ax.set_yticks(y); ax.set_yticklabels(labels_top, fontsize=8.5)
        else:
            ax.set_yticks(y); ax.set_yticklabels([])
        if ri == 2:
            ax.set_xlabel("Final energy (TWh/yr)", fontsize=9)
        ax.tick_params(axis="x", labelsize=8)
    # sector row label on the left (read the gridspec cell position; do NOT add an axis)
    p0 = gs[ri, 0].get_position(fig)
    fig.text(0.025, (p0.y0 + p0.y1) / 2, sname, rotation=90, va="center", ha="center",
             fontsize=12, fontweight="bold")

# shared legend (all carriers that appear)
seen = []
for _, _, _, carr in SECTORS:
    for c in carr:
        if c not in seen:
            seen.append(c)
handles = [plt.Rectangle((0, 0), 1, 1, color=PAL[c]) for c in seen]
fig.legend(handles, seen, loc="lower center", ncol=min(len(seen), 5), frameon=False,
           fontsize=9.5, bbox_to_anchor=(0.5, 0.005))
fig.suptitle("Transport final energy demand by carrier, case and year", fontsize=14.5, y=0.965)
for ext in ("png", "pdf"):
    fig.savefig(f"{PAPER}/results_42e_energy_by_carrier_case_year.{ext}",
                bbox_inches="tight", dpi=150 if ext == "png" else None)
plt.close(fig)
print("wrote results_42e_energy_by_carrier_case_year")
