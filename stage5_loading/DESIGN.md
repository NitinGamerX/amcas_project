# Stage 5: Data Loading and Break-Even (Ramulator 2.0 + Python)

How much time and energy it takes to load a dataset of N 32-bit words from host DRAM into
the QRAM's leaf memory, and how many queries must reuse one loaded dataset before loading
becomes a small share of the total cost.

## Load cost

- **DRAM reads (Ramulator 2.0):** the N words are stored contiguously and read in address
  order, one 64-byte line (16 words) per request. DDR4-2400, 8 Gb x8 chips, one channel,
  one rank, FR-FCFS, open-row policy, RoBaRaCoCh mapping (`configs/base_ddr4.yaml`).
  Sequential reading is the best case for DRAM, so this is a lower bound on the load cost.
- **DRAM energy:** Ramulator's built-in DRAMPower-style DDR4 model (`drampower_enable`,
  default DDR4 currents): command energy from the datasheet currents plus background energy
  for the whole run. It uses the currents of one chip, so the result is multiplied by the 8
  chips of a 64-bit rank.
- **Leaf SRAM writes (CACTI, Stage 2):** N x write energy per word, one word per CACTI cycle.
- **Load time:** the slower of the DRAM transfer and the SRAM writes, which overlap.
- **Leakage during the load:** the routers, wires and leaf array (Stage 3 leakage power)
  leak for the whole load time.

Ramulator stops as soon as the whole trace has been sent, while the last requests are still
queued. The trace therefore continues with 64 extra sequential reads, so every real request
is served, and time and energy are scaled by (data lines / requests served).

## Break-even

With Q queries per load, loading's share of the total is `E_load / (E_load + Q E_query)`.
Requiring it to be at most ETA = 10% gives the minimum reuse

    Q* = (1 - ETA) E_load / (ETA E_query)

and the same in time with T_load and T_query. Query costs come from Stage 3 (pipelined,
upper leaf bound, plus leakage per query):

- **superposed (broadcast)** queries, the case quantum ML needs;
- **classical-address (path-only)** queries, for reference.

Q* is also reported with all leakage removed, to show how much leakage drives the result.

## Assumptions to state in the report

- Sequential, contiguous data: a best case for DRAM.
- The leaf SRAM is written one 32-bit word per cycle; from N = 2^12 upward this, not DRAM,
  limits the load time. A wider write port would shorten the load.
- Ramulator's default DDR4 currents; DRAM I/O and termination energy are not included.
- Host-side software (address generation, copying) is not modelled (gem5 is optional).

## Files

- `configs/base_ddr4.yaml`: Ramulator template
- `scripts/run_loading.py`: writes the traces, runs Ramulator, parses the statistics
- `scripts/breakeven.py`: load cost and break-even analysis, plots
- `configs/load_n*.yaml`, `raw/load_n*.txt`: generated configs and Ramulator output
- `results/dram_load.csv`: DRAM time, bandwidth, row-hit rate and energy per N
- `results/load_breakeven.csv`, `results/load_breakeven.json`: full load cost and Q* per N
- `results/load_energy.png`, `results/breakeven.png`

## Technology scenarios

`breakeven.py <scenario>` uses the scenario's leaf write energy and write time (one word per
SRAM cycle, or per MRAM write latency) and its Stage 3 query model; the DRAM side is the
same for all scenarios. `compare_scenarios.py` writes `results/comparison/summary.csv`,
`comparison_query.png` and `comparison_load.png`. `run_scenarios.py` in the repository root
runs Stages 2, 3 and 5 for all three scenarios.

MRAM is non-volatile, so a loaded dataset survives power-down and may not need reloading;
the break-even analysis still charges one full load per dataset.
