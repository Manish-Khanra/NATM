# NATM to ASSUME: transport electricity demand, 23 December 2026, version 3

Replaces version 2 (`../transport_assume_2026-12-22_v2/`). Version 2 and the older
deliveries are unchanged. Please do not mix files from different deliveries, except as
described under "Which runs to repeat".

Model code and inputs of these runs: git commit `ea106e24b2bed5a1036dba3bf9f66c08d93b7016`
(branch `fix/pathway-independent-investment`).

## Why there is a new delivery
The utilisation factor (demand divided by fleet capacity) was stored by segment and year,
without the pathway. When an operator valued an investment under several pathways, it reused
the demand of the simulated pathway. Investment decisions therefore depended on the pathway
that was simulated. The stored value now includes the pathway. All 24 main cases and all 144
case and pathway runs were repeated for the three sectors. Nothing else changed.

## Which runs to repeat
Largest change of the total load against version 2, over the six pathways:

| Case | 2040 | 2045 |
|---|---|---|
| WC-ES | 1.76 TWh (9.5%) | 1.67 TWh (6.2%) |
| AN-HighDem | 0.60 TWh (3.5%) | 0.55 TWh (2.3%) |
| WC-mean | 0.60 TWh (3.5%) | 0.55 TWh (2.3%) |
| AN-Elec | 0.03 TWh (0.2%) | 0.17 TWh (0.3%) |
| AN-LowDem | 0.03 TWh (0.2%) | 0.16 TWh (0.3%) |
| AN-Mix | 0.02 TWh (0.2%) | 0.09 TWh (0.3%) |
| AN-H2 | 0.02 TWh (0.2%) | 0.06 TWh (0.2%) |
| AN-ExPol | 0.03 TWh (0.2%) | 0.02 TWh (0.05%) |

- WC-ES, AN-HighDem and WC-mean change noticeably from 2036: we suggest repeating these.
- For the other five cases the total changes by at most 0.35% in 2040 and 2045.
- AN-HighDem and WC-mean now have identical loads in every pathway, year and location, so
  one set of runs can serve both if their other inputs are also identical.
- Until 2035 no case changes by more than 0.06 TWh. Air cargo does not change at all.
- All values: `change_vs_v2_total.csv` (all sectors) and `change_vs_v2.csv` (by sector).

## Fleet check
Number of aircraft or ships by year, operator, segment and technology, compared across the
six pathways (`fleet_check.csv`, script `analysis/check_fleet_invariance.py`):
- 25,721 rows compared, 8 differ. In version 2, 835 of 25,963 rows differed.
- The 8 rows (`fleet_check_differences.csv`) are one Lufthansa short-haul aircraft in WC-ES,
  2043 to 2050, only under ExPol. Hydrogen aircraft carry fewer passengers, so capacity falls
  to 11.54 billion passenger-km in 2043. Demand is 11.66 billion under ExPol, but only 9.6 to
  9.7 billion under Elec and HighDem. The model adds one aircraft to serve this demand.
  This is growth to meet actual demand, not the corrected error.
- The run of each case in its own pathway equals its main run in all 24 cases and sectors.

## Files
- `passenger/`, `cargo/`, `maritime/`: 48 files each, `<DecisionCase>__<world>.csv.gz`.
- `manifest.csv`: annual kWh per sector, case, world, year, location and carrier, summed from
  the written files.
- `reconciliation.csv`: profile sums against the annual tables.
- `case_spread.csv`: lowest and highest total load of the eight cases, per pathway and year.
- `change_vs_v2.csv`, `change_vs_v2_total.csv`: change against version 2, all years.
- `fleet_check.csv`, `fleet_check_differences.csv`: the fleet check above.
- `locations.csv`: coordinates of airports and ports; same 14 locations as version 2.
- `build_delivery.py`: the script that wrote and checked the load files.

## Format (unchanged)
Columns: `scenario, timestamp, "<Location> -- <Carrier>", ...`. Values are kWh per 15-minute
slot, not power. Timestamps are UTC without a time zone. **An empty cell means zero.**
Aviation files cover 2025 to 2050. Maritime files start in the first year with hydrogen ships
(2032); before that, the maritime load is zero.

| Carrier in the column name | Efficiency | Sectors |
|---|---|---|
| E-kerosene (PtL) | 0.48 | passenger, cargo |
| Renewable hydrogen | 0.68 | passenger (only WC-ES, from 2036), cargo (from 2030), maritime (from 2032) |

## Total load in TWh, lowest to highest of the eight cases
| Pathway | 2030 | 2035 | 2040 | 2045 | 2050 |
|---|---|---|---|---|---|
| ExPol | 3.6-3.8 | 7.9-8.3 | 16.1-16.9 | 23.7-25.2 | 54.2-55.5 |
| Elec | 1.8-2.0 | 7.2-7.6 | 14.5-15.3 | 29.4-30.6 | 49.2-50.4 |
| Mix | 1.8-2.0 | 7.3-7.7 | 14.8-15.6 | 40.4-41.5 | 50.1-51.2 |
| LowDem | 1.8-2.0 | 7.0-7.4 | 14.1-14.9 | 44.2-45.1 | 47.8-48.9 |
| H2 | 1.8-2.0 | 7.1-7.5 | 14.4-15.2 | 54.0-54.8 | 53.8-54.9 |
| HighDem | 1.8-2.0 | 7.2-7.5 | 14.4-15.2 | 77.1-77.5 | 76.7-77.5 |

In 2045 the cases differ by at most 1.5 TWh in one pathway (version 2: 3.2 TWh).

## Checks
- Profile sums equal the annual tables: 4,386 values, largest difference 5e-5 TWh (rounding).
- Total load equals `analysis/section_45_electricity_grid.csv` in all 1,248 case, pathway and
  year cells: largest difference 5e-5 TWh.
- Every year has all 15-minute slots, with no duplicates and no negative values.
- A clean copy of the commit reproduces the AN-Mix main runs for air cargo and shipping exactly.

## Limits
- The load is placed at the airport or port where the fuel is used. Fuel plants may stand
  elsewhere; NATM does not model their location or imports.
- The 15-minute shape follows flight departures and port arrivals. A fuel plant would
  probably run more evenly or follow the electricity price.
- Schiphol and Palma de Mallorca are outside Germany (`country` in `locations.csv`).
- Fuel prices in NATM do not respond to the ASSUME electricity price.
