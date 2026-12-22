#!/usr/bin/env python
"""All-pathway (behavioural) transport energy: each case's realised fleet evaluated
across all six Ariadne worlds at equal weight (the Section 4.1 convention), from the
_assess grid. Complements the per-case (diagonal) section_42_energy_by_carrier.csv.
Under this convention a difference between cases is purely behavioural (fleet), with
the realised-pathway activity+mandate averaged out.

Writes analysis/section_42_energy_all_pathway.csv (case, sector, year, carrier, final_energy_twh).
"""
import os
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE if os.path.isdir(os.path.join(HERE, "data")) else os.path.dirname(HERE)
OUT = os.path.join(ROOT, "data", "output")

BELIEF = [("AN\u2013Mix", "technologiemix"), ("AN\u2013Elec", "fokusstrom"), ("AN\u2013H\u2082", "fokush2"),
          ("AN\u2013LowDem", "nachfrageniedrig"), ("AN\u2013HighDem", "hohenachfrage"),
          ("AN\u2013ExPol", "aktuellepolitiken"), ("Worst-case mean", "worstcasemean"),
          ("Worst-case ES", "worstcasetailrisk")]
WORLDS = ["aktuellepolitiken", "fokusstrom", "fokusH2", "technologiemix", "hohenachfrage", "niedrigenachfrage"]
SECTORS = [("Passenger aviation", "passenger", "aviation"),
           ("Air cargo", "cargo", "aviation"),
           ("Maritime cargo", "maritime", "maritime")]


def carriers(sp, folder):
    d = pd.read_csv(f"{OUT}/{folder}/{sp}_energy_emissions.csv")
    p, s = d.primary_energy_consumption, d.secondary_energy_consumption
    pc, sc = d.primary_energy_carrier, d.secondary_energy_carrier
    g = d.groupby("year")
    if sp == "aviation":
        out = pd.DataFrame({
            "Kerosene": d.assign(x=p.where(pc == "kerosene", 0)).groupby("year").x.sum(),
            "HEFA SAF": g.secondary_energy_consumption.sum(),
            "E-kerosene (PtL)": g.esaf_energy_consumption.sum(),
            "Hydrogen": d.assign(x=p.where(pc == "hydrogen", 0)).groupby("year").x.sum()}) / 1e9
    else:
        out = pd.DataFrame({
            "Marine diesel": d.assign(x=p.where(pc == "marine_diesel", 0) + s.where(sc == "marine_diesel", 0)).groupby("year").x.sum(),
            "LNG": d.assign(x=p.where(pc == "lng", 0)).groupby("year").x.sum(),
            "Methanol": d.assign(x=p.where(pc == "methanol", 0)).groupby("year").x.sum(),
            "Biofuel": d.assign(x=s.where(sc == "biofuel", 0)).groupby("year").x.sum(),
            "On-board electricity": d.assign(x=s.where(sc == "electricity", 0)).groupby("year").x.sum()}) / 1e9
    return out


rows = []
for sname, sect, sp in SECTORS:
    for clab, belief in BELIEF:
        frames = [carriers(sp, f"_assess_{sect}_{belief}__{w}") for w in WORLDS]
        idx = frames[0].index
        mean = sum(f.reindex(idx).fillna(0.0) for f in frames) / len(frames)   # equal-weight over 6 worlds
        for yr in mean.index.astype(int):
            for carr in mean.columns:
                rows.append({"case": clab, "sector": sname, "year": int(yr),
                             "carrier": carr, "final_energy_twh": round(float(mean.loc[yr, carr]), 4)})
df = pd.DataFrame(rows)
p = os.path.join(HERE, "section_42_energy_all_pathway.csv")
df.to_csv(p, index=False)
print("wrote", p, f"({len(df)} rows)")
# headline: behavioural e-kero spread at 2045 (passenger) under all-pathway
pax = df[(df.sector == "Passenger aviation") & (df.year == 2045)]
tot = pax.groupby("case").final_energy_twh.sum()
ek = pax[pax.carrier == "E-kerosene (PtL)"].set_index("case").final_energy_twh
sh = (100 * ek / tot)
print(f"all-pathway passenger 2045 e-kerosene share: {sh.min():.1f}-{sh.max():.1f}% (spread {sh.max()-sh.min():.1f}pp); total {tot.min():.1f}-{tot.max():.1f} TWh")
