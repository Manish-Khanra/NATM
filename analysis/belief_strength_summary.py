"""Do the transport investment decisions depend on the belief strength epsilon?

A belief gives its favoured pathway the probability (1 - eps) * base + eps and every other pathway
(1 - eps) * base; the main results use eps = 0.50. The runs with eps = 0.30, 0.50 (control) and
0.70 were made with this model and its current inputs by run_transport.py in the folder RUNS.
Only the probability table differs. Counted: 2030 to 2050.

Usage (repo root): python analysis/belief_strength_summary.py
Writes analysis/belief_strength/*.csv
"""
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from transport_energy import FIRST_YEAR

ROOT = Path(__file__).resolve().parents[1]
RUNS = Path("/root/auris-model/data/output/belief_strength_sensitivity_20261225")
OUT = ROOT / "analysis/belief_strength"
CASES = {"AN-Mix": "technologiemix-risk-neutral", "AN-Elec": "fokusstrom-risk-neutral",
         "AN-H2": "fokush2-risk-neutral", "AN-LowDem": "nachfrageniedrig-risk-neutral",
         "AN-HighDem": "hohenachfrage-risk-neutral", "AN-ExPol": "aktuellepolitiken-risk-neutral",
         "WC-mean": "worstcasemean-risk-averse", "WC-ES": "worstcasetailrisk-risk-averse"}
SECTORS = {"passenger": ("passenger", "aircraft_id"), "cargo": ("cargo", "aircraft_id"),
           "maritime": ("maritime-cargo", "vessel_id")}
EPS = (0.3, 0.5, 0.7)
CONVENTIONAL = ("kerosene", "marine_diesel")


def family(name: str) -> str:
    return re.sub(r"_(long|medium|short|deepsea|regional)$", "", name)


def fleet(folder: Path, idc: str) -> pd.DataFrame:
    f = pd.read_csv(folder / "aircraft.csv", low_memory=False,
                    usecols=["year", "operator_name", idc, "current_technology"])
    f["asset"] = f.operator_name + "|" + f[idc].astype(str)
    f["tech"] = f.current_technology.map(family)
    return f[["year", "asset", "tech"]].sort_values(["asset", "year"], ignore_index=True)


def load(key):
    sector, eps, case = key
    name, idc = SECTORS[sector]
    folder = f"baseline-{name}-transition-{CASES[case]}"
    run = RUNS / f"epsilon_{eps:.2f}/transport/data/output" / folder
    if not (run / "complete").exists():
        raise SystemExit(f"not finished: {run}")
    f = fleet(run, idc)
    same = f.equals(fleet(ROOT / "data/output" / folder, idc)) if eps == 0.5 else None
    return key, f[f.year >= FIRST_YEAR], same


def main():
    OUT.mkdir(exist_ok=True)
    keys = [(s, e, c) for s in SECTORS for e in EPS for c in CASES]
    with ProcessPoolExecutor(6) as pool:
        data = list(pool.map(load, keys))
    control = [k for k, _, same in data if same is False]
    print("control eps 0.50 equals the main results:", "yes, all 24" if not control else f"NO: {control}")
    data = {k: f for k, f, _ in data}
    comp, agree, changed = [], [], []
    an = [c for c in CASES if c.startswith("AN")]
    groups = {"six AN cases": an, "five AN cases without AN-ExPol": an[:5], "all eight cases": list(CASES)}
    for s in SECTORS:
        wide = {}
        for e in EPS:
            for c in CASES:
                f = data[s, e, c]
                for (y, t), n in f.groupby(["year", "tech"]).size().items():
                    comp.append((s, e, c, y, t, n))
            wide[e] = pd.DataFrame({c: data[s, e, c].set_index(["asset", "year"]).tech for c in CASES})
            for g, cs in groups.items():
                w = wide[e][cs].dropna()
                same = w.nunique(axis=1).eq(1)
                every = same.groupby(level=0).all()
                y = same.groupby(level=1).mean() * 100
                agree.append((s, e, g, len(every), int(every.sum()), round(every.mean() * 100, 1),
                              *(round(y[k], 1) for k in (2035, 2040, 2045, 2050)), round(y.mean(), 1)))
        for e in (0.3, 0.7):
            for c in CASES:
                a = pd.concat([wide[0.5][c], wide[e][c]], axis=1, keys=["main", "new"]).dropna(how="all")
                diff = a.main.fillna("-") != a.new.fillna("-")
                n = a.xs(2050, level=1)
                changed.append((s, e, c, len(n), int(diff.groupby(level=0).any().sum()),
                                int(diff.xs(2050, level=1).sum())))
    comp = pd.DataFrame(comp, columns="sector eps case year technology assets".split())
    share = comp.assign(alt=comp.assets.where(~comp.technology.str.startswith(CONVENTIONAL), 0)).groupby(
        ["sector", "eps", "case", "year"])[["alt", "assets"]].sum()
    share = (share.alt / share.assets * 100).round(1).rename("alternative_share_pct").reset_index()
    agree = pd.DataFrame(agree, columns=["sector", "eps", "cases", "assets", "same_in_every_year",
                                         "same_in_every_year_pct", "same_2035_pct", "same_2040_pct",
                                         "same_2045_pct", "same_2050_pct", "same_mean_2030_2050_pct"])
    changed = pd.DataFrame(changed, columns=["sector", "eps", "case", "assets_2050",
                                             "assets_that_differ_from_main_in_any_year", "differ_in_2050"])
    for name, d in {"fleet_by_technology": comp, "alternative_share": share,
                    "agreement_between_cases": agree, "change_against_main": changed}.items():
        d.to_csv(OUT / f"{name}.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 50)
    print(agree.to_string(index=False))
    print(changed.pivot(index=["sector", "case"], columns="eps").drop(columns="assets_2050").reindex(list(CASES), level=1))
    print(comp[comp.year == 2050].pivot_table(index=["sector", "technology", "eps"], columns="case",
                                              values="assets", fill_value=0)[list(CASES)].astype(int).to_string())
    print(share[share.year.isin([2030, 2035, 2040, 2045])].pivot_table(
        index=["sector", "year", "eps"], columns="case", values="alternative_share_pct")[list(CASES)].to_string())


if __name__ == "__main__":
    main()
