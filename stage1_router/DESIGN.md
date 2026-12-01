# Stage 1: Router Control Cell

CMOS control logic for one bucket-brigade QRAM router, in PTM 45 nm at VDD = 1.0 V.
This is a classical stand-in for the router's control electronics, not a quantum router.

## Ports

| Port | Direction | Meaning |
|---|---|---|
| `in` | input | Bit arriving from the parent router |
| `cap` | input | Level strobe (clock). The router acts on its rising edge |
| `rst` | input | Synchronous reset: return to W on the next `cap` edge |
| `outl`, `outr` | output | Bit forwarded to the left / right child |

## State

Two flip-flops hold the state:

- `S` (set): 0 = W (waiting), 1 = set
- `D` (direction): 0 = L, 1 = R (only meaningful when `S` = 1)

## Next-state table (on the rising edge of `cap`)

| `rst` | `S` | Next `S` | Next `D` | Meaning |
|---|---|---|---|---|
| 1 | x | 0 | x | Reset to W (uncompute) |
| 0 | 0 | 1 | `in` | Absorb the incoming bit |
| 0 | 1 | 1 | `D` | Already set: keep direction |

Logic: `S_next = NOT rst`, `D_next = S ? D : in` (a NAND-based 2:1 mux).

## Outputs (combinational)

| `S` | `D` | `outl` | `outr` |
|---|---|---|---|
| 0 | x | 0 | 0 |
| 1 | 0 | `in` | 0 |
| 1 | 1 | 0 | `in` |

Each output is driven by a transmission gate from the buffered input. When an output
is not selected, an NMOS pull-down holds it at 0 so it never floats.

## Why there is an input buffer

`in` passes through two inverters before the transmission gates. This regenerates the
signal at every router, so the delay of a path through the tree is the sum of per-router
hop delays. Without it, a bit would pass through a long chain of transmission gates and
the delay would grow quadratically instead.

## What is measured

- `t_set`: `cap` rising edge to `S` (and `D`) settled, for a router in W
- `t_pass`: `in` to `outl`/`outr`, for a router already set
- `E_r`: energy per operation (set, pass, reset, and a clock edge with no state change)
- Leakage: static power of an idle router

The testbench load on each output is the input capacitance of a next-level router only.
Wire capacitance comes from CACTI (Stage 2) and is added in Stage 3.

## Files

- `netlists/cells.sp`: inverter, NAND2, transmission gate, D flip-flop
- `netlists/tb_cells.sp`: unit tests for those cells
- `scripts/plot_cells.py`: plots the unit-test waveforms
- `netlists/router.sp`: the router control cell (about 76 transistors)
- `netlists/tb_router_func.sp`: functional test (reset, absorb, forward, hold, reset)
- `scripts/check_router_func.py`: checks the functional test (30 checks) and plots it

## Observed behaviour

Right after a router absorbs a bit, that same bit briefly appears on the newly selected
output, because `in` still holds it. This is harmless: the child router only captures on
its own level's strobe, after the next bit has arrived. It does cost energy, which the
`E_set` measurement includes.

## Measurement method

`netlists/tb_router_meas.sp` runs one 29 ns sequence, and `scripts/measure_router.py`
integrates supply current over a separate window for each operation.

- The router, the `cap`/`rst` drivers, a second identical set of unloaded drivers, and the
  input driver plus loads each have their own supply. Control-line energy is the loaded
  drivers' energy minus the unloaded drivers' energy, which leaves only the charge delivered
  to the router's `cap` and `rst` pins.
- Absorb (set) is measured for all four combinations of old direction and new bit, so the
  average corresponds to uniformly random address bits.
- Leakage is measured in two quiet windows (router in W, router set), and the leakage
  expected during each window is subtracted from that window's energy.
- Delays are measured between 50% crossings.
- Results are written to `results/router_params.json`, which Stage 3 reads.

## How the results are used (Stage 3)

Each edge window contains one full `cap` pulse (rising and falling edge), so every strobe
pulse a router receives costs exactly one of the following, never a sum:

| Router action on that strobe | Energy per pulse (key in `router_params.json`) |
|---|---|
| Absorbs a bit | `set_total` |
| No state change | `hold_total` |
| Resets to W | `reset_total` |

Added on top:

- `pass_per_transition` for every change of `in` while the router is set and forwarding
- `input_toggle_in_W` when the bit to be absorbed arrives while the router is waiting
- Leakage (`leakage_W.mean`) for every router over the full duration of a query

Delays: a bit crossing a set router costs `t_pass`; the router at the end of the path
needs `t_set` after its strobe. Wire delay from Stage 2 is added to each hop in Stage 3.

## Technologies

Every testbench includes `netlists/tech.sp`, which holds the model card and the supply
voltage. `scripts/run_stage1.py <tech>` copies `tech_<tech>.sp` to `tech.sp`, runs all
testbenches and writes the results to `results/<tech>/`:

| tech | Model card | VDD |
|---|---|---|
| hp | `models/ptm45.pm`, PTM 45 nm bulk (2006) | 1.0 V |
| lp | `models/ptm45_lp.pm`, PTM 45 nm low power (metal gate / high-k / strained Si) | 1.1 V |

Functional checks sample each output just before the next input or strobe event, so the
slower low-power cell has time to settle. Logic thresholds and delay crossings are relative
to VDD. The original results in `results/router_params.json` (hp) are reproduced exactly by
`run_stage1.py hp`.
