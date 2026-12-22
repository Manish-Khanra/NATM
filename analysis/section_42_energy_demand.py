#!/usr/bin/env python
"""Section 4.2 (Sectoral Energy Demand) figures.

Reads data/output/<case>/{aviation,maritime}_energy_emissions.csv and writes
three publication figures to docs/paper/:
  results_42a_energy_by_carrier     - final energy (TWh) by carrier, 3 sectors, over time
  results_42b_electricity_by_source - derived electricity (TWh) by source + cross-case envelope
  results_42c_electricity_by_case   - 2050 electricity (TWh) by behavioural case and source

Energy columns are in kWh (=> /1e9 for TWh). Derived electricity efficiencies:
  direct charging 0.95, hydrogen (electrolysis) 0.68, PtL/e-kerosene (FT+electrolysis) 0.48.
These mirror analysis/run_world_assessment.py::electricity_split.
"""
import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = _HERE if os.path.isdir(os.path.join(_HERE, "data")) else os.path.dirname(_HERE)
OUT = os.path.join(ROOT, "data", "output")
PAPER = os.path.join(ROOT, "docs", "paper")
os.makedirs(PAPER, exist_ok=True)

ETA_DIRECT, ETA_H2, ETA_PTL = 0.95, 0.68, 0.48

sns.set_theme(context="paper", style="whitegrid", font="serif")
plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["DejaVu Serif", "Times New Roman", "Nimbus Roman No9 L", "STIXGeneral"],
    "mathtext.fontset": "dejavuserif",
    "axes.titleweight": "normal", "axes.titlesize": 11,
    "grid.color": "#ebebeb",
})

CASES = [("aktuellepolitiken-risk-neutral", "AN–ExPol"),
         ("fokusstrom-risk-neutral", "AN–Elec"),
         ("fokush2-risk-neutral", "AN–H₂"),
         ("technologiemix-risk-neutral", "AN–Mix"),
         ("hohenachfrage-risk-neutral", "AN–HighDem"),
         ("nachfrageniedrig-risk-neutral", "AN–LowDem"),
         ("worstcasemean-risk-averse", "WC-mean"),
         ("worstcasetailrisk-risk-averse", "WC-ES")]
REP = "technologiemix-risk-neutral"  # representative risk-neutral case

CARRIER_COL = {"kerosene": "#8A8A8A", "HEFA SAF": "#1BA784", "e-kerosene": "#2A78D6",
               "hydrogen": "#D6537F", "marine diesel": "#8A8A8A", "LNG": "#C4A000",
               "methanol": "#1B3A6B", "biofuel": "#6BB745", "electricity": "#17A2B8"}
SRC_COL = {"Aviation PtL (passenger)": "#2A78D6", "Aviation PtL (air cargo)": "#7FB0E8",
           "Hydrogen (electrolysis)": "#D6537F", "Maritime direct charging": "#17A2B8"}


def av_frame(prefix, folder):
    d = pd.read_csv(f"{OUT}/{prefix}-{folder}/aviation_energy_emissions.csv")
    p, pc = d.primary_energy_consumption, d.primary_energy_carrier
    g = d.groupby("year")
    f = pd.DataFrame({
        "kerosene": d.assign(x=p.where(pc == "kerosene", 0)).groupby("year").x.sum() / 1e9,
        "HEFA SAF": g.secondary_energy_consumption.sum() / 1e9,
        "e-kerosene": g.esaf_energy_consumption.sum() / 1e9,
        "hydrogen": d.assign(x=p.where(pc == "hydrogen", 0)).groupby("year").x.sum() / 1e9,
    })
    f["elec"] = (d.assign(x=p.where(pc == "hydrogen", 0) / ETA_H2).groupby("year").x.sum()
                 + g.esaf_energy_consumption.sum() / ETA_PTL) / 1e9
    f["elec_ptl"] = g.esaf_energy_consumption.sum() / ETA_PTL / 1e9
    f["elec_h2"] = d.assign(x=p.where(pc == "hydrogen", 0) / ETA_H2).groupby("year").x.sum() / 1e9
    return f


def ma_frame(folder):
    d = pd.read_csv(f"{OUT}/baseline-maritime-cargo-transition-{folder}/maritime_energy_emissions.csv")
    p, pc = d.primary_energy_consumption, d.primary_energy_carrier
    s, sc = d.secondary_energy_consumption, d.secondary_energy_carrier
    f = pd.DataFrame({
        "marine diesel": d.assign(x=p.where(pc == "marine_diesel", 0) + s.where(sc == "marine_diesel", 0)).groupby("year").x.sum() / 1e9,
        "LNG": d.assign(x=p.where(pc == "lng", 0)).groupby("year").x.sum() / 1e9,
        "methanol": d.assign(x=p.where(pc == "methanol", 0)).groupby("year").x.sum() / 1e9,
        "biofuel": d.assign(x=s.where(sc == "biofuel", 0)).groupby("year").x.sum() / 1e9,
        "electricity": d.assign(x=s.where(sc == "electricity", 0)).groupby("year").x.sum() / 1e9,
    })
    f["elec"] = d.assign(x=s.where(sc == "electricity", 0) / ETA_DIRECT).groupby("year").x.sum() / 1e9
    return f


def total_elec(folder):
    pP = av_frame("baseline-passenger-transition", folder)["elec"]
    cP = av_frame("baseline-cargo-transition", folder)["elec"]
    mE = ma_frame(folder)["elec"]
    return pP + cP + mE


# ---------- results_42a : final energy by carrier, 3 sectors ----------
def fig_42a():
    panels = [("Passenger aviation", av_frame("baseline-passenger-transition", REP),
               ["kerosene", "HEFA SAF", "e-kerosene", "hydrogen"]),
              ("Air cargo", av_frame("baseline-cargo-transition", REP),
               ["kerosene", "HEFA SAF", "e-kerosene", "hydrogen"]),
              ("Maritime cargo", ma_frame(REP),
               ["marine diesel", "LNG", "methanol", "biofuel", "electricity"])]
    fig, axes = plt.subplots(1, 3, figsize=(15.6, 4.3), sharey=False)
    for ax, (title, f, carriers) in zip(axes, panels):
        present = [c for c in carriers if f[c].sum() > 1e-6]
        ax.stackplot(f.index.astype(int), [f[c].values for c in present],
                     colors=[CARRIER_COL[c] for c in present], labels=present,
                     edgecolor="white", linewidth=0.2)
        ax.set_title(title); ax.set_xlabel("Year"); ax.set_ylabel("Final energy (TWh/yr)")
        ax.set_xlim(2025, 2050); ax.margins(y=0); ax.grid(axis="x", visible=False)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=min(5, len(present)),
                  fontsize=8, frameon=False, handlelength=1.3, columnspacing=1.0)
    fig.suptitle("Final energy demand by carrier (AN–Mix; near-identical across the ambiguity-neutral cases)",
                 fontsize=12.5, y=1.03)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    for ext in ("png", "pdf"):
        fig.savefig(f"{PAPER}/results_42a_energy_by_carrier.{ext}",
                    bbox_inches="tight", dpi=150 if ext == "png" else None)
    plt.close(fig)


# ---------- results_42b : electricity by source + cross-case envelope ----------
def fig_42b():
    pf = av_frame("baseline-passenger-transition", REP)
    cf = av_frame("baseline-cargo-transition", REP)
    mf = ma_frame(REP)
    yr = pf.index.astype(int)
    stacks = {"Aviation PtL (passenger)": pf["elec_ptl"].values,
              "Aviation PtL (air cargo)": cf["elec_ptl"].values,
              "Hydrogen (electrolysis)": (pf["elec_h2"] + cf["elec_h2"]).values,
              "Maritime direct charging": mf["elec"].values}
    env = pd.DataFrame({lab: total_elec(folder) for folder, lab in CASES})
    fig, ax = plt.subplots(figsize=(8.4, 5.0))
    ax.stackplot(yr, list(stacks.values()), colors=[SRC_COL[k] for k in stacks],
                 labels=list(stacks.keys()), edgecolor="white", linewidth=0.2)
    ax.fill_between(env.index.astype(int), env.min(axis=1), env.max(axis=1),
                    color="#555555", alpha=0.14, zorder=5,
                    label="Across-case range (8 cases)")
    ax.plot(env.index.astype(int), env.max(axis=1), color="#555555", lw=0.8, ls="--", zorder=6)
    ax.plot(env.index.astype(int), env.min(axis=1), color="#555555", lw=0.8, ls="--", zorder=6)
    ax.set_xlim(2025, 2050); ax.set_ylim(0, None); ax.margins(y=0)
    ax.set_xlabel("Year"); ax.set_ylabel("Electricity demand (TWh/yr)")
    ax.set_title("Electricity demand to produce transport fuels, by source "
                 "(areas: AN–Mix; band: min–max across the eight cases)", fontsize=10.5)
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left", fontsize=8.5, frameon=False, handlelength=1.4)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(f"{PAPER}/results_42b_electricity_by_source.{ext}",
                    bbox_inches="tight", dpi=150 if ext == "png" else None)
    plt.close(fig)


# ---------- results_42c : 2050 electricity by case and source ----------
def fig_42c():
    rows = {}
    for folder, lab in CASES:
        pf = av_frame("baseline-passenger-transition", folder)
        cf = av_frame("baseline-cargo-transition", folder)
        mf = ma_frame(folder)
        rows[lab] = {"Aviation PtL (passenger)": pf["elec_ptl"].loc[2050],
                     "Aviation PtL (air cargo)": cf["elec_ptl"].loc[2050],
                     "Hydrogen (electrolysis)": (pf["elec_h2"] + cf["elec_h2"]).loc[2050],
                     "Maritime direct charging": mf["elec"].loc[2050]}
    df = pd.DataFrame(rows).T[list(SRC_COL)]
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    left = np.zeros(len(df))
    y = np.arange(len(df))
    for src in SRC_COL:
        ax.barh(y, df[src].values, left=left, color=SRC_COL[src], label=src,
                height=0.72, edgecolor="white", linewidth=0.5)
        left += df[src].values
    for i, v in enumerate(left):
        ax.text(v + 0.6, i, f"{v:.0f}", va="center", fontsize=8.5, color="#333333")
    ax.set_yticks(y); ax.set_yticklabels(df.index, fontsize=9); ax.invert_yaxis()
    ax.set_xlabel("Electricity demand in 2050 (TWh/yr)"); ax.set_xlim(0, left.max() * 1.1)
    ax.set_title("Transport electricity demand in 2050, by behavioural case and source", fontsize=11)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right", fontsize=8.5, frameon=False, handlelength=1.3)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(f"{PAPER}/results_42c_electricity_by_case.{ext}",
                    bbox_inches="tight", dpi=150 if ext == "png" else None)
    plt.close(fig)


# ---------- results_42d (MAIN) : total transport energy by carrier, case x year ----------
CARRIER_ORDER = ["kerosene", "marine diesel", "LNG", "methanol", "HEFA SAF",
                 "biofuel", "e-kerosene", "hydrogen", "electricity"]
CARRIER_PAL = {"kerosene": "#7A7A7A", "marine diesel": "#B5B5B5", "LNG": "#C4A000",
               "methanol": "#7E57C2", "HEFA SAF": "#1BA784", "biofuel": "#6BB745",
               "e-kerosene": "#2A78D6", "hydrogen": "#D6537F", "electricity": "#17A2B8"}


def carrier_totals(folder):
    """All-transport final energy (TWh) by carrier x year for one case."""
    pf = av_frame("baseline-passenger-transition", folder)
    cf = av_frame("baseline-cargo-transition", folder)
    mf = ma_frame(folder)
    out = pd.DataFrame(index=pf.index)
    out["kerosene"] = pf["kerosene"] + cf["kerosene"]
    out["HEFA SAF"] = pf["HEFA SAF"] + cf["HEFA SAF"]
    out["e-kerosene"] = pf["e-kerosene"] + cf["e-kerosene"]
    out["hydrogen"] = pf["hydrogen"] + cf["hydrogen"]
    for c in ["marine diesel", "LNG", "methanol", "biofuel", "electricity"]:
        out[c] = mf[c]
    return out[CARRIER_ORDER]


def fig_42d():
    years = [2030, 2040, 2050]
    data = {lab: carrier_totals(folder) for folder, lab in CASES}
    order = [lab for _, lab in CASES]
    present = [c for c in CARRIER_ORDER
               if max(data[lab].loc[y, c] for lab in order for y in years) > 0.05]
    fig, axes = plt.subplots(1, len(years), figsize=(16.0, 5.2), sharey=True)
    y = np.arange(len(order))
    for ax, yr in zip(axes, years):
        left = np.zeros(len(order))
        for c in present:
            vals = np.array([data[lab].loc[yr, c] for lab in order])
            ax.barh(y, vals, left=left, color=CARRIER_PAL[c], label=c,
                    height=0.74, edgecolor="white", linewidth=0.4)
            left += vals
        for i, v in enumerate(left):
            ax.text(v + 1.0, i, f"{v:.0f}", va="center", fontsize=8, color="#333333")
        ax.set_title(str(yr)); ax.set_xlabel("Final energy (TWh/yr)")
        ax.set_xlim(0, max(carrier_totals(f).loc[years].sum(axis=1).max() for f, _ in CASES) * 1.12)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(y); axes[0].set_yticklabels(order, fontsize=9); axes[0].invert_yaxis()
    handles, labels = axes[-1].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=len(present), fontsize=8.5,
               frameon=False, bbox_to_anchor=(0.5, -0.02), handlelength=1.3, columnspacing=1.1)
    fig.suptitle("Transport final energy by carrier, across the eight behavioural cases and over time",
                 fontsize=13, y=1.0)
    fig.tight_layout(rect=(0, 0.06, 1, 0.98))
    for ext in ("png", "pdf"):
        fig.savefig(f"{PAPER}/results_42d_carrier_case_year.{ext}",
                    bbox_inches="tight", dpi=150 if ext == "png" else None)
    plt.close(fig)


def export_csv():
    """Tidy CSVs behind every figure/number in Section 4.2."""
    # --- final energy by carrier: case x sector x year x carrier ---
    e_rows = []
    sectors = [("passenger aviation", lambda f: av_frame("baseline-passenger-transition", f),
                ["kerosene", "HEFA SAF", "e-kerosene", "hydrogen"]),
               ("air cargo", lambda f: av_frame("baseline-cargo-transition", f),
                ["kerosene", "HEFA SAF", "e-kerosene", "hydrogen"]),
               ("maritime cargo", lambda f: ma_frame(f),
                ["marine diesel", "LNG", "methanol", "biofuel", "electricity"])]
    for folder, lab in CASES:
        for sname, loader, carriers in sectors:
            fr = loader(folder)
            for yr in fr.index.astype(int):
                for c in carriers:
                    e_rows.append({"case": lab, "sector": sname, "year": int(yr),
                                   "carrier": c, "final_energy_twh": round(float(fr.loc[yr, c]), 4)})
    e = pd.DataFrame(e_rows)
    e_path = os.path.join(_HERE, "section_42_energy_by_carrier.csv")
    e.to_csv(e_path, index=False)

    # --- production electricity by source: case x year x source ---
    el_rows = []
    for folder, lab in CASES:
        pf = av_frame("baseline-passenger-transition", folder)
        cf = av_frame("baseline-cargo-transition", folder)
        mf = ma_frame(folder)
        for yr in pf.index.astype(int):
            vals = {"aviation PtL (passenger)": pf["elec_ptl"].loc[yr],
                    "aviation PtL (air cargo)": cf["elec_ptl"].loc[yr],
                    "hydrogen (electrolysis)": (pf["elec_h2"] + cf["elec_h2"]).loc[yr],
                    "maritime direct charging": mf["elec"].loc[yr]}
            for src, v in vals.items():
                el_rows.append({"case": lab, "year": int(yr), "source": src,
                                "electricity_twh": round(float(v), 4)})
            el_rows.append({"case": lab, "year": int(yr), "source": "TOTAL",
                            "electricity_twh": round(float(sum(vals.values())), 4)})
    el = pd.DataFrame(el_rows)
    el_path = os.path.join(_HERE, "section_42_electricity_demand.csv")
    el.to_csv(el_path, index=False)
    print("wrote", e_path, f"({len(e)} rows)")
    print("wrote", el_path, f"({len(el)} rows)")


if __name__ == "__main__":
    fig_42d(); fig_42a(); fig_42b(); fig_42c()
    export_csv()
    print("wrote results_42a/b/c/d to", PAPER)
