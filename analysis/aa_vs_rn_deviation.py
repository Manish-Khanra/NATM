#!/usr/bin/env python
"""Worst-case criteria vs the ambiguity-neutral cases: deviation from the ambiguity-neutral mean.

Upper row: against all six ambiguity-neutral cases. The two worst-case cases are realised in
the current-policies world, so part of that deviation is the world, not the criterion.
Lower row: against AN-ExPol only, which is realised in the same world. What remains is the
effect of beliefs and decision criterion alone.
Writes docs/paper/results_41f_aa_vs_rn_deviation.{png,pdf}.
"""
import pandas as pd

from transport_energy import AN_CASES, FIRST_YEAR, SECTORS, conventional_share, paper_style, save

plt = paper_style()
WC = [("Worst-case mean", "worstcasemean-risk-averse", "#E8711A", "-"),
      ("Worst-case ES", "worstcasetailrisk-risk-averse", "#C0152F", "--")]


def alternative(sector, folder):
    _, prefix, sp, stock, conv = sector
    return 100.0 - conventional_share(f"{prefix}-{folder}", sp, stock, conv).loc[FIRST_YEAR:]


fig, axes = plt.subplots(2, 3, figsize=(15.0, 7.6), sharex=True, sharey=True)
for col_i, sector in enumerate(SECTORS):
    an = pd.DataFrame({lab: alternative(sector, folder) for lab, folder in AN_CASES})
    mean = an.mean(axis=1)
    top, low = axes[0, col_i], axes[1, col_i]
    top.fill_between(an.index, an.min(axis=1) - mean, an.max(axis=1) - mean, color="#2A78D6",
                     alpha=0.16, lw=0, label="Range of the six ambiguity-neutral cases")
    for ax, ref in ((top, mean), (low, an["AN–ExPol"])):
        ax.axhline(0, color="#2A78D6", lw=1.6)
        for lab, folder, col, ls in WC:
            y = alternative(sector, folder) - ref
            ax.plot(y.index, y, color=col, lw=2.0, ls=ls, marker="o", ms=3.5, markevery=5, label=lab)
        ax.set_xlim(FIRST_YEAR, 2050); ax.set_xticks(range(FIRST_YEAR, 2051, 5)); ax.grid(axis="x", visible=False)
    top.set_title(sector[0]); low.set_xlabel("Year")
axes[0, 0].set_ylabel("Difference from the mean of\nthe six AN cases (pp)")
axes[1, 0].set_ylabel("Difference from AN–ExPol,\nsame realised world (pp)")
fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=3, frameon=False,
           fontsize=9.5, bbox_to_anchor=(0.5, -0.02))
fig.suptitle("Alternative-technology share under the worst-case criteria, relative to the ambiguity-neutral cases",
             fontsize=13, fontweight="bold", y=0.99)
fig.tight_layout(rect=(0, 0.03, 1, 0.98))
save(fig, "results_41f_aa_vs_rn_deviation")
