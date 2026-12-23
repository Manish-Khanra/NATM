#!/usr/bin/env python
"""Section 4.1 overview figures, read from the 24 main runs in data/output/.

  results_41a_alternative_share       - share of alternative technology over time, 8 cases
  results_41b_fleet_composition_2050  - technology composition in 2050, by case
  results_41c_fleet_composition       - technology composition over time, AN-Mix

"Alternative" means any technology other than the sector's conventional one (kerosene
aircraft, marine-diesel ships). It is a statement about the asset, not the fuel: by law,
conventional assets also burn a rising share of SAF or biofuel.
"""
import pandas as pd

from transport_energy import CASES, FIRST_YEAR, SECTORS, conventional_share, fleet_share, paper_style, save

plt = paper_style()
CASE_COLOR = {"AN–ExPol": "#0072B2", "AN–Elec": "#E69F00", "AN–H₂": "#009E73", "AN–Mix": "#CC79A7",
              "AN–HighDem": "#D55E00", "AN–LowDem": "#56B4E9",
              "Worst-case mean": "#000000", "Worst-case ES": "#6A6A6A"}
FAMILIES = {
    "Passenger aviation": [("kerosene", "Kerosene aircraft", "#8A8A8A"),
                           ("efficient_turbofan", "Efficient turbofan", "#C4A000"),
                           ("drop_in_saf", "SAF aircraft", "#1BA784"),
                           ("hydrogen", "Hydrogen aircraft", "#D6537F")],
    "Air cargo": [("kerosene_freight", "Kerosene freighter", "#8A8A8A"),
                  ("drop_in_saf_freight", "SAF freighter", "#1BA784"),
                  ("hydrogen_freight", "Hydrogen freighter", "#D6537F")],
    "Maritime cargo": [("marine_diesel", "Marine-diesel ship", "#8A8A8A"), ("lng", "LNG ship", "#C4A000"),
                       ("hydrogen", "Hydrogen ship", "#D6537F")]}


def shares(sector, folder):
    name, prefix, sp, stock, _ = sector
    piv = fleet_share(f"{prefix}-{folder}", sp, stock)
    unknown = set(piv.columns[piv.max() > 0]) - {f for f, _, _ in FAMILIES[name]}
    if unknown:
        raise ValueError(f"{name} {folder}: technologies without a colour: {unknown}")
    return piv.reindex(columns=[f for f, _, _ in FAMILIES[name]]).fillna(0.0)


def fig_41a():
    fig, axes = plt.subplots(1, 3, figsize=(15.6, 4.3))
    for ax, (name, prefix, sp, stock, conv) in zip(axes, SECTORS):
        for lab, folder in CASES:
            y = 100.0 - conventional_share(f"{prefix}-{folder}", sp, stock, conv).loc[FIRST_YEAR:]
            ax.plot(y.index, y, lw=1.9, color=CASE_COLOR[lab], label=lab, marker="o", ms=2.5,
                    ls={"Worst-case mean": "--", "Worst-case ES": ":"}.get(lab, "-"))
        ax.set_title(name); ax.set_xlabel("Year"); ax.set_ylim(-3, 103); ax.set_xticks(range(FIRST_YEAR, 2051, 5))
    axes[0].set_ylabel("Alternative technology, share of fleet (%)")
    fig.legend(*axes[0].get_legend_handles_labels(), ncol=8, loc="lower center", frameon=False,
               bbox_to_anchor=(0.5, -0.05), fontsize=9)
    fig.suptitle("Fleet share of alternative technology, 2030–2050", fontsize=13,
                 fontweight="bold", y=1.02)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    save(fig, "results_41a_alternative_share")


def fig_41b():
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.8), sharey=True)
    for ax, sector in zip(axes, SECTORS):
        piv = pd.DataFrame({lab: shares(sector, folder).loc[2050] for lab, folder in CASES}).T
        left = pd.Series(0.0, index=piv.index)
        for fam, lab, col in FAMILIES[sector[0]]:
            ax.barh(range(len(piv)), piv[fam], left=left, color=col, label=lab, height=0.74,
                    edgecolor="white", linewidth=0.8)
            for i, (v, l) in enumerate(zip(piv[fam], left)):
                if v >= 7:
                    ax.text(l + v / 2, i, f"{v:.0f}", ha="center", va="center", fontsize=8.5,
                            color="white" if col != "#C4A000" else "#222222")
            left += piv[fam]
        ax.set_yticks(range(len(piv))); ax.set_yticklabels(piv.index, fontsize=9)
        ax.set_xlim(0, 100); ax.set_xlabel("Share of fleet in 2050 (%)"); ax.set_title(sector[0])
        ax.grid(axis="y", visible=False)
        ax.legend(fontsize=8.5, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.14), frameon=False)
    axes[0].invert_yaxis()
    fig.suptitle("Fleet technology composition in 2050, by behavioural case", fontsize=13,
                 fontweight="bold", y=1.0)
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    save(fig, "results_41b_fleet_composition_2050")


def fig_41c():
    fig, axes = plt.subplots(1, 3, figsize=(15.6, 4.4))
    for ax, sector in zip(axes, SECTORS):
        piv = shares(sector, "technologiemix-risk-neutral").loc[FIRST_YEAR:]
        fams = [f for f in FAMILIES[sector[0]] if piv[f[0]].max() > 0]
        ax.stackplot(piv.index, [piv[f] for f, _, _ in fams], colors=[c for _, _, c in fams],
                     labels=[l for _, l, _ in fams], edgecolor="white", linewidth=0.4)
        ax.set_title(sector[0]); ax.set_xlabel("Year")
        ax.set_xlim(FIRST_YEAR, 2050); ax.set_xticks(range(FIRST_YEAR, 2051, 5)); ax.set_ylim(0, 100); ax.grid(axis="x", visible=False)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=2, fontsize=8.5, frameon=False)
    axes[0].set_ylabel("Share of fleet (%)")
    fig.suptitle("Fleet technology composition over time (AN–Mix)", fontsize=13,
                 fontweight="bold", y=1.0)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    save(fig, "results_41c_fleet_composition")


if __name__ == "__main__":
    fig_41a(); fig_41b(); fig_41c()
