"""Per-event 15-minute fuel-uptake export (aviation and maritime).

Places each asset's annual electricity-equivalent fuel uptake at its REAL
movement events, rather than spreading it with a repeating weekly pattern:

  * aviation  -- each aircraft's departure events (origin airport, ``firstSeen``
    time), energy-weighted by the flight's fuel burn;
  * maritime  -- each vessel's port visits (port, visit ``start`` time), one
    charging event per visit.

Conventions (agreed):
  1. Uptake is booked at DEPARTURE / PORT ARRIVAL.
  2. Observed events (one real year) are laid onto a target simulation year by
     WEEKDAY alignment (both anchored to a Monday), matching the weekly rhythm
     of electricity prices.
  3. New assets (no real movement history) borrow their HUB's existing-fleet
     15-minute pattern.

Electricity-equivalent uses the section 4.2 accounting (e-kerosene / 0.48,
hydrogen / 0.68, direct/battery electricity / 0.95). Output: 15-min electricity
(MWh) per airport/port, for each requested simulation year of one case.

Run:  python analysis/export_fuel_uptake_15min.py --sector aviation --case <dir> --years 2040
      python analysis/export_fuel_uptake_15min.py --sector maritime --case <dir> --years 2040
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SLOTS_PER_YEAR = 365 * 96


# --------------------------------------------------------------------------- #
# Sector-specific event tables: id, location, event timestamp, weight          #
# --------------------------------------------------------------------------- #
def aviation_events() -> pd.DataFrame:
    matched = ROOT / "data" / "archive" / "registration_matching" / "opensky_real_flights_matched.csv"
    fuel = ROOT / "data" / "processed" / "aviation" / "openap_flight_fuel_emissions.csv"
    m = pd.read_csv(matched, usecols=["icao24", "firstSeen", "estDepartureAirport", "callsign"])
    m["ts"] = pd.to_datetime(m["firstSeen"], unit="s", utc=True)
    m["date"] = m["ts"].dt.strftime("%Y-%m-%d")
    fu = pd.read_csv(fuel, usecols=["aircraft_id", "origin", "flight_id", "date", "energy_mwh"])
    ev = m.merge(fu, left_on=["icao24", "estDepartureAirport", "callsign", "date"],
                 right_on=["aircraft_id", "origin", "flight_id", "date"], how="inner")
    return ev.rename(columns={"icao24": "asset", "estDepartureAirport": "location",
                              "energy_mwh": "weight"})[["asset", "location", "ts", "weight"]]


def maritime_events() -> pd.DataFrame:
    visits = ROOT / "data" / "archive" / "maritime" / "AIS" / "gfw_port_visits_2024.csv"
    v = pd.read_csv(visits, usecols=["imo", "port_name", "start"])
    v = v[v.port_name.notna()].copy()
    v["ts"] = pd.to_datetime(v["start"], utc=True, errors="coerce")
    v = v[v.ts.notna()]
    v["asset"] = v["imo"].astype("Int64").astype(str)
    v["weight"] = 1.0  # one charging event per port visit
    return v.rename(columns={"port_name": "location"})[["asset", "location", "ts", "weight"]]


# --------------------------------------------------------------------------- #
# Sector-specific per-asset annual electricity (MWh), keyed by the same id      #
# --------------------------------------------------------------------------- #
def aviation_asset_electricity(aircraft_csv: Path, year: int) -> pd.DataFrame:
    a = pd.read_csv(aircraft_csv, usecols=[
        "year", "icao24", "main_hub_base", "primary_energy_carrier", "secondary_energy_carrier",
        "primary_energy_consumption", "secondary_energy_consumption"])
    a = a[a.year == year].copy()
    p, s = a.primary_energy_consumption, a.secondary_energy_consumption
    pc, sc = a.primary_energy_carrier, a.secondary_energy_carrier
    elec_kwh = (s.where(sc == "e_kerosene", 0) / 0.48 + p.where(pc == "hydrogen", 0) / 0.68
                + p.where(pc == "electricity", 0) / 0.95 + s.where(sc == "electricity", 0) / 0.95)
    return pd.DataFrame({"asset": a.icao24.astype(str), "hub": a.main_hub_base,
                         "elec_mwh": elec_kwh / 1e3})


def maritime_asset_electricity(aircraft_csv: Path, year: int) -> pd.DataFrame:
    a = pd.read_csv(aircraft_csv, usecols=[
        "year", "imo", "main_hub", "primary_energy_carrier", "secondary_energy_carrier",
        "primary_energy_consumption", "secondary_energy_consumption"])
    a = a[a.year == year].copy()
    p, s = a.primary_energy_consumption, a.secondary_energy_consumption
    pc, sc = a.primary_energy_carrier, a.secondary_energy_carrier
    elec_kwh = (p.where(pc == "electricity", 0) / 0.95 + s.where(sc == "electricity", 0) / 0.95)
    return pd.DataFrame({"asset": a.imo.astype("Int64").astype(str), "hub": a.main_hub,
                         "elec_mwh": elec_kwh / 1e3})


SECTORS = {
    "aviation": (aviation_events, aviation_asset_electricity),
    "maritime": (maritime_events, maritime_asset_electricity),
}


def year_slot(ts: pd.Series, year: int, ref_obs: pd.Timestamp) -> np.ndarray:
    """15-min slot-of-year (0..35039), weekday-aligned to `year` (both anchored
    to the Monday on/before their respective reference dates)."""
    jan1 = pd.Timestamp(year=year, month=1, day=1, tz="UTC")
    ref_y = jan1 - pd.Timedelta(days=int(jan1.dayofweek))
    days_from_ref = (ts.dt.normalize() - ref_obs).dt.days
    target = ref_y + pd.to_timedelta(days_from_ref, unit="D")
    doy = (target - jan1).dt.days % 365
    tod = ts.dt.hour * 4 + ts.dt.minute // 15
    return (doy * 96 + tod).to_numpy()


def export_case(sector: str, case_dir: str, years: list[int]) -> None:
    events_fn, elec_fn = SECTORS[sector]
    aircraft_csv = ROOT / "data" / "output" / case_dir / "aircraft.csv"
    out_dir = ROOT / "data" / "processed" / "fuel_uptake_15min"
    out_dir.mkdir(parents=True, exist_ok=True)

    events = events_fn()
    events["asset"] = events["asset"].astype(str)
    events["w"] = events.groupby("asset").weight.transform(lambda x: x / x.sum())
    ref_obs = events.ts.min().normalize()
    ref_obs -= pd.Timedelta(days=int(ref_obs.dayofweek))
    real_assets = set(events.asset.unique())

    for year in years:
        aelec = elec_fn(aircraft_csv, year)
        aelec = aelec[aelec.elec_mwh > 0]
        if aelec.empty:
            print(f"{case_dir} {year}: no electricity-using assets; skipped")
            continue
        slots = year_slot(events.ts, year, ref_obs)
        events_y = events.assign(slot=slots)
        per_loc: dict[str, np.ndarray] = {}

        real = aelec[aelec.asset.isin(real_assets)]
        new = aelec[~aelec.asset.isin(real_assets)]

        # (1) assets with real movements -> their own events
        ev = events_y.merge(real[["asset", "elec_mwh"]], on="asset", how="inner")
        ev["e"] = ev.w * ev.elec_mwh
        for location, g in ev.groupby("location"):
            per_loc.setdefault(location, np.zeros(SLOTS_PER_YEAR))
            np.add.at(per_loc[location], g.slot.to_numpy(), g.e.to_numpy())

        # (2) new assets -> their hub's existing-fleet pattern
        for hub, g in new.groupby("hub"):
            pat = events_y[events_y["location"] == hub]
            if pat.empty:
                pat = events_y
            shape = np.zeros(SLOTS_PER_YEAR)
            np.add.at(shape, pat.slot.to_numpy(), pat.weight.to_numpy())
            if shape.sum() == 0:
                continue
            per_loc.setdefault(str(hub), np.zeros(SLOTS_PER_YEAR))
            per_loc[str(hub)] += shape / shape.sum() * g.elec_mwh.sum()

        idx = pd.date_range(pd.Timestamp(year=year, month=1, day=1, tz="UTC"),
                            periods=SLOTS_PER_YEAR, freq="15min", name="timestamp")
        wide = pd.DataFrame({loc: v for loc, v in per_loc.items()}, index=idx)
        placed, total = wide.to_numpy().sum() / 1e6, aelec.elec_mwh.sum() / 1e6
        out = out_dir / f"{case_dir}__year{year}_fuel_uptake_15min.csv"
        wide.round(4).to_csv(out)
        print(f"{sector} {case_dir} {year}: placed {placed:.3f}/{total:.3f} TWh "
              f"({100*placed/max(total,1e-9):.1f}%) across {wide.shape[1]} locations -> {out.name}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sector", choices=list(SECTORS), required=True)
    ap.add_argument("--case", required=True, help="case output folder under data/output/")
    ap.add_argument("--years", nargs="+", type=int, default=[2040])
    args = ap.parse_args()
    export_case(args.sector, args.case, args.years)


if __name__ == "__main__":
    main()
