# Transport ⟷ ASSUME coupling: per-world, per-event 15-min fuel uptake

This mirrors the AURIS/FLEXIMOD industry side (`auris_inputs_15min/{steel,cement}/<decision_case>__<world>.csv.zst`)
for the two transport sectors (aviation, maritime). It answers, for each
behavioural decision assessed under each Ariadne world: **how much electricity
the fleet draws, when, at which German airport/port, and what it costs.**

## Two stages

**1. "How much" — per-world fleet operation** · [`run_world_assessment.py`](run_world_assessment.py)
Operates each behavioural decision under all six worlds (belief fixed,
`realized_scenario_id` swapped), so the same fleet's energy responds to each
world's transport demand. Validated: the own-world run reproduces the canonical
output exactly.

```bash
python analysis/run_world_assessment.py --sector maritime --keep-outputs
# produces data/output/_assess_<sector>_<variant>__<world>/ (one per case x world)
```

**2. "When, where, what it costs" — per-event 15-min** · [`export_fuel_uptake_15min.py`](export_fuel_uptake_15min.py)
Places each asset's annual electricity at its **real movement events** (aviation:
departures, origin airport + `firstSeen`, energy-weighted; maritime: port visits,
port + visit `start`), **weekday-aligned** to the target year, with new assets on
their **hub's existing-fleet** pattern. `--germany-only` keeps the locations that
draw on the grid ASSUME models; `--price` costs the uptake.

```bash
python analysis/export_fuel_uptake_15min.py --sector aviation \
    --case <case_world_output_dir> --years 2030 2035 2040 2045 \
    --germany-only --price path/to/assume_dayahead_15min.csv
```

## Conventions (fixed)
1. Uptake booked at **departure / port arrival**.
2. Observed events (one real year) laid onto each target year by **weekday alignment**.
3. New assets borrow their **hub's existing-fleet** 15-min pattern.
4. `--germany-only`: airports `ED*`; GFW German ports — the grid ASSUME prices.
5. Electricity-equivalent (§4.2): e-kerosene / 0.48, hydrogen / 0.68, direct/battery / 0.95.

## Full operational refuelling cost

For the **electricity-linked** fuels the refuelling cost is time-resolved and
world-dependent:

```
refuel_cost(slot, airport)  =  electricity_uptake(slot, airport) [MWh]
                               × ASSUME_dayahead_price(slot, world) [EUR/MWh]
```

`--price` accepts a flat EUR/MWh (for testing) **or** an ASSUME 15-min day-ahead
CSV (`timestamp,price_eur_per_mwh`) — the real per-world 2040 series plugs in here.
The output `*_refuel_cost_15min.csv` is this cost per 15-min per location.

The **full** operating cost of the fleet also includes the non-electricity fuel
bill (fossil kerosene, SAF, LNG, methanol, biofuel), which is annual and
scenario-priced and is already carried in the model's own
`aircraft.csv::effective_operating_cost`. So:

```
full operational cost  =  electricity refuelling cost (this pipeline, 15-min, ASSUME-priced)
                        +  commodity fuel cost          (model operating cost, annual, scenario-priced)
```

## Output
- `data/processed/fuel_uptake_15min/<case>__year<Y>[_DE]_fuel_uptake_15min.csv` — energy (MWh)
- `data/processed/fuel_uptake_15min/<case>__year<Y>[_DE]_refuel_cost_15min.csv` — cost (EUR)
- AURIS-shaped, compressed: `data/processed/auris_inputs_15min/{aviation,maritime}/<Case>__<world>.csv.zst`

All of these are **gitignored** (large, regenerated).

## Running the full set later (with corrected ASSUME 2040 prices)
```bash
# 1) per-world fleets (8 cases x 6 worlds), keep outputs
python analysis/run_world_assessment.py --sector aviation  --keep-outputs
python analysis/run_world_assessment.py --sector maritime --keep-outputs
# 2) per <case>__<world>: export German, ASSUME-priced 15-min uptake + cost, compress to .csv.zst
#    (loop over the _assess_* output dirs; see run_world_assessment for the naming)
```

## Validation status (method proven on canonical outputs)
| | Result |
|---|---|
| per-world own-world run = canonical | ✅ exact |
| aviation uptake placed | 8.38 TWh, 100%, 334 airports (4.76 TWh / 32 German) |
| maritime uptake placed | 1.49 TWh, 100%, 160 ports (0.035 TWh / 3 German) |
| cost = energy × price | ✅ exact |
| AURIS `<case>__<world>.csv.zst` | ✅ shape reproduced (35040 × 32) |

German-grid share: **aviation ~57%** of its electricity is taken up at German
airports; **maritime ~2%** (the deep-sea fleet charges mostly abroad) — so German
transport electricity demand is aviation-dominated.
