# Stage 4: Branch-Wise Monte Carlo Error Model (Python)

A classical proxy for how router faults damage a QRAM query, comparing bucket-brigade and
fan-out QRAM. It reproduces the known scaling contrast (polylogarithmic versus linear in N)
as a validation of the project's model. It is not a quantum fidelity calculation.

## Model

- A query on a uniform superposition of all N = 2^n addresses is N equally weighted
  branches; branch i is the path from the root to leaf i.
- Router (l, p) is at tree level l (root l = 0), position p. During one query it performs
  `ops_l = 2(n-1-l) + 4` operations: the forwarded bits counted in Stage 3, plus one set
  and one reset.
- Each operation fails independently with probability eps, so the router is faulty in a
  query with probability `q_l = 1 - (1 - eps)^ops_l`.
- The two architectures differ only in which branches a faulty router corrupts:
  - bucket-brigade: only the branches below it, leaves `[2^(n-l) p, 2^(n-l)(p+1) - 1]`
    (branch-range rule from Wang et al. 2025)
  - fan-out: every branch
- Infidelity proxy of one query = total weight of corrupted branches.

## Monte Carlo

For each (n, eps): sample how many routers fail at each level in each trial, place them
at random positions, take the union of the corrupted branch ranges (a fault only adds new
corrupted branches if none of its ancestors is also faulty), and average over trials.

Every level contributes about equally to the expected infidelity, but faults near the root
are rare and corrupt a large share of branches. The trial count is therefore chosen so that
about 150 trials contain a faulty root router; otherwise the Monte Carlo underestimates.

## Exact check

With a uniform superposition all branches are equivalent, so the expectation has a closed
form, used to validate the Monte Carlo:

- bucket-brigade: `1 - prod_l (1 - q_l)` (a fault anywhere on one path)
- fan-out: `1 - prod_l (1 - q_l)^(2^l)` (a fault anywhere in the tree)

For small eps, bucket-brigade infidelity is about `eps (n^2 + 3n)`, polylogarithmic in N,
and fan-out infidelity is about `eps * sum_l 2^l ops_l`, linear in N until it saturates at 1.

## Assumptions to state in the report

- Faults are independent, and a fault corrupts every branch through the router completely.
- Partial corruption, coherent addition of errors across branches, and error types that are
  harmless in a full quantum analysis are not modelled.
- Both architectures use the same operation counts, so the comparison isolates where a
  fault's damage can reach.
- eps is a swept input (1e-5, 1e-4, 1e-3), not derived from hardware. The optional
  extension in the report (SPICE-derived control timing errors) would supply it.

## Files

- `scripts/error_model.py`: Monte Carlo, exact check, plots
- `results/error_model.csv`: one row per (n, eps, architecture), with Monte Carlo mean,
  standard error, exact value and z-score
- `results/error_scaling.png`: infidelity versus N for each eps
- `results/error_slopes.png`: scaling exponents

## Fault rate from SPICE timing variation

`stage1_router/variation/mc_timing.py` gives every router transistor a random threshold
shift (Pelgrom, A_VT = 2.5 mV*um; sigma 28-39 mV) and simulates 1000 routers per technology.
A router is faulty if its worst-case slowdown (largest delay / nominal) exceeds 1 + margin,
where the margin is the controller's timing guard band. Mismatch is fixed at fabrication,
so the fault is per router, not per operation.

The slowdown is right-skewed (a maximum over operations, and delay grows faster than
linearly with Vth), so a per-operation Gaussian underestimates the tail by up to 100x.
Its tail is fitted with a Box-Cox transform (normality test passed for both technologies)
and checked against the measured counts and a generalised Pareto fit; a 90% bootstrap band
is reported.

`scripts/error_from_spice.py` turns the router fault rate into infidelity:
1 - (1 - eps)^n for bucket-brigade and 1 - (1 - eps)^(N - 1) for fan-out. For 1% infidelity
at N = 2^20 it needs a 24% margin (2006 card) or 32% (low-power card) for bucket-brigade,
and 40% or 84% for fan-out. Fan-out values depend on fault rates near 1e-8, far below what
1000 samples resolve, so their bands are wide.
