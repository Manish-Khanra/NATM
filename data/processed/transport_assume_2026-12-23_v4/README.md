# NATM to ASSUME: transport electricity demand, 23 December 2026, version 4

Replaces version 3 (`../transport_assume_2026-12-23_v3/`). Version 3 and the older
deliveries are unchanged. Please do not mix files from different deliveries.

Model code of these runs: git commit `ea106e24b2bed5a1036dba3bf9f66c08d93b7016`
with the aviation inputs of commit `20762093a45558d1061d287632de6c673a60720e`.

## Why there is a new delivery
Only aviation demand changed. Fuel prices, laws, technologies and decision rules are the same.

1. **Passenger demand follows Ariadne in every year.** In version 3 it stayed at its 2035
   level until 2050. It now follows the relative change of domestic and international
   aviation in each pathway up to 2050, with straight lines between the five-year values.
2. **The 2025 baseline is what the fleet really carries.** In version 3, aviation demand in
   2025 counted all seats and the full payload, although the model compares it with occupied
   seats and loaded freight. The model therefore bought about 90 passenger aircraft and 40
   freighters in 2026 that were not needed. The baseline is now 132.6 billion passenger-km and
   5.79 billion tonne-km (air cargo).
3. **37 aircraft are active again.** An older fleet list called them parked, but flight records
   show all of them flying in at least 10 months of the year.
4. **Air-cargo demand** grows in straight lines to 2030 (+14%) and 2035 (+31%), then stays
   constant. This growth is an assumption of the study, the same in all pathways, because
   Ariadne has no air-freight data.

Shipping did not change: all 48 maritime files are identical to version 3.

## Which runs to repeat
**All eight cases, in every pathway.** From 2030 on, the total load is lower than in version 3 in
every case, pathway and year: by 18% to 33% in the five years below, and by 15% to 34% over
all years. Average change over the eight cases:

| Pathway | 2030 | 2035 | 2040 | 2045 | 2050 |
|---|---|---|---|---|---|
| ExPol | -0.8 TWh | -1.7 | -3.3 | -4.7 | -10.5 |
| Elec | -0.5 | -1.6 | -3.8 | -8.0 | -12.1 |
| Mix | -0.5 | -1.6 | -3.8 | -11.0 | -12.4 |
| LowDem | -0.5 | -1.6 | -3.9 | -13.9 | -15.5 |
| H2 | -0.5 | -1.6 | -3.9 | -15.5 | -15.0 |
| HighDem | -0.5 | -1.6 | -3.8 | -21.4 | -20.6 |

**WC-mean and AN-HighDem no longer have the same load.** Air cargo and shipping are still
identical, but passenger aviation differs by up to 0.22 TWh (single location, carrier and year).
One set of runs can no longer serve both. All values: `change_vs_v3_total.csv` (all sectors)
and `change_vs_v3.csv` (by sector).

## Investments are held fixed across pathways
Each case decides its investments once, from its own belief. The same fleet is then operated in
all six pathways. Only the operation changes: how much the fleet travels and which fuels it uses,
mainly the e-kerosene share required by law. For case X in pathway Y, use the files `X__Y`.

## Fleet check
Number of aircraft or ships by year, operator, segment and technology, compared across the
six pathways (`fleet_check.csv`, script `analysis/check_fleet_invariance.py`):
- 25,157 rows compared, 0 differ. Each case has the same fleet in every pathway.
- The run of each case in its own pathway equals its main run in all 24 cases and sectors.

## Files
- `passenger/`, `cargo/`, `maritime/`: 48 files each, `<DecisionCase>__<world>.csv.gz`.
- `manifest.csv`: annual kWh per sector, case, world, year, location and carrier, summed from
  the written files.
- `reconciliation.csv`: profile sums against the annual tables.
- `case_spread.csv`: lowest and highest total load of the eight cases, per pathway and year.
- `change_vs_v3.csv`, `change_vs_v3_total.csv`: change against version 3, all years.
- `fleet_check.csv`, `fleet_check_differences.csv`: the fleet check above.
- `locations.csv`: coordinates of airports and ports; same 14 locations as version 3.
- `build_delivery.py`: the script that wrote and checked the load files.

## Format (unchanged)
Columns: `scenario, timestamp, "<Location> -- <Carrier>", ...`. Values are kWh per 15-minute
slot, not power. Timestamps are UTC without a time zone. **An empty cell means zero.**
Aviation files cover 2025 to 2050; the study analyses 2030 to 2050. Maritime files start in the
first year with hydrogen ships (2032); before that, the maritime load is zero.

| Carrier in the column name | Efficiency | Sectors |
|---|---|---|
| E-kerosene (PtL) | 0.48 | passenger, cargo |
| Renewable hydrogen | 0.68 | cargo (from 2030), maritime (from 2032) |

Passenger aviation no longer uses hydrogen in any case.

## Total load in TWh, lowest to highest of the eight cases
| Pathway | 2030 | 2035 | 2040 | 2045 | 2050 |
|---|---|---|---|---|---|
| ExPol | 2.9-3.0 | 6.4-6.6 | 13.0-13.1 | 19.2-19.5 | 43.7-44.4 |
| Elec | 1.4-1.5 | 5.8-6.0 | 11.0-11.1 | 21.6-21.9 | 37.2-37.8 |
| Mix | 1.5-1.5 | 5.9-6.1 | 11.2-11.4 | 29.6-29.9 | 37.8-38.4 |
| LowDem | 1.5-1.5 | 5.6-5.8 | 10.4-10.6 | 30.5-30.8 | 32.5-33.0 |
| H2 | 1.5-1.5 | 5.8-5.9 | 10.7-10.9 | 38.5-38.9 | 38.9-39.5 |
| HighDem | 1.5-1.5 | 5.8-5.9 | 10.9-11.0 | 55.5-56.0 | 56.1-56.8 |

In one pathway the cases differ by at most 0.5 TWh in 2045 and 0.8 TWh in 2050. The pathway
matters far more than the case.

## Checks
- Profile sums equal the annual tables: 4,296 values, largest difference 5e-5 TWh (rounding).
- Total load equals `analysis/section_45_electricity_grid.csv` in all 1,248 case, pathway and
  year cells: largest difference 5e-5 TWh.
- Every year has all 15-minute slots, with no duplicates and no negative values.
- Demand in all case folders matches the Ariadne relative changes in every year.

## Limits
- The load is placed at the airport or port where the fuel is used. Fuel plants may stand
  elsewhere; NATM does not model their location or imports.
- The 15-minute shape follows flight departures and port arrivals. A fuel plant would
  probably run more evenly or follow the electricity price.
- Schiphol and Palma de Mallorca are outside Germany (`country` in `locations.csv`).
- Fuel prices in NATM do not respond to the ASSUME electricity price.
- Demand covers the fleets of German operators, not all traffic to and from Germany.
