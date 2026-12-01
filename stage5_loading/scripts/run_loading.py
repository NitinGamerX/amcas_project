"""Stage 5a: DRAM cost of loading the QRAM's data, simulated in Ramulator 2.0.

Run from the stage5_loading/scripts/ directory:
    python run_loading.py

For every memory size N = 2^8 ... 2^24 this script
  1. writes a trace that reads N 32-bit words stored contiguously in host DRAM,
     one 64-byte cache line (16 words) per request, in address order;
  2. fills ../configs/base_ddr4.yaml with that trace and runs Ramulator;
  3. keeps Ramulator's statistics in ../raw/load_n{n}.txt and deletes the
     trace (the largest is about 70 MB);
  4. writes the parsed numbers to ../results/dram_load.csv.

Two corrections are applied to Ramulator's raw numbers:
  * Ramulator's DDR4 energy model uses the datasheet currents of one DRAM chip.
    A 64-bit rank of x8 chips has 8 chips, so energy is multiplied by 8.
  * Ramulator stops as soon as the whole trace has been sent, while the last
    requests are still queued in the controller. The trace therefore continues
    past the data with PAD_LINES extra sequential reads, so every real request
    is served, and time and energy are scaled by (data lines / requests served).
    The padding reads follow the same access pattern, so this apportioning is
    accurate.
"""
import os
import re
import subprocess
from pathlib import Path

import pandas as pd

# ------------------------------------------------------------------ settings
RAMULATOR = Path(os.environ.get("RAMULATOR_BIN",
                                Path.home() / "ramulator2" / "build" / "ramulator2")).expanduser()
LOG2_N = range(8, 25)
WORD_BYTES = 4                  # one 32-bit word per leaf, as in Stage 2
LINE_BYTES = 64                 # one DRAM request = one 64-byte cache line
TCK_NS = 1.0 / 1.2              # DDR4-2400: 1200 MHz memory clock
CHIPS_PER_RANK = 64 // 8        # 64-bit channel built from x8 chips
PAD_LINES = 64                  # more than the controller queue (32 requests)

HERE = Path(__file__).resolve().parent
CFG_DIR, RAW_DIR, RES_DIR = HERE.parent / "configs", HERE.parent / "raw", HERE.parent / "results"
TRACE_DIR = HERE.parent / "traces"
for d in (RAW_DIR, RES_DIR, TRACE_DIR):
    d.mkdir(exist_ok=True)


def stat(text, key):
    m = re.search(rf"^\s*{re.escape(key)}:\s*([-+0-9.eE]+)\s*$", text, flags=re.M)
    if m is None:
        raise RuntimeError(f"Statistic {key!r} not found in Ramulator output")
    return float(m.group(1))


if not RAMULATOR.exists():
    raise SystemExit(f"Ramulator binary not found at {RAMULATOR}. "
                     f"Set RAMULATOR_BIN to its path.")

template = (CFG_DIR / "base_ddr4.yaml").read_text()
rows = []
print(f"{'n':>3} {'lines':>9} | {'time (us)':>10} {'GB/s':>6} {'row hits':>9} | "
      f"{'DRAM energy (uJ)':>16} {'nJ per line':>11}")
for n in LOG2_N:
    N = 2 ** n
    lines = N * WORD_BYTES // LINE_BYTES

    trace = TRACE_DIR / f"load_n{n}.trace"
    with open(trace, "w") as f:
        f.writelines(f"LD 0x{i * LINE_BYTES:x}\n" for i in range(lines + PAD_LINES))
    cfg = CFG_DIR / f"load_n{n}.yaml"
    cfg.write_text(template.replace("TRACE_PATH", str(trace)))

    out = subprocess.run([str(RAMULATOR), "-f", str(cfg)], capture_output=True, text=True)
    (RAW_DIR / f"load_n{n}.txt").write_text(out.stdout + out.stderr)
    trace.unlink()
    if out.returncode != 0:
        raise RuntimeError(f"Ramulator failed for n = {n}; see ../raw/load_n{n}.txt")

    text = out.stdout
    served = stat(text, "row_hits_0") + stat(text, "row_misses_0") + stat(text, "row_conflicts_0")
    if served < lines:
        raise RuntimeError(f"n = {n}: only {served:.0f} of {lines} data requests served; "
                           f"increase PAD_LINES")
    scale = lines / served
    cycles = stat(text, "memory_system_cycles")
    t_dram = cycles * TCK_NS * 1e-9 * scale
    e_chip_nj = stat(text, "total_energy")
    e_dram = e_chip_nj * 1e-9 * CHIPS_PER_RANK * scale
    row = {
        "log2_N": n, "N": N, "lines": lines, "bytes": N * WORD_BYTES,
        "requests_served": int(served), "scale": scale,
        "dram_cycles": cycles, "T_dram_s": t_dram,
        "bandwidth_GBps": N * WORD_BYTES / t_dram / 1e9,
        "row_hit_rate": stat(text, "row_hits_0") / served,
        "E_dram_J": e_dram,
        "E_dram_cmd_J": stat(text, "total_cmd_energy") * 1e-9 * CHIPS_PER_RANK * scale,
        "E_dram_background_J": stat(text, "total_background_energy") * 1e-9 * CHIPS_PER_RANK * scale,
    }
    rows.append(row)
    print(f"{n:>3} {lines:>9,d} | {t_dram * 1e6:10.3f} {row['bandwidth_GBps']:6.2f} "
          f"{row['row_hit_rate']:9.3f} | {e_dram * 1e6:16.3f} {e_dram / lines * 1e9:11.3f}")

pd.DataFrame(rows).to_csv(RES_DIR / "dram_load.csv", index=False)
print(f"\nPeak DDR4-2400 x64 bandwidth is 19.2 GB/s. Saved {RES_DIR / 'dram_load.csv'}")
