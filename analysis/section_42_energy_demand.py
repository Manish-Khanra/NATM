#!/usr/bin/env python
"""Section 4.2 (Sectoral Energy Demand): figures and CSV exports from the 24 main runs.

Figures (docs/paper/):
  results_42a_energy_by_carrier     - final energy by carrier and sector over time, AN-Mix
  results_42b_electricity_by_source - electricity to supply the fuels, AN-Mix + 8-case range
  results_42c_electricity_by_case   - the same electricity in 2050, by case
  results_42d_carrier_case_year     - final energy by carrier, case and year, all transport
CSVs (analysis/):
  section_42_energy_by_carrier.csv, section_42_electricity_demand.csv
Fuel and electricity accounting: see transport_energy.py.
"""
import os

import numpy as np
import pandas as pd

from transport_energy import (AVIATION_CARRIERS, CARRIER_COLOR, CASES, FIRST_YEAR, HERE, MARITIME_CARRIERS,
                              SECTORS, carriers_by_year, electricity, paper_style, save)

plt = paper_style()
REP = "AN–Mix"
SRC_COL = {"E-kerosene, passenger aviation": "#2A78D6", "E-kerosene, air cargo": "#7FB0E8",
           "Hydrogen, aviation": "#D6537F", "Hydrogen, shipping": "#F0A9C0",
           "Direct charging": "#17A2B8"}
ORDER = ["Kerosene", "Marine diesel", "LNG", "Methanol", "Ammonia", "HEFA SAF", "Biofuel",
         "E-kerosene (PtL)", "Hydrogen", "Electricity"]
LABEL = {"Biofuel": "Ship biofuel"}
CSV_NAME = {"Kerosene": "kerosene", "E-kerosene (PtL)": "e-kerosene", "Hydrogen": "hydrogen",
            "Marine diesel": "marine diesel", "Methanol": "methanol", "Ammonia": "ammonia",
            "Biofuel": "biofuel", "Electricity": "electricity"}

ENERGY = {(lab, name): carriers_by_year(f"{prefix}-{folder}", sp)
          for lab, folder in CASES for name, prefix, sp, _, _ in SECTORS}


def sources(case):
    pax, cargo, ship = (electricity(ENERGY[case, s[0]]) for s in SECTORS)
    return pd.DataFrame({"E-kerosene, passenger aviation": pax.ptl,
                         "E-kerosene, air cargo": cargo.ptl,
                         "Hydrogen, aviation": pax.hydrogen + cargo.hydrogen,
                         "Hydrogen, shipping": ship.hydrogen,
                         "Direct charging": pax.direct + cargo.direct + ship.direct})


ELEC = {lab: sources(lab) for lab, _ in CASES}
USED = [s for s in SRC_COL if max(e[s].max() for e in ELEC.values()) > 1e-6]


def fig_42a():
    fig, axes = plt.subplots(1, 3, figsize=(15.6, 4.3))
    for ax, sector in zip(axes, SECTORS):
        f = ENERGY[REP, sector[0]].loc[FIRST_YEAR:]
        present = [c for c in ORDER if c in f and f[c].max() > 1e-6]
        ax.stackplot(f.index, [f[c] for c in present], colors=[CARRIER_COLOR[c] for c in present],
                     labels=[LABEL.get(c, c) for c in present], edgecolor="white", linewidth=0.4)
        ax.set_title(sector[0]); ax.set_xlabel("Year")
        ax.set_xlim(FIRST_YEAR, 2050); ax.set_xticks(range(FIRST_YEAR, 2051, 5)); ax.margins(y=0); ax.grid(axis="x", visible=False)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=4, fontsize=8.5,
                  frameon=False, handlelength=1.3, columnspacing=1.0)
    axes[0].set_ylabel("Final energy (TWh/yr)")
    fig.suptitle("Final energy demand by carrier and sector (AN–Mix; vertical scales differ)",
                 fontsize=12.5, fontweight="bold", y=1.0)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    save(fig, "results_42a_energy_by_carrier")


def fig_42b():
    f = ELEC[REP].loc[FIRST_YEAR:]
    env = pd.DataFrame({lab: e.sum(axis=1) for lab, e in ELEC.items()}).loc[FIRST_YEAR:]
    fig, ax = plt.subplots(figsize=(8.6, 5.0))
    ax.stackplot(f.index, [f[s] for s in USED], colors=[SRC_COL[s] for s in USED], labels=USED,
                 edgecolor="white", linewidth=0.4)
    ax.fill_between(env.index, env.min(axis=1), env.max(axis=1), color="#555555", alpha=0.16,
                    zorder=5, label="Range of all eight cases")
    for edge in (env.min(axis=1), env.max(axis=1)):
        ax.plot(edge.index, edge, color="#555555", lw=0.8, ls="--", zorder=6)
    ax.set_xlim(FIRST_YEAR, 2050); ax.set_xticks(range(FIRST_YEAR, 2051, 5)); ax.set_ylim(0, None); ax.grid(axis="x", visible=False)
    ax.set_xlabel("Year"); ax.set_ylabel("Electricity demand (TWh/yr)")
    ax.set_title("Electricity needed to supply the transport fuels (areas: AN–Mix)", fontsize=11)
    ax.legend(loc="upper left", fontsize=8.5, frameon=False, handlelength=1.4)
    fig.tight_layout()
    save(fig, "results_42b_electricity_by_source")


def fig_42c():
    df = pd.DataFrame({lab: e.loc[2050] for lab, e in ELEC.items()}).T
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    left, y = np.zeros(len(df)), np.arange(len(df))
    for s in USED:
        ax.barh(y, df[s], left=left, color=SRC_COL[s], label=s, height=0.72, edgecolor="white",
                linewidth=0.8)
        left += df[s].values
    for i, v in enumerate(left):
        ax.text(v + 0.8, i, f"{v:.0f}", va="center", fontsize=9, color="#333333")
    ax.set_yticks(y); ax.set_yticklabels(df.index, fontsize=9); ax.invert_yaxis()
    ax.set_xlabel("Electricity demand in 2050 (TWh/yr)"); ax.set_xlim(0, left.max() * 1.08)
    ax.set_title("Electricity needed to supply the transport fuels in 2050, by case", fontsize=11)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=4, fontsize=8.5, frameon=False,
              handlelength=1.3)
    fig.tight_layout()
    save(fig, "results_42c_electricity_by_case")


def fig_42d():
    years = [2030, 2040, 2050]
    data = {lab: sum(ENERGY[lab, s[0]].reindex(columns=ORDER).fillna(0.0) for s in SECTORS)
            for lab, _ in CASES}
    present = [c for c in ORDER if max(d[c].loc[years].max() for d in data.values()) > 0.05]
    xmax = 1.10 * max(d.loc[years].sum(axis=1).max() for d in data.values())
    fig, axes = plt.subplots(1, 3, figsize=(16.0, 5.0), sharey=True)
    y = np.arange(len(CASES))
    for ax, yr in zip(axes, years):
        left = np.zeros(len(CASES))
        for c in present:
            v = np.array([data[lab].loc[yr, c] for lab, _ in CASES])
            ax.barh(y, v, left=left, color=CARRIER_COLOR[c], label=LABEL.get(c, c), height=0.74,
                    edgecolor="white", linewidth=0.6)
            left += v
        for i, v in enumerate(left):
            ax.text(v + 1.0, i, f"{v:.0f}", va="center", fontsize=8.5, color="#333333")
        ax.set_title(str(yr)); ax.set_xlabel("Final energy (TWh/yr)"); ax.set_xlim(0, xmax)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(y); axes[0].set_yticklabels([c for c, _ in CASES], fontsize=9)
    axes[0].invert_yaxis()
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=len(present),
               fontsize=9, frameon=False, bbox_to_anchor=(0.5, -0.02), handlelength=1.3,
               columnspacing=1.2)
    fig.suptitle("Transport final energy demand by carrier, case and year", fontsize=13,
                 fontweight="bold", y=1.0)
    fig.tight_layout(rect=(0, 0.05, 1, 0.99))
    save(fig, "results_42d_carrier_case_year")


def export_csv():
    short = {"Worst-case mean": "WC-mean", "Worst-case ES": "WC-ES"}  # labels used in these files
    rows = []
    for lab, _ in CASES:
        for name, _, sp, _, _ in SECTORS:
            f = ENERGY[lab, name]
            for c in AVIATION_CARRIERS if sp == "aviation" else MARITIME_CARRIERS:
                rows += [{"case": short.get(lab, lab), "sector": name.lower(), "year": yr,
                          "carrier": CSV_NAME.get(c, c), "final_energy_twh": round(v, 4)}
                         for yr, v in f[c].items()]
    pd.DataFrame(rows).to_csv(os.path.join(HERE, "section_42_energy_by_carrier.csv"), index=False)
    rows = []
    for lab, _ in CASES:
        e = ELEC[lab].assign(TOTAL=ELEC[lab].sum(axis=1))
        rows += [{"case": short.get(lab, lab), "year": yr, "source": s, "electricity_twh": round(e.loc[yr, s], 4)}
                 for yr in e.index for s in e]
    pd.DataFrame(rows).to_csv(os.path.join(HERE, "section_42_electricity_demand.csv"), index=False)
    print("wrote section_42_energy_by_carrier.csv, section_42_electricity_demand.csv")


if __name__ == "__main__":
    fig_42a(); fig_42b(); fig_42c(); fig_42d()
    export_csv()
