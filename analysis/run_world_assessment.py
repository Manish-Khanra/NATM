"""Decision-under-each-world assessment (AURIS-style `<case>__<world>`).

For each behavioural decision case, the fleet is operated under each of the six
Ariadne worlds by swapping ``ambiguity_aware_decision.realized_scenario_id``
while keeping the decision belief fixed, re-running the model, and collecting
the realised transport energy/electricity. This mirrors FLEXIMOD/AURIS, whose
``auris_inputs_15min/<sector>/<decision_case>__<world>.csv.zst`` files assess one
fixed decision under every world.

Usage (from repo root):
    python analysis/run_world_assessment.py --sector maritime passenger cargo
        --workers 30 --keep-outputs

Writes data/processed/world_assessment/<sector>_demand_by_case_world.csv
(annual energy + electricity by source, per case x world x year). alt_share counts
every technology other than conventional kerosene / marine-diesel assets; energy
includes the legal ReFuelEU SAF and FuelEU biofuel top-ups.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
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


def run_case_world(job: tuple[str, str, str]) -> tuple[str, bool]:
    """Run one case under one world from its own temporary config, so that runs can
    go in parallel and the case's scenario.yaml is never touched."""
    case_dir, world, out_name = job
    folder = ROOT / "data" / "input" / case_dir
    config = folder / f".assess_{world}.yaml"
    config.write_text(set_realized_world((folder / "scenario.yaml").read_text(), world))
    details = ROOT / "data" / "output" / out_name
    details.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    try:
        proc = subprocess.run(
            [sys.executable, "-c",
             "import sys; from navaero_transition_model.cli import main; sys.exit(main())", "--config", str(config),
             "--output", str(details / "model_summary.csv"), "--details-dir", str(details)],
            cwd=ROOT, capture_output=True, text=True, env=env,
        )
        if proc.returncode != 0:
            print(proc.stderr[-1500:], flush=True)
        return out_name, proc.returncode == 0
    finally:
        config.unlink(missing_ok=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sector", choices=list(SECTOR), nargs="+", required=True)
    ap.add_argument("--workers", type=int, default=8, help="runs at the same time")
    ap.add_argument("--keep-outputs", action="store_true",
                    help="keep the per-(case,world) output folders (default: remove after reading)")
    args = ap.parse_args()

    out_dir = ROOT / "data" / "processed" / "world_assessment"
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(SECTOR[s][0].format(v=v, r=r), w, f"_assess_{s}_{v}__{w}")
            for s in args.sector for v, r in VARIANTS for w in WORLDS]
    with ThreadPoolExecutor(args.workers) as pool:
        status = dict(pool.map(run_case_world, jobs))
    failed = [name for name, ok in status.items() if not ok]
    if failed:
        raise SystemExit(f"{len(failed)} runs failed: {failed}")

    for sector in args.sector:
        write_summary(sector, out_dir)
        if not args.keep_outputs:
            for name in status:
                if name.startswith(f"_assess_{sector}_"):
                    shutil.rmtree(ROOT / "data" / "output" / name, ignore_errors=True)


def write_summary(sector: str, out_dir: Path) -> None:
    _, tech_file, count_col, conventional = SECTOR[sector]
    fuels = ["primary_energy_consumption", "secondary_energy_consumption",
             "esaf_energy_consumption", "refueleu_saf_consumption",
             "fueleu_biofuel_consumption"]
    rows: list[dict] = []
    for variant, _ in VARIANTS:
        for world in WORLDS:
            tech = pd.read_csv(ROOT / "data" / "output" / f"_assess_{sector}_{variant}__{world}"
                               / tech_file)
            for year, sub in tech.groupby("year"):
                n = sub[count_col].sum()
                conv = sub[sub.current_technology.str.startswith(conventional)][count_col].sum()
                direct, hydrogen, ptl = electricity_split(sub)
                rows.append({
                    "decision_case": CASE_LABEL[variant], "world": world, "sector": sector,
                    "year": int(year), "fleet": int(n),
                    "alt_share": round((n - conv) / n, 4) if n else None,
                    "fuel_energy_twh": round(sum(sub[c].sum() for c in fuels
                                                 if c in sub.columns) / 1e9, 4),
                    "mandated_biofuel_twh": round(sum(sub[c].sum() for c in fuels[3:]
                                                      if c in sub.columns) / 1e9, 4),
                    "elec_direct_twh": round(direct, 4),
                    "elec_hydrogen_twh": round(hydrogen, 4),
                    "elec_synthetic_kerosene_twh": round(ptl, 4),
                    "elec_total_twh": round(direct + hydrogen + ptl, 4),
                })
    df = pd.DataFrame(rows)
    out_csv = out_dir / f"{sector}_demand_by_case_world.csv"
    df.to_csv(out_csv, index=False)
    print(f"Wrote {out_csv}  ({df.decision_case.nunique()} cases x {df.world.nunique()} worlds)")


if __name__ == "__main__":
    main()
