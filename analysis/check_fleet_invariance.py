"""Check that each case has the same fleet under all six simulated pathways.

An operator decides on its beliefs, not on the pathway that is simulated, so the fleet of a
case must not depend on that pathway. Compared: number of aircraft or ships by year, operator,
segment and technology, for 3 sectors x 8 cases. Also checked: the run of a case in its own
pathway equals the main run of that case (fleet and energy).

Usage: check_fleet_invariance.py [output folder] [csv for the summary] [csv for the differences]
Exit code 1 if anything differs.
"""
import sys
from pathlib import Path

import pandas as pd

from run_world_assessment import SECTOR, VARIANTS, WORLDS

ROOT = Path(__file__).resolve().parents[1]
FILE = {"passenger": ("aviation", "aircraft_count"), "cargo": ("aviation", "aircraft_count"),
        "maritime": ("maritime", "vessel_count")}
KEY = ["year", "operator_name", "segment", "current_technology"]
OWN = {"fokush2": "fokusH2", "nachfrageniedrig": "niedrigenachfrage",
       "worstcasemean": "aktuellepolitiken", "worstcasetailrisk": "aktuellepolitiken"}


def table(folder: Path, sector: str) -> pd.DataFrame:
    kind, stock = FILE[sector]
    return pd.read_csv(folder / f"{kind}_technology.csv").rename(columns={stock: "n"})


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data/output"
    rows, differences = [], []
    for sector in FILE:
        for variant, risk in VARIANTS:
            runs = {w: table(out / f"_assess_{sector}_{variant}__{w}", sector) for w in WORLDS}
            fleet = pd.DataFrame({w: d.groupby(KEY).n.sum() for w, d in runs.items()}).fillna(0)
            gap = fleet.max(axis=1) - fleet.min(axis=1)
            differences.append(fleet[gap > 0].assign(sector=sector, case=variant).reset_index())
            own = runs[OWN.get(variant, variant)]
            main_run = table(out / SECTOR[sector][0].format(v=variant, r=risk), sector)
            rows.append({"sector": sector, "case": variant, "rows_compared": len(fleet),
                         "units_first_year": int(fleet.iloc[:, 0].groupby("year").sum().iloc[0]),
                         "units_last_year": int(fleet.iloc[:, 0].groupby("year").sum().iloc[-1]),
                         "rows_that_differ": int((gap > 0).sum()), "largest_difference": int(gap.max()),
                         "own_pathway_run_equals_main_run": own.equals(main_run)})
    summary = pd.DataFrame(rows)
    print(summary.to_string(index=False))
    if len(sys.argv) > 2:
        summary.to_csv(sys.argv[2], index=False)
    if len(sys.argv) > 3:
        pd.concat(differences).to_csv(sys.argv[3], index=False)
    bad = int(summary.rows_that_differ.sum())
    print(f"rows compared {summary.rows_compared.sum()}, rows that differ {bad}, "
          f"main runs equal {summary.own_pathway_run_equals_main_run.sum()} of {len(summary)}")
    return int(bad > 0 or not summary.own_pathway_run_equals_main_run.all())


if __name__ == "__main__":
    sys.exit(main())
