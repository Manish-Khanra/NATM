"""Decision-under-each-world assessment (AURIS-style `<case>__<world>`).

For each behavioural decision case, the fleet is operated under each of the six
Ariadne worlds by swapping ``ambiguity_aware_decision.realized_scenario_id``
while keeping the decision belief fixed, re-running the model, and collecting
the realised transport energy/electricity. This mirrors FLEXIMOD/AURIS, whose
``auris_inputs_15min/<sector>/<decision_case>__<world>.csv.zst`` files assess one
fixed decision under every world.

Usage (from repo root):
    python analysis/run_world_assessment.py --sector maritime
    python analysis/run_world_assessment.py --sector passenger
    python analysis/run_world_assessment.py --sector cargo

Writes data/processed/world_assessment/<sector>_demand_by_case_world.csv
(annual energy + electricity by source, per case x world x year), and leaves
no modified case config behind (each config is restored after its run).
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
WORLDS = ["aktuellepolitiken", "fokusstrom", "fokusH2",
          "technologiemix", "hohenachfrage", "niedrigenachfrage"]
VARIANTS = [("aktuellepolitiken", "risk-neutral"), ("fokusstrom", "risk-neutral"),
            ("fokush2", "risk-neutral"), ("technologiemix", "risk-neutral"),
            ("hohenachfrage", "risk-neutral"), ("nachfrageniedrig", "risk-neutral"),
            ("worstcasemean", "risk-averse"), ("worstcasetailrisk", "risk-averse")]
CASE_LABEL = {"aktuellepolitiken": "AktuellePolitiken_risk_neutral",
              "fokusstrom": "FokusStrom_risk_neutral", "fokush2": "FokusH2_risk_neutral",
              "technologiemix": "Technologiemix_risk_neutral",
              "hohenachfrage": "HoheNachfrage_risk_neutral",
              "nachfrageniedrig": "NachfrageNiedrig_risk_neutral",
              "worstcasemean": "WorstCaseMean_risk_averse",
              "worstcasetailrisk": "WorstCaseTailRisk_risk_averse"}
SECTOR = {
    "maritime": ("baseline-maritime-cargo-transition-{v}-{r}", "maritime_technology.csv",
                 "vessel_count", "marine_diesel"),
    "passenger": ("baseline-passenger-transition-{v}-{r}", "aviation_technology.csv",
                  "aircraft_count", "kerosene"),
    "cargo": ("baseline-cargo-transition-{v}-{r}", "aviation_technology.csv",
              "aircraft_count", "kerosene"),
}


def electricity_split(sub: pd.DataFrame) -> tuple[float, float, float]:
    """(direct charging, hydrogen production, synthetic kerosene) in TWh -- the
    same accounting used in section 4.2 / 4.5."""
    p, s = sub["primary_energy_consumption"], sub["secondary_energy_consumption"]
    pc, sc = sub["primary_energy_carrier"], sub["secondary_energy_carrier"]
    direct = ((p.where(pc == "electricity", 0) / 0.95)
              + (s.where(sc == "electricity", 0) / 0.95)).sum() / 1e9
    hydrogen = (p.where(pc == "hydrogen", 0) / 0.68).sum() / 1e9
    # ReFuelEU e-SAF: e-kerosene is recorded in its own column (not the secondary
    # slot, which stays bio-SAF/HEFA). PtL electricity = e-kerosene energy / 0.48.
    if "esaf_energy_consumption" in sub.columns:
        ptl = (pd.to_numeric(sub["esaf_energy_consumption"], errors="coerce").fillna(0.0)
               / 0.48).sum() / 1e9
    else:
        ptl = 0.0
    return direct, hydrogen, ptl


def set_realized_world(config_text: str, world: str) -> str:
    return re.sub(r"(?m)^(\s*realized_scenario_id:\s*).*$", rf"\g<1>{world}", config_text)


def run_case_world(case_dir: str, world: str, out_name: str) -> bool:
    proc = subprocess.run(
        [sys.executable, "run.py", "--case", case_dir,
         "--output-name", out_name, "--no-sqlite"],
        cwd=ROOT, capture_output=True, text=True,
    )
    return proc.returncode == 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sector", choices=list(SECTOR), required=True)
    ap.add_argument("--keep-outputs", action="store_true",
                    help="keep the per-(case,world) output folders (default: remove after reading)")
    args = ap.parse_args()

    pattern, tech_file, count_col, fossil = SECTOR[args.sector]
    out_dir = ROOT / "data" / "processed" / "world_assessment"
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    for variant, risk in VARIANTS:
        case_dir = pattern.format(v=variant, r=risk)
        config = ROOT / "data" / "input" / case_dir / "scenario.yaml"
        if not config.exists():
            print(f"  SKIP (no config): {case_dir}", flush=True)
            continue
        original = config.read_text()
        case_label = CASE_LABEL[variant]
        try:
            for world in WORLDS:
                config.write_text(set_realized_world(original, world))
                out_name = f"_assess_{args.sector}_{variant}__{world}"
                ok = run_case_world(case_dir, world, out_name)
                tag = f"{case_label}__{world}"
                if not ok:
                    print(f"  FAIL {tag}", flush=True)
                    continue
                tech = pd.read_csv(ROOT / "data" / "output" / out_name / tech_file)
                for year, sub in tech.groupby("year"):
                    n = sub[count_col].sum()
                    foss = sub[(sub.primary_energy_carrier == fossil)
                               & (sub.secondary_energy_carrier == "none")][count_col].sum()
                    direct, hydrogen, ptl = electricity_split(sub)
                    rows.append({
                        "decision_case": case_label, "world": world, "sector": args.sector,
                        "year": int(year), "fleet": int(n),
                        "alt_share": round((n - foss) / n, 4) if n else None,
                        "fuel_energy_twh": round((sub.primary_energy_consumption.sum()
                                                  + sub.secondary_energy_consumption.sum()
                                                  + (sub["esaf_energy_consumption"].sum()
                                                     if "esaf_energy_consumption" in sub.columns
                                                     else 0.0)) / 1e9, 4),
                        "elec_direct_twh": round(direct, 4),
                        "elec_hydrogen_twh": round(hydrogen, 4),
                        "elec_synthetic_kerosene_twh": round(ptl, 4),
                        "elec_total_twh": round(direct + hydrogen + ptl, 4),
                    })
                if not args.keep_outputs:
                    shutil.rmtree(ROOT / "data" / "output" / out_name, ignore_errors=True)
                print(f"  done {tag}", flush=True)
        finally:
            config.write_text(original)  # always restore, even on error
            print(f"  restored config: {case_dir}", flush=True)

    df = pd.DataFrame(rows)
    out_csv = out_dir / f"{args.sector}_demand_by_case_world.csv"
    df.to_csv(out_csv, index=False)
    print(f"\nWrote {out_csv}  ({df.decision_case.nunique()} cases x {df.world.nunique()} worlds)")


if __name__ == "__main__":
    main()
