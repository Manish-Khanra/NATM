"""Annual transport demand by sector, segment and Ariadne pathway, 2025-2050, as read by the model.

Reads data/input/ (demand is identical in all eight case folders of a sector) and writes
analysis/annual_demand_by_scenario.csv in billion passenger-km or tonne-km.
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
YEARS = [str(y) for y in range(2025, 2051)]
PATHWAY = {"aktuellepolitiken": "ExPol", "fokusstrom": "Elec", "fokusH2": "H2",
           "technologiemix": "Mix", "hohenachfrage": "HighDem", "niedrigenachfrage": "LowDem"}
SECTOR = {"Passenger aviation": ("passenger", "aviation", "passenger_km_demand", "bn pkm"),
          "Air cargo": ("cargo", "aviation", "freight_tonne_km_demand", "bn tkm"),
          "Shipping": ("maritime-cargo", "maritime", "freight_tonne_km_demand", "bn tkm")}

parts = []
for name, (folder, kind, variable, unit) in SECTOR.items():
    d = pd.read_csv(ROOT / f"data/input/baseline-{folder}-transition-technologiemix-risk-neutral/{kind}_scenario.csv",
                    low_memory=False)
    d = d[(d.variable_name == variable) & d.scenario_id.isin(PATHWAY)]
    d = d.assign(scenario=d.scenario_id.map(PATHWAY)).melt(["segment", "scenario"], YEARS, "year", "value")
    d["value"] /= 1e9
    total = d.groupby(["scenario", "year"], as_index=False).value.sum().assign(segment="total")
    parts.append(pd.concat([total, d]).assign(sector=name, unit=unit))
wide = pd.concat(parts).pivot(index=["sector", "segment", "unit", "year"], columns="scenario", values="value")
wide = wide[list(PATHWAY.values())].round(4).reset_index()
wide.to_csv(ROOT / "analysis/annual_demand_by_scenario.csv", index=False)
print("rows", len(wide))
