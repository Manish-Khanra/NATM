#!/usr/bin/env python
"""Final energy by carrier, case and year, one row per sector (parallels the industry figure).

3 sector rows x 5 year columns; each cell holds the eight cases as stacked bars.
Writes docs/paper/results_42e_energy_by_carrier_case_year.{png,pdf}.
"""
import matplotlib.gridspec as gridspec
import numpy as np

from transport_energy import (AVIATION_CARRIERS, CARRIER_COLOR, CASES, MARITIME_CARRIERS, SECTORS,
                              carriers_by_year, paper_style, save)

plt = paper_style()
YEARS = [2030, 2035, 2040, 2045, 2050]
LABEL = {"Biofuel": "Ship biofuel"}
fig = plt.figure(figsize=(16.5, 9.2))
gs = gridspec.GridSpec(3, len(YEARS), figure=fig, wspace=0.10, hspace=0.28,
                       left=0.11, right=0.985, top=0.90, bottom=0.11)
y, seen = np.arange(len(CASES)), []
for ri, (name, prefix, sp, _, _) in enumerate(SECTORS):
    data = {lab: carriers_by_year(f"{prefix}-{folder}", sp) for lab, folder in CASES}
    carriers = [c for c in (AVIATION_CARRIERS if sp == "aviation" else MARITIME_CARRIERS)
                if max(d[c].loc[YEARS].max() for d in data.values()) > 1e-6]
    seen += [c for c in carriers if c not in seen]
    xmax = 1.08 * max(d.loc[YEARS].sum(axis=1).max() for d in data.values())
    for ci, yr in enumerate(YEARS):
        ax = fig.add_subplot(gs[ri, ci])
        left = np.zeros(len(CASES))
        for c in carriers:
            v = np.array([data[lab].loc[yr, c] for lab, _ in CASES])
            ax.barh(y, v, left=left, color=CARRIER_COLOR[c], height=0.74, edgecolor="white",
                    linewidth=0.5)
            left += v
        ax.set_xlim(0, xmax); ax.set_ylim(-0.6, len(CASES) - 0.4); ax.invert_yaxis()
        ax.grid(axis="y", visible=False); ax.tick_params(axis="x", labelsize=8)
        ax.set_yticks(y); ax.set_yticklabels([c for c, _ in CASES] if ci == 0 else [], fontsize=8.5)
        if ri == 0:
            ax.set_title(str(yr), fontsize=12)
        if ri == 2:
            ax.set_xlabel("Final energy (TWh/yr)", fontsize=9)
    p0 = gs[ri, 0].get_position(fig)
    fig.text(0.025, (p0.y0 + p0.y1) / 2, name, rotation=90, va="center", ha="center",
             fontsize=12, fontweight="bold")
fig.legend([plt.Rectangle((0, 0), 1, 1, color=CARRIER_COLOR[c]) for c in seen],
           [LABEL.get(c, c) for c in seen], loc="lower center", ncol=len(seen), frameon=False,
           fontsize=9.5, bbox_to_anchor=(0.5, 0.02))
fig.suptitle("Final energy demand by sector, carrier, case and year", fontsize=14.5,
             fontweight="bold", y=0.955)
save(fig, "results_42e_energy_by_carrier_case_year")
