#!/usr/bin/env python
"""Where uncertainty matters: range of the ambiguity-neutral cases vs the two worst-case criteria.

Per sector, the fleet share of alternative technology over time: the min-max band and mean
of the six ambiguity-neutral cases, and the two ambiguity-averse cases as lines.
Writes docs/paper/results_41e_uncertainty_envelope.{png,pdf}.
"""
import pandas as pd

from transport_energy import AN_CASES, FIRST_YEAR, SECTORS, conventional_share, paper_style, save

plt = paper_style()
WC = [("Worst-case mean", "worstcasemean-risk-averse", "#E8711A", "-"),
      ("Worst-case ES", "worstcasetailrisk-risk-averse", "#C0152F", "--")]


def alternative(sector, folder):
    _, prefix, sp, stock, conv = sector
    return 100.0 - conventional_share(f"{prefix}-{folder}", sp, stock, conv).loc[FIRST_YEAR:]


fig, axes = plt.subplots(1, 3, figsize=(15.0, 4.6))
for ax, sector in zip(axes, SECTORS):
    an = pd.DataFrame({lab: alternative(sector, folder) for lab, folder in AN_CASES})
    lo, hi, mean = an.min(axis=1), an.max(axis=1), an.mean(axis=1)
    ax.fill_between(an.index, lo, hi, color="#2A78D6", alpha=0.18, lw=0,
                    label="Ambiguity-neutral range (6 cases)")
    ax.plot(an.index, mean, color="#2A78D6", lw=2.0, label="Ambiguity-neutral mean")
    for lab, folder, col, ls in WC:
        y = alternative(sector, folder)
        ax.plot(y.index, y, color=col, lw=1.8, ls=ls, marker="o", ms=3, markevery=5, label=lab)
        print(f"{sector[0]:18s} {lab:15s} minus AN mean:",
              (y - mean).loc[[2030, 2035, 2040, 2045, 2050]].round(1).to_dict())
    print(f"{sector[0]:18s} AN spread:", (hi - lo).loc[[2030, 2035, 2040, 2045, 2050]].round(1).to_dict())
    ax.annotate(f"largest spread {(hi - lo).max():.0f} pp ({(hi - lo).idxmax()})", xy=(0.97, 0.045),
                xycoords="axes fraction", ha="right", fontsize=9, color="#444", style="italic")
    ax.set_title(sector[0]); ax.set_xlabel("Year")
    ax.set_xlim(FIRST_YEAR, 2050); ax.set_xticks(range(FIRST_YEAR, 2051, 5)); ax.set_ylim(0, 100); ax.grid(axis="x", visible=False)
axes[0].set_ylabel("Alternative technology, share of fleet (%)")
fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=4, frameon=False,
           fontsize=9.5, bbox_to_anchor=(0.5, -0.03))
fig.suptitle("Alternative-technology share: range of the ambiguity-neutral cases and the worst-case criteria",
             fontsize=13, fontweight="bold", y=1.0)
fig.tight_layout(rect=(0, 0.06, 1, 0.98))
save(fig, "results_41e_uncertainty_envelope")
