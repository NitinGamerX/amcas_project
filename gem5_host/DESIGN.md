# gem5 Host Model (optional extension)

gem5 cannot simulate the QRAM tree itself (Stages 1-4 cover that). It simulates the host
computer that feeds the QRAM: a CPU running a real program that loads the dataset into the
QRAM's leaf memory, and that reads it back classically. This checks Stage 5's loading
model with a processor, caches and a cycle-level DDR4 model included.

## System (`configs/qram_host.py`, syscall-emulation mode)

| Part | Setting |
|---|---|
| CPU | one x86 out-of-order core (X86O3CPU), 3 GHz |
| Caches | 32 KiB L1-I, 32 KiB L1-D, 1 MiB L2 |
| Main memory | DDR4-2400 x64 (8 x8 chips), one channel, one rank, 512 MiB; gem5's DRAMPower energy statistics |
| Leaf memory | SimpleMemory at physical 4 GiB, mapped uncacheable at virtual 0x200000000; each access takes the scenario's leaf access time, and bandwidth is limited to one 32-bit word per access |

## Workload (`workload/qram_loader.c`)

- `load`: copy N 32-bit words from a DRAM array into the leaf memory (the Stage 5 load).
- `scan`: read all N words back from the leaf memory, one by one (a classical scan).

Only the loop is measured: gem5's statistics are reset before it and dumped after it with
gem5's x86 pseudo-instructions. The dataset is a zero-initialised global array, so no setup
writes reach DRAM before the loop.

## Sweep (`scripts/run_gem5_sweep.py`)

Scenarios baseline, lowpower and lowpower_mram (as in Stages 3 and 5); N = 2^8, 2^10, ...,
2^20; modes load and scan: 42 runs, in parallel. The leaf access time comes from each
scenario's Stage 2 leaf table: `write_time_s` for load, `access_time_s` for scan.
Results go to `results/gem5_runs.csv`; gem5's own output to `runs/` (not committed).

## Comparisons (`scripts/analyze_gem5.py`)

1. Load time, gem5 versus the Stage 5 model `max(DRAM time, N x leaf write time)`.
2. DRAM energy during the load, gem5 (DRAMPower) versus Ramulator. gem5 also charges
   DRAM background energy while the CPU waits for slow leaf writes.
3. Reading all N words: a classical CPU scan versus one superposed QRAM query (Stage 3).

## Assumptions

- Leaf writes and reads are uncacheable and strictly ordered, one word at a time, as a
  memory-mapped device would be.
- CPU energy is not modelled (that would need McPAT).
- N stops at 2^20 to keep simulation time reasonable.
