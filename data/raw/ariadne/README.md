# Ariadne transport activity, Germany

`transport_service_germany.csv`: passenger aviation (domestic, international) and international
shipping for the six pathways, 2025-2050 in five-year steps. Copied unrounded from the sheet `data`
(model REMIND-EU v1.1, region DEU) of the Ariadne scenario data file; versions 15174592 (v1.0) and
19630730 hold the same values. The source file has no air-freight activity.

`build_aviation_demand.py` writes the yearly aviation demand into `data/input/baseline-*-transition*/`.
Run it with `--check` to compare without writing.

The 2025 level is not taken from Ariadne. It is what the fleet in the case folder carries: catalogue
seats or payload x recorded annual distance x load factor. The 37 passenger aircraft that the
January 2023 fleet list calls "Parked" were set to "Active" on 23 December 2026, because the OpenSky
records show each of them flying in at least 10 months between August 2025 and August 2026.
Air-cargo growth to 2030 (+14%) and 2035 (+31%) is an assumption of this study.
