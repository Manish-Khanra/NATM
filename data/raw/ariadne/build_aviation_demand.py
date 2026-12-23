"""Write yearly aviation demand to 2050 and operator shares into every aviation case folder.

Level: demand in 2025 is what the active fleet carries, counted exactly as the model counts
capacity: catalogue seats (or payload) x recorded annual distance x load factor, without parked
aircraft (none are parked at present). Operator shares are shares of the same quantity, so no operator starts with a gap.

Passenger growth: the Ariadne domestic/international index of each pathway, weighted with the
observed domestic share of each segment, interpolated linearly between the milestones (2025,
2030, ..., 2050), as in the maritime inputs. The row without pathway is the pathway mean.

Cargo growth: Ariadne has no air-freight activity. The growth to 2030 and 2035 is assumed, the same in
every pathway, interpolated linearly; demand stays at the 2035 level afterwards.

Usage: python data/raw/ariadne/build_aviation_demand.py [--check]
"""
import csv, io, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from navaero_transition_model.core.case_inputs.aviation_cargo_case import AviationCargoCaseData  # noqa: E402
from navaero_transition_model.core.case_inputs.aviation_passenger_case import AviationPassengerCaseData  # noqa: E402

HERE = Path(__file__).resolve().parent
INPUT = HERE.parents[1] / "input"
YEARS = list(range(2025, 2051))
STONES = list(range(2025, 2051, 5))
PATHWAY = {"ExPol": "aktuellepolitiken", "KN2045_Elek": "fokusstrom", "KN2045_H2": "fokusH2",
           "KN2045_Mix": "technologiemix", "KN2045_NFhoch": "hohenachfrage",
           "KN2045_NFniedrig": "niedrigenachfrage"}
DOMESTIC = {"short": 0.11303, "medium": 0.011604, "long": 0.001344}  # observed domestic share
CARGO_INDEX = {"medium": {2025: 1.0, 2030: 412705331.5 / 361924463.3, 2035: 470880196.5 / 361924463.3},
               "long": {2025: 1.0, 2030: 9185835345.3 / 8026647730.2, 2035: 10513186637.6 / 8026647730.2}}


def interpolate(points):
    """Linear between the given {year: value}; constant after the last one."""
    known, out = sorted(points), {}
    for y in YEARS:
        lo = max(k for k in known if k <= y)
        hi = min((k for k in known if k >= y), default=lo)
        w = 0 if hi == lo else (y - lo) / (hi - lo)
        out[y] = points[lo] * (1 - w) + points[hi] * w
    return out


def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def carried(folder):
    """Traffic of the active fleet in 2025 by (operator, segment), as the model computes capacity."""
    cargo = "cargo" in folder.name
    fleet = (AviationCargoCaseData if cargo else AviationPassengerCaseData).from_directory(folder).fleet
    tech = {r["technology_name"]: r for r in read(folder / "aviation_technology_catalog.csv")}
    share = {(r["variable_name"], r["operator_name"]): float(r["2025"]) for r in read(folder / "aviation_scenario.csv")
             if r["variable_name"].endswith("_occupancy") or r["variable_name"] == "load_factor"}
    out = {}
    for r in fleet.to_dict("records"):
        op, t = r["operator_name"], tech[r["current_technology"]]
        if cargo:
            load = float(t["payload_capacity_kg"]) / 1000 * share["load_factor", op]
        else:
            load = sum(float(t[f"{c}_seats"]) * share[f"{c.removesuffix('_class')}_occupancy", op]
                       for c in ("economy", "business", "first_class"))
        active = str(r["status"]).strip().lower() != "parked"
        out[op, r["segment"]] = out.get((op, r["segment"]), 0.0) + active * load * float(r["annual_distance_km_base"])
    return out


def passenger_index():
    src = {(PATHWAY[r["scenario"]], r["variable"].rsplit("|", 1)[1]): {y: float(r[str(y)]) for y in STONES}
           for r in read(HERE / "transport_service_germany.csv")}
    out = {}
    for seg, d in DOMESTIC.items():
        for p in PATHWAY.values():
            dom, intl = src[p, "Domestic Aviation"], src[p, "International Aviation"]
            out[seg, p] = interpolate({y: d * dom[y] / dom[2025] + (1 - d) * intl[y] / intl[2025] for y in STONES})
        out[seg, ""] = {y: sum(out[seg, p][y] for p in PATHWAY.values()) / len(PATHWAY) for y in YEARS}
    return out


def rewrite(folder, variable, index, check):
    """Replace only the demand and share rows; every other line stays byte-identical."""
    path = folder / "aviation_scenario.csv"
    lines, base = path.read_text().splitlines(keepends=True), carried(folder)
    total = {s: sum(v for (_, seg), v in base.items() if seg == s) for s in {k[1] for k in base}}
    head, n, seen = next(csv.reader([lines[0]])), 0, set()
    for i, line in enumerate(lines[1:], 1):
        if f",{variable}," not in line and ",operator_market_share," not in line:
            continue
        row = dict(zip(head, next(csv.reader([line])), strict=True))
        seg = row["segment"]
        if row["variable_name"] == variable:
            new = {y: f"{total[seg] * index(row)[y]:.1f}" for y in YEARS}
        else:
            key = (row["operator_name"], seg)
            seen.add(key)
            new = {y: f"{base[key] / total[seg]:.12f}" for y in YEARS}
        row.update({str(y): new[y] for y in YEARS})
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerow([row[h] for h in head])
        lines[i], n = buf.getvalue(), n + 1
    if seen != set(base):
        raise SystemExit(f"{path}: operators without a share row: {set(base) ^ seen}")
    if not check:
        path.write_text("".join(lines))
    print(f"{folder.name}: {n} rows, 2025 level (bn) " + ", ".join(f"{s} {v / 1e9:.4f}" for s, v in sorted(total.items())))


if __name__ == "__main__":
    check, pax = "--check" in sys.argv, passenger_index()
    for f in sorted(INPUT.glob("baseline-passenger-transition*")):
        rewrite(f, "passenger_km_demand", lambda r: pax[r["segment"], r["scenario_id"]], check)
    for f in sorted(INPUT.glob("baseline-cargo-transition*")):
        rewrite(f, "freight_tonne_km_demand", lambda r: interpolate(CARGO_INDEX[r["segment"]]), check)
