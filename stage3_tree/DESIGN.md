# Stage 3: QRAM Tree Model (Python)

Combines the router cell (Stage 1) and the CACTI leaf array and wires (Stage 2) into the
latency, energy and area of one bucket-brigade QRAM query, for N = 2^8 ... 2^24.

## Structure

- Routers form a binary tree with n = log2 N levels; level l has 2^l routers.
- Wires follow an H-tree over a square footprint whose area is the leaf array area plus
  the router area. Level 0 segments are side/4, level 1 side/4, level 2 side/8, and so on.
  A feed wire of half the side connects the controller to the root.
- CACTI's own outline is not used for the tree. CACTI optimises a single-bank SRAM for its
  own read path, and at N = 2^23 and 2^24 its array becomes very elongated (height/width of
  5.5 and 10.5), which would inflate the tree's wire lengths. A square is the layout an
  H-tree is designed for and gives the shortest root-to-leaf path for a given area.
- Router area: 76 transistors x 0.2 um^2 (Nangate 45 nm NAND2_X1 is 0.798 um^2 for
  4 transistors).

## One query

1. Address loading: bit k crosses levels 0..k-1 and is absorbed at level k.
2. Data bus down to the leaves.
3. Leaf access.
4. Data bus back up.
5. Address retrieval: loading in reverse, with reset instead of set.

Latency is reported for sequential address loading (each bit sent after the previous one
is absorbed) and pipelined loading (bits launched every max(hop delay, t_set)).

## Path-only versus broadcast

- **Path-only** (one classical address): the n routers and the wire segments of one path.
- **Broadcast** (superposed address): every router and every wire segment in the tree,
  because the controller cannot know which branches the query uses.

Per router at level l: one set pulse, one reset pulse, the absorbed bit arriving while in
W, and `2(n-1-l) + 2` forwarded bits (deeper address bits in loading and retrieval, plus
the bus down and up). Each wire segment at level l carries the same number of bits.
Every forwarded bit toggles a line with probability ALPHA = 0.5.

## Leaf access

- Time: CACTI access time minus CACTI's own H-tree delays (our tree replaces them).
- Energy, two bounds per word read:
  - upper: CACTI read energy minus CACTI's own H-tree energy
  - lower: bitlines + bitline precharge + sense amplifier energy
- Path-only reads one word; broadcast reads all N words (in parallel, so one access time).

## Leakage

All routers, all wires and the leaf array leak for the whole query, whichever mode is used.

## Classical baseline

One read of the same array from CACTI: access time and read energy.

## Assumptions to state in the report

- Short deep-level wire segments use the same per-mm global-wire model as long ones.
- Router area is an estimate from standard-cell density, not a layout.
- Non-smooth steps in some curves come from CACTI choosing a different array
  organisation at certain sizes.
- The classical baseline at N = 2^23 and 2^24 comes from CACTI's elongated single bank, so
  it is pessimistic there; a real memory of that size would be split into several banks.

## Files

- `scripts/qram_tree_model.py`: the model
- `results/query_model.csv`, `results/query_model.json`: one row per N (JSON includes the
  assumptions)
- `results/query_latency.png`, `results/query_energy.png`, `results/energy_breakdown.png`

## Technology scenarios

`qram_tree_model.py <scenario>` selects the router, leaf memory and wires:

| Scenario | Router (Stage 1) | Leaves (Stage 2) | Wires | Results |
|---|---|---|---|---|
| baseline | PTM 2006, 1.0 V | CACTI itrs-hp SRAM | CACTI itrs-hp | `results/` |
| lowpower | PTM LP, 1.1 V | CACTI itrs-lstp SRAM | CACTI itrs-lstp | `results/lowpower/` |
| lowpower_mram | PTM LP, 1.1 V | NVSim STT-MRAM | CACTI itrs-lstp | `results/lowpower_mram/` |

The leaf values come from the standard columns of each `leaf_array.csv`. The baseline
reproduces the original results exactly.
