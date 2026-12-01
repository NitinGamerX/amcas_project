"""Stage 3: latency, energy and area of one bucket-brigade QRAM query versus N.

Run from the stage3_tree/scripts/ directory:
    python qram_tree_model.py                  # baseline, writes ../results/
    python qram_tree_model.py lowpower         # writes ../results/lowpower/
    python qram_tree_model.py lowpower_mram    # writes ../results/lowpower_mram/

Scenarios (router from Stage 1, leaves and wires from Stage 2):
    baseline       PTM 45 nm 2006 router, 1.0 V   + CACTI itrs-hp SRAM leaves
    lowpower       PTM 45 nm LP router, 1.1 V     + CACTI itrs-lstp SRAM leaves
    lowpower_mram  PTM 45 nm LP router, 1.1 V     + NVSim STT-MRAM leaves (LSTP periphery)
Wires come from CACTI with the matching device type (itrs-lstp for both
low-power scenarios).

Outputs (in the scenario's results folder):
    query_model.csv, query_model.json
    query_latency.png, query_energy.png, energy_breakdown.png

Model summary (see ../DESIGN.md for the full description):
  * Routers form a binary tree with n = log2 N levels; level l has 2^l routers.
  * Wires follow an H-tree over a square footprint (leaf array + routers).
  * A query = address loading, data bus down, leaf access, data bus up,
    address retrieval (loading in reverse, with reset instead of set).
  * Path-only   : the n routers and wire segments of one address path.
  * Broadcast   : every router and every wire segment in the tree, because the
                  controller cannot know which branches a superposed query uses.
  * Leaf access : path-only reads one word; broadcast reads all N words in
                  parallel, reported as an upper and a lower bound.
  * Leakage of all routers, wires and the leaf array is charged over the query.
"""
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# ------------------------------------------------------------------ settings
ALPHA = 0.5              # probability that a bit toggles a line it travels on
ROUTER_TRANSISTORS = 76  # transistor count of the Stage 1 router cell
# Router area estimate: Nangate 45 nm Open Cell Library NAND2_X1 is 0.798 um^2
# for 4 transistors, i.e. about 0.2 um^2 per transistor in standard-cell logic.
AREA_PER_TRANSISTOR_UM2 = 0.798 / 4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SCENARIOS = {
    "baseline": {
        "router": "stage1_router/results/router_params.json",
        "leaf": "stage2_cacti/results/leaf_array.csv",
        "wires": "stage2_cacti/results/cacti_params.json",
        "out": "",
    },
    "lowpower": {
        "router": "stage1_router/results/lp/router_params.json",
        "leaf": "stage2_cacti/results/lstp/leaf_array.csv",
        "wires": "stage2_cacti/results/lstp/cacti_params.json",
        "out": "lowpower",
    },
    "lowpower_mram": {
        "router": "stage1_router/results/lp/router_params.json",
        "leaf": "stage2_nvsim/results/leaf_array.csv",
        "wires": "stage2_cacti/results/lstp/cacti_params.json",
        "out": "lowpower_mram",
    },
}
NAME = sys.argv[1] if len(sys.argv) > 1 else "baseline"
if NAME not in SCENARIOS:
    raise SystemExit(f"Scenario must be one of {list(SCENARIOS)}")
SC = SCENARIOS[NAME]
RES_DIR = HERE.parent / "results" / SC["out"]
RES_DIR.mkdir(parents=True, exist_ok=True)

router = json.loads((ROOT / SC["router"]).read_text())
cacti = json.loads((ROOT / SC["wires"]).read_text())
leaf = pd.read_csv(ROOT / SC["leaf"])

# ---- router (Stage 1) ----
t_pass = router["delay_s"]["t_pass"]
t_set = router["delay_s"]["t_set"]
t_reset = router["delay_s"]["t_reset"]
E_set = router["energy_J"]["set_total"]
E_reset = router["energy_J"]["reset_total"]
E_pass = router["energy_J"]["pass_per_transition"]
E_inW = router["energy_J"]["input_toggle_in_W"]
P_router = router["leakage_W"]["mean"]
A_router_mm2 = ROUTER_TRANSISTORS * AREA_PER_TRANSISTOR_UM2 * 1e-6

# ---- wires (Stage 2) ----
wire = cacti["wire_per_mm"][cacti["meta"]["default_wire_variant"]]
t_w = wire["delay_s_per_mm"]       # s per mm
E_w = wire["energy_J_per_mm"]      # J per mm per transition
P_w = wire["leakage_W_per_mm"]     # W per mm


# ------------------------------------------------------------------ geometry
def htree_segments(n, width_mm, height_mm):
    """Length (mm) of each child segment at router level l = 0 .. n-1.

    The root sits at the centre. Level 0 splits along the width (segments of
    width/4), level 1 along the height (height/4), level 2 along the width
    (width/8), and so on: each direction halves every two levels.
    """
    L = np.empty(n)
    for l in range(n):
        side = width_mm if l % 2 == 0 else height_mm
        L[l] = side / 2 ** (l // 2 + 2)
    return L


# ------------------------------------------------------------------ one N
def model(row):
    n, N = int(row["log2_N"]), int(row["N"])

    # Footprint: leaf array plus routers, laid out as a square of the same total
    # area. The memory model's own outline is not used: CACTI's single bank
    # becomes very elongated at large N.
    A_leaf = row["area_mm2"]
    A_routers = (N - 1) * A_router_mm2
    width = height = np.sqrt(A_leaf + A_routers)

    L = htree_segments(n, width, height)       # child-segment length per level
    L_feed = height / 2                        # controller at the array edge -> root
    hop = t_pass + t_w * L                     # router l passes a bit to level l+1
    t_feed = t_w * L_feed

    # ---- leaf access: local array read, without the memory model's own H-tree ----
    t_leaf = row["local_read_time_s"]
    E_leaf_upper = row["local_read_upper_J"]
    E_leaf_lower = row["local_read_lower_J"]

    # ---- latency ----
    # bit k (k = 0 .. n-1) is absorbed at level k after crossing levels 0..k-1
    arrive = t_feed + np.concatenate(([0.0], np.cumsum(hop)[:-1]))  # arrival at level k
    T_bit = arrive + t_set
    T_addr_seq = T_bit.sum()
    spacing = max(hop.max(), t_set)            # pipelined launch interval
    T_addr_pipe = (n - 1) * spacing + T_bit[-1]
    T_bus = t_feed + hop.sum()                 # bus bit from controller to leaf
    T_ret_extra = n * (t_reset - t_set)        # retrieval resets instead of sets
    T_q_seq = 2 * T_addr_seq + T_ret_extra + 2 * T_bus + t_leaf
    T_q_pipe = 2 * T_addr_pipe + T_ret_extra + 2 * T_bus + t_leaf

    # ---- dynamic energy ----
    # Bits crossing level l: address bits absorbed deeper (n-1-l of them) in
    # loading and again in retrieval, plus the bus bit down and up.
    levels = np.arange(n)
    crossings = 2 * (n - 1 - levels) + 2
    feed_crossings = 2 * n + 2
    E_router_level = (crossings * ALPHA * E_pass       # forwarding
                      + ALPHA * E_inW                  # absorbed bit arrives in W
                      + E_set + E_reset)               # one set, one reset pulse
    E_seg_level = crossings * ALPHA * E_w * L          # one child segment
    E_feed = feed_crossings * ALPHA * E_w * L_feed

    routers_per_level = 2.0 ** levels
    out = {"log2_N": n, "N": N}
    for mode, r_count, s_count, n_leaf in [
        ("path", np.ones(n), np.ones(n), 1),
        ("bcast", routers_per_level, 2 * routers_per_level, N),
    ]:
        out[f"E_{mode}_routers_J"] = float((r_count * E_router_level).sum())
        out[f"E_{mode}_wires_J"] = float((s_count * E_seg_level).sum() + E_feed)
        out[f"E_{mode}_leaf_upper_J"] = n_leaf * E_leaf_upper
        out[f"E_{mode}_leaf_lower_J"] = n_leaf * E_leaf_lower
        for b in ("upper", "lower"):
            out[f"E_{mode}_dyn_{b}_J"] = (out[f"E_{mode}_routers_J"] + out[f"E_{mode}_wires_J"]
                                          + out[f"E_{mode}_leaf_{b}_J"])

    # ---- leakage over one query ----
    wire_total_mm = float((2 * routers_per_level * L).sum() + L_feed)
    P_leak = (N - 1) * P_router + wire_total_mm * P_w + row["leakage_W"]
    out.update({
        "T_addr_seq_s": T_addr_seq, "T_addr_pipe_s": T_addr_pipe, "T_bus_s": T_bus,
        "t_leaf_s": t_leaf, "T_q_seq_s": T_q_seq, "T_q_pipe_s": T_q_pipe,
        "P_leak_W": P_leak,
        "P_leak_routers_W": (N - 1) * P_router,
        "P_leak_wires_W": wire_total_mm * P_w,
        "P_leak_leaf_W": row["leakage_W"],
        "E_leak_seq_J": P_leak * T_q_seq, "E_leak_pipe_J": P_leak * T_q_pipe,
        "wire_path_mm": float(L.sum() + L_feed), "wire_total_mm": wire_total_mm,
        "area_leaf_mm2": A_leaf, "area_routers_mm2": A_routers,
        "area_total_mm2": A_leaf + A_routers,
        "baseline_access_s": row["access_time_s"],
        "baseline_read_J": row["read_energy_J"],
        "baseline_leak_J": row["leakage_W"] * row["access_time_s"],
    })
    return out


# ------------------------------------------------------------------ run
rows = [model(r) for _, r in leaf.iterrows()]
df = pd.DataFrame(rows)
df.to_csv(RES_DIR / "query_model.csv", index=False)
assumptions = {
    "scenario": NAME,
    "router_params": SC["router"],
    "leaf_array": SC["leaf"],
    "wires": SC["wires"],
    "alpha_toggle_probability": ALPHA,
    "router_area_mm2": A_router_mm2,
    "router_area_source": "76 transistors x (Nangate 45nm NAND2_X1 0.798 um^2 / 4)",
    "wire_variant": cacti["meta"]["default_wire_variant"],
    "geometry": "H-tree over a square footprint of leaf array + router area; "
                "feed wire = half the side",
    "leaf_upper": "memory model read energy minus its own H-tree energy",
    "leaf_lower": "bitlines (and cell) + precharge + sense amplifier energy",
    "pipelined_spacing": "max(per-hop delay, t_set)",
}
(RES_DIR / "query_model.json").write_text(json.dumps(
    {"assumptions": assumptions, "rows": rows}, indent=2))

# ------------------------------------------------------------------ print
print(f"Scenario: {NAME}")
print(f"{'n':>3} {'T_q seq':>9} {'T_q pipe':>9} {'base acc':>9} | "
      f"{'E path':>9} {'base rd':>9} | {'E bcast lo':>11} {'E bcast hi':>11} {'E leak':>9}")
print(f"{'':>3} {'(ns)':>9} {'(ns)':>9} {'(ns)':>9} | "
      f"{'(pJ)':>9} {'(pJ)':>9} | {'(nJ)':>11} {'(nJ)':>11} {'(nJ)':>9}")
for r in rows:
    print(f"{r['log2_N']:>3} {r['T_q_seq_s'] * 1e9:9.3f} {r['T_q_pipe_s'] * 1e9:9.3f} "
          f"{r['baseline_access_s'] * 1e9:9.3f} | "
          f"{r['E_path_dyn_upper_J'] * 1e12:9.2f} {r['baseline_read_J'] * 1e12:9.2f} | "
          f"{r['E_bcast_dyn_lower_J'] * 1e9:11.2f} {r['E_bcast_dyn_upper_J'] * 1e9:11.2f} "
          f"{r['E_leak_pipe_J'] * 1e9:9.3f}")
print(f"E leak uses the pipelined query time. Saved {RES_DIR / 'query_model.csv'} and .json")

# ------------------------------------------------------------------ plots
x = df["log2_N"]

fig, ax = plt.subplots(figsize=(8, 5))
ax.plot(x, df["T_q_seq_s"] * 1e9, "o-", label="QRAM query, sequential address loading")
ax.plot(x, df["T_q_pipe_s"] * 1e9, "s-", label="QRAM query, pipelined address loading")
ax.plot(x, df["baseline_access_s"] * 1e9, "^--", label="Classical read (memory model)")
ax.set_xlabel("log$_2$ N")
ax.set_ylabel("Latency (ns)")
ax.set_yscale("log")
ax.grid(True, which="both", alpha=0.4)
ax.legend()
ax.set_title(f"Query latency versus memory size ({NAME})")
fig.tight_layout()
fig.savefig(RES_DIR / "query_latency.png", dpi=150)

fig, ax = plt.subplots(figsize=(8, 5))
ax.plot(x, df["E_path_dyn_upper_J"] * 1e12, "o-", color="tab:blue",
        label="Path-only (one classical address)")
ax.fill_between(x, df["E_bcast_dyn_lower_J"] * 1e12, df["E_bcast_dyn_upper_J"] * 1e12,
                color="tab:orange", alpha=0.35,
                label="Broadcast (superposed address), between leaf bounds")
ax.plot(x, df["E_bcast_dyn_upper_J"] * 1e12, "-", color="tab:orange", lw=1)
ax.plot(x, df["E_leak_pipe_J"] * 1e12, "s--", color="tab:green",
        label="Leakage over one pipelined query")
ax.plot(x, df["baseline_read_J"] * 1e12, "^--", color="tab:red", label="Classical read (memory model)")
ax.set_xlabel("log$_2$ N")
ax.set_ylabel("Energy per query (pJ)")
ax.set_yscale("log")
ax.grid(True, which="both", alpha=0.4)
ax.legend(fontsize=8)
ax.set_title(f"Energy per query versus memory size ({NAME})")
fig.tight_layout()
fig.savefig(RES_DIR / "query_energy.png", dpi=150)

fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), sharey=True)
for ax, mode, title in [(axes[0], "path", "Path-only"), (axes[1], "bcast", "Broadcast")]:
    parts = {
        "routers": df[f"E_{mode}_routers_J"],
        "wires": df[f"E_{mode}_wires_J"],
        "leaf (upper)": df[f"E_{mode}_leaf_upper_J"],
    }
    total = sum(parts.values())
    bottom = np.zeros(len(df))
    for name, vals in parts.items():
        frac = (vals / total).to_numpy()
        ax.bar(x, frac, bottom=bottom, label=name)
        bottom += frac
    ax.set_title(f"{title}: share of dynamic energy")
    ax.set_xlabel("log$_2$ N")
    ax.grid(True, axis="y", alpha=0.4)
axes[0].set_ylabel("Fraction")
axes[1].legend(loc="upper left", fontsize=8)
fig.suptitle(NAME)
fig.tight_layout()
fig.savefig(RES_DIR / "energy_breakdown.png", dpi=150)
print("Saved query_latency.png, query_energy.png, energy_breakdown.png")
