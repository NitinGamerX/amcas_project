* =====================================================================
* cells.sp -- Basic CMOS cells for the QRAM router control cell
* Technology : PTM 45 nm bulk (BSIM4), L = 45 nm everywhere
* Sizing     : near-minimum. NMOS 90 nm, PMOS 180 nm (2x for mobility);
*              series NMOS stacks in NAND2 are doubled to 180 nm.
* Supply pins (vdd, vss) are explicit on every cell so that the router's
* own supply current can be measured separately from the testbench.
* =====================================================================

* ---------------------------------------------------------------------
* Inverter:  y = NOT a
* ---------------------------------------------------------------------
.subckt inv a y vdd vss
Mp y a vdd vdd pmos W=180n L=45n
Mn y a vss vss nmos W=90n  L=45n
.ends inv

* ---------------------------------------------------------------------
* 2-input NAND:  y = NOT (a AND b)
* ---------------------------------------------------------------------
.subckt nand2 a b y vdd vss
Mp1 y  a vdd vdd pmos W=180n L=45n
Mp2 y  b vdd vdd pmos W=180n L=45n
Mn1 y  a n1  vss nmos W=180n L=45n
Mn2 n1 b vss vss nmos W=180n L=45n
.ends nand2

* ---------------------------------------------------------------------
* Transmission gate: connects a <-> b when en = 1 (enb = 0)
* ---------------------------------------------------------------------
.subckt tg a b en enb vdd vss
Mn a en  b vss nmos W=90n  L=45n
Mp a enb b vdd pmos W=180n L=45n
.ends tg

* ---------------------------------------------------------------------
* Positive-edge-triggered D flip-flop (transmission-gate master-slave)
*   Master latch is transparent while clk = 0, slave while clk = 1,
*   so q takes the value of d on each rising edge of clk.
* ---------------------------------------------------------------------
.subckt dff d clk q vdd vss
Xck  clk clkb vdd vss inv
* master latch (transparent when clk = 0)
Xt1  d   m   clkb clk  vdd vss tg
Xi1  m   mb  vdd  vss  inv
Xi2  mb  mfb vdd  vss  inv
Xt2  mfb m   clk  clkb vdd vss tg
* slave latch (transparent when clk = 1)
Xt3  mb  s   clk  clkb vdd vss tg
Xi3  s   q   vdd  vss  inv
Xi4  q   sfb vdd  vss  inv
Xt4  sfb s   clkb clk  vdd vss tg
.ends dff
