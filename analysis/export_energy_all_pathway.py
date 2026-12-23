#!/usr/bin/env python
"""All-pathway transport energy: each behavioural case run in all six Ariadne worlds, equal weight.

Complements section_42_energy_by_carrier.csv, where each case runs in one world only. Every
case faces the same six worlds here, so a difference between cases is purely behavioural.
Reads data/output/_assess_* (written by run_world_assessment.py --keep-outputs).
Writes analysis/section_42_energy_all_pathway.csv.
"""
import os

import pandas as pd

from transport_energy import CASES, HERE, carriers_by_year

WORLDS = ["aktuellepolitiken", "fokusstrom", "fokusH2", "technologiemix", "hohenachfrage",
          "niedrigenachfrage"]
SECTORS = [("Passenger aviation", "passenger", "aviation"), ("Air cargo", "cargo", "aviation"),
           ("Maritime cargo", "maritime", "maritime")]

rows = []
for name, sect, sp in SECTORS:
    for lab, folder in CASES:
        mean = sum(carriers_by_year(f"_assess_{sect}_{folder.split('-')[0]}__{w}", sp)
                   for w in WORLDS) / len(WORLDS)
        rows += [{"case": lab, "sector": name, "year": yr, "carrier": c,
                  "final_energy_twh": round(mean.loc[yr, c], 4)}
                 for yr in mean.index for c in mean]
df = pd.DataFrame(rows)
df.to_csv(os.path.join(HERE, "section_42_energy_all_pathway.csv"), index=False)
print(f"wrote section_42_energy_all_pathway.csv ({len(df)} rows)")
