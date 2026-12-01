"""gem5 host runs: load the dataset into the QRAM leaves, and scan it classically.

Run from the gem5_host/scripts/ directory:
    python run_gem5_sweep.py --test     # one small run, to check the setup
    python run_gem5_sweep.py            # full sweep (42 runs, in parallel)

For each scenario (baseline, lowpower, lowpower_mram), each N = 2^8, 2^10, ...,
2^20 and each mode (load, scan), gem5 runs ../workload/qram_loader on the system
in ../configs/qram_host.py. The leaf memory's access time is taken from the
scenario's Stage 2 leaf table:
    load : write_time_s  (time to write one 32-bit word)
    scan : access_time_s (time for one classical read)

Outputs:
    ../runs/<scenario>/<mode>_n<n>/   gem5 output (stats.txt, config.ini, ...)
    ../results/gem5_runs.csv          parsed statistics, one row per run
Set GEM5 (path to gem5.opt) and GEM5_JOBS (parallel runs) to override defaults.
"""
import argparse
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
ROOT = BASE.parent
GEM5 = Path(os.environ.get("GEM5", Path.home() / "gem5/build/X86/gem5.opt")).expanduser()
JOBS = int(os.environ.get("GEM5_JOBS", max(1, (os.cpu_count() or 2) // 2)))
CONFIG = BASE / "configs" / "qram_host.py"
SRC = BASE / "workload" / "qram_loader.c"
BINARY = BASE / "workload" / "qram_loader"
RUNS, RES = BASE / "runs", BASE / "results"

LEAF_TABLES = {
    "baseline": "stage2_cacti/results/leaf_array.csv",
    "lowpower": "stage2_cacti/results/lstp/leaf_array.csv",
    "lowpower_mram": "stage2_nvsim/results/leaf_array.csv",
}
STATS = {
    "sim_ticks": "simTicks",
    "dram_avg_power_mW": "system.mem_ctrl.dram.rank0.averagePower",
    "sim_insts": "simInsts",
    "cpu_cycles": "system.cpu.numCycles",
    "dram_read_reqs": "system.mem_ctrl.readReqs",
    "dram_write_reqs": "system.mem_ctrl.writeReqs",
    "dram_total_pJ": "system.mem_ctrl.dram.rank0.totalEnergy",
    "dram_act_pJ": "system.mem_ctrl.dram.rank0.actEnergy",
    "dram_pre_pJ": "system.mem_ctrl.dram.rank0.preEnergy",
    "dram_read_pJ": "system.mem_ctrl.dram.rank0.readEnergy",
    "dram_write_pJ": "system.mem_ctrl.dram.rank0.writeEnergy",
    "dram_refresh_pJ": "system.mem_ctrl.dram.rank0.refreshEnergy",
    "dram_act_back_pJ": "system.mem_ctrl.dram.rank0.actBackEnergy",
    "dram_pre_back_pJ": "system.mem_ctrl.dram.rank0.preBackEnergy",
    "leaf_writes": "system.leaf.numWrites::total",
    "leaf_reads": "system.leaf.numReads::total",
}


def first_dump(stats_text):
    """The first statistics block: the measured loop (between reset and dump)."""
    blocks = stats_text.split("---------- Begin Simulation Statistics ----------")
    if len(blocks) < 2:
        raise RuntimeError("no statistics block in stats.txt")
    return blocks[1]


def stat(block, name):
    m = re.search(rf"^{re.escape(name)}\s+([-+0-9.eE]+|nan)", block, flags=re.M)
    return float(m.group(1)) if m else float("nan")


def run_one(scenario, n, mode, latency_ns):
    out = RUNS / scenario / f"{mode}_n{n}"
    out.mkdir(parents=True, exist_ok=True)
    cmd = [str(GEM5), f"--outdir={out}", str(CONFIG), "--binary", str(BINARY),
           "--n", str(2 ** n), "--mode", mode, "--leaf-latency-ns", f"{latency_ns:.6f}"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    (out / "gem5_stdout.txt").write_text(proc.stdout + proc.stderr)
    if proc.returncode != 0 or not (out / "stats.txt").exists():
        raise RuntimeError(f"gem5 failed for {scenario} {mode} n={n}; see {out / 'gem5_stdout.txt'}")
    block = first_dump((out / "stats.txt").read_text())
    row = {"scenario": scenario, "log2_N": n, "N": 2 ** n, "mode": mode,
           "leaf_latency_ns": latency_ns}
    row.update({k: stat(block, v) for k, v in STATS.items()})
    # simSeconds is printed to only six decimals (1 us); simTicks counts picoseconds
    row["sim_seconds"] = row["sim_ticks"] * 1e-12
    # gem5 leaves out counters that stayed at zero
    for k in ("leaf_writes", "leaf_reads", "dram_read_reqs", "dram_write_reqs"):
        if row[k] != row[k]:
            row[k] = 0.0
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="one small run only")
    args = ap.parse_args()

    if not GEM5.exists():
        raise SystemExit(f"gem5 not found at {GEM5}; set GEM5 to the path of gem5.opt")
    subprocess.run(["gcc", "-O2", "-static", "-Wall", "-o", str(BINARY), str(SRC)], check=True)

    jobs = []
    for scenario, table in LEAF_TABLES.items():
        leaf = pd.read_csv(ROOT / table).set_index("log2_N")
        for n in range(8, 21, 2):
            for mode, col in (("load", "write_time_s"), ("scan", "access_time_s")):
                jobs.append((scenario, n, mode, leaf.loc[n, col] * 1e9))
    if args.test:
        jobs = [j for j in jobs if j[0] == "lowpower" and j[1] == 8]

    print(f"{len(jobs)} gem5 runs, {JOBS} at a time, with {GEM5}")
    rows = []
    with ThreadPoolExecutor(max_workers=JOBS) as pool:
        futures = {pool.submit(run_one, *j): j for j in jobs}
        for f in as_completed(futures):
            r = f.result()
            rows.append(r)
            print(f"  {r['scenario']:14s} {r['mode']:4s} n={r['log2_N']:2d}  "
                  f"time {r['sim_seconds'] * 1e6:12.3f} us  "
                  f"leaf writes {r['leaf_writes']:9.0f}  reads {r['leaf_reads']:9.0f}  "
                  f"DRAM reads {r['dram_read_reqs']:8.0f}  DRAM energy {r['dram_total_pJ'] / 1e6:10.3f} uJ",
                  flush=True)

    RES.mkdir(exist_ok=True)
    df = pd.DataFrame(rows).sort_values(["scenario", "mode", "log2_N"])
    name = "gem5_test.csv" if args.test else "gem5_runs.csv"
    df.to_csv(RES / name, index=False)
    print(f"Saved {RES / name}")


if __name__ == "__main__":
    main()
