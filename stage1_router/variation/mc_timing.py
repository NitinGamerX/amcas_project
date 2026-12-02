"""Monte Carlo timing variation of the router cell, and the fault rate it implies.

Run from the stage1_router/variation/ directory:
    python mc_timing.py lp                    # low-power card (default 1000 samples)
    python mc_timing.py hp --samples 500
    python mc_timing.py lp --analyze-only     # re-analyse saved samples, no simulation

Every transistor of the router gets its own random threshold-voltage shift
(local mismatch), drawn from Pelgrom's law

    sigma_Vth = A_VT / sqrt(W * L),     A_VT = 2.5 mV*um by default,

which gives about 39 mV for a 90 nm x 45 nm NMOS and 28 mV for the 180 nm
devices. For each sample the router is simulated through the same operation
sequence as the Stage 1 measurement testbench, and its worst-case delays are
measured:
    t_set    cap edge -> state (s and d) settled, worst of the absorb cases
    t_pass   input edge -> output edge, worst of 6 transitions
    t_reset  cap edge -> s = 0, worst of 3 resets
plus a functional check of the final states.

Mismatch is fixed when a chip is made, so a router that is too slow is too slow
on every query: the result is a per-router fault probability, not a
per-operation one. With a timing window equal to the nominal delay times
(1 + margin), a router is faulty if any of its delays exceeds its window, or if
it malfunctions. Equivalently, a router is faulty if its worst-case slowdown
ratio (largest delay / nominal, over all operations) exceeds 1 + margin.

The fault rate is estimated three ways:
    eps_fit          main estimate: a Box-Cox fit of the worst-case ratio (a power
                     transform that makes it Gaussian), whose tail reaches far
                     smaller probabilities than the sample count; with a 90%
                     bootstrap confidence band
    eps_empirical    the fraction of samples that fail (resolves down to ~1e-3)
    eps_gaussian_ops the first estimate, independent Gaussians per operation; kept
                     for comparison, it underestimates the right-skewed tail

Outputs (../results/<tech>/):
    mc_samples.csv     one row per sample: delays and pass/fail of the function check
    mc_timing.json     nominal delays, spreads, tail model, fault rate versus margin
    mc_timing.png      delay distributions, worst-case ratio with fit, fault rate
"""
import argparse
import json
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import boxcox, norm

HERE = Path(__file__).resolve().parent
NET = HERE.parent / "netlists"
RES = HERE.parent / "results"
MARGINS = np.round(np.arange(0.0, 1.001, 0.01), 2)  # timing guard band above nominal
BOOTSTRAP = 300                                     # resamples for the fit's confidence band

# ------------------------------------------------------------ the router, flattened
# Same circuit as netlists/cells.sp + router.sp, written out transistor by
# transistor so that each one can get its own threshold shift.
CELLS = {
    "inv": (["a", "y"], [("p", "y", "a", "vdd", 180), ("n", "y", "a", "vss", 90)], []),
    "nand2": (["a", "b", "y"], [("p", "y", "a", "vdd", 180), ("p", "y", "b", "vdd", 180),
                                ("n", "y", "a", "n1", 180), ("n", "n1", "b", "vss", 180)], []),
    "tg": (["a", "b", "en", "enb"], [("n", "a", "en", "b", 90), ("p", "a", "enb", "b", 180)], []),
    "dff": (["d", "clk", "q"], [], [
        ("ck", "inv", ["clk", "clkb"]),
        ("t1", "tg", ["d", "m", "clkb", "clk"]), ("i1", "inv", ["m", "mb"]),
        ("i2", "inv", ["mb", "mfb"]), ("t2", "tg", ["mfb", "m", "clk", "clkb"]),
        ("t3", "tg", ["mb", "s", "clk", "clkb"]), ("i3", "inv", ["s", "q"]),
        ("i4", "inv", ["q", "sfb"]), ("t4", "tg", ["sfb", "s", "clkb", "clk"]),
    ]),
}
ROUTER = [  # (instance, cell, pins); top-level nets keep their names
    ("b1", "inv", ["in", "inb"]), ("b2", "inv", ["inb", "ib"]),
    ("ri", "inv", ["rst", "rstb"]), ("fs", "dff", ["rstb", "cap", "s"]),
    ("si", "inv", ["s", "sb"]),
    ("m1", "nand2", ["s", "d", "m1o"]), ("m2", "nand2", ["sb", "ib", "m2o"]),
    ("m3", "nand2", ["m1o", "m2o", "dn"]), ("fd", "dff", ["dn", "cap", "d"]),
    ("di", "inv", ["d", "db"]), ("sl", "nand2", ["s", "db", "sellb"]),
    ("sli", "inv", ["sellb", "sell"]), ("sr", "nand2", ["s", "d", "selrb"]),
    ("sri", "inv", ["selrb", "selr"]),
    ("tl", "tg", ["ib", "outl", "sell", "sellb"]), ("tr", "tg", ["ib", "outr", "selr", "selrb"]),
]
ROUTER_EXTRA = [("n", "outl", "sellb", "vss", 90), ("n", "outr", "selrb", "vss", 90)]


def flatten():
    """List of transistors (name, type, drain, gate, source, W in nm)."""
    out = []

    def expand(prefix, cell, pins):
        ports, fets, subs = CELLS[cell]
        net = dict(zip(ports, pins))
        net.update({"vdd": "vdd", "vss": "vss"})

        def node(x):
            return net.get(x, f"{prefix}_{x}")
        for k, (t, d, g, s, w) in enumerate(fets):
            out.append((f"{prefix}_{k}", t, node(d), node(g), node(s), w))
        for name, sub, subpins in subs:
            expand(f"{prefix}_{name}", sub, [node(p) for p in subpins])

    for name, cell, pins in ROUTER:
        expand(name, cell, pins)
    for k, (t, d, g, s, w) in enumerate(ROUTER_EXTRA):
        out.append((f"pd{k}", t, d, g, s, w))
    return out


FETS = flatten()
assert len(FETS) == 76, len(FETS)


def router_netlist(dvth):
    lines = []
    for (name, t, d, g, s, w), dv in zip(FETS, dvth):
        model, bulk = ("pmos", "vdd") if t == "p" else ("nmos", "vss")
        lines.append(f"M{name} {d} {g} {s} {bulk} {model} W={w}n L=45n delvto={dv:.6e}")
    return "\n".join(lines)


# ------------------------------------------------------------ testbench
# Same stimulus as tb_router_meas.sp (cap/rst/in driven through inverter pairs,
# outputs loaded by one inverter each), timing only.
CAP = ("0 0 1n 0 1.02n 1 2n 1 2.02n 0 3n 0 3.02n 1 4n 1 4.02n 0 5n 0 5.02n 1 6n 1 6.02n 0 "
       "7n 0 7.02n 1 8n 1 8.02n 0 9n 0 9.02n 1 10n 1 10.02n 0 11n 0 11.02n 1 12n 1 12.02n 0 "
       "13n 0 13.02n 1 14n 1 14.02n 0 15n 0 15.02n 1 16n 1 16.02n 0 17n 0 17.02n 1 18n 1 "
       "18.02n 0 19n 0 19.02n 1 20n 1 20.02n 0 21n 0 21.02n 1 22n 1 22.02n 0 25n 0 25.02n 1 "
       "26n 1 26.02n 0")
RST = ("0 0 0.85n 0 0.87n 1 1.6n 1 1.62n 0 8.85n 0 8.87n 1 9.6n 1 9.62n 0 14.85n 0 14.87n 1 "
       "15.6n 1 15.62n 0 20.85n 0 20.87n 1 21.6n 1 21.62n 0")
INS = ("0 0 2.5n 0 2.52n 1 4.5n 1 4.52n 0 6.5n 0 6.52n 1 12.5n 1 12.52n 0 14.5n 0 14.52n 1 "
       "16.5n 1 16.52n 0 18.5n 0 18.52n 1 20.5n 1 20.52n 0")


def pwl(s):
    t = s.split()
    return " ".join("{vdd}" if (i % 2 == 1 and v == "1") else v for i, v in enumerate(t))


def testbench(tech, router, datafile):
    return f"""* Monte Carlo timing sample
.include {NET / f'tech_{tech}.sp'}
.include {NET / 'cells.sp'}
Vdd vdd 0 {{vdd}}
Vss vss 0 0
Vtb vtb 0 {{vdd}}
Vcaps caps 0 PWL({pwl(CAP)})
Vrsts rsts 0 PWL({pwl(RST)})
Vins ins 0 PWL({pwl(INS)})
Xc1 caps capb vtb 0 inv
Xc2 capb cap vtb 0 inv
Xr1 rsts rstb0 vtb 0 inv
Xr2 rstb0 rst vtb 0 inv
Xd1 ins insb vtb 0 inv
Xd2 insb in vtb 0 inv
{router}
Xll outl ll vtb 0 inv
Xlr outr lr vtb 0 inv
.tran 1p 27n 0 2p
.control
set num_threads=1
run
set wr_singlescale
set wr_vecnames
wrdata {datafile} v(cap) v(in) v(s) v(d) v(outl) v(outr) v(vdd)
.endc
.end
"""


# ------------------------------------------------------------ measurement
def crossing(t, v, level, after, direction):
    i0 = np.searchsorted(t, after)
    a, b = v[i0:-1], v[i0 + 1:]
    hit = (a < level) & (b >= level) if direction == "rise" else (a > level) & (b <= level)
    idx = np.flatnonzero(hit)
    if len(idx) == 0:
        return np.nan
    i = i0 + idx[0]
    return t[i] + (level - v[i]) / (v[i + 1] - v[i]) * (t[i + 1] - t[i])


def measure(datafile):
    df = pd.read_csv(datafile, sep=r"\s+")
    t = df.iloc[:, 0].to_numpy()
    V = {k: df[f"v({k})"].to_numpy() for k in ("cap", "in", "s", "d", "outl", "outr")}
    vdd = float(df["v(vdd)"].iloc[0])
    half = vdd / 2
    ns = 1e-9

    def dly(trig, tdir, targ, gdir, after_ns):
        t0 = crossing(t, V[trig], half, after_ns * ns, tdir)
        t1 = crossing(t, V[targ], half, t0, gdir) if t0 == t0 else np.nan
        return t1 - t0

    sets = [dly("cap", "rise", "s", "rise", a) for a in (2.9, 10.9, 16.9, 24.9)]
    sets += [dly("cap", "rise", "d", "fall", 16.9)]
    # The first absorb (3 ns) changes d from 0 to 1 only if d powered up as 0.
    # Its power-up value depends on the mismatch, so measure it only then.
    if np.interp(2.9 * ns, t, V["d"]) < half:
        sets.append(dly("cap", "rise", "d", "rise", 2.9))
    passes = [dly("in", "fall", "outr", "fall", 4.4), dly("in", "rise", "outr", "rise", 6.4),
              dly("in", "fall", "outr", "fall", 12.4), dly("in", "rise", "outr", "rise", 14.4),
              dly("in", "rise", "outl", "rise", 18.4), dly("in", "fall", "outl", "fall", 20.4)]
    resets = [dly("cap", "rise", "s", "fall", a) for a in (8.9, 14.9, 20.9)]

    def lvl(sig, t_ns):
        return np.interp(t_ns * ns, t, V[sig]) / vdd
    # final functional check: states after each operation, as in measure_router.py
    checks = [(2.4, "s", 0), (4.3, "s", 1), (4.3, "d", 1), (10.3, "s", 0), (12.3, "s", 1),
              (12.3, "d", 1), (16.3, "s", 0), (18.3, "s", 1), (18.3, "d", 0), (22.3, "s", 0),
              (26.3, "s", 1), (26.3, "d", 0), (5.0, "outr", 0), (7.0, "outr", 1),
              (19.5, "outl", 1), (19.5, "outr", 0)]
    ok = all((lvl(sig, tt) > 0.9) if exp else (lvl(sig, tt) < 0.1) for tt, sig, exp in checks)
    allv = sets + passes + resets
    return {"t_set": np.max(sets), "t_pass": np.max(passes), "t_reset": np.max(resets),
            "functional": bool(ok and np.all(np.isfinite(allv)))}


def run_sample(tech, dvth, workdir, k):
    data = Path(workdir) / f"s{k}.txt"
    sp = Path(workdir) / f"s{k}.sp"
    sp.write_text(testbench(tech, router_netlist(dvth), data))
    # One thread per ngspice. ngspice sets its OpenMP thread count from its own
    # num_threads variable (default 2), overriding OMP_NUM_THREADS, so the netlist
    # sets num_threads=1; spinning OpenMP threads in many parallel samples
    # otherwise fight over the CPU and slow everything down enormously.
    env = {**os.environ, "OMP_NUM_THREADS": "1", "OMP_WAIT_POLICY": "PASSIVE"}
    subprocess.run(["ngspice", "-b", str(sp)], capture_output=True, text=True, cwd=workdir,
                   env=env)
    try:
        r = measure(data)
    except Exception:
        r = {"t_set": np.nan, "t_pass": np.nan, "t_reset": np.nan, "functional": False}
    for f in (data, sp):
        f.unlink(missing_ok=True)
    return r


# ------------------------------------------------------------ analysis
def boxcox_eps(ratio, margins):
    """Fault probability P(ratio > 1 + margin) from a Box-Cox fit of the ratio.

    The worst-case slowdown ratio is right-skewed: it is a maximum over several
    operations, and delay grows faster than linearly with a threshold increase
    (roughly 1/(VDD - Vth)^alpha). A Box-Cox power transform, with its exponent
    lambda chosen by maximum likelihood, makes it Gaussian; the tail is then a
    Gaussian tail in the transformed variable.
    """
    y, lam = boxcox(ratio)
    mu, sd = y.mean(), y.std(ddof=1)
    thr = 1.0 + np.asarray(margins)
    t = np.log(thr) if abs(lam) < 1e-12 else (thr ** lam - 1.0) / lam
    return norm.sf((t - mu) / sd), lam, mu, sd


def analyze(tech, df, nominal, meta, out):
    ops = ["t_set", "t_pass", "t_reset"]
    func = df.functional.to_numpy(dtype=bool)
    good = df[func]
    n_fail = int((~func).sum())
    f_fail = n_fail / len(df)
    # worst-case slowdown of each router: its slowest delay relative to nominal
    ratio = np.max([good[op].to_numpy() / nominal[op] for op in ops], axis=0)
    stats = {op: {"nominal_s": nominal[op], "mean_s": float(good[op].mean()),
                  "sigma_s": float(good[op].std(ddof=1))} for op in ops}

    eps_fit, lam, mu, sd = boxcox_eps(ratio, MARGINS)
    # bootstrap the fit for a 90% confidence band
    rng = np.random.default_rng(12345)
    boots = np.array([boxcox_eps(rng.choice(ratio, len(ratio)), MARGINS)[0]
                      for _ in range(BOOTSTRAP)])
    lo, hi = np.quantile(boots, [0.05, 0.95], axis=0)

    def comb(e):  # routers that malfunction count as faulty at every margin
        return f_fail + (1 - f_fail) * e

    table = []
    for i, m in enumerate(MARGINS):
        win = {op: nominal[op] * (1 + m) for op in ops}
        late = np.zeros(len(df), dtype=bool)
        for op in ops:
            late |= (df[op] > win[op]).to_numpy()
        gauss_op = np.array([norm.sf((win[op] - stats[op]["mean_s"]) / stats[op]["sigma_s"])
                             for op in ops])
        table.append({
            "margin": float(m),
            "eps_empirical": float((late | ~func).mean()),
            "faulty_samples": int((late | ~func).sum()),
            "eps_fit": float(comb(eps_fit[i])),
            "eps_fit_lo": float(comb(lo[i])),
            "eps_fit_hi": float(comb(hi[i])),
            # earlier estimate, kept for comparison: independent Gaussians per operation
            "eps_gaussian_ops": float(-np.expm1(np.sum(np.log1p(-gauss_op)))),
        })
    tab = pd.DataFrame(table)

    result = {
        **meta,
        "nominal_functional": True, "functional_failures": n_fail,
        "delays": stats,
        "worst_ratio": {"mean": float(ratio.mean()), "sigma": float(ratio.std(ddof=1)),
                        "max": float(ratio.max())},
        "tail_model": {"type": "Box-Cox transform of the worst-case slowdown ratio, "
                               "Gaussian in the transformed variable",
                       "lambda": float(lam), "mu": float(mu), "sigma": float(sd),
                       "bootstrap_resamples": BOOTSTRAP, "band": "5th to 95th percentile"},
        "fault_rate_vs_margin": table,
        "note": "Per-router fault probability: mismatch is fixed at fabrication, so a router "
                "outside its timing window fails on every query. Window = nominal x (1 + margin). "
                "eps_fit is the main estimate; eps_empirical is the fraction of samples; "
                "eps_gaussian_ops is the earlier per-operation Gaussian, which underestimates "
                "the tail.",
    }
    (out / "mc_timing.json").write_text(json.dumps(result, indent=2))

    print(f"\nFunctional failures: {n_fail} of {len(df)}")
    for op in ops:
        s_ = stats[op]
        print(f"{op:8s} nominal {s_['nominal_s'] * 1e12:7.2f} ps   mean {s_['mean_s'] * 1e12:7.2f} ps   "
              f"sigma {s_['sigma_s'] * 1e12:6.2f} ps   ({100 * s_['sigma_s'] / s_['mean_s']:.1f}%)")
    print(f"Worst-case slowdown ratio: mean {ratio.mean():.4f}, sigma {ratio.std(ddof=1):.4f}, "
          f"largest {ratio.max():.3f}; Box-Cox lambda {lam:.2f}")
    print("\nmargin  faulty samples   eps (samples)   eps (Box-Cox fit)   90% band              "
          "old Gaussian")
    for r in table:
        if abs(r["margin"] * 100 % 5) < 1e-9 and r["margin"] <= 0.6:
            print(f"{r['margin']:5.0%}   {r['faulty_samples']:10d}     {r['eps_empirical']:11.4g}   "
                  f"{r['eps_fit']:15.3g}   [{r['eps_fit_lo']:.2g}, {r['eps_fit_hi']:.2g}]"
                  f"{'':6s}{r['eps_gaussian_ops']:.3g}")

    fig, axes = plt.subplots(1, 3, figsize=(16, 4.5))
    ax = axes[0]
    for op in ops:
        ax.hist(good[op] / nominal[op], bins=40, histtype="step", density=True, label=op)
    ax.set_xlabel("Delay / nominal")
    ax.set_title("Delay distributions")
    ax.legend(fontsize=8)
    ax = axes[1]
    ax.hist(ratio, bins=40, density=True, alpha=0.6, label="worst-case ratio")
    x = np.linspace(ratio.min(), ratio.max() * 1.05, 300)
    tx = np.log(x) if abs(lam) < 1e-12 else (x ** lam - 1) / lam
    ax.plot(x, norm.pdf(tx, mu, sd) * x ** (lam - 1), "k-", label=f"Box-Cox fit, lambda {lam:.2f}")
    ax.set_xlabel("Worst delay / nominal")
    ax.set_title("Worst-case slowdown per router")
    ax.legend(fontsize=8)
    ax = axes[2]
    sel = tab.margin <= 0.6
    t6 = tab[sel]
    ax.fill_between(t6.margin * 100, t6.eps_fit_lo.clip(lower=1e-30),
                    t6.eps_fit_hi.clip(lower=1e-30), alpha=0.25, label="fit, 90% band")
    ax.semilogy(t6.margin * 100, t6.eps_fit, "-", label="Box-Cox fit")
    ax.semilogy(t6.margin * 100, t6.eps_gaussian_ops.clip(lower=1e-30), ":", color="grey",
                label="earlier per-op Gaussian")
    emp = t6[t6.eps_empirical > 0]
    ax.semilogy(emp.margin * 100, emp.eps_empirical, "o", ms=3, color="k",
                label=f"{len(df)} samples")
    ax.set_ylim(1e-14, 1.5)
    ax.set_xlabel("Timing margin above nominal (%)")
    ax.set_ylabel("Router fault probability")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=8)
    ax.set_title("Fault rate versus timing margin")
    fig.suptitle(f"Router timing under Vth mismatch ({tech}, A_VT = {meta['A_VT_mV_um']} mV*um)")
    fig.tight_layout()
    fig.savefig(out / "mc_timing.png", dpi=150)
    print(f"\nSaved {out / 'mc_timing.json'} and mc_timing.png")


# ------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tech", choices=["hp", "lp"])
    ap.add_argument("--samples", type=int, default=1000)
    ap.add_argument("--avt", type=float, default=2.5, help="Pelgrom A_VT in mV*um")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--analyze-only", action="store_true",
                    help="re-analyse the saved mc_samples.csv without simulating")
    args = ap.parse_args()

    out = RES / args.tech
    out.mkdir(parents=True, exist_ok=True)

    if args.analyze_only:
        old = json.loads((out / "mc_timing.json").read_text())
        nominal = {op: v["nominal_s"] for op, v in old["delays"].items()}
        df = pd.read_csv(out / "mc_samples.csv")
        meta = {k: old[k] for k in ("tech", "samples", "A_VT_mV_um", "seed", "sigma_vth_mV")}
        print(f"{args.tech}: re-analysing {len(df)} saved samples")
        analyze(args.tech, df, nominal, meta, out)
        return

    rng = np.random.default_rng(args.seed)
    area_um2 = np.array([w * 45 for *_, w in FETS]) * 1e-6
    sigma_v = args.avt * 1e-3 / np.sqrt(area_um2)            # volts, per transistor
    print(f"{args.tech}: {len(FETS)} transistors, sigma_Vth {sigma_v.min() * 1e3:.1f} to "
          f"{sigma_v.max() * 1e3:.1f} mV (A_VT = {args.avt} mV*um); {args.samples} samples, "
          f"{args.jobs} at a time", flush=True)

    with tempfile.TemporaryDirectory() as work:
        nominal_run = run_sample(args.tech, np.zeros(len(FETS)), work, "nom")
        print(f"nominal: t_set {nominal_run['t_set'] * 1e12:.2f} ps, t_pass "
              f"{nominal_run['t_pass'] * 1e12:.2f} ps, t_reset {nominal_run['t_reset'] * 1e12:.2f} ps, "
              f"functional {nominal_run['functional']}", flush=True)
        shifts = rng.normal(0.0, sigma_v, size=(args.samples, len(FETS)))
        rows = [None] * args.samples
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futures = {pool.submit(run_sample, args.tech, shifts[k], work, k): k
                       for k in range(args.samples)}
            for done, f in enumerate(as_completed(futures), 1):
                rows[futures[f]] = f.result()
                if done % 50 == 0 or done == args.samples:
                    print(f"  {done} / {args.samples} samples done", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(out / "mc_samples.csv", index=False)
    nominal = {op: nominal_run[op] for op in ("t_set", "t_pass", "t_reset")}
    meta = {"tech": args.tech, "samples": args.samples, "A_VT_mV_um": args.avt, "seed": args.seed,
            "sigma_vth_mV": {"min": float(sigma_v.min() * 1e3), "max": float(sigma_v.max() * 1e3)}}
    analyze(args.tech, df, nominal, meta, out)


if __name__ == "__main__":
    main()
