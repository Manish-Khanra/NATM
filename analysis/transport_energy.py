"""Shared fuel and electricity accounting for the transport figures and CSV exports.

All scripts of Sections 4.1, 4.2 and 4.5 read model outputs through this module, so that
every fuel is counted in the same way:

  HEFA SAF       = SAF bought with a SAF aircraft (secondary energy)
                   + SAF added to meet the ReFuelEU total minimum (refueleu_saf_consumption)
  e-kerosene     = ReFuelEU synthetic-fuel sub-quota (esaf_energy_consumption)
  ship biofuel   = biofuel added to meet the FuelEU Maritime limit (fueleu_biofuel_consumption)
                   + any voluntary biofuel (secondary energy)

Energies are in kWh in the model outputs and in TWh here.
Electricity needed to supply a fuel: direct charging 0.95, hydrogen 0.68, e-kerosene 0.48.
"""
import os
import re

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "data", "output")
PAPER = os.path.join(ROOT, "docs", "paper")

FIRST_YEAR = 2030  # the study analyses 2030-2050; figures start here, CSV exports keep all years
ETA_DIRECT, ETA_H2, ETA_PTL = 0.95, 0.68, 0.48

AVIATION_CARRIERS = ["Kerosene", "HEFA SAF", "E-kerosene (PtL)", "Hydrogen", "Electricity"]
MARITIME_CARRIERS = ["Marine diesel", "LNG", "Methanol", "Ammonia", "Biofuel", "Hydrogen",
                     "Electricity"]
CARRIER_COLOR = {"Kerosene": "#7A7A7A", "Marine diesel": "#B5B5B5", "LNG": "#C4A000",
                 "Methanol": "#7E57C2", "Ammonia": "#E8711A", "HEFA SAF": "#1BA784",
                 "Biofuel": "#6BB745", "E-kerosene (PtL)": "#2A78D6", "Hydrogen": "#D6537F",
                 "Electricity": "#17A2B8"}

# (label, output-folder suffix), in the order used in the paper
CASES = [("AN–Mix", "technologiemix-risk-neutral"), ("AN–Elec", "fokusstrom-risk-neutral"),
         ("AN–H₂", "fokush2-risk-neutral"), ("AN–LowDem", "nachfrageniedrig-risk-neutral"),
         ("AN–HighDem", "hohenachfrage-risk-neutral"), ("AN–ExPol", "aktuellepolitiken-risk-neutral"),
         ("Worst-case mean", "worstcasemean-risk-averse"),
         ("Worst-case ES", "worstcasetailrisk-risk-averse")]
AN_CASES = [c for c in CASES if c[0].startswith("AN")]
# (name, folder prefix, file prefix, count column, conventional technology)
SECTORS = [("Passenger aviation", "baseline-passenger-transition", "aviation", "aircraft_count",
            "kerosene"),
           ("Air cargo", "baseline-cargo-transition", "aviation", "aircraft_count",
            "kerosene_freight"),
           ("Maritime cargo", "baseline-maritime-cargo-transition", "maritime", "vessel_count",
            "marine_diesel")]


def family(technology):
    """Technology name without its segment suffix."""
    return re.sub(r"_(long|medium|short|deepsea|regional)$", "", str(technology))


def carriers_by_year(folder, sp):
    """Final energy (TWh) by carrier (columns) and year (index) of one output folder."""
    d = pd.read_csv(os.path.join(OUT, folder, f"{sp}_energy_emissions.csv"))
    extra = (["esaf_energy_consumption", "refueleu_saf_consumption"] if sp == "aviation"
             else ["fueleu_biofuel_consumption"])
    missing = [c for c in extra if c not in d]
    if missing:
        raise ValueError(f"{folder}: columns {missing} missing - output of an older model version")
    p, s = d.primary_energy_consumption, d.secondary_energy_consumption.fillna(0.0)
    pc, sc = d.primary_energy_carrier, d.secondary_energy_carrier

    def by_year(x):
        return x.groupby(d.year).sum() / 1e9

    def used(name):
        return by_year(p.where(pc == name, 0.0) + s.where(sc == name, 0.0))

    if sp == "aviation":
        out = pd.DataFrame({
            "Kerosene": used("kerosene"),
            "HEFA SAF": by_year(s.where(sc == "saf", 0.0) + d.refueleu_saf_consumption.fillna(0.0)),
            "E-kerosene (PtL)": by_year(d.esaf_energy_consumption.fillna(0.0)),
            "Hydrogen": used("hydrogen"), "Electricity": used("electricity")})
    else:
        out = pd.DataFrame({
            "Marine diesel": used("marine_diesel"), "LNG": used("lng"),
            "Methanol": used("methanol"), "Ammonia": used("ammonia"),
            "Biofuel": used("biofuel") + by_year(d.fueleu_biofuel_consumption.fillna(0.0)),
            "Hydrogen": used("hydrogen"), "Electricity": used("electricity")})
    total = by_year(p + s + sum(d[c].fillna(0.0) for c in extra))
    if (out.sum(axis=1) - total).abs().max() > 1e-6:
        raise ValueError(f"{folder}: carriers do not add up to total energy")
    out.index = out.index.astype(int)
    return out


def electricity(carriers):
    """Electricity (TWh) needed to supply the carriers, by route."""
    zero = pd.Series(0.0, index=carriers.index)
    return pd.DataFrame({"direct": carriers.get("Electricity", zero) / ETA_DIRECT,
                         "hydrogen": carriers.get("Hydrogen", zero) / ETA_H2,
                         "ptl": carriers.get("E-kerosene (PtL)", zero) / ETA_PTL})


def fleet_share(folder, sp, stock):
    """Fleet share (%) by technology family (columns) and year (index)."""
    d = pd.read_csv(os.path.join(OUT, folder, f"{sp}_technology.csv"))
    piv = (d.assign(f=d.current_technology.map(family))
           .pivot_table(index="year", columns="f", values=stock, aggfunc="sum").fillna(0.0))
    piv.index = piv.index.astype(int)
    return 100.0 * piv.div(piv.sum(axis=1), axis=0)


def conventional_share(folder, sp, stock, conventional):
    """Fleet share (%) of the sector's conventional technology."""
    piv = fleet_share(folder, sp, stock)
    return piv[conventional] if conventional in piv else pd.Series(0.0, index=piv.index)


def paper_style():
    import matplotlib.pyplot as plt
    import seaborn as sns
    sns.set_theme(context="paper", style="whitegrid", font="serif")
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["DejaVu Serif", "Times New Roman", "Nimbus Roman No9 L", "STIXGeneral"],
        "mathtext.fontset": "dejavuserif", "axes.titleweight": "bold", "grid.color": "#ebebeb"})
    return plt


def save(fig, name):
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(PAPER, f"{name}.{ext}"), bbox_inches="tight",
                    dpi=150 if ext == "png" else None)
    print("wrote", name)
