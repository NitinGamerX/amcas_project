# AMCAS Project: Bucket-Brigade QRAM Latency/Energy Modeling

stage1_router/  - ngspice router control cell (PTM 45 nm)
stage2_cacti/   - CACTI leaf array and wire models
stage3_tree/    - Python QRAM tree latency/energy model
stage4_error/   - Python branch-wise Monte Carlo error model
stage5_loading/ - Ramulator 2.0 data-loading traces and break-even analysis

Setup: python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
