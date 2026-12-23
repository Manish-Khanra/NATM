# NATM to ASSUME: transport electricity demand, 22 December 2026, version 2

Replaces the deliveries of 14 December (`../transport_assume/`) and of earlier on
22 December (`../transport_assume_2026-12-22/`). Both stay unchanged, but their numbers
come from an older model version. Please do not mix files from different deliveries.

## Why there is a new delivery
All 24 NATM cases and all 144 case and pathway runs were repeated on 22 December with a
corrected model. The changes that matter for the load:
- **Ships:** no hybrid or battery ship is chosen any more, so there is no direct charging.
  Earlier deliveries had about 1.5 to 2 TWh per year. Regional hydrogen ships appear from
  2032 (electrolysis, about 0.5 to 0.7 TWh in 2050).
- **Aircraft:** corrected fleet ages, a ten-year review rule, efficient turbofans, the full
  ReFuelEU SAF minimum, and an operator that judges a pathway by that pathway's own
  e-kerosene share. E-kerosene still makes up more than 90% of the load.
- **2050 is included** for all three sectors, also for air cargo.

## Files
- `passenger/`, `cargo/`, `maritime/`: 48 files each, `<DecisionCase>__<world>.csv.gz`,
  one for every case and pathway. No links to older folders.
- `manifest.csv`: annual kWh per sector, case, world, year, location and carrier, summed
  from the written files.
- `reconciliation.csv`: profile sums against the annual tables, same case and same world.
- `case_spread.csv`: lowest and highest total load of the eight cases, per pathway and year.
- `change_vs_previous.csv`: total per sector, case, world and year against the earlier
  delivery of 22 December (2030, 2035, 2040, 2045).
- `locations.csv`: coordinates of all airports and ports.
- `build_delivery.py`: the script that wrote and checked these files.

## Format (unchanged)
Columns: `scenario, timestamp, "<Location> -- <Carrier>", ...`. Values are kWh per
15-minute slot, not power. Timestamps are UTC without a time zone. **An empty cell means
zero.** Aviation files cover 2025 to 2050; maritime files start in the first year with
hydrogen ships (2032). Before that, the maritime load is zero.

## Carriers
| Name in the column | Efficiency | Sectors |
|---|---|---|
| E-kerosene (PtL) | 0.48 | passenger, cargo |
| Renewable hydrogen | 0.68 | passenger (from 2036, some cases), cargo (from 2030), maritime (from 2032) |

`Hybrid propulsion electricity` and `Direct electricity` no longer occur.

## Location changes
Bremen is new (hydrogen ships). Bremerhaven no longer has any load. Please update the
mapping of locations to network nodes.

## Total load in TWh, lowest to highest of the eight cases
| Pathway | 2030 | 2035 | 2040 | 2045 | 2050 |
|---|---|---|---|---|---|
| ExPol | 3.6-3.8 | 7.9-8.3 | 16.0-18.7 | 23.7-26.8 | 54.2-56.7 |
| Elec | 1.8-2.0 | 7.1-7.6 | 14.5-16.7 | 29.4-31.8 | 49.3-51.4 |
| Mix | 1.8-2.0 | 7.3-7.7 | 14.8-17.0 | 40.4-42.6 | 50.1-52.3 |
| LowDem | 1.8-2.0 | 6.9-7.4 | 14.1-16.3 | 44.2-46.1 | 47.8-49.9 |
| H2 | 1.8-2.0 | 7.1-7.5 | 14.4-16.5 | 54.0-55.7 | 53.8-55.8 |
| HighDem | 1.8-2.0 | 7.1-7.5 | 14.5-16.6 | 77.0-78.1 | 76.7-78.2 |

The spread between cases in one pathway is now up to 3.2 TWh in 2045. The request of
22 December expected about 1 TWh or less. The difference is real: under worst-case ES,
airlines buy 36 to 39 hydrogen aircraft, which adds electrolysis load.

## Checks
- Profile sums equal the annual tables for the same case and world: 4,566 values, largest
  difference 5e-5 TWh (rounding in the tables).
- Total load equals the grid `analysis/section_45_electricity_grid.csv` in all 1,248 case,
  pathway and year cells: largest difference 5e-5 TWh.
- Every year has all 15-minute slots, with no duplicates and no negative values.
- Each run of a case in its own pathway gives the same result as the main run of that case.

## Source runs (`data/output/_assess_<sector>_<case>__<world>/`, 22 December 2026)
| Sector | Finished |
|---|---|
| Passenger | 20:44 to 20:48 |
| Air cargo | 20:46 to 20:48 |
| Maritime | 19:52 to 19:54 |

The model code of these runs is not yet committed to git.

## Limits
- The load is placed at the airport or port where the fuel is used. Fuel plants may stand
  elsewhere; NATM does not model their location or imports.
- The 15-minute shape follows flight departures and port arrivals. A fuel plant would
  probably run more evenly or follow the electricity price.
- Schiphol and Palma de Mallorca are outside Germany (`country` in `locations.csv`).
- Fuel prices in NATM do not respond to the ASSUME electricity price.
