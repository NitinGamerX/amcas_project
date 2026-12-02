"""Stage 4 with a circuit-derived fault rate: QRAM infidelity from router timing variation.

Run from the stage4_error/scripts/ directory, after
stage1_router/variation/mc_timing.py has been run for hp and lp:
    python error_from_spice.py

The Monte Carlo timing analysis gives, for each timing margin, the probability
eps_r that a router is too slow for its window (a Box-Cox fit of the routers'
worst-case slowdown, with a 90% bootstrap band). Mismatch is fixed when the
chip is made, so a faulty router fails on every query: the fault is per
router, not per operation. With independent routers, the expected corrupted
share of a uniform superposition is (the same branch argument as
error_model.py, with one "operation" per router):

    bucket-brigade: 1 - (1 - eps_r)^n          (any faulty router on one path)
    fan-out:        1 - (1 - eps_r)^(N - 1)    (any faulty router anywhere)

Outputs (../results/):
    spice_eps.csv            infidelity per technology, margin and N (fit and band)
    spice_margin_needed.csv  smallest margin for 1% infidelity (fit and band)
    spice_eps.png
"""
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
RES = HERE.parent / "results"
RES.mkdir(exist_ok=True)
TECHS = {"hp": "2006 card, 1.0 V", "lp": "low-power card, 1.1 V"}
N_LEVELS = np.arange(4, 25)
SHOW_MARGINS = [0.2, 0.3, 0.5]
TARGET = 0.01


def infid(eps, count):
    """1 - (1 - eps)^count, accurate for tiny eps."""
    return -np.expm1(count * np.log1p(-np.asarray(eps)))


rows, need, fault = [], [], {}
for tech in TECHS:
    mc = json.loads((ROOT / f"stage1_router/results/{tech}/mc_timing.json").read_text())
    tab = pd.DataFrame(mc["fault_rate_vs_margin"])
    fault[tech] = (mc, tab)
    for _, r in tab.iterrows():
        for n in N_LEVELS:
            N = 2 ** int(n)
            row = {"tech": tech, "margin": r.margin, "log2_N": int(n), "eps_router": r.eps_fit,
                   "eps_router_lo": r.eps_fit_lo, "eps_router_hi": r.eps_fit_hi}
            for key, col in (("", "eps_fit"), ("_lo", "eps_fit_lo"), ("_hi", "eps_fit_hi")):
                row[f"bb_infidelity{key}"] = float(infid(r[col], n))
                row[f"fo_infidelity{key}"] = float(infid(r[col], N - 1))
            rows.append(row)
    for n in N_LEVELS:
        N = 2 ** int(n)
        allowed = {"bb": -np.expm1(np.log1p(-TARGET) / n),
                   "fo": -np.expm1(np.log1p(-TARGET) / (N - 1))}
        rec = {"tech": tech, "log2_N": int(n), "eps_allowed_bb": allowed["bb"],
               "eps_allowed_fo": allowed["fo"]}
        for arch in ("bb", "fo"):
            for key, col in (("", "eps_fit"), ("_optimistic", "eps_fit_lo"),
                             ("_pessimistic", "eps_fit_hi")):
                ok = tab[tab[col] <= allowed[arch]]
                rec[f"margin_{arch}{key}"] = float(ok.margin.min()) if len(ok) else np.nan
        need.append(rec)

df = pd.DataFrame(rows)
nd = pd.DataFrame(need)
df.to_csv(RES / "spice_eps.csv", index=False)
nd.to_csv(RES / "spice_margin_needed.csv", index=False)


def pct(x):
    return "above 100%" if x != x else f"{x:.0%}"


for tech, label in TECHS.items():
    mc, tab = fault[tech]
    tm = mc["tail_model"]
    print(f"\n{tech} ({label}), {mc['samples']} samples, A_VT = {mc['A_VT_mV_um']} mV*um, "
          f"Box-Cox lambda {tm['lambda']:.2f}")
    print(f"{'margin':>7} {'eps_router':>11} {'90% band':>22} | {'BB, N=2^10':>11} {'BB, N=2^20':>11} | "
          f"{'FO, N=2^10':>11} {'FO, N=2^20':>11}")
    for m in [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]:
        s = df[(df.tech == tech) & np.isclose(df.margin, m)]
        e = s.iloc[0]

        def g(n, c):
            return s[s.log2_N == n][c].iloc[0]
        print(f"{m:7.0%} {e.eps_router:11.3g} [{e.eps_router_lo:9.2g}, {e.eps_router_hi:9.2g}] | "
              f"{g(10, 'bb_infidelity'):11.3g} {g(20, 'bb_infidelity'):11.3g} | "
              f"{g(10, 'fo_infidelity'):11.3g} {g(20, 'fo_infidelity'):11.3g}")
    for n in (10, 20):
        s = nd[(nd.tech == tech) & (nd.log2_N == n)].iloc[0]
        print(f"Margin for {TARGET:.0%} infidelity at N = 2^{n}: "
              f"bucket-brigade {pct(s.margin_bb)} (band {pct(s.margin_bb_optimistic)} to "
              f"{pct(s.margin_bb_pessimistic)}), fan-out {pct(s.margin_fo)} (band "
              f"{pct(s.margin_fo_optimistic)} to {pct(s.margin_fo_pessimistic)})")
print(f"\nSaved {RES / 'spice_eps.csv'} and spice_margin_needed.csv")

# ---------------------------------------------------------------- plots
fig, axes = plt.subplots(1, 3, figsize=(17, 4.8))
ax = axes[0]
for (tech, label), c in zip(TECHS.items(), ["tab:blue", "tab:green"]):
    tab = fault[tech][1]
    tab = tab[tab.margin <= 0.8]
    ax.fill_between(tab.margin * 100, tab.eps_fit_lo.clip(lower=1e-30),
                    tab.eps_fit_hi.clip(lower=1e-30), color=c, alpha=0.2)
    ax.semilogy(tab.margin * 100, tab.eps_fit, "-", color=c, label=f"{label}: fit, 90% band")
    emp = tab[tab.eps_empirical > 0]
    ax.semilogy(emp.margin * 100, emp.eps_empirical, "o", ms=3, color=c, label=f"{label}: samples")
ax.set_ylim(1e-15, 1.5)
ax.set_xlabel("Timing margin above nominal (%)")
ax.set_ylabel("Router fault probability eps_r")
ax.set_title("Router fault rate from Vth mismatch")
ax.grid(True, which="both", alpha=0.3)
ax.legend(fontsize=7)
for ax, tech in zip(axes[1:], TECHS):
    for m, c in zip(SHOW_MARGINS, ["tab:red", "tab:orange", "tab:green"]):
        s = df[(df.tech == tech) & np.isclose(df.margin, m)]
        for arch, ls, name in (("bb", "-", "bucket-brigade"), ("fo", "--", "fan-out")):
            ax.fill_between(s.log2_N, s[f"{arch}_infidelity_lo"].clip(lower=1e-16),
                            s[f"{arch}_infidelity_hi"].clip(lower=1e-16), color=c, alpha=0.12)
            ax.semilogy(s.log2_N, s[f"{arch}_infidelity"].clip(lower=1e-16), ls, color=c,
                        label=f"{name}, margin {m:.0%}")
    ax.axhline(TARGET, color="grey", lw=1, ls=":")
    ax.set_ylim(1e-14, 1.5)
    ax.set_xlabel("log$_2$ N")
    ax.set_ylabel("Corrupted share of the query")
    ax.set_title(f"QRAM infidelity, {TECHS[tech]}")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=7)
fig.tight_layout()
fig.savefig(RES / "spice_eps.png", dpi=150)
print("Saved spice_eps.png")
