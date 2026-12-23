"""Transport electricity profiles for ASSUME, all sectors, one file per case and pathway.

Source: data/output/_assess_<sector>_<case>__<pathway>/ (runs of 2026-12-23, after the utilisation-factor correction).
Writes the profiles, manifest.csv, reconciliation.csv, case_spread.csv, change_vs_v2.csv,
change_vs_v2_total.csv
and locations.csv next to this script. Earlier deliveries are only read.
"""
import re, sys, pathlib
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
ROOT = pathlib.Path("/root/NATM"); sys.path.insert(0, str(ROOT))
from analysis.export_electricity_15min import (expand_scenario_to_15min,
    aviation_quarter_hour_shape, maritime_quarter_hour_shape)
NEW = pathlib.Path(__file__).resolve().parent
PREV = ROOT / "data/processed/transport_assume_2026-12-22_v2"
W = {"aktuellepolitiken": "ExPol", "fokusstrom": "Elec", "fokusH2": "H2", "technologiemix": "Mix",
     "hohenachfrage": "HighDem", "niedrigenachfrage": "LowDem"}
C = {"aktuellepolitiken": ("AktuellePolitiken_risk_neutral", "AN-ExPol"), "fokusstrom": ("FokusStrom_risk_neutral", "AN-Elec"),
     "fokush2": ("FokusH2_risk_neutral", "AN-H2"), "technologiemix": ("Technologiemix_risk_neutral", "AN-Mix"),
     "hohenachfrage": ("HoheNachfrage_risk_neutral", "AN-HighDem"), "nachfrageniedrig": ("NachfrageNiedrig_risk_neutral", "AN-LowDem"),
     "worstcasemean": ("WorstCaseMean_risk_averse", "WC-mean"), "worstcasetailrisk": ("WorstCaseTailRisk_risk_averse", "WC-ES")}
CLS = {"E-kerosene (PtL)": "elec_synthetic_kerosene_twh", "Renewable hydrogen": "elec_hydrogen_twh",
       "Direct electricity": "elec_direct_twh", "Direct electricity (battery)": "elec_direct_twh",
       "Hybrid propulsion electricity": "elec_direct_twh"}
L2D = {v[1]: v[0] for v in C.values()}; S2W = {v: k for k, v in W.items()}

def job(a):
    s, b, w, shape = a; dc = C[b][0]
    f = expand_scenario_to_15min(f"_assess_{s}_{b}__{w}", shape, "maritime" if s == "maritime" else "aviation")
    if f is None: return [(s, dc, w)], []
    f.insert(0, "scenario", f"{dc}__{w}")
    p = NEW / s / f"{dc}__{w}.csv.gz"; f.to_csv(p, index=False, compression="gzip")
    g = pd.read_csv(p); y = g.timestamp.str[:4].astype(int)          # sums re-read from the written file
    for k, n in y.value_counts().items(): assert n == (366 if k % 4 == 0 else 365) * 96, (p, k, n)
    assert not g.timestamp.duplicated().any()
    v = g.drop(columns=["scenario", "timestamp"]); assert (v.fillna(0) >= 0).all().all()
    ann = v.groupby(y).sum()
    return [], [(s, dc, w, int(k), *c.rsplit(" -- ", 1), ann.loc[k, c]) for k in ann.index for c in ann if ann.loc[k, c] > 0]

def locations(man):
    from openap import nav
    av = pd.read_csv(nav.db_airport); av["icao"] = av.icao.astype(str).str.upper(); av = av.drop_duplicates("icao").set_index("icao")
    r = pd.read_csv(ROOT / "data/processed/maritime/maritime_sea_routes.csv"); pc = {}
    for a in ("from", "to"):
        for t in r[[a + "_port", a + "_lat", a + "_lon"]].dropna().itertuples(index=False): pc.setdefault(str(t[0]).upper(), t[1:])
    old = pd.read_csv(PREV / "locations.csv").set_index(["sector", "location"]); rows = []
    for s, l in sorted(set(zip(man.sector, man.location))):
        if (s, l) in old.index: rows.append(dict(location=l, sector=s, **old.loc[(s, l)].to_dict())); continue
        if s == "maritime":
            lat, lon = pc.get(l.upper(), ("", "")); rows.append(dict(location=l, sector=s, hub_code=l.upper(), icao_or_unlocode="", lat=lat, lon=lon, country="DE" if l.upper() == "BREMEN" else "", name=l))
        else:
            k = re.search(r"\((\w{3,4})\)\s*$", l); k = (k[1] if k else l).upper(); a = av.loc[k] if k in av.index else None
            rows.append(dict(location=l, sector=s, hub_code=k, icao_or_unlocode=k, lat="" if a is None else a.lat, lon="" if a is None else a.lon,
                             country="" if a is None else a.country, name="" if a is None else a["name"]))
    d = pd.DataFrame(rows)[["location", "sector", "hub_code", "icao_or_unlocode", "lat", "lon", "country", "name"]]
    d.to_csv(NEW / "locations.csv", index=False)
    print("locations", len(d), "| new:", [(x.sector, x.location, x.lat, x.lon, x.country) for x in d.itertuples() if (x.sector, x.location) not in old.index],
          "| no longer used:", sorted(set(old.index) - set(zip(d.sector, d.location))))

def main():
    av, ma = aviation_quarter_hour_shape(), maritime_quarter_hour_shape()
    with ProcessPoolExecutor(12) as ex:
        res = list(ex.map(job, [(s, b, w, ma if s == "maritime" else av) for s in ("passenger", "cargo", "maritime") for b in C for w in W]))
    print("without electricity demand:", sum((r[0] for r in res), []))
    man = pd.DataFrame(sum((r[1] for r in res), []), columns=["sector", "decision_case", "world", "year", "location", "carrier", "annual_kWh"])
    man.to_csv(NEW / "manifest.csv", index=False); locations(man)
    man["carrier_class"] = man.carrier.map(CLS); assert man.carrier_class.notna().all()
    print("carriers", man.groupby(["sector", "carrier"]).year.agg(["min", "max"]).to_string())
    prof = man.groupby(["sector", "decision_case", "world", "year", "carrier_class"]).annual_kWh.sum() / 1e9
    ann = pd.concat([pd.read_csv(ROOT / f"data/processed/world_assessment/{s}_demand_by_case_world.csv").assign(sector=s)
                     .melt(["sector", "decision_case", "world", "year"], sorted(set(CLS.values())), "carrier_class", "v")
                     for s in ("passenger", "cargo", "maritime")]).set_index(prof.index.names).v
    r = pd.concat([prof.rename("twh_profile"), ann.rename("twh_annual")], axis=1).fillna(0)
    r = r[(r != 0).any(axis=1)]; r["abs_diff_twh"] = (r.twh_profile - r.twh_annual).abs()
    r.round(6).reset_index().to_csv(NEW / "reconciliation.csv", index=False)
    print("reconciliation", len(r), "rows, max diff", r.groupby("sector").abs_diff_twh.max().to_dict())
    k = ["decision_case", "world", "year"]
    g = pd.read_csv(ROOT / "analysis/section_45_electricity_grid.csv"); g = g[g.source == "TOTAL"].copy()
    g["decision_case"] = g.case.map(L2D); g["world"] = g.pathway.map(S2W)
    j = g.set_index(k).join((man.groupby(k).annual_kWh.sum() / 1e9).rename("t")).reset_index()
    print("grid cells", len(j), "missing", int(j.t.isna().sum()), "max |profile - grid|", (j.t - j.electricity_twh).abs().max())
    sp = j.groupby(["year", "pathway"]).t.agg(["min", "max"]); sp["spread_twh"] = sp["max"] - sp["min"]; sp.round(4).reset_index().to_csv(NEW / "case_spread.csv", index=False)
    Y = [2030, 2035, 2040, 2045, 2050]
    print("spread\n", sp.spread_twh.unstack().loc[Y].round(2).to_string()); print("max\n", sp["max"].unstack().loc[Y].round(1).to_string()); print("min\n", sp["min"].unstack().loc[Y].round(1).to_string())
    o = pd.read_csv(PREV / "manifest.csv"); ks = ["sector"] + k           # change against version 2, all years
    ch = pd.concat([o.groupby(ks).annual_kWh.sum().rename("v2_twh"), man.groupby(ks).annual_kWh.sum().rename("v3_twh")], axis=1).fillna(0) / 1e9
    def add(d): d["change_twh"] = d.v3_twh - d.v2_twh; d["change_pct"] = 100 * d.change_twh / d.v2_twh.where(d.v2_twh > 0); return d
    add(ch).round(4).reset_index().to_csv(NEW / "change_vs_v2.csv", index=False)
    to = add(ch.groupby(k)[["v2_twh", "v3_twh"]].sum()); to.round(4).reset_index().to_csv(NEW / "change_vs_v2_total.csv", index=False)
    print("change by sector, range\n", ch.change_twh.groupby(["sector", "year"]).agg(["min", "max"]).unstack(0).round(3).to_string())
    print("total change by case and pathway\n", to.change_twh.unstack("year")[Y].round(3).to_string())
    print("largest total change", to.change_twh.abs().idxmax(), to.change_twh.abs().max())
    print("files", {s: len(list((NEW / s).glob("*.gz"))) for s in ("passenger", "cargo", "maritime")})

if __name__ == "__main__": main()
