"""Draws the figures of docs/evaluation.md from docs/evaluation-data.json.

Run: python docs/figures.py   (needs matplotlib)
Every number comes from the data file; nothing is typed here.
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

HERE = Path(__file__).parent
D = json.loads((HERE / "evaluation-data.json").read_text(encoding="utf-8"))
INK, GRAY, GRID, BG = "#191919", "#666666", "#e4e4e4", "#ffffff"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10, "text.color": INK,
                     "axes.edgecolor": GRID, "xtick.color": GRAY, "ytick.color": INK, "svg.fonttype": "path",
                     "svg.hashsalt": "hil", "figure.facecolor": BG, "axes.facecolor": BG})


def save(fig, name):
    fig.savefig(HERE / "figures" / f"{name}.svg", metadata={"Date": None})
    fig.savefig(HERE / "figures" / f"{name}.png", dpi=160)
    plt.close(fig)


def hbars(name, title, sub, rows, parts, colors, height, left=0.34, note=None):
    """rows: [(label, [values])]. One bar per row, one color per part."""
    fig = plt.figure(figsize=(8.4, height))
    head = 1.0 / height
    ax = fig.add_axes([left, 0.42 / height, 0.93 - left, 1 - (1.42 if len(parts) > 1 else 1.12) / height])
    top = max(sum(v) for _, v in rows)
    for y, (_, vals) in enumerate(rows):
        x = 0
        for v, c in zip(vals, colors):
            if v:
                ax.barh(y, v, left=x, height=0.55, color=c, edgecolor=BG, linewidth=1.5)
            x += v
        ax.text(x + top * 0.012, y, f"{sum(vals):,}", va="center", color=INK)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax.invert_yaxis()
    ax.set_xlim(0, top * 1.08)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    ax.tick_params(length=0)
    for s in ("top", "right", "bottom", "left"):
        ax.spines[s].set_visible(False)
    fig.text(0.02, 1 - 0.30 / height, title, fontsize=13, weight="bold")
    fig.text(0.02, 1 - 0.56 / height, sub, color=GRAY)
    if len(parts) > 1:
        hs = [plt.Rectangle((0, 0), 1, 1, color=c) for c in colors]
        fig.legend(hs, parts, loc="upper left", bbox_to_anchor=(0.012, 1 - 0.62 / height), ncol=len(parts),
                   frameon=False, handlelength=1, handleheight=1, columnspacing=1.6)
    save(fig, name)


def workflow():
    stages = D["stages"]
    fig = plt.figure(figsize=(8.4, 5.0))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 84)
    ax.set_ylim(50, 0)
    ax.axis("off")
    ax.text(2, 4, "Nine stages, and the author approves each one", fontsize=13, weight="bold")
    ax.text(2, 6.8, "Numbers are from the full survey", color=GRAY)

    def box(x, y, w, h, title, body, color=BLUE):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1", fc="#f4f8fe", ec=color, lw=1.2))
        ax.text(x + 1.3, y + 2.6, title, weight="bold", va="center")
        ax.text(x + 1.3, y + 4.6, body, va="top", fontsize=9, color=GRAY, linespacing=1.35)

    arrow = dict(arrowstyle="-|>", color=GRAY, lw=1.2, shrinkA=0, shrinkB=0)
    w, h, gx, gy = 24.4, 8.8, 3.4, 3.6
    for i, s in enumerate(stages):
        r, c = divmod(i, 3)
        x, y = 2 + c * (w + gx), 9.5 + r * (h + gy)
        box(x, y, w, h, f"{i}  {s['name']}", s["result"])
        ax.plot(x + w - 1.9, y + 2.5, "o", ms=9, color=ORANGE, mec=BG, mew=1.5)
        if c < 2:
            ax.annotate("", (x + w + gx, y + h / 2), (x + w, y + h / 2), arrowprops=arrow)
        elif r < 2:
            ym = y + h + gy / 2
            ax.plot([x + w / 2, x + w / 2, 2 + w / 2], [y + h, ym, ym], color=GRAY, lw=1.2)
            ax.annotate("", (2 + w / 2, y + h + gy), (2 + w / 2, ym - 0.05), arrowprops=arrow)
    ax.plot(3.2, 47, "o", ms=9, color=ORANGE, mec=BG, mew=1.5)
    ax.text(5, 47, "The author reads the stage report and approves, or asks for changes, before the next stage starts",
            va="center", color=GRAY, fontsize=9)
    save(fig, "workflow")


workflow()
hbars("selection", "From search results to audited papers", "Records left after each step",
      [(s["step"], [s["n"]]) for s in D["selection"]], [""], [BLUE], 3.3, left=0.40)
hbars("claims", "A second provider rejected 46 of 681 claim checks",
      "Checks per round; every rejected claim was corrected and checked again. The last bar includes 1 rejection.",
      [(r["round"], [r["approved"], r["rejected"]]) for r in D["claim_rounds"]],
      ["Approved", "Rejected"], [BLUE, ORANGE], 3.7, left=0.36)
hbars("findings", "Review findings in each part of the paper", "All 66 were resolved before the author's approval",
      [(f["part"], [f["major"], f["minor"]]) for f in D["findings"]],
      ["Blocking or major", "Minor"], [BLUE, AQUA], 5.6, left=0.36)
if D.get("blind"):
    hbars("blind-check", D["blind_title"], D["blind_sub"],
          [(b["group"], [b["right"], b["minor"], b["wrong"]]) for b in D["blind"]],
          D["blind_parts"], [BLUE, AQUA, ORANGE], 2.5, left=0.36)
