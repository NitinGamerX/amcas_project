"""Check and plot the router functional test (tb_router_func.sp).

Run from the scripts/ directory after running the testbench:
    python check_router_func.py
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

df = pd.read_csv("../results/tb_router_func.txt", sep=r"\s+")
t = df.iloc[:, 0].to_numpy()

SIG = {
    "cap": "v(cap)", "rst": "v(rst)", "in": "v(in)",
    "s": "v(xr.s)", "d": "v(xr.d)", "outl": "v(outl)", "outr": "v(outr)",
}


def value(name, t_ns):
    """Voltage of a signal at a given time (ns)."""
    return np.interp(t_ns * 1e-9, t, df[SIG[name]].to_numpy())


# (time in ns, signal, expected logic value, what is being checked)
CHECKS = [
    (1.3, "s", 0, "after reset: router is in W"),
    (1.3, "outl", 0, "in W: outl stays 0 while in = 1"),
    (1.3, "outr", 0, "in W: outr stays 0 while in = 1"),
    (1.8, "s", 1, "absorb: router is set"),
    (1.8, "d", 1, "absorb in = 1: direction is R"),
    (1.8, "outr", 1, "set to R: in = 1 forwarded to outr"),
    (1.8, "outl", 0, "set to R: outl stays 0"),
    (2.4, "outr", 0, "set to R: in = 0 forwarded to outr"),
    (3.0, "d", 1, "edge at 2.5 ns with in = 0 did not change direction"),
    (3.0, "outr", 1, "still R: in = 1 forwarded to outr"),
    (3.0, "outl", 0, "still R: outl stays 0"),
    (3.4, "outr", 0, "still R: in = 0 forwarded to outr"),
    (4.0, "outr", 1, "still R after edge at 3.5 ns"),
    (4.0, "outl", 0, "still R: outl stays 0"),
    (5.0, "s", 0, "second reset: router is in W"),
    (5.0, "outl", 0, "in W: outl stays 0 while in = 1"),
    (5.0, "outr", 0, "in W: outr stays 0 while in = 1"),
    (6.0, "s", 1, "absorb: router is set"),
    (6.0, "d", 0, "absorb in = 0: direction is L"),
    (6.0, "outl", 1, "set to L: in = 1 forwarded to outl"),
    (6.0, "outr", 0, "set to L: outr stays 0"),
    (6.2, "outl", 0, "set to L: in = 0 forwarded to outl"),
    (6.6, "d", 0, "edge at 6.5 ns with in = 1 did not change direction"),
    (6.6, "outl", 1, "still L: in = 1 forwarded to outl"),
    (6.6, "outr", 0, "still L: outr stays 0"),
    (6.9, "outl", 0, "still L: in = 0 forwarded to outl"),
    (7.1, "outl", 1, "still L: in = 1 forwarded to outl"),
    (8.0, "s", 0, "third reset: router is in W"),
    (8.0, "outl", 0, "in W: outl stays 0 while in = 1"),
    (8.0, "outr", 0, "in W: outr stays 0 while in = 1"),
]

fails = 0
for t_ns, name, expected, what in CHECKS:
    v = value(name, t_ns)
    ok = v > 0.9 if expected == 1 else v < 0.1
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  t={t_ns:4.1f} ns  {name:4s} = {v:5.3f} V  ({what})")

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
    ax.set_ylim(-0.1, 1.2)
    ax.grid(True)
    ax.legend(loc="upper right", fontsize=8)
for edge in np.arange(0.5, 8.0, 1.0):
    for ax in axes:
        ax.axvline(edge, color="grey", lw=0.5, ls=":")
axes[-1].set_xlabel("Time (ns)  (dotted lines: cap rising edges)")
fig.tight_layout()
fig.savefig("../results/tb_router_func.png", dpi=150)
print("Saved ../results/tb_router_func.png")
