# NATM to ASSUME: transport electricity demand, 2026-12-22

Replaces the cargo part of the 2026-12-14 delivery (`../transport_assume/`), which stays
unchanged. Passenger and maritime profiles are the same files as on 14 December.

## Correction
The 14 December README called cargo "world-invariant (verified)". **That was wrong.**
Cargo electricity depends strongly on the pathway: about 7.2 TWh (ExPol) to 26.4 TWh
(HighDem) of e-kerosene electricity in 2045. The old files held each case under its own
pathway only (ExPol for both worst-case cases). Do not reuse them under other pathways.

## Files
- `cargo/<DecisionCase>__<world>.csv.gz`: 48 files, new. Years 2030, 2035, 2040, 2045 only.
- `passenger/`, `maritime/`: links to the 14 December folders (48 files each, all years to
  2050). If you copy this folder elsewhere, copy the link targets too (e.g. `cp -rL`).
- `manifest.csv`: annual kWh per sector, case, world, year, location and carrier, summed
  from the written profile files.
- `reconciliation.csv`: profile sums against the annual tables, same case and same world.
- `case_spread.csv`: total load, minimum, maximum and spread between cases, per pathway and year.
- `locations.csv`: unchanged (same locations).
- `build_cargo_per_pathway.py`: script that wrote and checked these files.

## Format
Columns: `scenario, timestamp, "<Location> -- <Carrier>", ...`. Values are kWh per 15-minute
slot, not power. Timestamps are UTC without a time zone. **An empty cell means zero** (the
location has no demand for that carrier in that year). Electricity per unit of fuel uses
efficiencies of 0.48 (e-kerosene), 0.68 (hydrogen) and 0.95 (direct). Electricity for
e-methanol and e-ammonia is not included.

## Source runs (`/root/NATM/data/output/`)
| Sector | Folders | Run |
|---|---|---|
| Passenger | `_assess_passenger_<case>__<world>` | 2026-12-02, 22:39 to 23:29 |
| Cargo | `_assess_cargo_<case>__<world>` | 2026-12-02, 22:29 to 22:47 |
| Maritime | `_assess_maritime_<case>__<world>` | 2026-12-14, 15:19 to 15:54 |

Maritime was re-run on 14 December with the updated day-ahead prices. Aviation was not
re-run for all cases: no aviation candidate technology uses grid electricity, so the
price cannot affect its decisions. Grid: `analysis/section_45_electricity_grid.csv`.

## Checks
- Profile sums equal the annual tables for the same case and world: max difference 5e-5 TWh
  (rounding in the tables).
- Total load equals the grid in all 192 case, pathway and year cells: max difference 5e-5 TWh.
- The eight combinations that were already correct are identical in every slot.
- Spread between cases within a pathway: 0 TWh (2030), 0.60-0.81 (2035), 0.44-0.98 (2040),
  0.38-0.86 (2045).
