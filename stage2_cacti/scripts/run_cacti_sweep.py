"""Stage 2: CACTI models of the QRAM leaf array and the inter-level wires.

Run from the stage2_cacti/scripts/ directory:
    python run_cacti_sweep.py          # itrs-hp devices (baseline), writes ../results/
    python run_cacti_sweep.py lstp     # itrs-lstp low-standby-power devices, writes ../results/lstp/

For every memory size N (number of leaves) this script fills in the template
../configs/base_ram.cfg (45 nm, 300 K, scratch RAM), runs CACTI, keeps the raw
output and parses the numbers we need. It also parses CACTI's repeated-wire
properties (delay, energy and leakage per mm), which are the same for every
size because they depend only on the technology.

Besides CACTI's own totals, each row has the standard leaf columns that
Stages 3 and 5 read, so a different memory model (NVSim) can be swapped in:
    local_read_time_s     access time minus CACTI's internal H-tree delays
    local_read_upper_J    read energy minus CACTI's internal H-tree energy
    local_read_lower_J    bitlines + bitline precharge + sense amplifiers
    write_time_s          time per word written (one word per cycle)

Outputs (in ../results/ or ../results/lstp/, likewise configs/ and raw/):
    leaf_n{n}.cfg, leaf_n{n}.txt     generated CACTI configs and raw output
    leaf_array.csv                   one row per N
    cacti_params.json                everything Stage 3 needs
    leaf_array.png                   plots versus N
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

# ------------------------------------------------------------------ settings
DEVICE = sys.argv[1] if len(sys.argv) > 1 else "hp"
if DEVICE not in ("hp", "lstp"):
    raise SystemExit("Device type must be hp or lstp")
CELL = {"hp": "itrs-hp", "lstp": "itrs-lstp"}[DEVICE]
CACTI_DIR = Path(os.environ.get("CACTI_DIR", Path.home() / "cacti")).expanduser()
WORD_BITS = 32                 # bits stored per leaf (one data word x_i)
LOG2_N = range(8, 25)          # N = 2^8 ... 2^24 leaves
WIRE_VARIANT = "Delay Optimal" # repeated-wire design Stage 3 uses by default

HERE = Path(__file__).resolve().parent
SUB = "" if DEVICE == "hp" else DEVICE
TPL = HERE.parent / "configs" / "base_ram.cfg"
CFG_DIR = HERE.parent / "configs" / SUB
RAW_DIR = HERE.parent / "raw" / SUB
RES_DIR = HERE.parent / "results" / SUB
for d in (CFG_DIR, RAW_DIR, RES_DIR):
    d.mkdir(parents=True, exist_ok=True)


# ------------------------------------------------------------------ config
def make_config(size_bytes):
    """base_ram.cfg with the size, block size, bus width and device type filled in."""
    base = TPL.read_text()
    changes = {
        r"^-size \(bytes\).*$": f"-size (bytes) {size_bytes}",
        r"^-block size \(bytes\).*$": f"-block size (bytes) {WORD_BITS // 8}",
        r"^-output/input bus width.*$": f"-output/input bus width {WORD_BITS}",
        r"^-Data array cell type.*$": f'-Data array cell type - "{CELL}"',
        r"^-Data array peripheral type.*$": f'-Data array peripheral type - "{CELL}"',
        r"^-Tag array cell type.*$": f'-Tag array cell type - "{CELL}"',
        r"^-Tag array peripheral type.*$": f'-Tag array peripheral type - "{CELL}"',
    }
    for pattern, line in changes.items():
        base, count = re.subn(pattern, line, base, flags=re.M)
        if count != 1:
            raise RuntimeError(f"Expected exactly one line matching {pattern!r} in base_ram.cfg")
    return base


# ------------------------------------------------------------------ parsing
def grab(text, label):
    """Number following 'label' in CACTI output, or None."""
    m = re.search(re.escape(label) + r"\s*:?\s*([-+0-9.eE]+)", text)
    return float(m.group(1)) if m else None


def parse_leaf(text):
    hw = re.search(r"Cache height x width \(mm\):\s*([0-9.eE+-]+)\s*x\s*([0-9.eE+-]+)", text)
    row = {
        "access_time_s": grab(text, "Access time (ns)") * 1e-9,
        "cycle_time_s": grab(text, "Cycle time (ns)") * 1e-9,
        "read_energy_J": grab(text, "Total dynamic read energy per access (nJ)") * 1e-9,
        "write_energy_J": grab(text, "Total dynamic write energy per access (nJ)") * 1e-9,
        "leakage_W": grab(text, "Total leakage power of a bank (mW)") * 1e-3,
        "gate_leakage_W": grab(text, "Total gate leakage power of a bank (mW)") * 1e-3,
        "height_mm": float(hw.group(1)),
        "width_mm": float(hw.group(2)),
        "area_mm2": grab(text, "Data array: Area (mm2)"),
        "htree_in_delay_s": grab(text, "H-tree input delay (ns)") * 1e-9,
        "htree_out_delay_s": grab(text, "H-tree output delay (ns)") * 1e-9,
        "htree_energy_J": grab(text, "Total energy in H-tree (that includes both address "
                                     "and data transfer) (nJ)") * 1e-9,
    }
    row["local_read_time_s"] = row["access_time_s"] - row["htree_in_delay_s"] - row["htree_out_delay_s"]
    row["local_read_upper_J"] = row["read_energy_J"] - row["htree_energy_J"]
    row["local_read_lower_J"] = (grab(text, "Bitlines (nJ)")
                                 + grab(text, "Bitlines precharge and equalization circuit (nJ)")
                                 + grab(text, "Sense amplifier energy (nJ)")) * 1e-9
    row["write_time_s"] = row["cycle_time_s"]
    return row


def parse_wires(text):
    """Repeated-wire properties per mm for every variant CACTI prints."""
    section = text.split("Wire Properties:")[1].split("Low-swing wire")[0]
    wires = {}
    for block in re.split(r"\n\s*\n", section):
        lines = [l.strip() for l in block.strip().splitlines() if l.strip()]
        if not lines:
            continue
        name = lines[0]
        body = "\n".join(lines[1:])
        wires[name] = {
            "delay_s_per_mm": grab(body, "Delay -") * 1e-9,
            "energy_J_per_mm": grab(body, "PowerD -") * 1e-9,
            "leakage_W_per_mm": grab(body, "PowerL -") * 1e-3,
            "gate_leakage_W_per_mm": grab(body, "PowerLgate -") * 1e-3,
            "repeater_spacing_mm": grab(body, "Repeater spacing -"),
            "wire_width_um": grab(body, "Wire width -"),
        }
    return wires


# ------------------------------------------------------------------ sweep
print(f"Device type: {CELL}")
rows, wires = [], None
for n in LOG2_N:
    N = 2 ** n
    size_bytes = N * WORD_BITS // 8
    cfg = CFG_DIR / f"leaf_n{n}.cfg"
    cfg.write_text(make_config(size_bytes))
    # CACTI must be run from its own directory (it reads data files there)
    out = subprocess.run(["./cacti", "-infile", str(cfg)], cwd=CACTI_DIR,
                         capture_output=True, text=True)
    (RAW_DIR / f"leaf_n{n}.txt").write_text(out.stdout + out.stderr)
    # CACTI also writes a copy of its output next to the config; not needed
    Path(str(cfg) + ".out").unlink(missing_ok=True)
    if "Access time (ns)" not in out.stdout:
        print(f"n = {n:2d}: CACTI found no valid configuration, skipped")
        continue
    row = {"log2_N": n, "N": N, "size_bytes": size_bytes, **parse_leaf(out.stdout)}
    rows.append(row)
    if wires is None:
        wires = parse_wires(out.stdout)
    print(f"n = {n:2d}  N = {N:>9,d}  size = {size_bytes / 1024:>8.0f} KB  "
          f"access = {row['access_time_s'] * 1e9:6.3f} ns  "
          f"read = {row['read_energy_J'] * 1e12:8.3f} pJ  "
          f"area = {row['area_mm2']:8.3f} mm2  leak = {row['leakage_W'] * 1e3:9.3f} mW")

df = pd.DataFrame(rows)
df.to_csv(RES_DIR / "leaf_array.csv", index=False)

params = {
    "meta": {
        "tool": "CACTI 7",
        "technology_um": 0.045,
        "cell_and_peripheral_type": CELL,
        "temperature_K": 300,
        "word_bits": WORD_BITS,
        "array_type": "scratch RAM (no tag array), direct mapped, 1 read/write port",
        "wire_outside_mat": "global",
        "default_wire_variant": WIRE_VARIANT,
        "note": "CACTI uses its own ITRS-based 45 nm device models, not the PTM card "
                "used in Stage 1. Leaf rows are per array; wire values are per mm.",
    },
    "wire_per_mm": wires,
    "leaf_array": rows,
}
with open(RES_DIR / "cacti_params.json", "w") as f:
    json.dump(params, f, indent=2)

w = wires[WIRE_VARIANT]
print()
print(f"Global wire ({WIRE_VARIANT}): {w['delay_s_per_mm'] * 1e12:.1f} ps/mm, "
      f"{w['energy_J_per_mm'] * 1e15:.1f} fJ/mm per transition, "
      f"{w['leakage_W_per_mm'] * 1e6:.2f} uW/mm leakage")
print(f"Saved {RES_DIR / 'leaf_array.csv'} and {RES_DIR / 'cacti_params.json'}")

# ------------------------------------------------------------------ plots
fig, axes = plt.subplots(2, 2, figsize=(11, 8))
plots = [
    ("access_time_s", 1e9, "Access time (ns)"),
    ("read_energy_J", 1e12, "Read energy per access (pJ)"),
    ("area_mm2", 1, "Area (mm$^2$)"),
    ("leakage_W", 1e3, "Leakage power (mW)"),
]
for ax, (col, scale, label) in zip(axes.flat, plots):
    ax.plot(df["log2_N"], df[col] * scale, "o-")
    ax.set_xlabel("log$_2$ N (number of leaves)")
    ax.set_ylabel(label)
    ax.grid(True)
    if col in ("area_mm2", "leakage_W", "read_energy_J"):
        ax.set_yscale("log")
fig.suptitle(f"CACTI leaf array, {WORD_BITS}-bit words, 45 nm, {CELL}")
fig.tight_layout()
fig.savefig(RES_DIR / "leaf_array.png", dpi=150)
print(f"Saved {RES_DIR / 'leaf_array.png'}")
