"""Redraw results/collusion.png from results/results.json."""

import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, ".")
from experiments.run_experiments import (
    C_AQUA,
    C_BLUE,
    EPS,
    GRID,
    INK2,
    N_RECIPIENTS,
)

C_VIOLET = "#4a3aa7"
STYLES = [("majority", C_BLUE, "o"), ("random", C_AQUA, "s"),
          ("minority", C_VIOLET, "^")]

res = json.load(open("results/results.json"))["collusion"]
cs, data, n_trials = res["c_values"], res["data"], res["n_trials"]
c_max, m = res["design_c_max"], None
budget = json.load(open("results/results.json"))["capacity"]["budget"]["c=8"]
m = budget["tardos_bits_m"]

fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.4))

ax = axes[0]
for name, color, mk in STYLES:
    ax.plot(cs, data[name]["catch"], color=color, marker=mk,
            label=f"{name} strategy", alpha=0.85)
ax.axvline(c_max, color=GRID, linewidth=1.2, zorder=0)
ax.text(c_max, 0.902, " design bound c=8", fontsize=8, color=INK2, va="bottom")
ax.set_xlabel("actual colluders c")
ax.set_ylabel("catch rate")
ax.set_ylim(0.9, 1.005)
ax.set_title("Catch rate (≥1 true colluder accused) — y zoomed", fontsize=11)
ax.legend(loc="lower left", fontsize=9)

ax = axes[1]
for name, color, mk in STYLES:
    ax.scatter(cs, data[name]["false"], color=color, marker=mk, s=45,
               label=f"{name} strategy", alpha=0.85)
ax.axhline(EPS, color=GRID, linewidth=1.4, zorder=0)
ax.text(15.9, EPS, f" design ε={EPS:g}", fontsize=8, color=INK2, va="bottom",
        ha="right")
ax.axvline(c_max, color=GRID, linewidth=1.2, zorder=0)
ax.set_xlabel("actual colluders c")
ax.set_ylabel("false accusation rate")
ax.set_ylim(-0.0004, 0.0075)
ax.set_title(
    f"False accusations (markers = point estimates, {n_trials} trials)",
    fontsize=11)
ax.legend(loc="upper left", fontsize=9)

fig.suptitle(
    f"Collusion tracing  (n={N_RECIPIENTS}, design c≤{c_max}, ε={EPS:g}, "
    f"m={m} bits, {n_trials} trials/point)",
    y=1.02, fontsize=12)
fig.savefig("results/collusion.png", dpi=160, bbox_inches="tight")
print("wrote results/collusion.png")
