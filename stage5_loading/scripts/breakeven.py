"""Stage 5b: total cost of loading the QRAM's data, and the break-even point.

Run from the stage5_loading/scripts/ directory, after run_loading.py:
    python breakeven.py

Inputs:
    ../results/dram_load.csv                        DRAM time and energy (Ramulator)
    ../../stage2_cacti/results/leaf_array.csv       leaf SRAM write energy, cycle time
    ../../stage3_tree/results/query_model.csv       query cost and leakage power

Load cost of one dataset of N words:
    DRAM read    : from Ramulator (run_loading.py)
    SRAM writes  : N x CACTI write energy; one word per cycle, so N x cycle time
    Load time    : the slower of the two (they overlap)
    Leakage      : the whole QRAM (routers, wires, leaf array) leaks during the load

Break-even: with Q queries per load, the load's share of the total is
    s(Q) = E_load / (E_load + Q E_query).
Requiring s <= ETA gives the minimum reuse
    Q* = (1 - ETA) E_load / (ETA E_query),
and the same in time with T_load and T_query.

Query cost (from Stage 3, pipelined address loading, including leakage):
    broadcast = superposed address, the case quantum ML needs
    path-only = one classical address, for reference
"""
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ETA = 0.10   # loading may be at most 10% of the total

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
RES_DIR = HERE.parent / "results"

dram = pd.read_csv(RES_DIR / "dram_load.csv")
leaf = pd.read_csv(ROOT / "stage2_cacti/results/leaf_array.csv")
query = pd.read_csv(ROOT / "stage3_tree/results/query_model.csv")
d = dram.merge(leaf[["log2_N", "write_energy_J", "cycle_time_s"]], on="log2_N")
d = d.merge(query[["log2_N", "P_leak_W", "T_q_pipe_s", "E_leak_pipe_J",
                   "E_path_dyn_upper_J", "E_bcast_dyn_upper_J", "E_bcast_dyn_lower_J"]],
            on="log2_N")

# ---------------------------------------------------------------- load cost
d["E_write_J"] = d["N"] * d["write_energy_J"]
d["T_write_s"] = d["N"] * d["cycle_time_s"]
d["T_load_s"] = np.maximum(d["T_dram_s"], d["T_write_s"])
d["load_bound"] = np.where(d["T_write_s"] > d["T_dram_s"], "SRAM writes", "DRAM")
d["E_load_dyn_J"] = d["E_dram_J"] + d["E_write_J"]
d["E_load_leak_J"] = d["P_leak_W"] * d["T_load_s"]
d["E_load_J"] = d["E_load_dyn_J"] + d["E_load_leak_J"]

# ---------------------------------------------------------------- query cost
d["E_q_bcast_J"] = d["E_bcast_dyn_upper_J"] + d["E_leak_pipe_J"]
d["E_q_path_J"] = d["E_path_dyn_upper_J"] + d["E_leak_pipe_J"]


def q_star(load, per_query):
    return (1 - ETA) * load / (ETA * per_query)


d["Qstar_energy_bcast"] = q_star(d["E_load_J"], d["E_q_bcast_J"])
d["Qstar_energy_path"] = q_star(d["E_load_J"], d["E_q_path_J"])
d["Qstar_time"] = q_star(d["T_load_s"], d["T_q_pipe_s"])
# Without any leakage, in load or query (dynamic energy only)
d["Qstar_energy_bcast_noleak"] = q_star(d["E_load_dyn_J"], d["E_bcast_dyn_upper_J"])
d["Qstar_energy_path_noleak"] = q_star(d["E_load_dyn_J"], d["E_path_dyn_upper_J"])
# Superposed query versus reading every word classically (N CACTI reads)
d["E_classical_scan_J"] = d["N"] * leaf.set_index("log2_N").loc[d["log2_N"], "read_energy_J"].to_numpy()

d.to_csv(RES_DIR / "load_breakeven.csv", index=False)
(RES_DIR / "load_breakeven.json").write_text(json.dumps({
    "assumptions": {
        "eta": ETA,
        "access_pattern": "sequential 64-byte reads of contiguous 32-bit words",
        "dram": "DDR4-2400, 8 Gb x8, 1 channel, 1 rank, FR-FCFS, open row, RoBaRaCoCh; "
                "Ramulator built-in DDR4 energy model (Default currents) x 8 chips",
        "sram_writes": "N x CACTI write energy; one word per CACTI cycle",
        "load_time": "max(DRAM time, SRAM write time)",
        "leakage": "routers + wires + leaf array leak during the load (Stage 3 P_leak)",
        "query": "Stage 3, pipelined, upper leaf bound, plus leakage per query",
    },
    "rows": d.to_dict(orient="records"),
}, indent=2))

# ---------------------------------------------------------------- print
print(f"{'n':>3} {'T_load':>9} {'bound':>11} | {'DRAM':>8} {'writes':>8} {'leak':>9} {'total':>9} | "
      f"{'Q* bcast':>9} {'Q* path':>10} {'Q* time':>10}")
print(f"{'':>3} {'(us)':>9} {'':>11} | {'(uJ)':>8} {'(uJ)':>8} {'(uJ)':>9} {'(uJ)':>9} | "
      f"{'energy':>9} {'energy':>10} {'':>10}")
for _, r in d.iterrows():
    print(f"{int(r.log2_N):>3} {r.T_load_s * 1e6:9.2f} {r.load_bound:>11} | "
          f"{r.E_dram_J * 1e6:8.2f} {r.E_write_J * 1e6:8.2f} {r.E_load_leak_J * 1e6:9.2f} "
          f"{r.E_load_J * 1e6:9.2f} | {r.Qstar_energy_bcast:9.3g} {r.Qstar_energy_path:10.3g} "
          f"{r.Qstar_time:10.3g}")
print(f"\nQ* = queries that must reuse one load so that loading is at most {ETA:.0%} of the total.")
print("Saved ../results/load_breakeven.csv and .json")

# ---------------------------------------------------------------- plots
x = d["log2_N"]
fig, ax = plt.subplots(figsize=(8, 5))
ax.plot(x, d["E_dram_J"], "o-", label="DRAM reads (Ramulator)")
ax.plot(x, d["E_write_J"], "s-", label="Leaf SRAM writes (CACTI)")
ax.plot(x, d["E_load_leak_J"], "^--", label="QRAM leakage during the load")
ax.plot(x, d["E_load_J"], "k-", lw=2, label="Total load energy")
ax.set_yscale("log")
ax.set_xlabel("log$_2$ N")
ax.set_ylabel("Energy to load one dataset (J)")
ax.grid(True, which="both", alpha=0.3)
ax.legend(fontsize=8)
ax.set_title("Energy to load N 32-bit words into the QRAM")
fig.tight_layout()
fig.savefig(RES_DIR / "load_energy.png", dpi=150)

fig, ax = plt.subplots(figsize=(8, 5))
ax.plot(x, d["Qstar_energy_bcast"], "o-", color="tab:orange", label="Energy, superposed queries")
ax.plot(x, d["Qstar_energy_path"], "s-", color="tab:blue", label="Energy, classical-address queries")
ax.plot(x, d["Qstar_time"], "^-", color="tab:green", label="Time (any query)")
ax.plot(x, d["Qstar_energy_bcast_noleak"], ":", color="tab:orange", label="Energy, superposed, no leakage")
ax.axhline(1, color="grey", lw=1, ls="--")
ax.text(8.1, 1.3, "one query per load (streaming)", fontsize=8, color="grey")
ax.set_yscale("log")
ax.set_xlabel("log$_2$ N")
ax.set_ylabel(f"Queries per load for loading <= {ETA:.0%} of total")
ax.grid(True, which="both", alpha=0.3)
ax.legend(fontsize=8)
ax.set_title("Break-even reuse Q* versus memory size")
fig.tight_layout()
fig.savefig(RES_DIR / "breakeven.png", dpi=150)
print("Saved load_energy.png and breakeven.png")
