* =====================================================================
* tb_router_meas.sp -- Delay, energy and leakage of the router cell
* Technology and supply come from tech.sp (see tech_hp.sp, tech_lp.sp).
* Run from this directory:  ngspice -b tb_router_meas.sp
* Then extract numbers:     python ../scripts/measure_router.py
*
* Supplies (all at VDD):
*   Vdd    router under test             -> router's own energy
*   Vclk   drivers of cap and rst        -> control-line energy (with router)
*   Vclk0  identical drivers, no load    -> driver self-energy, subtracted
*   Vtb    input driver and output loads -> not counted
* Control-line energy delivered to the router = E(Vclk) - E(Vclk0).
*
* cap rising edges at 1, 3, ..., 21 and 25 ns (each falls 1 ns later).
* Every edge and every change of 'in' sits in its own measurement window.
* The four absorb operations cover all combinations of (old direction,
* new bit), so their average corresponds to uniformly random address bits.
*    1 ns  reset (initialisation, not measured)
*  2.5 ns  in 0->1 while router is in W
*    3 ns  absorb 1, direction 0 -> 1 (R)    set
*  4.5 ns  in 1->0 forwarded to outr         pass
*    5 ns  cap pulse, no state change        hold
*  6.5 ns  in 0->1 forwarded to outr         pass
*    7 ns  cap pulse, no state change        hold
*    9 ns  reset from R                      reset
*   11 ns  absorb 1, direction 1 -> 1 (R)    set
* 12.5 ns  in 1->0 forwarded to outr         pass
*   13 ns  cap pulse, no state change        hold
* 14.5 ns  in 0->1 forwarded to outr         pass
*   15 ns  reset from R                      reset
* 16.5 ns  in 1->0 while router is in W
*   17 ns  absorb 0, direction 1 -> 0 (L)    set
* 18.5 ns  in 0->1 forwarded to outl         pass
*   19 ns  cap pulse, no state change        hold
* 20.5 ns  in 1->0 forwarded to outl         pass
*   21 ns  reset from L                      reset
* 22.6-24.6 ns  quiet, router in W           leakage
*   25 ns  absorb 0, direction 0 -> 0 (L)    set
* 26.6-28.9 ns  quiet, router set            leakage
* =====================================================================

.include tech.sp
.include cells.sp
.include router.sp

Vdd   vdd   0 {vdd}
Vclk  vclk  0 {vdd}
Vclk0 vclk0 0 {vdd}
Vtb   vtb   0 {vdd}

* ---- Ideal stimulus waveforms (20 ps edges) ----
Vcaps caps 0 PWL(0 0 1n 0 1.02n {vdd} 2n {vdd} 2.02n 0 3n 0 3.02n {vdd} 4n {vdd} 4.02n 0 5n 0 5.02n {vdd} 6n {vdd} 6.02n 0 7n 0 7.02n {vdd} 8n {vdd} 8.02n 0 9n 0 9.02n {vdd} 10n {vdd} 10.02n 0 11n 0 11.02n {vdd} 12n {vdd} 12.02n 0 13n 0 13.02n {vdd} 14n {vdd} 14.02n 0 15n 0 15.02n {vdd} 16n {vdd} 16.02n 0 17n 0 17.02n {vdd} 18n {vdd} 18.02n 0 19n 0 19.02n {vdd} 20n {vdd} 20.02n 0 21n 0 21.02n {vdd} 22n {vdd} 22.02n 0 25n 0 25.02n {vdd} 26n {vdd} 26.02n 0)
Vrsts rsts 0 PWL(0 0 0.85n 0 0.87n {vdd} 1.6n {vdd} 1.62n 0 8.85n 0 8.87n {vdd} 9.6n {vdd} 9.62n 0 14.85n 0 14.87n {vdd} 15.6n {vdd} 15.62n 0 20.85n 0 20.87n {vdd} 21.6n {vdd} 21.62n 0)
Vins  ins  0 PWL(0 0 2.5n 0 2.52n {vdd} 4.5n {vdd} 4.52n 0 6.5n 0 6.52n {vdd} 12.5n {vdd} 12.52n 0 14.5n 0 14.52n {vdd} 16.5n {vdd} 16.52n 0 18.5n 0 18.52n {vdd} 20.5n {vdd} 20.52n 0)

* ---- cap and rst drivers feeding the router (supply Vclk) ----
Xc1  caps capb vclk 0 inv
Xc2  capb cap  vclk 0 inv
Xr1  rsts rstb vclk 0 inv
Xr2  rstb rst  vclk 0 inv

* ---- identical unloaded drivers (supply Vclk0), for subtraction ----
Xc1d caps capbd vclk0 0 inv
Xc2d capbd capd vclk0 0 inv
Xr1d rsts rstbd vclk0 0 inv
Xr2d rstbd rstd vclk0 0 inv

* ---- input driver (supply Vtb, not counted) ----
Xd1  ins  insb vtb 0 inv
Xd2  insb in   vtb 0 inv

* ---- router under test (supply Vdd) ----
Xr   in cap rst outl outr vdd 0 router

* ---- output loads: input of one next-level router each (supply Vtb) ----
Xll  outl ll vtb 0 inv
Xlr  outr lr vtb 0 inv

* 1 ps maximum step so the current integrals are accurate
.tran 1p 29n 0 1p

.control
run
set wr_singlescale
set wr_vecnames
wrdata ../results/tb_router_meas.txt v(cap) v(rst) v(in) v(xr.s) v(xr.d) v(outl) v(outr) i(vdd) i(vclk) i(vclk0) v(vdd)
.endc
.end
