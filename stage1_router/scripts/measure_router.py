"""Extract router delay, energy and leakage from tb_router_meas.sp.

Run from the scripts/ directory after running the testbench:
    python measure_router.py          # reads and writes ../results/
    python measure_router.py lp       # reads and writes ../results/lp/

Writes router_params.json (read by Stage 3) and tb_router_meas.png
(waveforms with the measurement windows) into the same folder.
The supply voltage is read from the data file, so the same script works for
every technology.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

TECH = sys.argv[1] if len(sys.argv) > 1 else ""
RES = Path("../results") / TECH
TECH_INFO = {
    "": "PTM 45 nm bulk (2006), BSIM4",
    "hp": "PTM 45 nm bulk (2006), BSIM4",
    "lp": "PTM 45 nm low power (metal gate / high-k / strained Si), BSIM4",
}

df = pd.read_csv(RES / "tb_router_meas.txt", sep=r"\s+")
t = df.iloc[:, 0].to_numpy()
VDD = float(df["v(vdd)"].iloc[0])
V = {name: df[f"v({col})"].to_numpy() for name, col in [
    ("cap", "cap"), ("rst", "rst"), ("in", "in"), ("s", "xr.s"),
    ("d", "xr.d"), ("outl", "outl"), ("outr", "outr")]}
# ngspice reports source current flowing into the + terminal, so a supply
# that delivers power has negative current. Flip the sign.
I_router = -df["i(vdd)"].to_numpy()
I_line = -(df["i(vclk)"].to_numpy() - df["i(vclk0)"].to_numpy())

NS = 1e-9


# ------------------------------------------------------------------ helpers
def window(t0_ns, t1_ns):
    return (t >= t0_ns * NS) & (t <= t1_ns * NS)


def energy(current, t0_ns, t1_ns):
    """Energy (J) drawn from the supply between t0 and t1."""
    m = window(t0_ns, t1_ns)
    return VDD * np.trapezoid(current[m], t[m])


def mean_power(current, t0_ns, t1_ns):
    m = window(t0_ns, t1_ns)
    return VDD * np.trapezoid(current[m], t[m]) / (t[m][-1] - t[m][0])


def crossing(sig, after_ns, direction):
    """First time (s) after 'after_ns' where sig crosses VDD/2 rising/falling."""
    level = 0.5 * VDD
    v = V[sig]
    i0 = np.searchsorted(t, after_ns * NS)
    for i in range(i0, len(t) - 1):
        lo, hi = v[i], v[i + 1]
        if direction == "rise" and lo < level <= hi or \
           direction == "fall" and lo > level >= hi:
            return t[i] + (level - lo) / (hi - lo) * (t[i + 1] - t[i])
    raise RuntimeError(f"No {direction} crossing of {sig} after {after_ns} ns")


def delay(trig, trig_dir, targ, targ_dir, after_ns):
    t_trig = crossing(trig, after_ns, trig_dir)
    return crossing(targ, t_trig / NS, targ_dir) - t_trig


def level_at(sig, t_ns):
    return np.interp(t_ns * NS, t, V[sig])


# ------------------------------------------- sanity checks on the sequence
STATE_CHECKS = [  # (time ns, s, d) expected after each operation
    (2.4, 0, None), (4.3, 1, 1), (8.3, 1, 1), (10.3, 0, None), (12.3, 1, 1),
    (16.3, 0, None), (18.3, 1, 0), (22.3, 0, None), (26.3, 1, 0),
]
ok = True
for t_ns, s_exp, d_exp in STATE_CHECKS:
    for sig, exp in (("s", s_exp), ("d", d_exp)):
        if exp is None:
            continue
        v = level_at(sig, t_ns) / VDD
        if (v > 0.9) != bool(exp) or (0.1 <= v <= 0.9):
            ok = False
            print(f"STATE CHECK FAILED at {t_ns} ns: {sig} = {v * VDD:.3f} V, expected {exp}")
print(f"VDD = {VDD:.2f} V. " +
      ("State sequence as expected." if ok else "WARNING: state sequence wrong, numbers invalid."))

# ------------------------------------------------------------ leakage
P_leak_W = mean_power(I_router, 22.6, 24.6)
P_leak_set = mean_power(I_router, 26.6, 28.9)
P_leak = 0.5 * (P_leak_W + P_leak_set)

# ------------------------------------------------------------ energies
# (name, t0, t1) windows in ns. Edge windows hold one full cap pulse.
WINDOWS = {
    "in_W_rise": (2.4, 2.8), "set_01": (2.8, 4.4), "pass_fall_R1": (4.4, 4.8),
    "hold_1": (4.8, 6.4), "pass_rise_R1": (6.4, 6.8), "hold_2": (6.8, 8.4),
    "reset_1": (8.8, 10.4), "set_11": (10.8, 12.4), "pass_fall_R2": (12.4, 12.8),
    "hold_3": (12.8, 14.4), "pass_rise_R2": (14.4, 14.8), "reset_2": (14.8, 16.4),
    "in_W_fall": (16.4, 16.8), "set_10": (16.8, 18.4), "pass_rise_L": (18.4, 18.8),
    "hold_4": (18.8, 20.4), "pass_fall_L": (20.4, 20.8), "reset_3": (20.8, 22.4),
    "set_00": (24.8, 26.4),
}
E_router, E_ctrl = {}, {}
for name, (t0, t1) in WINDOWS.items():
    # subtract the leakage that would have flowed anyway during the window
    E_router[name] = energy(I_router, t0, t1) - P_leak * (t1 - t0) * NS
    E_ctrl[name] = energy(I_line, t0, t1)


def avg(d, keys):
    return float(np.mean([d[k] for k in keys]))


# set_XY: old direction X, absorbed bit Y. All four cases = uniform random bits.
SET = ["set_01", "set_11", "set_10", "set_00"]
PASS = ["pass_fall_R1", "pass_rise_R1", "pass_fall_R2", "pass_rise_R2",
        "pass_rise_L", "pass_fall_L"]
HOLD = ["hold_1", "hold_2", "hold_3", "hold_4"]
RESET = ["reset_1", "reset_2", "reset_3"]
INW = ["in_W_rise", "in_W_fall"]

# ------------------------------------------------------------ delays
t_set_list = [delay("cap", "rise", "s", "rise", t0) for t0 in (2.9, 10.9, 16.9, 24.9)]
t_set_list += [delay("cap", "rise", "d", "rise", 2.9), delay("cap", "rise", "d", "fall", 16.9)]
t_set = max(t_set_list)
t_pass_list = [
    delay("in", "fall", "outr", "fall", 4.4), delay("in", "rise", "outr", "rise", 6.4),
    delay("in", "fall", "outr", "fall", 12.4), delay("in", "rise", "outr", "rise", 14.4),
    delay("in", "rise", "outl", "rise", 18.4), delay("in", "fall", "outl", "fall", 20.4),
]
t_reset = max(delay("cap", "rise", "s", "fall", t0) for t0 in (8.9, 14.9, 20.9))

# ------------------------------------------------------------ results
params = {
    "meta": {
        "technology": TECH_INFO.get(TECH, TECH),
        "vdd_V": VDD,
        "load": "each output drives one router input (one inverter gate); no wire",
        "energy_note": "router = router supply only; ctrl_line = energy to drive the "
                       "router's cap (and rst) pins, driver self-energy subtracted. "
                       "Leakage over each window is subtracted.",
    },
    "delay_s": {
        "t_set": t_set,
        "t_pass": float(np.mean(t_pass_list)),
        "t_pass_max": float(np.max(t_pass_list)),
        "t_reset": t_reset,
    },
    "energy_J": {
        "set_router": avg(E_router, SET),
        "set_router_min": min(E_router[k] for k in SET),
        "set_router_max": max(E_router[k] for k in SET),
        "set_ctrl_line": avg(E_ctrl, SET),
        "pass_per_transition": avg(E_router, PASS),
        "hold_router": avg(E_router, HOLD),
        "hold_ctrl_line": avg(E_ctrl, HOLD),
        "reset_router": avg(E_router, RESET),
        "reset_ctrl_line": avg(E_ctrl, RESET),
        "input_toggle_in_W": avg(E_router, INW),
    },
    "leakage_W": {"waiting": P_leak_W, "set": P_leak_set, "mean": P_leak},
    "raw_windows_J": {"router": E_router, "ctrl_line": E_ctrl},
}
params["energy_J"]["set_total"] = params["energy_J"]["set_router"] + params["energy_J"]["set_ctrl_line"]
params["energy_J"]["hold_total"] = params["energy_J"]["hold_router"] + params["energy_J"]["hold_ctrl_line"]
params["energy_J"]["reset_total"] = params["energy_J"]["reset_router"] + params["energy_J"]["reset_ctrl_line"]

with open(RES / "router_params.json", "w") as f:
    json.dump(params, f, indent=2)

# ------------------------------------------------------------ print summary
e = params["energy_J"]
print()
print("Delays")
print(f"  t_set   (cap edge -> state settled) : {t_set * 1e12:7.2f} ps")
print(f"  t_pass  (in -> out, mean / max)     : {params['delay_s']['t_pass'] * 1e12:7.2f} / "
      f"{params['delay_s']['t_pass_max'] * 1e12:.2f} ps")
print(f"  t_reset (cap edge -> s = 0)         : {t_reset * 1e12:7.2f} ps")
print()
print("Energy per operation              router   ctrl line     total")
for op, r, c in [("set (absorb a bit)", "set_router", "set_ctrl_line"),
                 ("hold (cap pulse, no change)", "hold_router", "hold_ctrl_line"),
                 ("reset", "reset_router", "reset_ctrl_line")]:
    print(f"  {op:30s} {e[r] * 1e15:7.3f} fJ {e[c] * 1e15:7.3f} fJ {(e[r] + e[c]) * 1e15:7.3f} fJ")
print(f"  {'pass (per input transition)':30s} {e['pass_per_transition'] * 1e15:7.3f} fJ")
print(f"  {'input toggle while in W':30s} {e['input_toggle_in_W'] * 1e15:7.3f} fJ")
print()
print("Leakage")
print(f"  waiting : {P_leak_W * 1e9:9.4f} nW")
print(f"  set     : {P_leak_set * 1e9:9.4f} nW")
print()
print(f"Saved {RES / 'router_params.json'}")

# ------------------------------------------------------------ plot
fig, axes = plt.subplots(4, 1, figsize=(12, 9), sharex=True)
t_ns = t / NS
for ax, names in zip(axes[:3], [["cap", "rst"], ["in", "s", "d"], ["outl", "outr"]]):
    for n in names:
        ax.plot(t_ns, V[n], label=n)
    ax.set_ylabel("V")
    ax.set_ylim(-0.1, 1.15 * VDD)
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(True)
axes[3].plot(t_ns, I_router * 1e6, label="router supply")
axes[3].plot(t_ns, I_line * 1e6, label="ctrl line (driver-subtracted)")
axes[3].set_ylabel("Current (uA)")
axes[3].legend(loc="upper right", fontsize=8)
axes[3].grid(True)
colors = {"set": "tab:green", "pass": "tab:orange", "hold": "tab:grey",
          "reset": "tab:red", "in_W": "tab:purple"}
for name, (t0, t1) in WINDOWS.items():
    c = next(v for k, v in colors.items() if name.startswith(k))
    for ax in axes:
        ax.axvspan(t0, t1, color=c, alpha=0.12)
for t0, t1 in [(22.6, 24.6), (26.6, 28.9)]:
    for ax in axes:
        ax.axvspan(t0, t1, color="tab:blue", alpha=0.08)
axes[0].set_title("Measurement windows: green set, orange pass, grey hold, red reset, "
                  "purple input-in-W, blue leakage", fontsize=9)
axes[-1].set_xlabel("Time (ns)")
fig.tight_layout()
fig.savefig(RES / "tb_router_meas.png", dpi=150)
print(f"Saved {RES / 'tb_router_meas.png'}")
