# Stage 2: Leaf Array and Wires (CACTI 7)

CACTI models the classical parts of the QRAM tree that are not routers:

1. **Leaf array**: the SRAM holding the N data words at the leaves, for N = 2^8 ... 2^24.
2. **Classical lookup baseline**: one read of the same array, which Stage 3 compares a
   QRAM query against.
3. **Wire cost per mm**: delay, energy and leakage of a repeated global wire. Stage 3
   multiplies these by the wire length of each tree level, derived from the array size.

## Settings

| Setting | Value |
|---|---|
| Technology | 45 nm, CACTI `itrs-hp` cells and peripherals |
| Temperature | 300 K (same as the ngspice runs) |
| Array | scratch RAM (no tag array), direct mapped, 1 read/write port, no ECC |
| Word | 32 bits per leaf (`WORD_BITS` in the script) |
| Wires outside mats | global; Stage 3 uses the delay-optimal variant by default |

`configs/base_ram.cfg` is a self-contained template, so results do not depend on any local
edits to CACTI's own `cache.cfg`. The script only fills in the size, block size and bus width.

## Caveat

CACTI uses its own ITRS-based 45 nm device models, not the PTM card used in Stage 1.
Router and wire/array numbers therefore come from different (but same-node) models.

## Files

- `configs/base_ram.cfg`: CACTI template
- `scripts/run_cacti_sweep.py`: generates configs, runs CACTI, parses results
- `configs/leaf_n*.cfg`, `raw/leaf_n*.txt`: generated configs and raw CACTI output
- `results/cacti_params.json`: all numbers Stage 3 reads
- `results/leaf_array.csv`, `results/leaf_array.png`: per-N table and plots

## Single bank

`base_ram.cfg` models the leaf array as one bank (`UCA bank count 1`, CACTI's default).
Stage 3 uses only CACTI's local leaf read and its area, and lays its own tree out over a
square footprint, so this does not affect the tree model. It does affect the classical
baseline at N = 2^23 and 2^24, where the single bank becomes very elongated (44.5 mm x 4.2 mm
at 2^24) and its access time and read energy are therefore pessimistic.

## Low-power devices and standard leaf columns

`run_cacti_sweep.py lstp` repeats the sweep with `itrs-lstp` (low standby power) cells and
peripherals and writes to `configs/lstp/`, `raw/lstp/` and `results/lstp/`; the default
(`hp`) is unchanged. Every `leaf_array.csv` also holds the leaf values Stages 3 and 5 read,
so another memory model (NVSim, `stage2_nvsim/`) can be swapped in:
`local_read_time_s` (access time minus CACTI's H-tree delays), `local_read_upper_J` (read
energy minus CACTI's H-tree energy), `local_read_lower_J` (bitlines + precharge + sense
amplifiers) and `write_time_s` (one word per cycle).
