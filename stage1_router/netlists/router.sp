* =====================================================================
* router.sp -- Bucket-brigade QRAM router control cell
* Requires cells.sp. See ../DESIGN.md for the state table.
*
*   in    : bit from the parent router
*   cap   : level strobe; the router acts on its rising edge
*   rst   : synchronous reset to W (takes effect on a cap edge)
*   outl  : bit forwarded to the left child
*   outr  : bit forwarded to the right child
*
* Internal state: s (0 = W, 1 = set), d (0 = L, 1 = R)
* =====================================================================
.subckt router in cap rst outl outr vdd vss

* ---- input buffer: regenerates the incoming bit at every router ----
Xb1  in    inb   vdd vss inv
Xb2  inb   ib    vdd vss inv

* ---- state flip-flop S:  s_next = NOT rst ----
Xri  rst   rstb  vdd vss inv
Xfs  rstb  cap   s     vdd vss dff
Xsi  s     sb    vdd vss inv

* ---- state flip-flop D:  d_next = s ? d : ib  (NAND-based 2:1 mux) ----
Xm1  s     d     m1    vdd vss nand2
Xm2  sb    ib    m2    vdd vss nand2
Xm3  m1    m2    dn    vdd vss nand2
Xfd  dn    cap   d     vdd vss dff

* ---- steering:  sell = s AND (NOT d),  selr = s AND d ----
Xdi  d     db    vdd vss inv
Xsl  s     db    sellb vdd vss nand2
Xsli sellb sell  vdd vss inv
Xsr  s     d     selrb vdd vss nand2
Xsri selrb selr  vdd vss inv

* ---- output switches; unselected output is pulled down to 0 ----
Xtl  ib    outl  sell  sellb vdd vss tg
Xtr  ib    outr  selr  selrb vdd vss tg
Mpl  outl  sellb vss   vss   nmos W=90n L=45n
Mpr  outr  selrb vss   vss   nmos W=90n L=45n

.ends router
