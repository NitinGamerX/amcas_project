"""Check and plot the router functional test (tb_router_func.sp).

Run from the scripts/ directory after running the testbench:
    python check_router_func.py            # reads ../results/
    python check_router_func.py lp         # reads ../results/lp/

Logic levels are judged against the supply in the data file:
a 1 must be above 90% of VDD and a 0 below 10% of VDD.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

RES = Path("../results") / (sys.argv[1] if len(sys.argv) > 1 else "")
df = pd.read_csv(RES / "tb_router_func.txt", sep=r"\s+")
t = df.iloc[:, 0].to_numpy()
VDD = float(df["v(vdd)"].iloc[0])

SIG = {
    "cap": "v(cap)", "rst": "v(rst)", "in": "v(in)",
    "s": "v(xr.s)", "d": "v(xr.d)", "outl": "v(outl)", "outr": "v(outr)",
}


def value(name, t_ns):
    """Voltage of a signal at a given time (ns)."""
    return np.interp(t_ns * 1e-9, t, df[SIG[name]].to_numpy())


# (time in ns, signal, expected logic value, what is being checked)
# Each check is taken just before the next input or cap event, so that slower
# technologies have time to settle (the low-power card needs about 130 ps).
CHECKS = [
    (1.45, "s", 0, "after reset: router is in W"),
    (1.45, "outl", 0, "in W: outl stays 0 while in = 1"),
    (1.45, "outr", 0, "in W: outr stays 0 while in = 1"),
    (1.95, "s", 1, "absorb: router is set"),
    (1.95, "d", 1, "absorb in = 1: direction is R"),
    (1.95, "outr", 1, "set to R: in = 1 forwarded to outr"),
    (1.95, "outl", 0, "set to R: outl stays 0"),
    (2.45, "outr", 0, "set to R: in = 0 forwarded to outr"),
    (3.15, "d", 1, "edge at 2.5 ns with in = 0 did not change direction"),
    (3.15, "outr", 1, "still R: in = 1 forwarded to outr"),
    (3.15, "outl", 0, "still R: outl stays 0"),
    (3.45, "outr", 0, "still R: in = 0 forwarded to outr"),
    (4.4, "outr", 1, "still R after edge at 3.5 ns"),
    (4.4, "outl", 0, "still R: outl stays 0"),
    (5.15, "s", 0, "second reset: router is in W"),
    (5.15, "outl", 0, "in W: outl stays 0 while in = 1"),
    (5.15, "outr", 0, "in W: outr stays 0 while in = 1"),
    (6.05, "s", 1, "absorb: router is set"),
    (6.05, "d", 0, "absorb in = 0: direction is L"),
    (6.05, "outl", 1, "set to L: in = 1 forwarded to outl"),
    (6.05, "outr", 0, "set to L: outr stays 0"),
    (6.28, "outl", 0, "set to L: in = 0 forwarded to outl"),
    (6.75, "d", 0, "edge at 6.5 ns with in = 1 did not change direction"),
    (6.75, "outl", 1, "still L: in = 1 forwarded to outl"),
    (6.75, "outr", 0, "still L: outr stays 0"),
    (6.98, "outl", 0, "still L: in = 0 forwarded to outl"),
    (7.45, "outl", 1, "still L: in = 1 forwarded to outl"),
    (8.4, "s", 0, "third reset: router is in W"),
    (8.4, "outl", 0, "in W: outl stays 0 while in = 1"),
    (8.4, "outr", 0, "in W: outr stays 0 while in = 1"),
]

print(f"VDD = {VDD:.2f} V (thresholds: 1 above {0.9 * VDD:.2f} V, 0 below {0.1 * VDD:.2f} V)")
fails = 0
for t_ns, name, expected, what in CHECKS:
    v = value(name, t_ns)
    ok = v > 0.9 * VDD if expected == 1 else v < 0.1 * VDD
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  t={t_ns:5.2f} ns  {name:4s} = {v:5.3f} V  ({what})")

print()
print("ALL ROUTER FUNCTIONAL CHECKS PASSED" if fails == 0
      else f"{fails} ROUTER FUNCTIONAL CHECK(S) FAILED")

# ---- Plot ----
panels = [
    ("Control", ["cap", "rst"]),
    ("Input bit", ["in"]),
    ("Router state", ["s", "d"]),
    ("Outputs", ["outl", "outr"]),
]
t_ns = t * 1e9
fig, axes = plt.subplots(len(panels), 1, figsize=(10, 9), sharex=True)
for ax, (title, names) in zip(axes, panels):
    for name in names:
        ax.plot(t_ns, df[SIG[name]], label=name)
    ax.set_title(title)
    ax.set_ylabel("V")
    ax.set_ylim(-0.1, 1.15 * VDD)
    ax.grid(True)
    ax.legend(loc="upper right", fontsize=8)
for edge in np.arange(0.5, 8.0, 1.0):
    for ax in axes:
        ax.axvline(edge, color="grey", lw=0.5, ls=":")
axes[-1].set_xlabel("Time (ns)  (dotted lines: cap rising edges)")
fig.tight_layout()
fig.savefig(RES / "tb_router_func.png", dpi=150)
print(f"Saved {RES / 'tb_router_func.png'}")
