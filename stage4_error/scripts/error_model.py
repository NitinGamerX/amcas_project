"""Stage 4: branch-wise Monte Carlo error model, bucket-brigade versus fan-out QRAM.

Run from the stage4_error/scripts/ directory:
    python error_model.py

What is simulated
-----------------
A query on a uniform superposition of all N = 2^n addresses is treated as N
equally weighted branches, one per address (branch i = the path to leaf i).
Router (l, p) sits at tree level l (root l = 0), position p, and is used for
ops_l operations during a query, the same operation count Stage 3 uses:

    ops_l = 2(n-1-l) + 2   forwarded bits (address bits in loading and
                           retrieval, plus the data bus down and up)
          + 2              one set and one reset

Each operation fails independently with probability eps, so router (l, p) is
faulty in a query with probability q_l = 1 - (1 - eps)^ops_l.

The two architectures differ only in which branches a faulty router corrupts:
  * bucket-brigade: only the branches below it, i.e. leaves
        [2^(n-l) p, 2^(n-l)(p+1) - 1]      (Wang et al. 2025)
  * fan-out: every branch (all routers are entangled with the whole query).

Infidelity proxy of one trial = total weight of corrupted branches.
Monte Carlo averages it over many trials. Because all branches are equivalent
under a uniform superposition, the expectation also has a closed form, which
is used as an independent check on the Monte Carlo:

    bucket-brigade: 1 - prod_l (1 - q_l)            (faults on one path)
    fan-out       : 1 - prod_l (1 - q_l)^(2^l)      (faults anywhere)

This is a classical proxy for the branch-counting argument of Hann et al.;
it is not a quantum fidelity calculation.

Outputs:
    ../results/error_model.csv     one row per (n, eps, architecture)
    ../results/error_scaling.png   infidelity versus n
    ../results/error_slopes.png    scaling check (exponent fits)
"""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# ------------------------------------------------------------------ settings
N_LEVELS = range(4, 21)          # n = log2 N from 4 to 20
EPS_LIST = [1e-5, 1e-4, 1e-3]    # per-operation fault probability
ROOT_EVENTS = 150                # aim for this many trials with a faulty root router
MIN_TRIALS, MAX_TRIALS = 2_000, 3_000_000
FAULTS_PER_BATCH = 2_000_000     # memory limit: faults handled at once
SEED = 2026

HERE = Path(__file__).resolve().parent
RES_DIR = HERE.parent / "results"
RES_DIR.mkdir(exist_ok=True)
rng = np.random.default_rng(SEED)


def ops_per_level(n):
    l = np.arange(n)
    return 2 * (n - 1 - l) + 2 + 2


def fault_prob(n, eps):
    return 1.0 - (1.0 - eps) ** ops_per_level(n)


def analytic(n, eps):
    q = fault_prob(n, eps)
    sizes = 2.0 ** np.arange(n)
    bb = 1.0 - np.prod(1.0 - q)
    # use logs for fan-out: (1-q)^(2^l) underflows/rounds badly otherwise
    fo = -np.expm1(np.sum(sizes * np.log1p(-q)))
    return bb, fo


def choose_trials(n, eps):
    """Number of trials, chosen so that rare faults near the root are sampled.

    Every level contributes about equally to the expected infidelity, but a
    fault near the root is rare and corrupts a large share of the branches.
    The trial count is set so that about ROOT_EVENTS trials contain a root fault.
    """
    q_root = fault_prob(n, eps)[0]
    return int(np.clip(ROOT_EVENTS / q_root, MIN_TRIALS, MAX_TRIALS))


def batch_size(n, eps):
    q = fault_prob(n, eps)
    expected_faults = float(np.sum(2.0 ** np.arange(n) * q))
    return max(1_000, int(FAULTS_PER_BATCH / max(expected_faults, 1e-9)))


def monte_carlo(n, eps, trials):
    """Return per-trial infidelity arrays (bucket-brigade, fan-out)."""
    q = fault_prob(n, eps)
    trial_ids, heap_ids, levels = [], [], []
    for l in range(n):
        counts = rng.binomial(2 ** l, q[l], size=trials)   # faulty routers per trial
        total = int(counts.sum())
        if total == 0:
            continue
        # Positions are drawn with replacement; duplicates are harmless here
        # because a branch is either corrupted or not.
        p = rng.integers(0, 2 ** l, size=total)
        trial_ids.append(np.repeat(np.arange(trials), counts))
        heap_ids.append((1 << l) + p)                     # heap index of router (l, p)
        levels.append(np.full(total, l))
    if not trial_ids:
        z = np.zeros(trials)
        return z, z
    t = np.concatenate(trial_ids)
    h = np.concatenate(heap_ids).astype(np.int64)
    lv = np.concatenate(levels)

    # Fan-out: any fault corrupts the whole superposition.
    fo = np.zeros(trials)
    fo[np.unique(t)] = 1.0

    # Bucket-brigade: union of the faulty routers' subtrees. A fault only adds
    # new corrupted branches if none of its ancestors is also faulty.
    base = t.astype(np.int64) * (1 << (n + 1))
    key = base + h
    key_set = np.unique(key)                            # sorted
    has_faulty_ancestor = np.zeros(len(h), dtype=bool)
    for k in range(1, n):
        anc = h >> k
        valid = anc >= 1
        anc_key = base + anc
        pos = np.searchsorted(key_set, anc_key)
        pos = np.minimum(pos, len(key_set) - 1)
        has_faulty_ancestor |= valid & (key_set[pos] == anc_key)
    top = ~has_faulty_ancestor
    # remove duplicate top-level faults (same router drawn twice in one trial)
    top_keys, first = np.unique(key[top], return_index=True)
    top_idx = np.flatnonzero(top)[first]
    weights = 2.0 ** (-lv[top_idx])                     # fraction of branches below router
    bb = np.bincount(t[top_idx], weights=weights, minlength=trials)
    return bb, fo


# ------------------------------------------------------------------ sweep
rows = []
print(f"{'n':>3} {'eps':>7} {'trials':>8} | {'BB MC':>11} {'BB exact':>11} | "
      f"{'FO MC':>9} {'FO exact':>9}")
for eps in EPS_LIST:
    for n in N_LEVELS:
        trials = choose_trials(n, eps)
        size = batch_size(n, eps)
        parts = [monte_carlo(n, eps, min(size, trials - start))
                 for start in range(0, trials, size)]
        bb = np.concatenate([p[0] for p in parts])
        fo = np.concatenate([p[1] for p in parts])
        bb_exact, fo_exact = analytic(n, eps)
        for arch, samples, exact in (("bucket_brigade", bb, bb_exact), ("fan_out", fo, fo_exact)):
            mean = samples.mean()
            stderr = samples.std(ddof=1) / np.sqrt(trials)
            # Standard error expected if the exact value is right. For fan-out each
            # trial is 0 or 1, so use the binomial formula, which stays valid when
            # every trial fails (sample stderr would be 0 there).
            if arch == "fan_out":
                se_test = np.sqrt(exact * (1 - exact) / trials)
            else:
                se_test = stderr
            z = (mean - exact) / se_test if se_test > 0 else 0.0
            rows.append({"log2_N": n, "N": 2 ** n, "eps": eps, "architecture": arch,
                         "trials": trials, "mc_mean": mean, "mc_stderr": stderr,
                         "exact": exact, "z_score": z,
                         "within_3_sigma": bool(abs(z) <= 3 or abs(mean - exact) < 1.0 / trials)})
        print(f"{n:>3} {eps:>7.0e} {trials:>8d} | {bb.mean():11.3e} {bb_exact:11.3e} | "
              f"{fo.mean():9.3e} {fo_exact:9.3e}")

df = pd.DataFrame(rows)
df.to_csv(RES_DIR / "error_model.csv", index=False)

# ------------------------------------------------------------------ validation
ok = df["within_3_sigma"].mean()
print()
print(f"Monte Carlo within 3 standard errors of the exact expectation: "
      f"{df['within_3_sigma'].sum()} of {len(df)} points ({100 * ok:.0f}%)")

# Scaling exponents in the small-error regime (eps = smallest value).
small = df[df["eps"] == min(EPS_LIST)]
bb_s = small[small["architecture"] == "bucket_brigade"]
fo_s = small[(small["architecture"] == "fan_out") & (small["exact"] < 0.1)]
slope_bb = np.polyfit(np.log(bb_s["log2_N"]), np.log(bb_s["exact"]), 1)[0]
slope_fo = np.polyfit(np.log(fo_s["N"]), np.log(fo_s["exact"]), 1)[0]
print(f"Bucket-brigade: infidelity ~ (log2 N)^{slope_bb:.2f}   (polylogarithmic in N)")
print(f"Fan-out       : infidelity ~ N^{slope_fo:.2f}          (linear in N, before saturating)")
print("Saved ../results/error_model.csv")

# ------------------------------------------------------------------ plots
fig, axes = plt.subplots(1, len(EPS_LIST), figsize=(15, 4.6), sharey=True)
for ax, eps in zip(axes, EPS_LIST):
    for arch, color, label in (("bucket_brigade", "tab:blue", "bucket-brigade"),
                               ("fan_out", "tab:red", "fan-out")):
        d = df[(df["eps"] == eps) & (df["architecture"] == arch)]
        ax.plot(d["log2_N"], d["exact"], "-", color=color, label=f"{label}, exact")
        ax.errorbar(d["log2_N"], d["mc_mean"], yerr=d["mc_stderr"], fmt="o",
                    color=color, ms=4, capsize=2, label=f"{label}, Monte Carlo")
    ax.set_yscale("log")
    ax.set_title(f"per-operation fault probability $\\epsilon$ = {eps:.0e}")
    ax.set_xlabel("log$_2$ N")
    ax.grid(True, which="both", alpha=0.3)
axes[0].set_ylabel("Infidelity proxy (corrupted branch weight)")
axes[0].legend(fontsize=8)
fig.tight_layout()
fig.savefig(RES_DIR / "error_scaling.png", dpi=150)

fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
for eps in EPS_LIST:
    d = df[(df["eps"] == eps) & (df["architecture"] == "bucket_brigade")]
    axes[0].loglog(d["log2_N"], d["exact"] / eps, "o-", ms=3, label=f"$\\epsilon$ = {eps:.0e}")
    d = df[(df["eps"] == eps) & (df["architecture"] == "fan_out")]
    axes[1].loglog(d["N"], d["exact"] / eps, "o-", ms=3, label=f"$\\epsilon$ = {eps:.0e}")
# reference lines anchored to the smallest-eps data at n = 20 (BB) and N = 16 (FO)
y_bb = bb_s.set_index("log2_N").loc[20, "exact"] / min(EPS_LIST)
n_ref = np.array([4, 20])
axes[0].loglog(n_ref, y_bb * (n_ref / 20) ** 2, "k--", lw=1, label="slope 2 reference")
y_fo = fo_s.set_index("N").loc[16, "exact"] / min(EPS_LIST)
N_ref = np.array([16, 2 ** 20])
axes[1].loglog(N_ref, y_fo * N_ref / 16, "k--", lw=1, label="slope 1 reference")
axes[0].set_title(f"Bucket-brigade: fitted exponent {slope_bb:.2f} in log$_2$ N")
axes[0].set_xlabel("log$_2$ N")
axes[1].set_title(f"Fan-out: fitted exponent {slope_fo:.2f} in N (before saturation)")
axes[1].set_xlabel("N")
for ax in axes:
    ax.set_ylabel("Infidelity / $\\epsilon$")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig(RES_DIR / "error_slopes.png", dpi=150)
print("Saved ../results/error_scaling.png and ../results/error_slopes.png")
