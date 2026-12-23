"""Per-pathway air cargo profiles for ASSUME (corrects the 2026-12-14 delivery).

Source: data/output/_assess_cargo_<case>__<pathway>/. Same expansion function and format
as the passenger profiles. Writes cargo/, manifest.csv, reconciliation.csv, locations.csv
and case_spread.csv next to this script; reads transport_assume/ but never writes to it.
"""
import sys, pathlib
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
ROOT = pathlib.Path("/root/NATM"); sys.path.insert(0, str(ROOT))
from analysis.export_electricity_15min import expand_scenario_to_15min, aviation_quarter_hour_shape
NEW = pathlib.Path(__file__).resolve().parent
OLD = ROOT / "data/processed/transport_assume"
RUNS = ROOT / "data/output"
YEARS = [2030, 2035, 2040, 2045]
W = {"aktuellepolitiken": "ExPol", "fokusstrom": "Elec", "fokusH2": "H2", "technologiemix": "Mix",
     "hohenachfrage": "HighDem", "niedrigenachfrage": "LowDem"}
C = {"aktuellepolitiken": ("AktuellePolitiken_risk_neutral", "AN-ExPol", "aktuellepolitiken"),
     "fokusstrom": ("FokusStrom_risk_neutral", "AN-Elec", "fokusstrom"),
     "fokush2": ("FokusH2_risk_neutral", "AN-H2", "fokusH2"),
     "technologiemix": ("Technologiemix_risk_neutral", "AN-Mix", "technologiemix"),
     "hohenachfrage": ("HoheNachfrage_risk_neutral", "AN-HighDem", "hohenachfrage"),
     "nachfrageniedrig": ("NachfrageNiedrig_risk_neutral", "AN-LowDem", "niedrigenachfrage"),
     "worstcasemean": ("WorstCaseMean_risk_averse", "WC-mean", "aktuellepolitiken"),
     "worstcasetailrisk": ("WorstCaseTailRisk_risk_averse", "WC-ES", "aktuellepolitiken")}
CLS = {"E-kerosene (PtL)": "elec_synthetic_kerosene_twh", "Renewable hydrogen": "elec_hydrogen_twh",
       "Direct electricity (battery)": "elec_direct_twh", "Hybrid propulsion electricity": "elec_direct_twh"}
L2D = {v[1]: v[0] for v in C.values()}; S2W = {v: k for k, v in W.items()}

def annual_from_csv(path):
    """Yearly sums re-read from the written file, plus slot counts."""
    f = pd.read_csv(path); y = f.timestamp.str[:4].astype(int)
    v = f.drop(columns=["scenario", "timestamp"])
    return f, v.groupby(y).sum(), y.value_counts().to_dict()

def cargo_job(a):
    b, w, shape = a; dc = C[b][0]
    f = expand_scenario_to_15min(f"_assess_cargo_{b}__{w}", shape, "aviation")
    f = f[f.timestamp.dt.year.isin(YEARS)].copy(); f.insert(0, "scenario", f"{dc}__{w}")
    f = f.loc[:, [c for c in f if c in ("scenario", "timestamp") or f[c].notna().any()]]
    p = NEW / "cargo" / f"{dc}__{w}.csv.gz"; f.to_csv(p, index=False, compression="gzip")
    g, ann, slots = annual_from_csv(p)
    for y in YEARS: assert slots[y] == (366 if y % 4 == 0 else 365) * 96, (p, y)
    rows = [("cargo", dc, w, y, *c.rsplit(" -- ", 1), ann.loc[y, c]) for y in YEARS for c in ann if ann.loc[y, c] > 0]
    own = None
    if C[b][2] == w:                      # already-correct combination: compare slot by slot
        o = pd.read_csv(OLD / "cargo" / f"{dc}.csv.gz"); o = o[o.timestamp.str[:4].astype(int).isin(YEARS)].reset_index(drop=True)
        cols = sorted((set(o) | set(g)) - {"scenario", "timestamp"})
        x = o.reindex(columns=cols).fillna(0).to_numpy(); z = g.reindex(columns=cols).fillna(0).to_numpy()
        own = (C[b][1], W[w], bool((o.timestamp == g.timestamp).all()), float(np.abs(x - z).max()))
    return rows, own

def old_job(p):
    s = p.parent.name; dc, w = p.name[:-7].split("__"); _, ann, _ = annual_from_csv(p)
    return [(s, dc, w, int(y), *c.rsplit(" -- ", 1), ann.loc[y, c]) for y in ann.index for c in ann if ann.loc[y, c] > 0]

def main():
    shape = aviation_quarter_hour_shape()
    with ProcessPoolExecutor(12) as ex:
        res = list(ex.map(cargo_job, [(b, w, shape) for b in C for w in W]))
        old = sum(ex.map(old_job, sorted([*OLD.glob("passenger/*.gz"), *OLD.glob("maritime/*.gz")])), [])
    cols = ["sector", "decision_case", "world", "year", "location", "carrier", "annual_kWh"]
    man = pd.DataFrame(old + sum((r[0] for r in res), []), columns=cols)
    man.to_csv(NEW / "manifest.csv", index=False)
    print("own-pathway cargo vs 14 Dec files (case, pathway, same timestamps, max slot diff kWh):")
    for r in res:
        if r[1]: print("  ", r[1])
    # reconciliation against annual tables, same case AND same pathway, both directions
    man["carrier_class"] = man.carrier.map(CLS); assert man.carrier_class.notna().all()
    prof = man.groupby(["sector", "decision_case", "world", "year", "carrier_class"]).annual_kWh.sum() / 1e9
    ann = []
    for s in ["passenger", "maritime", "cargo"]:
        t = pd.read_csv(ROOT / f"data/processed/world_assessment/{s}_demand_by_case_world.csv")
        if s == "cargo": t = t[t.year.isin(YEARS)]
        ann.append(t.assign(sector=s).melt(["sector", "decision_case", "world", "year"], sorted(set(CLS.values())), "carrier_class", "v"))
    ann = pd.concat(ann).set_index(prof.index.names).v
    r = pd.concat([prof.rename("twh_profile"), ann.rename("twh_annual")], axis=1).fillna(0)
    r = r[(r != 0).any(axis=1)]; r["abs_diff_twh"] = (r.twh_profile - r.twh_annual).abs()
    r.round(6).reset_index().to_csv(NEW / "reconciliation.csv", index=False)
    print("reconciliation:", len(r), "rows; max diff by sector", r.groupby("sector").abs_diff_twh.max().to_dict())
    # totals against the confirmed grid
    g = pd.read_csv(ROOT / "analysis/section_45_electricity_grid.csv"); g = g[(g.source == "TOTAL") & g.year.isin(YEARS)].copy()
    g["decision_case"] = g.case.map(L2D); g["world"] = g.pathway.map(S2W)
    k = ["decision_case", "world", "year"]
    t = man[man.year.isin(YEARS)].groupby(k).annual_kWh.sum() / 1e9
    j = g.set_index(k).join(t.rename("t")); print("grid cells", len(j), "missing", int(j.t.isna().sum()), "max |profile - grid|", (j.t - j.electricity_twh).abs().max())
    j = j.reset_index()
    sp = j.groupby(["year", "pathway"]).t.agg(["min", "max"]); sp["spread_twh"] = sp["max"] - sp["min"]
    sp.round(4).reset_index().to_csv(NEW / "case_spread.csv", index=False)
    print("spread between cases:\n", sp.spread_twh.unstack().round(3).to_string())
    # previous delivery's wrong construction, for reference
    loc = pd.read_csv(OLD / "locations.csv"); need = set(zip(man.sector, man.location)); have = set(zip(loc.sector, loc.location))
    print("locations missing", need - have, "| no longer used", have - need)
    loc.to_csv(NEW / "locations.csv", index=False)
    print("cargo files", len(list((NEW / "cargo").glob("*.gz"))))

if __name__ == "__main__": main()
