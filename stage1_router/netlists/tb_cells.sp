* =====================================================================
* tb_cells.sp -- Unit tests for the cells in cells.sp
* Technology and supply come from tech.sp (see tech_hp.sp, tech_lp.sp).
* Run from this directory:  ngspice -b tb_cells.sp
* Each check prints PASS or FAIL; a summary line is printed at the end.
* Logic thresholds are 10% and 90% of VDD.
* =====================================================================

.include tech.sp
.include cells.sp

Vdd vdd 0 {vdd}

* ------------------------- NAND2 -------------------------------------
* a: 0,1,0,1 and b: 0,0,1,1 over four 1 ns windows
Va  na 0 PULSE(0 {vdd} 1n 20p 20p 980p 2n)
Vb  nb 0 PULSE(0 {vdd} 2n 20p 20p 1.98n 4n)
Xn  na nb ny vdd 0 nand2
Cn  ny 0 0.5f

* ------------------------- Transmission gate --------------------------
* 'in' toggles every 0.5 ns. The gate is on until 1.8 ns, then off.
Vtin tin 0 PULSE(0 {vdd} 0.5n 20p 20p 480p 1n)
Vten ten 0 PWL(0 {vdd} 1.8n {vdd} 1.82n 0)
Vtenb tenb 0 PWL(0 0 1.8n 0 1.82n {vdd})
Xt  tin tout ten tenb vdd 0 tg
Ct  tout 0 1f

* ------------------------- D flip-flop -------------------------------
* clk rising edges at 0.5, 1.5, 2.5, 3.5 ns
* d is high around the 0.5 ns edge, pulses high while clk is high
* (1.7-2.2 ns, must NOT be captured), and is high again before 3.5 ns.
Vck dclk 0 PULSE(0 {vdd} 0.5n 20p 20p 480p 1n)
Vd  dd 0 PWL(0 0 0.2n 0 0.22n {vdd} 1.2n {vdd} 1.22n 0 1.7n 0 1.72n {vdd} 2.2n {vdd} 2.22n 0 3.2n 0 3.22n {vdd})
Xf  dd dclk dq vdd 0 dff
Cf  dq 0 0.5f

.tran 1p 4n

.control
run
let vref = v(vdd)[0]
let hi = 0.9 * vref
let lo = 0.1 * vref
let hold = 0.8 * vref
let half = 0.5 * vref
let fails = 0

meas tran n00 FIND v(ny) AT=0.8n
meas tran n10 FIND v(ny) AT=1.8n
meas tran n01 FIND v(ny) AT=2.8n
meas tran n11 FIND v(ny) AT=3.8n
meas tran t_on_hi FIND v(tout) AT=0.95n
meas tran t_on_lo FIND v(tout) AT=1.45n
meas tran t_off   FIND v(tout) AT=3.9n
meas tran q1 FIND v(dq) AT=1.3n
meas tran q2 FIND v(dq) AT=2.3n
meas tran q3 FIND v(dq) AT=3.0n
meas tran q4 FIND v(dq) AT=3.9n

if n00 > hi
  echo "PASS nand2 a=0 b=0 -> 1"
else
  echo "FAIL nand2 a=0 b=0 -> 1"
  let fails = fails + 1
end
if n10 > hi
  echo "PASS nand2 a=1 b=0 -> 1"
else
  echo "FAIL nand2 a=1 b=0 -> 1"
  let fails = fails + 1
end
if n01 > hi
  echo "PASS nand2 a=0 b=1 -> 1"
else
  echo "FAIL nand2 a=0 b=1 -> 1"
  let fails = fails + 1
end
if n11 < lo
  echo "PASS nand2 a=1 b=1 -> 0"
else
  echo "FAIL nand2 a=1 b=1 -> 0"
  let fails = fails + 1
end
if t_on_hi > hi
  echo "PASS tg on: passes 1"
else
  echo "FAIL tg on: passes 1"
  let fails = fails + 1
end
if t_on_lo < lo
  echo "PASS tg on: passes 0"
else
  echo "FAIL tg on: passes 0"
  let fails = fails + 1
end
if t_off > hold
  echo "PASS tg off: output isolated from toggling input"
else
  echo "FAIL tg off: output isolated from toggling input"
  let fails = fails + 1
end
if q1 > hi
  echo "PASS dff captures 1 at first edge"
else
  echo "FAIL dff captures 1 at first edge"
  let fails = fails + 1
end
if q2 < lo
  echo "PASS dff captures 0 at second edge, ignores d while clk high"
else
  echo "FAIL dff captures 0 at second edge, ignores d while clk high"
  let fails = fails + 1
end
if q3 < lo
  echo "PASS dff ignores d pulse that ends before third edge"
else
  echo "FAIL dff ignores d pulse that ends before third edge"
  let fails = fails + 1
end
if q4 > hi
  echo "PASS dff captures 1 at fourth edge"
else
  echo "FAIL dff captures 1 at fourth edge"
  let fails = fails + 1
end

* ---- A few timing numbers for reference ----
meas tran nand_tphl TRIG v(na) VAL=$&half RISE=2 TARG v(ny) VAL=$&half FALL=1
meas tran dff_clk2q TRIG v(dclk) VAL=$&half RISE=1 TARG v(dq) VAL=$&half RISE=1

echo
if fails = 0
  echo "ALL CELL TESTS PASSED"
else
  echo "SOME CELL TESTS FAILED: count below"
  print fails
end

set wr_singlescale
set wr_vecnames
wrdata ../results/tb_cells.txt v(na) v(nb) v(ny) v(tin) v(ten) v(tout) v(dclk) v(dd) v(dq)
.endc
.end
