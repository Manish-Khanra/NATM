# Change report — maritime correctness, Section 4.5, and the transport⟷ASSUME coupling

*Scope: the model, analysis, and coupling changes made in November 2026. Each item
states what was wrong or missing, what was changed, and why the result is better,
with the verifying numbers.*

---

## 0. Executive summary

| # | Change | Before | After |
|---|---|---|---|
| 1 | Maritime fleet over-build fixed | 131 → ~1,970 vessels (phantom) | 131 → ~240 (physical) |
| 1 | Maritime technology result | "methanol 78% by 2050" (artifact) | hybrid ~56% / LNG ~35% / biofuel ~4–9% by energy |
| 2 | Section 4.5 results notebook | passenger-only, stale maritime prose | 3-segment, both risk-averse actors, corrected numbers |
| 3 | Data-preparation documentation | none (diagram only, compact) | detailed per-asset method + two paper figures |
| 4 | Transport ⟷ ASSUME coupling | transport demand world-invariant (asymmetric vs industry) | per-world assessment + per-event 15-min uptake & cost |
| 5 | Review response | — | ready-to-paste text for all four referee points |
| 6 | Repo hygiene | >1 GB of generated data blocked the push | gitignored; push unblocked |

---

## 1. Maritime fleet over-build — the one real model bug (fixed)

### What was wrong
The maritime model expanded the German cargo fleet from **131 vessels (2025) to ~1,940–2,060 by 2030** — a ~15× explosion in five years. This was reported as a result; it was a bug. It also drove the headline maritime conclusion that **methanol reaches 78% of the fleet by 2050**.

### Root cause (traced, not guessed)
- The fleet is sized by `demand ÷ per-vessel capacity`, where per-vessel capacity = `cargo_capacity_tonnes × annual_distance_km × load_factor`.
- At the catalog/MRV level the 131 vessels are only **~1.1–1.2× short** of the 396.8 bn tkm demand → ~150 vessels needed, not ~2,000.
- One operator (Cuxhavener Mineraloel) owns a single vessel whose input `annual_distance_km_base` is **59.5 km/yr** — ~1,000× too low (an EU MRV/AIS-coverage artifact; the regional segment median is ~59,000 km/yr).
- Because each growth newbuild is templated from a representative existing vessel and copies its activity, and each regional operator owns exactly one vessel, that corrupt 59.5 km value became the operator's **growth template** — under-sizing every newbuild's capacity ~1,000× — and the capacity-based growth loop (`scorer.py:_add_growth_assets`) added **~1,800 phantom vessels** to close the gap.
- The phantom vessels each sailed ~nothing (**~30 MWh/yr** vs a realistic ~120 GWh/yr), so they inflated the **vessel count and technology shares** while barely affecting delivered energy.

### The fix
`navaero_transition_model/core/case_inputs/maritime_cargo_case.py` → new
`_floor_implausible_annual_distance`: in the fleet-stock loader, any per-vessel
`annual_distance_km_base` below **10% of its segment median** is raised to that
median, with a logged warning. It runs on every maritime case automatically and
**touches only vessel activity — scenario tonne-km demand is untouched.** Four
vessels are floored (Cuxhavener 59.5, Broring 570, Harry Stalzus 5,353 regional;
Hapag-Lloyd 6,110 deep-sea). No input CSV was edited — the correction lives in code.

### Why it is better (validated, all 8 cases re-run)
| | Before | After |
|---|---|---|
| Fleet 2030–2050 | ~1,940–2,060 | **239–241** |
| Energy per vessel | ~6 GWh/yr | **~52–66 GWh/yr** |
| 2050 technology (by delivered energy) | methanol 78%, ammonia 9% | **hybrid ~56%, LNG ~35%, biofuel ~4–9%**; methanol/ammonia not selected |

The corrected fleet is physically sensible, and the **maritime technology-choice result changes fundamentally**: the "methanol dominance" was an artifact of phantom vessels; the real German fleet decarbonises via hybrid + LNG + biofuel. Robustness was also improved — a single noisy tail-value can no longer blow up the fleet.

*Commit `2e1ec56` on `main`.*

---

## 2. Section 4.5 — behavioural-case analysis (built + corrected)

`analysis/section_4_5_fleet_fuel_electricity.ipynb` quantifies fleet renewal, fuel
choice and electricity demand across the eight behavioural cases, and connects it to
ASSUME. Key content and improvements:

- **Fig 4.5-B redesigned for clarity and completeness.** From a single passenger
  panel with unexplained coloured lines to a **three-segment** figure (passenger /
  air cargo / maritime) showing, per segment, the risk-neutral range band, **both
  risk-averse actors** (Worst-case mean and Worst-case ES, which coincide exactly),
  and orange rings marking where the robust case leaves the risk-neutral range.
  Plain-language subtitle; no jargon.
- **Finding:** the ambiguity-averse case's **passenger-aviation electricity breaches
  the risk-neutral envelope in 2035 and 2040** (+0.16 and +0.22 TWh above the RN max;
  +0.67 and +1.99 TWh at the all-transport level) — a *fuel-mix* effect (more
  e-kerosene at a constant fleet share), not a fleet-size effect, resolving mid-period
  by 2045. The two robust criteria are identical across all metrics and all
  technology rows, so it is a property of ambiguity-aversion itself.
- **Corrected maritime prose** after the fleet fix: fleet "1,943–2,058"→"~240";
  alt-share "0.96–0.98"→"0.68–0.82"; the LowDem-vs-Elec maritime difference
  "+115 vessels / ammonia / methanol"→"+2 vessels / marine-diesel / lng"; and the
  mechanism "ammonia/methanol"→"hybrid/LNG/biofuel".
- Deliverables: `section_4_5_transport_demand_for_assume.csv` (32 case-year rows),
  `section_4_5_investment_table.csv` (six-pathway NPVs, scores, margins),
  `section_4_5_assume_join_scaffold.csv` (192 case-pathway-year rows), and figures
  in both PNG and vector PDF.

*The notebook re-runs end-to-end on the corrected data.*

---

## 3. Data-preparation documentation (added)

Two paper-ready figures and a methods write-up make the dataset construction
reproducible and legible:

- `docs/paper/fig_fleet_dataset_construction.pdf` — a monochrome, journal-style
  diagram of how the **observed** per-asset aviation and maritime datasets are built:
  flight/port-call records → distance (great-circle / searoute) → OpenAP /
  MRV-intensity fuel maths → per-asset annual activity and energy. Each box carries
  its key formula.
- `docs/paper/fig_data_preparation_pipeline.pdf` — the end-to-end flow (open-source
  sources → filter → map/match → derive → calibrate → 24 case inputs → model),
  with the Ariadne-pathway track dashed to mark it as scenario, not observed, data.
- `docs/paper/data_preparation_pipeline.tex` — the detailed prose section (sources,
  filtering, mapping, and what each stage determines), with the per-asset equations
  ($m_{\text{fuel}}=\sum_k \dot f(\tau_k)\Delta t_k$, $E=m_{\text{fuel}}\,\text{LHV}/3600$, etc.).

Figures are reproducible via `analysis/make_fleet_dataset_figure.py` and
`analysis/make_data_preparation_figure.py`.

---

## 4. Transport ⟷ ASSUME coupling (new capability)

### The gap this closes (referee point N3)
In the coupled study, **industry (AURIS/FLEXIMOD) assesses each decision under all
six Ariadne worlds** — `auris_inputs_15min/<sector>/<decision_case>__<world>.csv.zst`,
48 files, demand world-varying. **Transport (NATM) realised only one trajectory per
case**, so its demand was *fixed* across assessment worlds — two of the four sectors
contributed no cross-world variance. This asymmetry is what a referee flagged and
what the new capability removes.

### What was added (branch `feature/transport-per-world-assessment`)
**Stage 1 — per-world operation** · `analysis/run_world_assessment.py`
Operates each behavioural decision under all six worlds (belief fixed,
`realized_scenario_id` swapped), collecting realised energy/electricity per
**case × world × year**. Validated at full scale (48 maritime runs): the own-world
run reproduces the canonical output exactly, and maritime electricity now spans
**~0.47–0.50 TWh across worlds per case** — transport is no longer zero-variance.
*(Structure matches AURIS: 8 cases × 6 worlds = 48. The realised fleet differs by
±2 vessels across worlds because NATM fleets grow endogenously to demand — a minor,
documented departure from AURIS's byte-identical decision; switchable to exact
parity by freezing the trajectory and re-operating only.)*

**Stage 2 — per-event 15-min uptake & cost** · `analysis/export_fuel_uptake_15min.py`
Places each asset's annual electricity at its **real movement events** instead of a
repeating weekly pattern:
- aviation at **departures** (origin airport + `firstSeen`, energy-weighted);
- maritime at **port visits** (port + visit `start`);
- **weekday-aligned** to the target year (matching the weekly rhythm of prices);
- new assets borrow their **hub's existing-fleet** pattern;
- `--germany-only` keeps the airports (`ED*`) and German ports that draw on the grid
  ASSUME models;
- `--price` costs the uptake: `refuel_cost(slot, loc) = energy × price`, accepting a
  flat EUR/MWh or an ASSUME 15-min day-ahead CSV.

Validated: aviation 8.38 TWh placed (100%, 334 airports; **4.76 TWh / 32 German**),
maritime 1.49 TWh (100%, 160 ports; **0.035 TWh / 3 German**); cost = energy × price
exact; AURIS-shaped `<case>__<world>.csv.zst` reproduced (35,040 × 32).

### Why it is better
- Transport is now treated **symmetrically with industry** — same case × world
  structure — so cross-pathway variance is complete.
- Fuel uptake is **timed to real refuelling events** at real airports/ports, so it
  lines up with ASSUME's real-calendar 15-min day-ahead prices rather than an
  averaged week.
- It surfaces that **German transport electricity is aviation-dominated** (aviation
  57% of its electricity at German airports; maritime only 2% — the deep-sea fleet
  charges abroad).
- The fleets now **account for the full operational refuelling cost**:
  `electricity (15-min, ASSUME-priced) + commodity fuel (annual, scenario-priced,
  already in the model's effective_operating_cost)`.

The method is documented in `analysis/README_transport_assume_coupling.md` with the
single command set for the full run once the corrected ASSUME 2040 prices arrive.

*Commits `05e7dcc`, `6cc96a5` on the feature branch.*

---

## 5. Referee-response document (added)

`docs/paper/review_response_maritime_and_4_5.md` — ready-to-paste `main.tex` text
for all four points:
- **1.10a** maritime over-build — fixed; corrected results + replacement paragraph.
- **1.10b** methanol/ammonia synthesis electricity excluded — **dissolves** after the
  fix (those fuels are no longer chosen) + a caveat sentence for robustness.
- **1.11** aviation share vs electricity — **not a bug**; a framing issue (aircraft-
  count share vs fuel-energy share; mismatched years). The numbers reconcile exactly
  (52.6% of aircraft are e-kerosene in 2045, but at a realised 28% blend = 15.2% of
  fuel = 16.1 TWh electricity). Reframing text provided.
- **N3 / cross-pathway** — the two-axis clarification (realised pathway vs assessment
  pathway) + the symmetry resolution via the new coupling.

---

## 6. Repository hygiene

- Added `data/processed/electricity_15min/` and `*.csv.gz` to `.gitignore`, and
  removed 6 oversized generated files (30–523 MB) from the pending commit — several
  exceeded GitHub's 100 MB hard limit and were blocking the push. Files are kept on
  disk; only tracking was removed.

---

## Index of changed/added files

**Model (main):**
- `navaero_transition_model/core/case_inputs/maritime_cargo_case.py` — distance floor.

**Analysis / method (feature branch):**
- `analysis/run_world_assessment.py` — per-world operation (8×6).
- `analysis/export_fuel_uptake_15min.py` — per-event 15-min uptake + cost.
- `analysis/README_transport_assume_coupling.md` — coupling recipe.
- `analysis/section_4_5_fleet_fuel_electricity.ipynb` — §4.5 analysis.
- `analysis/make_fleet_dataset_figure.py`, `analysis/make_data_preparation_figure.py`.

**Paper (docs):**
- `docs/paper/review_response_maritime_and_4_5.md`
- `docs/paper/data_preparation_pipeline.tex`
- `docs/paper/fig_fleet_dataset_construction.pdf`, `docs/paper/fig_data_preparation_pipeline.pdf`
- `docs/change_report_2026-11.md` (this file)

**Generated outputs** (gitignored): `data/output/baseline-maritime-*` (re-run),
`data/processed/{world_assessment,fuel_uptake_15min,auris_inputs_15min}/`.
