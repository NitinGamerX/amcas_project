"""Compare the gem5 host runs with the Stage 3 and Stage 5 models.

Run from the gem5_host/scripts/ directory after run_gem5_sweep.py:
    python analyze_gem5.py

Three comparisons per scenario and N:
  1. Load time: gem5 (CPU + caches + DDR4 + leaf memory) versus the Stage 5
     model, max(DRAM time from Ramulator, N x leaf write time).
  2. DRAM energy during the load: gem5's DRAMPower statistics versus Ramulator's.
     Command energy (activate, precharge, read, write) is compared directly; the
     background power of the rank is printed separately for both tools, because
     background energy scales with the load time, and gem5's load takes longer
     (the CPU waits for each leaf write).
  3. Reading every word: a classical CPU scan of the leaf memory (gem5) versus
     one superposed QRAM query, which reaches all N leaves at once (Stage 3).

Outputs (../results/):
    gem5_comparison.csv, gem5_load_time.png, gem5_dram_energy.png, gem5_scan_vs_query.png
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
ROOT = BASE.parent
RES = BASE / "results"
SCEN = {  # name: (results subfolder, label, colour)
    "baseline": ("", "Baseline", "tab:red"),
    "lowpower": ("lowpower", "Low power (LSTP SRAM)", "tab:blue"),
    "lowpower_mram": ("lowpower_mram", "Low power + STT-MRAM", "tab:green"),
}

g = pd.read_csv(RES / "gem5_runs.csv")
rows = []
for name, (sub, _, _) in SCEN.items():
    load = g[(g.scenario == name) & (g["mode"] == "load")].set_index("log2_N")
    scan = g[(g.scenario == name) & (g["mode"] == "scan")].set_index("log2_N")
    s5 = pd.read_csv(ROOT / "stage5_loading/results" / sub / "load_breakeven.csv").set_index("log2_N")
    s3 = pd.read_csv(ROOT / "stage3_tree/results" / sub / "query_model.csv").set_index("log2_N")
    for n in load.index:
        N = 2 ** n
        rows.append({
            "scenario": name, "log2_N": n, "N": N,
            "gem5_load_s": load.loc[n, "sim_seconds"],
            "model_load_s": s5.loc[n, "T_load_s"],
            "model_dram_s": s5.loc[n, "T_dram_s"],
            "model_write_s": s5.loc[n, "T_write_s"],
            "gem5_per_word_ns": load.loc[n, "sim_seconds"] / N * 1e9,
            "leaf_write_ns": load.loc[n, "leaf_latency_ns"],
            "gem5_dram_reads": load.loc[n, "dram_read_reqs"],
            "expected_lines": N * 4 // 64,
            "gem5_leaf_writes": load.loc[n, "leaf_writes"],
            "gem5_dram_J": load.loc[n, "dram_total_pJ"] * 1e-12,
            "gem5_dram_background_J": (load.loc[n, "dram_act_back_pJ"]
                                       + load.loc[n, "dram_pre_back_pJ"]) * 1e-12,
            "ramulator_dram_J": s5.loc[n, "E_dram_J"],
            "gem5_dram_access_J": (load.loc[n, "dram_act_pJ"] + load.loc[n, "dram_pre_pJ"]
                                   + load.loc[n, "dram_read_pJ"]
                                   + load.loc[n, "dram_write_pJ"]) * 1e-12,
            "ramulator_dram_cmd_J": s5.loc[n, "E_dram_cmd_J"],
            "gem5_dram_bg_W": (load.loc[n, "dram_act_back_pJ"] + load.loc[n, "dram_pre_back_pJ"])
                              * 1e-12 / load.loc[n, "sim_seconds"],
            "ramulator_dram_bg_W": s5.loc[n, "E_dram_background_J"] / s5.loc[n, "T_dram_s"],
            "gem5_scan_s": scan.loc[n, "sim_seconds"] if n in scan.index else float("nan"),
            "qram_query_s": s3.loc[n, "T_q_pipe_s"],
        })
d = pd.DataFrame(rows)
d["load_time_ratio"] = d["gem5_load_s"] / d["model_load_s"]
d["dram_energy_ratio"] = d["gem5_dram_J"] / d["ramulator_dram_J"]
d["dram_access_ratio"] = d["gem5_dram_access_J"] / d["ramulator_dram_cmd_J"]
d["scan_over_query"] = d["gem5_scan_s"] / d["qram_query_s"]
d.to_csv(RES / "gem5_comparison.csv", index=False)

print(f"{'scenario':14s} {'n':>3} | {'gem5 load':>11} {'model':>11} {'ratio':>6} {'ns/word':>8} "
      f"{'leaf ns':>8} | {'DRAM rd':>8} {'lines':>8} | {'gem5 DRAM':>10} {'Ramulator':>10} | "
      f"{'CPU scan':>11} {'QRAM query':>10} {'ratio':>9} | {'access':>6} {'bg gem5':>8} {'bg Ram':>7}")
for _, r in d.iterrows():
    print(f"{r.scenario:14s} {r.log2_N:>3} | {r.gem5_load_s * 1e6:9.2f}us {r.model_load_s * 1e6:9.2f}us "
          f"{r.load_time_ratio:6.2f} {r.gem5_per_word_ns:8.2f} {r.leaf_write_ns:8.2f} | "
          f"{r.gem5_dram_reads:8.0f} {r.expected_lines:8d} | {r.gem5_dram_J * 1e6:8.2f}uJ "
          f"{r.ramulator_dram_J * 1e6:8.2f}uJ | {r.gem5_scan_s * 1e6:9.2f}us "
          f"{r.qram_query_s * 1e9:8.2f}ns {r.scan_over_query:9.3g} | {r.dram_access_ratio:6.2f} "
          f"{r.gem5_dram_bg_W:7.3f}W {r.ramulator_dram_bg_W:6.3f}W")
print(f"Saved {RES / 'gem5_comparison.csv'}")

# ---------------------------------------------------------------- plots
def lines(ax, y1, y2, ylabel, title, l1, l2):
    for name, (_, label, c) in SCEN.items():
        s = d[d.scenario == name]
        ax.plot(s.log2_N, s[y1], "o-", color=c, label=f"{label}: {l1}")
        ax.plot(s.log2_N, s[y2], "--", color=c, label=f"{label}: {l2}")
    ax.set_yscale("log")
    ax.set_xlabel("log$_2$ N")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=7)


for fname, y1, y2, ylabel, title, l1, l2 in [
    ("gem5_load_time.png", "gem5_load_s", "model_load_s", "Load time (s)",
     "Loading N words: gem5 host versus the Stage 5 model", "gem5", "Stage 5 model"),
    ("gem5_dram_energy.png", "gem5_dram_access_J", "ramulator_dram_cmd_J", "DRAM energy (J)",
     "DRAM command energy during the load: gem5 versus Ramulator", "gem5", "Ramulator"),
    ("gem5_scan_vs_query.png", "gem5_scan_s", "qram_query_s", "Time (s)",
     "Reading all N words: classical CPU scan versus one superposed query",
     "CPU scan (gem5)", "QRAM query (Stage 3)"),
]:
    fig, ax = plt.subplots(figsize=(8, 5))
    lines(ax, y1, y2, ylabel, title, l1, l2)
    fig.tight_layout()
    fig.savefig(RES / fname, dpi=150)
print("Saved gem5_load_time.png, gem5_dram_energy.png, gem5_scan_vs_query.png")
