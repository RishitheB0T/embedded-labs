"""
plotstyle.py - one look for every plot in the labs.

Plots are saved as PNG files into out/ (nothing pops up, so the labs also
run on a server or in CI). Open them with any image viewer.
"""
import os

import matplotlib

matplotlib.use("Agg")           # draw into files, no window needed
import matplotlib.pyplot as plt  # noqa: E402

# Fixed colour order (colour-blind-safe): blue, orange, aqua; grey for targets.
BLUE, ORANGE, AQUA, YELLOW, MAGENTA = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"
GREEN, VIOLET, RED = "#008a17", "#6a4ce2", "#ec4647"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
TARGET = "#444444"

plt.rcParams.update({
    "figure.dpi": 100,
    "savefig.dpi": 110,
    "font.size": 10.5,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.labelcolor": INK,
    "axes.edgecolor": "#bbbbbb",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "lines.linewidth": 1.8,
    "legend.frameon": False,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
})


def save(fig, out_dir, name):
    path = os.path.join(out_dir, name)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    print(f"  saved plot {os.path.relpath(path)}")
    return path
