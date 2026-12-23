#!/usr/bin/env python
"""Scenario input figures: transport demand and energy prices by Ariadne pathway.

Every value is read from the scenario files the model runs on (data/input/), so the figures
always show the inputs of the current results. Writes to docs/paper/:
  scenario_demand_projections          - passenger demand by segment
  scenario_cargo_demand_projections    - freight demand, air cargo and shipping
  scenario_price_projections           - aviation energy prices
  scenario_maritime_price_projections  - shipping energy prices
"""
import os

import pandas as pd

from transport_energy import FIRST_YEAR, ROOT, paper_style, save

plt = paper_style()
PATHWAYS = {"technologiemix": ("Technology mix", "#CC79A7"),
            "fokusstrom": ("Electricity focus", "#E69F00"),
            "fokusH2": ("Hydrogen focus", "#009E73"),
            "niedrigenachfrage": ("Low demand", "#56B4E9"),
            "hohenachfrage": ("High demand", "#D55E00"),
            "aktuellepolitiken": ("Current policies", "#0072B2")}
YEARS = [str(y) for y in range(FIRST_YEAR, 2051)]


def inputs(sector, file):
    path = os.path.join(ROOT, "data", "input",
                        f"baseline-{sector}-transition-technologiemix-risk-neutral", file)
    return pd.read_csv(path, low_memory=False)


def rows(d, name, **where):
    d = d[(d.variable_name == name) & d.scenario_id.isin(PATHWAYS)]
    for col, val in where.items():
        d = d[d[col].isna()] if val is None else d[d[col] == val]
    return d.groupby("scenario_id")[YEARS].sum()


def panels(items, unit, title, name, ncols, same_scale=False):
    nrows = -(-len(items) // ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(4.7 * ncols, 3.5 * nrows), squeeze=False,
                             sharey=same_scale)
    for ax, (label, d) in zip(axes.flat, items):
        if len(d) != len(PATHWAYS):
            raise ValueError(f"{name}, {label}: {len(d)} pathways found")
        if (d.max() - d.min()).max() <= 1e-9 * d.max().max():
            ax.plot(range(FIRST_YEAR, 2051), d.iloc[0], color="#555555", lw=2, ls="--")
            ax.text(0.5, 0.06, "same in all pathways", transform=ax.transAxes, ha="center",
                    fontsize=8.5, style="italic", color="#555555")
        else:
            for p, (lab, col) in PATHWAYS.items():
                ax.plot(range(FIRST_YEAR, 2051), d.loc[p], color=col, lw=1.9, label=lab)
        ax.set_title(label); ax.set_xlabel("Year"); ax.set_xlim(FIRST_YEAR, 2050); ax.set_xticks(range(FIRST_YEAR, 2051, 5)); ax.set_ylim(0, None)
    for ax in axes.flat[len(items):]:
        ax.set_visible(False)
    for r in axes:
        r[0].set_ylabel(unit)
    keys = {}
    for ax in axes.flat:
        for h, l in zip(*ax.get_legend_handles_labels()):
            keys.setdefault(l, h)
    fig.legend(keys.values(), keys.keys(), ncol=6, loc="lower center", frameon=False,
               bbox_to_anchor=(0.5, -0.03 if nrows == 1 else -0.015), fontsize=9)
    fig.suptitle(title, fontsize=13, fontweight="bold", y=1.0)
    fig.tight_layout(rect=(0, 0.05 / nrows, 1, 1))
    save(fig, name)


pax, cargo = inputs("passenger", "aviation_scenario.csv"), inputs("cargo", "aviation_scenario.csv")
ship = inputs("maritime-cargo", "maritime_scenario.csv")

panels([(f"{s.capitalize()} haul", rows(pax, "passenger_km_demand", segment=s) / 1e9)
        for s in ("short", "medium", "long")], "Demand (billion passenger-km/yr)",
       "Passenger-aviation demand by pathway", "scenario_demand_projections", 3)
panels([("Air cargo", sum(rows(cargo, "freight_tonne_km_demand", segment=s)
                          for s in ("medium", "long")) / 1e9)]
       + [(f"Shipping, {lab}", rows(ship, "freight_tonne_km_demand", segment=s) / 1e9)
          for s, lab in (("deepsea", "deep-sea"), ("regional", "regional"))],
       "Demand (billion tonne-km/yr)", "Freight demand by pathway",
       "scenario_cargo_demand_projections", 3)


def price(d, carrier, slot, **where):
    return 1000.0 * rows(d, f"{slot}_energy_price", **{f"{slot}_energy_carrier": carrier}, **where)


panels([("Kerosene", price(pax, "kerosene", "primary", segment=None, technology_name=None)),
        ("HEFA SAF", price(pax, "saf", "secondary")),
        ("E-kerosene (PtL)", price(pax, "e_kerosene", "secondary")),
        ("Hydrogen", price(pax, "hydrogen", "primary")),
        ("Carbon price", rows(pax, "carbon_price"))], "EUR/MWh (carbon: EUR/t)",
       "Aviation energy prices and carbon price by pathway (prices exclude carbon)",
       "scenario_price_projections", 5)
panels([("Marine diesel", price(ship, "marine_diesel", "primary", technology_name=None)),
        ("LNG", price(ship, "lng", "primary")), ("Ship biofuel", price(ship, "biofuel", "secondary")),
        ("Hydrogen", price(ship, "hydrogen", "primary")),
        ("Methanol", price(ship, "methanol", "primary")), ("Ammonia", price(ship, "ammonia", "primary")),
        ("Electricity", price(ship, "electricity", "secondary")),
        ("Carbon price", rows(ship, "carbon_tax"))], "EUR/MWh (carbon: EUR/t)",
       "Shipping energy prices and carbon price by pathway (prices exclude carbon)",
       "scenario_maritime_price_projections", 4)
