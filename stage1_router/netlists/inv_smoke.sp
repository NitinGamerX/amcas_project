* Smoke test: PTM 45nm inverter
* Checks that models load, .tran runs and measurements work.
* If your card is the LP version (1.1 V), change 1.0 -> 1.1 and 0.5 -> 0.55 below.

.include ../models/ptm45.pm

Vdd vdd 0 1.0
Vin in 0 PULSE(0 1.0 100p 20p 20p 1n 2n)
Mp out in vdd vdd pmos W=180n L=45n
Mn out in 0   0   nmos W=90n  L=45n
Cl out 0 1f

.tran 1p 4n

.control
run
meas tran tphl TRIG v(in) VAL=0.5 RISE=1 TARG v(out) VAL=0.5 FALL=1
meas tran tplh TRIG v(in) VAL=0.5 FALL=1 TARG v(out) VAL=0.5 RISE=1
meas tran qdd  INTEG i(Vdd) FROM=0 TO=4n
let energy_fJ = -qdd * 1.0 * 1e15
print tphl tplh energy_fJ
set wr_singlescale
set wr_vecnames
wrdata ../results/inv_smoke.txt v(in) v(out)
.endc
.end
