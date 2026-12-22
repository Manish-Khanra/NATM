#!/usr/bin/env python
"""Clustered per-case fleet technology composition (mirrors the steel-plant figure).

For each transport sector, an 8-panel figure laid out like the industry comparison:
  Ambiguity-neutral cases (6 panels, 2x3)  |  Worst-case criteria (2 panels, 2x1)
separated by a dashed line. Each panel is a 100%-stacked fleet-count share over time.
Writes docs/paper/results_41d_<sector>_clustered.{png,pdf}.
"""
import os, re
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import seaborn as sns

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE if os.path.isdir(os.path.join(HERE, "data")) else os.path.dirname(HERE)
OUT = os.path.join(ROOT, "data", "output")
PAPER = os.path.join(ROOT, "docs", "paper")

sns.set_theme(context="paper", style="whitegrid", font="serif")
plt.rcParams.update({"font.family": "serif",
    "font.serif": ["DejaVu Serif", "Times New Roman", "Nimbus Roman No9 L", "STIXGeneral"],
    "mathtext.fontset": "dejavuserif", "axes.titleweight": "bold", "grid.color": "#ebebeb"})

def fam(t): return re.sub(r"_(long|medium|short|deepsea|regional)$", "", str(t))

# case label -> folder ; laid out exactly like the steel figure
RN_TOP = [("AN–Mix", "technologiemix-risk-neutral"), ("AN–Elec", "fokusstrom-risk-neutral"),
          ("AN–H₂", "fokush2-risk-neutral")]
RN_BOT = [("AN–LowDem", "nachfrageniedrig-risk-neutral"), ("AN–HighDem", "hohenachfrage-risk-neutral"),
          ("AN–ExPol", "aktuellepolitiken-risk-neutral")]
WC = [("Worst-case mean", "worstcasemean-risk-averse"), ("Worst-case ES", "worstcasetailrisk-risk-averse")]

SECTORS = {
    "passenger": dict(prefix="baseline-passenger-transition", sp="aviation", stock="aircraft_count",
        title="Passenger-aviation fleet technology composition",
        fams=["kerosene", "efficient_turbofan", "drop_in_saf", "hydrogen"],
        pal={"kerosene": "#8A8A8A", "efficient_turbofan": "#C4A000", "drop_in_saf": "#1BA784", "hydrogen": "#D6537F"},
        lab={"kerosene": "Kerosene (fossil)", "efficient_turbofan": "Efficient turbofan",
             "drop_in_saf": "Drop-in SAF airframe", "hydrogen": "Hydrogen"}),
    "cargo": dict(prefix="baseline-cargo-transition", sp="aviation", stock="aircraft_count",
        title="Air-cargo fleet technology composition",
        fams=["kerosene_freight", "drop_in_saf_freight", "hydrogen_freight"],
        pal={"kerosene_freight": "#8A8A8A", "drop_in_saf_freight": "#1BA784", "hydrogen_freight": "#D6537F"},
        lab={"kerosene_freight": "Kerosene (fossil)", "drop_in_saf_freight": "Drop-in SAF freighter",
             "hydrogen_freight": "Hydrogen freighter"}),
    "maritime": dict(prefix="baseline-maritime-cargo-transition", sp="maritime", stock="vessel_count",
        title="Maritime-cargo fleet technology composition",
        fams=["marine_diesel", "lng", "methanol", "hybrid", "biofuel"],
        pal={"marine_diesel": "#8A8A8A", "lng": "#C4A000", "methanol": "#7E57C2",
             "hybrid": "#17A2B8", "biofuel": "#6BB745"},
        lab={"marine_diesel": "Marine diesel", "lng": "LNG", "methanol": "Methanol",
             "hybrid": "Hybrid (battery-assist)", "biofuel": "Biofuel"}),
}


FOSSIL = {"passenger": "kerosene", "cargo": "kerosene_freight", "maritime": "marine_diesel"}
RN_FOLDERS = ["aktuellepolitiken-risk-neutral", "fokusstrom-risk-neutral", "fokush2-risk-neutral",
              "technologiemix-risk-neutral", "hohenachfrage-risk-neutral", "nachfrageniedrig-risk-neutral"]


def share(prefix, sp, stock, folder, fams):
    d = pd.read_csv(f"{OUT}/{prefix}-{folder}/{sp}_technology.csv")
    d["f"] = d.current_technology.map(fam)
    piv = d.pivot_table(index="year", columns="f", values=stock, aggfunc="sum").fillna(0.0)
    piv = piv.reindex(columns=fams).fillna(0.0)
    piv = 100.0 * piv.div(piv.sum(axis=1), axis=0)
    return piv


def fossil_share(prefix, sp, stock, folder, fossil):
    d = pd.read_csv(f"{OUT}/{prefix}-{folder}/{sp}_technology.csv")
    d["f"] = d.current_technology.map(fam)
    tot = d.groupby("year")[stock].sum()
    fo = d[d.f == fossil].groupby("year")[stock].sum().reindex(tot.index).fillna(0.0)
    return 100.0 * fo / tot


def rn_mean_fossil(prefix, sp, stock, fossil):
    return pd.DataFrame({f: fossil_share(prefix, sp, stock, f, fossil) for f in RN_FOLDERS}).mean(axis=1)


def build(sector):
    s = SECTORS[sector]
    present = []  # families that appear in any case/year of this sector
    data = {}
    for lab, folder in RN_TOP + RN_BOT + WC:
        data[lab] = share(s["prefix"], s["sp"], s["stock"], folder, s["fams"])
    for fm in s["fams"]:
        if max(data[l][fm].max() for l in data) > 0.05:
            present.append(fm)

    fig = plt.figure(figsize=(14.5, 6.2))
    # 2 rows x 4 cols; col 3 is the worst-case block, with a gap before it
    gs = gridspec.GridSpec(2, 5, figure=fig, wspace=0.16, hspace=0.42,
                           left=0.07, right=0.985, top=0.80, bottom=0.17,
                           width_ratios=[1, 1, 1, 0.28, 1.05])   # col 3 = empty spacer gap
    layout = [(0, 0, RN_TOP[0]), (0, 1, RN_TOP[1]), (0, 2, RN_TOP[2]), (0, 4, WC[0]),
              (1, 0, RN_BOT[0]), (1, 1, RN_BOT[1]), (1, 2, RN_BOT[2]), (1, 4, WC[1])]
    ax_map = {}
    fossil = FOSSIL[sector]
    ref = rn_mean_fossil(s["prefix"], s["sp"], s["stock"], fossil)   # RN-mean fossil boundary (common reference)
    for r, c, (lab, folder) in layout:
        ax = fig.add_subplot(gs[r, c])
        ax_map[(r, c)] = ax
        piv = data[lab]
        yrs = piv.index.astype(int)
        ax.stackplot(yrs, [piv[fm].values for fm in present],
                     colors=[s["pal"][fm] for fm in present], edgecolor="white", linewidth=0.15)
        # ---- deviation overlay: this case's fossil boundary vs the RN-mean reference ----
        cf = fossil_share(s["prefix"], s["sp"], s["stock"], folder, fossil).reindex(ref.index)
        yy = yrs
        ax.fill_between(yy, ref, cf, where=(cf > ref + 0.3), interpolate=True,
                        facecolor="none", hatch="////", edgecolor="#C0152F", linewidth=0.0, zorder=5)
        ax.fill_between(yy, ref, cf, where=(cf < ref - 0.3), interpolate=True,
                        facecolor="none", hatch="\\\\\\\\", edgecolor="#1552C0", linewidth=0.0, zorder=5)
        ax.plot(yy, ref, color="#222222", lw=1.1, ls=(0, (4, 3)), zorder=6)
        ax.set_title(lab, fontsize=11)
        ax.set_xlim(2025, 2050); ax.set_ylim(0, 100); ax.margins(0)
        ax.grid(axis="x", visible=False)
        ax.set_xticks([2030, 2040, 2050])
        ax.set_yticks([0, 25, 50, 75, 100])
        if c == 0:
            ax.set_yticklabels(["0", "25", "50", "75", "100%"], fontsize=8.5)
            ax.set_ylabel("Share of fleet", fontsize=9.5)
        else:
            ax.set_yticklabels([])
        if r == 1:
            ax.set_xticklabels(["2030", "2040", "2050"], fontsize=8.5)
            ax.set_xlabel("Year", fontsize=9.5)
        else:
            ax.set_xticklabels([])

    # group headers + dashed separator, placed from the ACTUAL axis positions so the
    # line sits cleanly in the spacer gap (never on a panel edge)
    p_rn_l = ax_map[(0, 0)].get_position(); p_rn_r = ax_map[(0, 2)].get_position()
    p_wc = ax_map[(0, 4)].get_position(); p_bot = ax_map[(1, 0)].get_position()
    sep_x = (p_rn_r.x1 + p_wc.x0) / 2.0
    top_y, bot_y = p_rn_l.y1, p_bot.y0
    fig.add_artist(plt.Line2D([sep_x, sep_x], [bot_y, top_y], color="#9a9a9a",
                              lw=1.1, ls=(0, (5, 4)), transform=fig.transFigure))
    fig.text((p_rn_l.x0 + p_rn_r.x1) / 2, top_y + 0.055, "Ambiguity-neutral cases",
             ha="center", fontsize=12.5, fontweight="bold")
    fig.text((p_wc.x0 + p_wc.x1) / 2, top_y + 0.055, "Worst-case criteria",
             ha="center", fontsize=12.5, fontweight="bold")
    # shared legend (technology families + the deviation overlay)
    import matplotlib.patches as mpatches
    handles = [plt.Rectangle((0, 0), 1, 1, color=s["pal"][fm]) for fm in present]
    labels = [s["lab"][fm] for fm in present]
    handles += [plt.Line2D([0], [0], color="#222222", lw=1.1, ls=(0, (4, 3))),
                mpatches.Patch(facecolor="none", hatch="////", edgecolor="#C0152F"),
                mpatches.Patch(facecolor="none", hatch="\\\\\\\\", edgecolor="#1552C0")]
    labels += ["Ambiguity-neutral mean", "More fossil than AN mean (slower)", "Less fossil (faster)"]
    fig.legend(handles, labels, loc="lower center", ncol=min(len(labels), 4),
               frameon=False, fontsize=9.0, bbox_to_anchor=(0.5, -0.04))
    fig.suptitle(s["title"], fontsize=14, fontweight="bold", y=0.965)
    for ext in ("png", "pdf"):
        fig.savefig(f"{PAPER}/results_41d_{sector}_clustered.{ext}",
                    bbox_inches="tight", dpi=150 if ext == "png" else None)
    plt.close(fig)
    print(f"wrote results_41d_{sector}_clustered  (families: {present})")


if __name__ == "__main__":
    for sect in ["passenger", "cargo", "maritime"]:
        build(sect)
