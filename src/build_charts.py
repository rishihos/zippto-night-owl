"""Build report figures from the analysis CSV outputs (PNG, 200 dpi)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
FIG = OUT / "figures"
FIG.mkdir(parents=True, exist_ok=True)

NAVY = "#102a43"
NAVY2 = "#1d425f"
AMBER = "#e79a1a"
CORAL = "#c9554a"
TEAL = "#167c69"
BLUEGREY = "#8ea4b4"
MUTED = "#6c7580"
LINE = "#ded7c9"
PAPER = "#fffdf9"

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10.5,
        "axes.edgecolor": "#cfc7b8",
        "axes.labelcolor": NAVY,
        "text.color": NAVY,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.titleweight": "bold",
        "axes.titlesize": 13,
        "figure.facecolor": PAPER,
        "axes.facecolor": PAPER,
        "savefig.facecolor": PAPER,
        "savefig.bbox": "tight",
        "svg.fonttype": "none",
    }
)


def style(ax, grid_axis="y"):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color("#b6ad9d")
    ax.grid(axis=grid_axis, color="#e9e2d6", linewidth=0.9, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def waterfall():
    steps = [
        ("Raw", 340249, "raw"),
        ("Duplicates", -3702, "minus"),
        ("Test orders", -900, "minus"),
        ("Cancelled", -8661, "minus"),
        ("Refunds\n(separated)", -10005, "minus"),
        ("Delivered", 316981, "final"),
    ]
    running = 0
    fig, ax = plt.subplots(figsize=(9.4, 4.1), dpi=200)
    for i, (label, val, kind) in enumerate(steps):
        bottom = running if val < 0 else 0
        color = NAVY if kind == "raw" else CORAL if kind == "minus" else TEAL
        ax.bar(i, abs(val), bottom=bottom, color=color, width=0.62, zorder=3)
        if val < 0:
            # The removal bars are deliberately to scale and therefore thin;
            # label them just above the running total rather than inside.
            ax.text(i, running + 7500, f"−{abs(val):,}", ha="center", va="bottom",
                    color=CORAL, fontsize=9.5, fontweight="bold")
            running += val
        else:
            ax.text(i, val / 2, f"{val:,}", ha="center", va="center", color="white",
                    fontsize=10, fontweight="bold")
            running = val
        if i < len(steps) - 1:
            ax.plot([i + 0.31, i + 1 - 0.31], [running, running], color="#8f887a", linewidth=0.9, linestyle=":")
    ax.set_xticks(range(len(steps)), [s[0] for s in steps], fontsize=9)
    ax.set_ylim(0, 365000)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x/1000:.0f}k"))
    ax.set_ylabel("rows")
    ax.set_title("Raw 340,249 rows → 316,981 cleaned delivered orders", loc="left", pad=14)
    style(ax)
    fig.savefig(FIG / "fig_waterfall.png", dpi=200)
    plt.close(fig)


def margin_bridge():
    band = pd.read_csv(OUT / "unit_economics_by_band.csv").set_index("band")
    labels = ["Net revenue", "Rider", "Packaging", "Night store", "Contribution"]
    vals = {}
    for b in ["day", "night"]:
        r = band.loc[b]
        vals[b] = [
            r.net_revenue / r.orders,
            -r.rider_cost / r.orders,
            -r.packaging_cost / r.orders,
            -r.fixed_cost / r.orders,
            r.contribution_margin_per_order,
        ]
    x = np.arange(len(labels))
    w = 0.36
    fig, ax = plt.subplots(figsize=(9.4, 4.1), dpi=200)
    day = ax.bar(x - w / 2, vals["day"], w, color=BLUEGREY, label="Day", zorder=3)
    night = ax.bar(x + w / 2, vals["night"], w, color=CORAL, label="Night", zorder=3)
    for bars in [day, night]:
        for bar in bars:
            v = bar.get_height()
            ypos = v + (3 if v >= 0 else -9)
            ax.text(bar.get_x() + bar.get_width() / 2, ypos, f"{v:,.1f}",
                    ha="center", va="bottom" if v >= 0 else "top", fontsize=8.7,
                    color=NAVY if v >= 0 else CORAL, fontweight="bold")
    ax.axhline(0, color="#796f60", linewidth=1)
    ax.set_xticks(x, labels, fontsize=9.5)
    ax.set_ylabel("₹ per delivered order")
    ax.set_title("Per-order bridge: night is variable-positive, fully-loaded negative", loc="left", pad=14)
    ax.legend(frameon=False, loc="upper right", ncol=2)
    ax.set_ylim(-95, 165)
    style(ax)
    fig.savefig(FIG / "fig_margin_bridge.png", dpi=200)
    plt.close(fig)


def city_margin():
    cb = pd.read_csv(OUT / "unit_economics_by_city_band.csv")
    order = ["Hyderabad", "Gurugram", "Mumbai", "Bengaluru"]
    x = np.arange(len(order))
    w = 0.36
    fig, ax = plt.subplots(figsize=(9.4, 4.2), dpi=200)
    for j, (band_name, color, offset) in enumerate([("day", BLUEGREY, -w / 2), ("night", CORAL, w / 2)]):
        vals = []
        for city in order:
            row = cb.loc[(cb.city == city) & (cb.band == band_name)].iloc[0]
            vals.append(row.contribution_margin_per_order)
        bars = ax.bar(x + offset, vals, w, color=color, label=band_name.title(), zorder=3)
        for bar, v in zip(bars, vals):
            ypos = v + (2.5 if v >= 0 else -8.5)
            ax.text(bar.get_x() + bar.get_width() / 2, ypos, f"{v:,.0f}",
                    ha="center", va="bottom" if v >= 0 else "top", fontsize=9,
                    color=NAVY if v >= 0 else CORAL, fontweight="bold")
    ax.axhline(0, color="#796f60", linewidth=1)
    ax.set_xticks(x, order)
    ax.set_ylabel("Fully-loaded contribution / order (₹)")
    ax.set_title("Fully-loaded contribution per order by city and hour band", loc="left", pad=14)
    ax.set_ylim(-80, 125)
    ax.legend(frameon=False, loc="upper right", ncol=2)
    style(ax)
    fig.savefig(FIG / "fig_city_margin.png", dpi=200)
    plt.close(fig)


def novelty():
    weekly = pd.read_csv(OUT / "experiment_weekly.csv")
    weeks = list(range(9, 17))
    c = weekly.loc[weekly.experiment_group.eq("control")].set_index("week").loc[weeks]
    t = weekly.loc[weekly.experiment_group.eq("free_delivery")].set_index("week").loc[weeks]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.1), dpi=200,
                                   gridspec_kw={"width_ratios": [1.32, 1]})
    ax1.plot(weeks, c.orders_per_assigned_user, color=NAVY2, marker="o", markersize=4.5,
             linewidth=2.1, label="Control")
    ax1.plot(weeks, t.orders_per_assigned_user, color=AMBER, marker="o", markersize=4.5,
             linewidth=2.5, label="Free delivery")
    ax1.set_xticks(weeks, [f"W{w}" for w in weeks], fontsize=9)
    ax1.set_ylabel("Night orders per assigned user / week")
    ax1.set_title("Volume response fades to zero", loc="left", pad=12)
    ax1.set_ylim(0.06, 0.12)
    ax1.legend(frameon=False, loc="upper right", ncol=2, fontsize=9)
    style(ax1)
    gap = t.orders_per_assigned_user - c.orders_per_assigned_user
    colors = [TEAL if v >= 0 else CORAL for v in gap]
    ax2.bar(weeks, gap, color=colors, width=0.62, zorder=3)
    ax2.axhline(0, color="#796f60", linewidth=1)
    ax2.set_xticks(weeks, [f"W{w}" for w in weeks], fontsize=9)
    ax2.set_ylabel("Free − control (orders / user / week)")
    ax2.set_title("Weekly gap: +0.029 → 0.000", loc="left", pad=12)
    ax2.set_ylim(-0.006, 0.037)
    style(ax2)
    for w, v in zip(weeks, gap):
        if w in [9, 13, 16]:
            label = "≈0.000" if abs(v) < 0.0005 else f"{v:+.3f}"
            ax2.text(w, v + (0.0015 if v >= 0 else -0.001), label,
                     ha="center", va="bottom" if v >= 0 else "top", fontsize=8, color=NAVY)
    fig.tight_layout(w_pad=2.0)
    fig.savefig(FIG / "fig_novelty.png", dpi=200)
    plt.close(fig)


def effect_strip():
    eff = pd.read_csv(OUT / "experiment_effects.csv").set_index("metric")
    # Prefer relative change for the four business metrics; conversion uses pp.
    metrics = [
        ("orders_per_assigned_user", "Orders / assigned user", eff.loc["orders_per_assigned_user", "relative_lift_pct"], eff.loc["orders_per_assigned_user", "p_value"]),
        ("conversion", "Night conversion", None, eff.loc["conversion", "p_value"]),
        ("aov_gmv", "AOV", eff.loc["aov_gmv", "relative_lift_pct"], eff.loc["aov_gmv", "p_value"]),
        ("variable_cm_per_assigned_user", "Variable CM / user", eff.loc["variable_cm_per_assigned_user", "relative_lift_pct"], eff.loc["variable_cm_per_assigned_user", "p_value"]),
    ]
    # Not used in the PDF: the table and novelty chart carry the experiment story.
    return


if __name__ == "__main__":
    waterfall()
    margin_bridge()
    city_margin()
    novelty()
    print("Charts written to", FIG)
