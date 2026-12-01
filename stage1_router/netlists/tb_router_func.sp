* =====================================================================
* tb_router_func.sp -- Functional test of the router control cell
* Technology and supply come from tech.sp (see tech_hp.sp, tech_lp.sp).
* Run from this directory:  ngspice -b tb_router_func.sp
* Then check the result:   python ../scripts/check_router_func.py
*
* cap rising edges every 1 ns at 0.5, 1.5, ..., 7.5 ns.
* Sequence:
*   0.5 ns  reset           -> W
*   1.5 ns  absorb in = 1   -> R; in then toggles and must appear on outr only
*   2.5 ns, 3.5 ns          -> no change of direction (one with in = 0)
*   4.5 ns  reset           -> W; outputs stay 0 while in toggles
*   5.5 ns  absorb in = 0   -> L; in then toggles and must appear on outl only
*   6.5 ns                  -> no change of direction (with in = 1)
*   7.5 ns  reset           -> W
* =====================================================================

.include tech.sp
.include cells.sp
.include router.sp

* Router supply (measured later) and a separate testbench supply
Vdd  vdd  0 {vdd}
Vtb  vtb  0 {vdd}

* ---- Control signals ----
Vcap cap 0 PULSE(0 {vdd} 0.5n 20p 20p 480p 1n)
Vrst rst 0 PWL(0 {vdd} 0.8n {vdd} 0.82n 0 4.2n 0 4.22n {vdd} 4.8n {vdd} 4.82n 0 7.2n 0 7.22n {vdd} 7.8n {vdd} 7.82n 0)

* ---- Input bit, driven through two inverters for realistic edges ----
Vins ins 0 PWL(0 0 1.2n 0 1.22n {vdd} 2.0n {vdd} 2.02n 0 2.7n 0 2.72n {vdd} 3.2n {vdd} 3.22n 0 3.7n 0 3.72n {vdd} 4.7n {vdd} 4.72n 0 4.9n 0 4.92n {vdd} 5.2n {vdd} 5.22n 0 5.8n 0 5.82n {vdd} 6.1n {vdd} 6.12n 0 6.3n 0 6.32n {vdd} 6.8n {vdd} 6.82n 0 7.0n 0 7.02n {vdd})
Xd1  ins  insb vtb 0 inv
Xd2  insb in   vtb 0 inv

* ---- Router under test ----
Xr   in cap rst outl outr vdd 0 router

* ---- Load: each output drives the input of one next-level router ----
Xll  outl ll vtb 0 inv
Xlr  outr lr vtb 0 inv

.tran 1p 8.5n

.control
run
set wr_singlescale
set wr_vecnames
wrdata ../results/tb_router_func.txt v(cap) v(rst) v(in) v(xr.s) v(xr.d) v(outl) v(outr) v(vdd)
.endc
.end
