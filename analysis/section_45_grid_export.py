#!/usr/bin/env python
"""Section 4.5 grid exports: the full 8-case x 6-pathway grid, re-solved per cell.

Reads data/output/_assess_<sector>_<belief>__<world>/ (the per-world assessment
runs: each cell is the belief's decision rule solved under that world's scenario).
Writes two tidy CSVs to analysis/:
  section_45_fleet_capacity_grid.csv  - case,pathway,year,sector,technology,
                                        capacity_units,capacity_share_pct,is_diagonal
  section_45_electricity_grid.csv     - case,pathway,year,source,electricity_twh,is_diagonal

Capacity weighting: passenger = seats, cargo/maritime = payload_capacity_kg
(units differ by sector; capacity_share_pct is within case x pathway x year x sector).
Electricity accounting: see transport_energy.py.
"""
import os
import pandas as pd

from transport_energy import carriers_by_year, electricity
from transport_energy import family as fam

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE if os.path.isdir(os.path.join(HERE, "data")) else os.path.dirname(HERE)
OUT = os.path.join(ROOT, "data", "output")

BELIEF = [("aktuellepolitiken", "AN-ExPol"), ("fokusstrom", "AN-Elec"), ("fokush2", "AN-H2"),
          ("technologiemix", "AN-Mix"), ("hohenachfrage", "AN-HighDem"),
          ("nachfrageniedrig", "AN-LowDem"), ("worstcasemean", "WC-mean"),
          ("worstcasetailrisk", "WC-ES")]
WORLD = [("aktuellepolitiken", "ExPol"), ("fokusstrom", "Elec"), ("fokusH2", "H2"),
         ("technologiemix", "Mix"), ("hohenachfrage", "HighDem"), ("niedrigenachfrage", "LowDem")]
# belief->believed world label (for the diagonal flag); the two WC cases realise worst-case (ExPol)
DIAG = {"AN-ExPol": "ExPol", "AN-Elec": "Elec", "AN-H2": "H2", "AN-Mix": "Mix",
        "AN-HighDem": "HighDem", "AN-LowDem": "LowDem", "WC-mean": "ExPol", "WC-ES": "ExPol"}

SECT = [("passenger", "aviation", "aircraft_count",
         "baseline-passenger-transition-technologiemix-risk-neutral/aviation_technology_catalog.csv"),
        ("cargo", "aviation", "aircraft_count",
         "baseline-cargo-transition-technologiemix-risk-neutral/aviation_technology_catalog.csv"),
        ("maritime", "maritime", "vessel_count",
         "baseline-maritime-cargo-transition-technologiemix-risk-neutral/maritime_technology_catalog.csv")]


def cap_lookup(rel, kind):
    t = pd.read_csv(os.path.join(ROOT, "data", "input", rel)).drop_duplicates("technology_name")
    v = (t.economy_seats.fillna(0) + t.business_seats.fillna(0) + t.first_class_seats.fillna(0)
         if kind == "passenger" else t.payload_capacity_kg.fillna(0))
    return dict(zip(t.technology_name, v))


def build_fleet():
    rows = []
    for lab, sp, stock, cat in SECT:
        cap = cap_lookup(cat, lab)
        for bf, bl in BELIEF:
            for wf, wl in WORLD:
                d = pd.read_csv(f"{OUT}/_assess_{lab}_{bf}__{wf}/{sp}_technology.csv")
                d["cw"] = d[stock] * d.current_technology.map(cap).fillna(0.0)
                d["fam"] = d.current_technology.map(fam)
                g = d.groupby(["year", "fam"]).cw.sum().reset_index()
                tot = g.groupby("year").cw.transform("sum")
                g["share"] = 100.0 * g.cw / tot
                for _, r in g.iterrows():
                    rows.append({"case": bl, "pathway": wl, "year": int(r.year),
                                 "sector": lab, "technology": r.fam,
                                 "capacity_units": round(float(r.cw), 2),
                                 "capacity_share_pct": round(float(r.share), 4),
                                 "is_diagonal": DIAG[bl] == wl})
    df = pd.DataFrame(rows)
    p = os.path.join(HERE, "section_45_fleet_capacity_grid.csv")
    df.to_csv(p, index=False)
    print("wrote", p, f"({len(df)} rows)")


def build_elec():
    rows = []
    for bf, bl in BELIEF:
        for wf, wl in WORLD:
            pp, cc = (electricity(carriers_by_year(f"_assess_{s}_{bf}__{wf}", "aviation"))
                      for s in ("passenger", "cargo"))
            mm = electricity(carriers_by_year(f"_assess_maritime_{bf}__{wf}", "maritime"))
            src = {"aviation PtL (passenger)": pp.ptl, "aviation PtL (air cargo)": cc.ptl,
                   "aviation hydrogen (electrolysis)": pp.hydrogen + cc.hydrogen,
                   "maritime hydrogen (electrolysis)": mm.hydrogen,
                   "direct charging": pp.direct + cc.direct + mm.direct}
            yrs = sorted(set().union(*[s.index for s in src.values()]))
            for y in yrs:
                tot = 0.0
                for name, s in src.items():
                    v = float(s.get(y, 0.0)); tot += v
                    rows.append({"case": bl, "pathway": wl, "year": int(y), "source": name,
                                 "electricity_twh": round(v, 4), "is_diagonal": DIAG[bl] == wl})
                rows.append({"case": bl, "pathway": wl, "year": int(y), "source": "TOTAL",
                             "electricity_twh": round(tot, 4), "is_diagonal": DIAG[bl] == wl})
    df = pd.DataFrame(rows)
    p = os.path.join(HERE, "section_45_electricity_grid.csv")
    df.to_csv(p, index=False)
    print("wrote", p, f"({len(df)} rows)")


if __name__ == "__main__":
    build_fleet()
    build_elec()
