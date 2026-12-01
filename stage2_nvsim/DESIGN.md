# Stage 2 (MRAM option): STT-MRAM Leaf Array (NVSim)

An alternative leaf memory for the QRAM: STT-MRAM instead of SRAM, modelled in NVSim with
the same node, word width and range of N as the CACTI sweep, and parsed into the same
columns, so Stages 3 and 5 can use either memory.

## Settings

| Setting | Value |
|---|---|
| Tool | NVSim (commit 6334d00), `configs/base_sttram.cfg` |
| Cell | NVSim's `sample_STTRAM.cell` (copied to `configs/`): 54 F², 3 k/6 kΩ, 10 ns write pulse, 80 µA |
| Node and devices | 45 nm, LSTP peripheral devices, 300 K |
| Array | RAM, 32-bit words, one bank (as in CACTI), optimised for read energy-delay product |
| Sizes | N = 2^8 to 2^24 |

## Columns used by Stages 3 and 5

- `local_read_time_s`, `local_read_upper_J`: read latency and energy minus NVSim's H-tree
  part (zero with one bank).
- `local_read_lower_J`: bitline and cell read energy plus sense amplifier energy.
- `write_energy_J`, `write_time_s`: one 32-bit word; loading writes one word per write
  latency, with no overlap between writes.
- `access_time_s`, `read_energy_J`: the classical baseline read.

## Caveats

- MRAM is non-volatile: a loaded dataset survives power-down, so it may not need reloading.
  The break-even analysis still charges one full load.
- The write latency includes the 10 ns pulse, so loading is write-bound and much slower
  than with SRAM.
- NVSim's design search chooses a different organisation at some sizes, so area and
  latency are not perfectly smooth in N (for example, 4 KB comes out smaller than 2 KB).
- NVSim is built with `-std=c++11` on recent compilers (newer standards make `data`
  ambiguous in `BankWithHtree.cpp`).
