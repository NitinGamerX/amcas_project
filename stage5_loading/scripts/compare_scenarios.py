"""Compare the three technology scenarios across Stages 3 and 5.

Run from the stage5_loading/scripts/ directory, after qram_tree_model.py and
breakeven.py have been run for every scenario:
    python compare_scenarios.py

Scenarios:
    baseline       PTM 45 nm 2006 router (1.0 V) + CACTI itrs-hp SRAM leaves
    lowpower       PTM 45 nm LP router (1.1 V)   + CACTI itrs-lstp SRAM leaves
    lowpower_mram  PTM 45 nm LP router (1.1 V)   + NVSim STT-MRAM leaves

Outputs (../results/comparison/):
    summary.csv           key numbers for every scenario at every N
    comparison_query.png  leakage, query latency, path-only and broadcast energy
    comparison_load.png   load time, load energy and break-even reuse Q*
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = HERE.parent / "results" / "comparison"
OUT.mkdir(parents=True, exist_ok=True)

SCENARIOS = {  # name: (results subfolder, label, colour)
    "baseline": ("", "Baseline: 2006 card + HP SRAM", "tab:red"),
    "lowpower": ("lowpower", "Low power: LP card + LSTP SRAM", "tab:blue"),
    "lowpower_mram": ("lowpower_mram", "Low power + STT-MRAM leaves", "tab:green"),
}

frames = []
for name, (sub, _, _) in SCENARIOS.items():
    q = pd.read_csv(ROOT / "stage3_tree/results" / sub / "query_model.csv")
    b = pd.read_csv(HERE.parent / "results" / sub / "load_breakeven.csv")
    d = q.merge(b[["log2_N", "T_load_s", "E_load_J", "E_load_leak_J", "E_dram_J", "E_write_J",
                   "Qstar_energy_bcast", "Qstar_energy_path", "Qstar_time"]], on="log2_N")
    d["E_q_path_J"] = d["E_path_dyn_upper_J"] + d["E_leak_pipe_J"]
    d["E_q_bcast_J"] = d["E_bcast_dyn_upper_J"] + d["E_leak_pipe_J"]
    d.insert(0, "scenario", name)
    frames.append(d)
allres = pd.concat(frames, ignore_index=True)
cols = ["scenario", "log2_N", "P_leak_W", "P_leak_routers_W", "P_leak_leaf_W", "T_q_pipe_s",
        "baseline_access_s", "E_q_path_J", "E_q_bcast_J", "E_leak_pipe_J", "area_total_mm2",
        "T_load_s", "E_load_J", "E_load_leak_J", "Qstar_energy_bcast", "Qstar_energy_path",
        "Qstar_time"]
allres[cols].to_csv(OUT / "summary.csv", index=False)

# ---------------------------------------------------------------- print
for n in (16, 20):
    print(f"\nN = 2^{n}")
    print(f"{'':32s} {'baseline':>12} {'lowpower':>12} {'lp + MRAM':>12}")
    rows = [
        ("Leakage power (mW)", "P_leak_W", 1e3, ".3g"),
        ("  of which routers (mW)", "P_leak_routers_W", 1e3, ".3g"),
        ("  of which leaves (mW)", "P_leak_leaf_W", 1e3, ".3g"),
        ("Query latency, pipelined (ns)", "T_q_pipe_s", 1e9, ".3g"),
        ("Classical read (ns)", "baseline_access_s", 1e9, ".3g"),
        ("Path-only query incl. leak (pJ)", "E_q_path_J", 1e12, ".3g"),
        ("Superposed query incl. leak (uJ)", "E_q_bcast_J", 1e6, ".3g"),
        ("Area (mm2)", "area_total_mm2", 1, ".3g"),
        ("Load time (ms)", "T_load_s", 1e3, ".3g"),
        ("Load energy (uJ)", "E_load_J", 1e6, ".3g"),
        ("Q*, energy, superposed", "Qstar_energy_bcast", 1, ".3g"),
        ("Q*, time", "Qstar_time", 1, ".3g"),
    ]
    for label, col, scale, fmt in rows:
        vals = [allres[(allres.scenario == s) & (allres.log2_N == n)][col].iloc[0] * scale
                for s in SCENARIOS]
        print(f"{label:32s} " + " ".join(f"{v:>12{fmt}}" for v in vals))
print(f"\nSaved {OUT / 'summary.csv'}")


# ---------------------------------------------------------------- plots
def panel(ax, col, scale, ylabel, title, extra=None):
    for name, (_, label, colour) in SCENARIOS.items():
        d = allres[allres.scenario == name]
        ax.plot(d["log2_N"], d[col] * scale, "o-", ms=3, color=colour, label=label)
        if extra:
            ax.plot(d["log2_N"], d[extra] * scale, "--", color=colour, lw=1)
    ax.set_yscale("log")
    ax.set_xlabel("log$_2$ N")
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=10)
    ax.grid(True, which="both", alpha=0.3)


fig, axes = plt.subplots(2, 2, figsize=(13, 9))
panel(axes[0, 0], "P_leak_W", 1e3, "Leakage power (mW)", "Standing leakage of the whole QRAM")
panel(axes[0, 1], "T_q_pipe_s", 1e9, "Latency (ns)",
      "Query latency, pipelined (dashed: classical read)", extra="baseline_access_s")
panel(axes[1, 0], "E_q_path_J", 1e12, "Energy per query (pJ)",
      "Classical-address query, incl. leakage (dashed: classical read)", extra="baseline_read_J")
panel(axes[1, 1], "E_q_bcast_J", 1e12, "Energy per query (pJ)",
      "Superposed (broadcast) query, incl. leakage")
axes[0, 0].legend(fontsize=8)
fig.tight_layout()
fig.savefig(OUT / "comparison_query.png", dpi=150)

fig, axes = plt.subplots(2, 2, figsize=(13, 9))
panel(axes[0, 0], "T_load_s", 1e3, "Load time (ms)", "Time to load one dataset")
panel(axes[0, 1], "E_load_J", 1e6, "Load energy (uJ)",
      "Energy to load one dataset (dashed: leakage part)", extra="E_load_leak_J")
panel(axes[1, 0], "Qstar_energy_bcast", 1, "Queries per load",
      "Break-even reuse Q*, energy, superposed queries")
panel(axes[1, 1], "Qstar_time", 1, "Queries per load", "Break-even reuse Q*, time")
axes[0, 0].legend(fontsize=8)
fig.tight_layout()
fig.savefig(OUT / "comparison_load.png", dpi=150)
print(f"Saved {OUT / 'comparison_query.png'} and comparison_load.png")
