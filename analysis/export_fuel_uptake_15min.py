"""Per-event 15-minute fuel-uptake and refuelling-cost export (aviation + maritime).

Places each asset's annual electricity-equivalent fuel uptake at its REAL
movement events, then costs that uptake against an electricity price:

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
  4. ``--germany-only`` keeps only German locations (airports ``ED*``; GFW
     German ports) -- the demand that actually draws on the grid ASSUME models.
  5. ``--price`` (flat EUR/MWh, or a 15-min ASSUME day-ahead CSV with columns
     ``timestamp,price_eur_per_mwh``) turns the 15-min energy into the 15-min
     **refuelling cost** = energy x price. This is the electricity part of the
     fleet's operating cost; the non-electricity fuel bill stays in the model's
     own ``effective_operating_cost`` (annual, scenario-priced).

Electricity-equivalent uses the section 4.2 accounting (e-kerosene / 0.48,
hydrogen / 0.68, direct/battery electricity / 0.95).

Run:  python analysis/export_fuel_uptake_15min.py --sector aviation \\
          --case <dir> --years 2040 --germany-only --price 60
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SLOTS_PER_YEAR = 365 * 96


# --------------------------------------------------------------------------- #
# Sector-specific event tables: asset, location, timestamp, weight, is_german  #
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
    ev = ev.rename(columns={"icao24": "asset", "estDepartureAirport": "location", "energy_mwh": "weight"})
    ev["is_german"] = ev["location"].astype(str).str.startswith("ED")  # German ICAO prefix
    return ev[["asset", "location", "ts", "weight", "is_german"]]


def maritime_events() -> pd.DataFrame:
    visits = ROOT / "data" / "archive" / "maritime" / "AIS" / "gfw_port_visits_2024.csv"
    v = pd.read_csv(visits, usecols=["imo", "port_name", "start", "port_country", "is_germany"])
    v = v[v.port_name.notna()].copy()
    v["ts"] = pd.to_datetime(v["start"], utc=True, errors="coerce")
    v = v[v.ts.notna()]
    v["asset"] = v["imo"].astype("Int64").astype(str)
    v["weight"] = 1.0  # one charging event per port visit
    v["is_german"] = v["is_germany"].fillna(False).astype(bool) | (v["port_country"] == "DEU")
    return v.rename(columns={"port_name": "location"})[["asset", "location", "ts", "weight", "is_german"]]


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
    return pd.DataFrame({"asset": a.icao24.astype(str), "hub": a.main_hub_base, "elec_mwh": elec_kwh / 1e3})


def maritime_asset_electricity(aircraft_csv: Path, year: int) -> pd.DataFrame:
    a = pd.read_csv(aircraft_csv, usecols=[
        "year", "imo", "main_hub", "primary_energy_carrier", "secondary_energy_carrier",
        "primary_energy_consumption", "secondary_energy_consumption"])
    a = a[a.year == year].copy()
    p, s = a.primary_energy_consumption, a.secondary_energy_consumption
    pc, sc = a.primary_energy_carrier, a.secondary_energy_carrier
    elec_kwh = (p.where(pc == "electricity", 0) / 0.95 + s.where(sc == "electricity", 0) / 0.95)
    return pd.DataFrame({"asset": a.imo.astype("Int64").astype(str), "hub": a.main_hub, "elec_mwh": elec_kwh / 1e3})


SECTORS = {
    "aviation": (aviation_events, aviation_asset_electricity),
    "maritime": (maritime_events, maritime_asset_electricity),
}


def year_slot(ts: pd.Series, year: int, ref_obs: pd.Timestamp) -> np.ndarray:
    """15-min slot-of-year (0..35039), weekday-aligned to `year`."""
    jan1 = pd.Timestamp(year=year, month=1, day=1, tz="UTC")
    ref_y = jan1 - pd.Timedelta(days=int(jan1.dayofweek))
    days_from_ref = (ts.dt.normalize() - ref_obs).dt.days
    target = ref_y + pd.to_timedelta(days_from_ref, unit="D")
    doy = (target - jan1).dt.days % 365
    return (doy * 96 + ts.dt.hour * 4 + ts.dt.minute // 15).to_numpy()


def _price_series(price_arg: str | None, year: int) -> np.ndarray | None:
    """Return a length-35040 EUR/MWh array: a flat number, or an ASSUME 15-min
    day-ahead CSV (timestamp,price_eur_per_mwh) reindexed onto the year grid."""
    if price_arg is None:
        return None
    try:
        flat = float(price_arg)
        return np.full(SLOTS_PER_YEAR, flat)
    except ValueError:
        idx = pd.date_range(pd.Timestamp(year=year, month=1, day=1, tz="UTC"),
                            periods=SLOTS_PER_YEAR, freq="15min")
        pr = pd.read_csv(price_arg)
        pr["timestamp"] = pd.to_datetime(pr["timestamp"], utc=True)
        s = pr.set_index("timestamp")["price_eur_per_mwh"].reindex(idx).ffill().bfill()
        return s.to_numpy()


def export_case(sector: str, case_dir: str, years: list[int], *,
                germany_only: bool = False, price: str | None = None) -> None:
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
    german_locs = set(events.loc[events.is_german, "location"].unique())

    for year in years:
        aelec = elec_fn(aircraft_csv, year)
        aelec = aelec[aelec.elec_mwh > 0]
        if aelec.empty:
            print(f"{case_dir} {year}: no electricity-using assets; skipped")
            continue
        events_y = events.assign(slot=year_slot(events.ts, year, ref_obs))
        per_loc: dict[str, np.ndarray] = {}

        real = aelec[aelec.asset.isin(real_assets)]
        new = aelec[~aelec.asset.isin(real_assets)]

        ev = events_y.merge(real[["asset", "elec_mwh"]], on="asset", how="inner")
        ev["e"] = ev.w * ev.elec_mwh
        for location, g in ev.groupby("location"):
            per_loc.setdefault(location, np.zeros(SLOTS_PER_YEAR))
            np.add.at(per_loc[location], g.slot.to_numpy(), g.e.to_numpy())

        for hub, g in new.groupby("hub"):
            pat = events_y[events_y["location"] == hub]
            pat = pat if not pat.empty else events_y
            shape = np.zeros(SLOTS_PER_YEAR)
            np.add.at(shape, pat.slot.to_numpy(), pat.weight.to_numpy())
            if shape.sum() == 0:
                continue
            per_loc.setdefault(str(hub), np.zeros(SLOTS_PER_YEAR))
            per_loc[str(hub)] += shape / shape.sum() * g.elec_mwh.sum()

        total = aelec.elec_mwh.sum() / 1e6
        if germany_only:
            per_loc = {loc: v for loc, v in per_loc.items() if loc in german_locs}

        idx = pd.date_range(pd.Timestamp(year=year, month=1, day=1, tz="UTC"),
                            periods=SLOTS_PER_YEAR, freq="15min", name="timestamp")
        energy = pd.DataFrame({loc: v for loc, v in per_loc.items()}, index=idx)
        tag = "_DE" if germany_only else ""
        e_out = out_dir / f"{case_dir}__year{year}{tag}_fuel_uptake_15min.csv"
        energy.round(4).to_csv(e_out)
        placed = energy.to_numpy().sum() / 1e6
        scope = f"German grid ({energy.shape[1]} locations)" if germany_only else f"{energy.shape[1]} locations"
        msg = (f"{sector} {case_dir} {year}: {placed:.3f} TWh at {scope}"
               f"  (of {total:.3f} TWh fleet-wide)")

        prices = _price_series(price, year)
        if prices is not None:
            cost = energy.mul(prices, axis=0)  # EUR per 15-min per location
            c_out = out_dir / f"{case_dir}__year{year}{tag}_refuel_cost_15min.csv"
            cost.round(2).to_csv(c_out)
            msg += f"  | refuelling cost {cost.to_numpy().sum()/1e6:.1f} M EUR"
        print(msg)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sector", choices=list(SECTORS), required=True)
    ap.add_argument("--case", required=True, help="case output folder under data/output/")
    ap.add_argument("--years", nargs="+", type=int, default=[2040])
    ap.add_argument("--germany-only", action="store_true",
                    help="keep only German airports/ports (the grid ASSUME models)")
    ap.add_argument("--price", default=None,
                    help="EUR/MWh: a flat number, or a 15-min ASSUME CSV (timestamp,price_eur_per_mwh)")
    args = ap.parse_args()
    export_case(args.sector, args.case, args.years,
                germany_only=args.germany_only, price=args.price)


if __name__ == "__main__":
    main()
