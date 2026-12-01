"""Stage 2 (MRAM option): NVSim model of an STT-MRAM leaf array.

Run from the stage2_nvsim/scripts/ directory:
    python run_nvsim_sweep.py

For every memory size N = 2^8 ... 2^24 (32-bit words) this script fills in
../configs/base_sttram.cfg, runs NVSim, keeps the raw output and parses it into
the same leaf columns the CACTI sweep produces, so Stages 3 and 5 can use
either memory:
    access_time_s, read_energy_J       full read (the classical baseline)
    local_read_time_s                  read latency minus NVSim's H-tree latency
    local_read_upper_J                 read energy minus NVSim's H-tree energy
    local_read_lower_J                 bitline & cell read + sense amplifier energy
    write_energy_J, write_time_s       one 32-bit word; one word per write latency
    leakage_W, area_mm2

Settings: 45 nm, LSTP peripheral devices, 300 K, one bank (as in the CACTI
sweep), NVSim's sample STT-MRAM cell (10 ns write pulse, 80 uA write current),
optimised for read energy-delay product.

Outputs:
    ../configs/leaf_n{n}.cfg, ../raw/leaf_n{n}.txt
    ../results/leaf_array.csv, ../results/leaf_array.png
"""
import os
import re
import subprocess
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

NVSIM_DIR = Path(os.environ.get("NVSIM_DIR", Path.home() / "NVSim")).expanduser()
WORD_BYTES = 4
LOG2_N = range(8, 25)

HERE = Path(__file__).resolve().parent
CFG_DIR, RAW_DIR, RES_DIR = HERE.parent / "configs", HERE.parent / "raw", HERE.parent / "results"
for d in (RAW_DIR, RES_DIR):
    d.mkdir(exist_ok=True)
CELL_FILE = CFG_DIR / "sample_STTRAM.cell"

UNITS = {"s": 1, "ms": 1e-3, "us": 1e-6, "ns": 1e-9, "ps": 1e-12,
         "J": 1, "mJ": 1e-3, "uJ": 1e-6, "nJ": 1e-9, "pJ": 1e-12, "fJ": 1e-15,
         "W": 1, "mW": 1e-3, "uW": 1e-6, "nW": 1e-9, "pW": 1e-12,
         "m": 1e3, "mm": 1, "um": 1e-3, "nm": 1e-6}          # lengths in mm


def value(text, label):
    """Number with unit after 'label = ', converted to SI (lengths to mm)."""
    m = re.search(re.escape(label) + r"\s*=\s*([-+0-9.eE]+)\s*([a-zA-Z]+)", text)
    if m is None:
        raise RuntimeError(f"{label!r} not found in NVSim output")
    return float(m.group(1)) * UNITS[m.group(2)]


def area(text):
    """Total area in mm^2 and its height x width in mm."""
    m = re.search(r"Total Area = ([0-9.]+)([a-z]+) x ([0-9.]+)([a-z]+) = ([0-9.]+)([a-z]+)\^2", text)
    h, w = float(m.group(1)) * UNITS[m.group(2)], float(m.group(3)) * UNITS[m.group(4)]
    a = float(m.group(5)) * UNITS[m.group(6)] ** 2
    return a, h, w


rows = []
template = (CFG_DIR / "base_sttram.cfg").read_text()
print(f"{'n':>3} {'size':>8} | {'read':>8} {'write':>8} | {'read E':>9} {'write E':>9} | "
      f"{'leakage':>10} {'area':>9}")
for n in LOG2_N:
    N = 2 ** n
    cap_kb = N * WORD_BYTES // 1024
    cfg = CFG_DIR / f"leaf_n{n}.cfg"
    cfg.write_text(template.replace("CAPACITY_KB", str(cap_kb)).replace("CELL_FILE", str(CELL_FILE)))
    out = subprocess.run(["./nvsim", str(cfg)], cwd=NVSIM_DIR, capture_output=True, text=True)
    (RAW_DIR / f"leaf_n{n}.txt").write_text(out.stdout + out.stderr)
    text = out.stdout
    if "Read Latency" not in text:
        print(f"{n:>3}: NVSim found no valid design, skipped")
        continue
    read_part = text.split("- Write Latency")[0]
    energy_part = text.split("Read Dynamic Energy")[1].split("- Write Dynamic Energy")[0]
    a, h, w = area(text)
    row = {
        "log2_N": n, "N": N, "size_bytes": N * WORD_BYTES,
        "access_time_s": value(text, "Read Latency"),
        "write_time_s": value(text, "Write Latency"),
        "read_energy_J": value(text, "Read Dynamic Energy"),
        "write_energy_J": value(text, "Write Dynamic Energy"),
        "leakage_W": value(text, "Leakage Power"),
        "area_mm2": a, "height_mm": h, "width_mm": w,
        "htree_read_delay_s": value(read_part.split("Read Latency")[1], "H-Tree Latency"),
        "htree_energy_J": value(energy_part, "H-Tree Dynamic Energy"),
        "bitline_read_J": value(energy_part, "Bitline & Cell Read Energy"),
        "senseamp_J": value(energy_part, "Senseamp Dynamic Energy"),
    }
    row["local_read_time_s"] = row["access_time_s"] - row["htree_read_delay_s"]
    row["local_read_upper_J"] = row["read_energy_J"] - row["htree_energy_J"]
    row["local_read_lower_J"] = row["bitline_read_J"] + row["senseamp_J"]
    row["cycle_time_s"] = row["write_time_s"]
    rows.append(row)
    print(f"{n:>3} {N * WORD_BYTES / 1024:>6.0f}KB | {row['access_time_s'] * 1e9:6.2f}ns "
          f"{row['write_time_s'] * 1e9:6.2f}ns | {row['read_energy_J'] * 1e12:7.2f}pJ "
          f"{row['write_energy_J'] * 1e12:7.2f}pJ | {row['leakage_W'] * 1e6:8.3f}uW "
          f"{a:7.3f}mm2")

df = pd.DataFrame(rows)
df.to_csv(RES_DIR / "leaf_array.csv", index=False)
print(f"\nSaved {RES_DIR / 'leaf_array.csv'}")

fig, axes = plt.subplots(2, 2, figsize=(11, 8))
for ax, (cols, scale, label, log) in zip(axes.flat, [
        (["access_time_s", "write_time_s"], 1e9, "Latency (ns)", False),
        (["read_energy_J", "write_energy_J"], 1e12, "Energy per access (pJ)", True),
        (["area_mm2"], 1, "Area (mm$^2$)", True),
        (["leakage_W"], 1e6, "Leakage power (uW)", True)]):
    for c in cols:
        ax.plot(df["log2_N"], df[c] * scale, "o-", label=c.split("_")[0])
    ax.set_xlabel("log$_2$ N (number of leaves)")
    ax.set_ylabel(label)
    ax.grid(True)
    if log:
        ax.set_yscale("log")
    if len(cols) > 1:
        ax.legend()
fig.suptitle("NVSim STT-MRAM leaf array, 32-bit words, 45 nm, LSTP periphery")
fig.tight_layout()
fig.savefig(RES_DIR / "leaf_array.png", dpi=150)
print(f"Saved {RES_DIR / 'leaf_array.png'}")
