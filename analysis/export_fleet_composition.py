#!/usr/bin/env python
"""Export the transport fleet composition series for verification of the 4.1 figures.

Writes docs/paper/transport_fleet_composition.xlsx with:
  fleet_composition   - sector, case, technology (family), year, count, share_pct
  alt_share_summary   - sector, case, year, alt_share_pct + AN min/max/mean + WC-mean/ES
  notes               - belief construction (epsilon=0.50) and definitions
Also a tidy CSV copy. Fleet-count share, which is what the clustered figures encode.
"""
import os, re
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE if os.path.isdir(os.path.join(HERE, "data")) else os.path.dirname(HERE)
OUT = os.path.join(ROOT, "data", "output")
PAPER = os.path.join(ROOT, "docs", "paper")

def fam(t): return re.sub(r"_(long|medium|short|deepsea|regional)$", "", str(t))

CASES = [("AN-Mix", "technologiemix-risk-neutral"), ("AN-Elec", "fokusstrom-risk-neutral"),
         ("AN-H2", "fokush2-risk-neutral"), ("AN-LowDem", "nachfrageniedrig-risk-neutral"),
         ("AN-HighDem", "hohenachfrage-risk-neutral"), ("AN-ExPol", "aktuellepolitiken-risk-neutral"),
         ("Worst-case mean", "worstcasemean-risk-averse"), ("Worst-case ES", "worstcasetailrisk-risk-averse")]
SECTORS = [("Passenger aviation", "baseline-passenger-transition", "aviation", "aircraft_count", "kerosene"),
           ("Air cargo", "baseline-cargo-transition", "aviation", "aircraft_count", "kerosene_freight"),
           ("Maritime cargo", "baseline-maritime-cargo-transition", "maritime", "vessel_count", "marine_diesel")]

long_rows, alt_rows = [], []
for sname, prefix, sp, stock, conv in SECTORS:
    per_case_alt = {}
    for clab, folder in CASES:
        d = pd.read_csv(f"{OUT}/{prefix}-{folder}/{sp}_technology.csv")
        d["technology"] = d.current_technology.map(fam)
        g = d.groupby(["year", "technology"])[stock].sum().reset_index()
        tot = g.groupby("year")[stock].transform("sum")
        g["share_pct"] = 100.0 * g[stock] / tot
        for _, r in g.iterrows():
            long_rows.append({"sector": sname, "case": clab, "technology": r.technology,
                              "year": int(r.year), "count": round(float(r[stock]), 3),
                              "share_pct": round(float(r.share_pct), 3)})
        yt = d.groupby("year")[stock].sum()
        fo = d[d.technology == conv].groupby("year")[stock].sum().reindex(yt.index).fillna(0)
        per_case_alt[clab] = 100.0 * (1 - fo / yt)
    df = pd.DataFrame(per_case_alt)
    an = df[[c for c, _ in CASES if c.startswith("AN")]]
    for yr in df.index:
        alt_rows.append({"sector": sname, "year": int(yr),
                         "AN_min": round(an.loc[yr].min(), 2), "AN_mean": round(an.loc[yr].mean(), 2),
                         "AN_max": round(an.loc[yr].max(), 2), "AN_spread_pp": round(an.loc[yr].max() - an.loc[yr].min(), 2),
                         "WC_mean": round(df.loc[yr, "Worst-case mean"], 2),
                         "WC_ES": round(df.loc[yr, "Worst-case ES"], 2),
                         **{c.replace("-", "_"): round(df.loc[yr, c], 2) for c, _ in CASES}})

comp = pd.DataFrame(long_rows)
alt = pd.DataFrame(alt_rows)
notes = pd.DataFrame({"field": [
    "metric", "share definition", "alt_share definition", "ambiguity-neutral belief",
    "ambiguity-averse belief", "belief table", "epsilon", "focal weight",
    "realized world (AN)", "realized world (worst-case)", "source"],
    "value": [
    "fleet-count share (aircraft_count / vessel_count), as the clustered figures encode",
    "share_pct = count of that technology family / total fleet in that (sector, case, year)",
    "alt_share_pct = 100 - share of the conventional technology (kerosene / kerosene_freight / marine_diesel). Conventional assets also burn the SAF or biofuel required by law, so this is not a fuel share",
    "single epsilon-contamination profile per case (risk_neutral_belief_set = B_<pathway>): all six pathways positive, focal tilted",
    "the full set of six profiles + robust_metric (worst_case_expected_utility / worst_case_expected_shortfall)",
    "ambiguity_probabilities.csv (identical across all three sectors; matches Chapter 3)",
    "0.50 (half the mass on the focal pathway, half on the common reference)",
    "62.5% (Mix, ExPol; reference p0=0.25) or 56.25% (others; reference p0=0.125)",
    "each AN case realized under its focal pathway (diagonal)",
    "aktuellepolitiken (both worst-case cases)",
    "data/output/baseline-{sector}-{case}/{aviation,maritime}_technology.csv"]})

xlsx = os.path.join(PAPER, "transport_fleet_composition.xlsx")
with pd.ExcelWriter(xlsx, engine="openpyxl") as w:
    comp.to_excel(w, sheet_name="fleet_composition", index=False)
    alt.to_excel(w, sheet_name="alt_share_summary", index=False)
    notes.to_excel(w, sheet_name="notes", index=False)
comp.to_csv(os.path.join(PAPER, "transport_fleet_composition.csv"), index=False)
print("wrote", xlsx, f"({len(comp)} composition rows, {len(alt)} summary rows)")
# echo the reviewer's checkpoints
for s in ["Passenger aviation", "Air cargo", "Maritime cargo"]:
    a = alt[alt.sector == s]
    for yr in [2030, 2045, 2050]:
        r = a[a.year == yr].iloc[0]
        print(f"  {s:18s} {yr}: alt AN {r.AN_min}-{r.AN_max} (mean {r.AN_mean}, spread {r.AN_spread_pp})  WCm {r.WC_mean}")
