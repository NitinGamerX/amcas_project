"""Run the low-power and MRAM technology scenarios through Stages 2, 3 and 5.

Run from the repository root:
    python run_scenarios.py

Scenarios:
    baseline       PTM 45 nm 2006 router (1.0 V) + CACTI itrs-hp SRAM leaves
    lowpower       PTM 45 nm LP router (1.1 V)   + CACTI itrs-lstp SRAM leaves
    lowpower_mram  PTM 45 nm LP router (1.1 V)   + NVSim STT-MRAM leaves

Prerequisites:
    Stage 1 for both technologies:  stage1_router/scripts/run_stage1.py hp | lp
    Stage 5 DRAM sweep:             stage5_loading/scripts/run_loading.py
    CACTI in ~/cacti and NVSim in ~/NVSim (or set CACTI_DIR / NVSIM_DIR)

Steps:
    Stage 2  CACTI sweep with itrs-hp (baseline, regenerated) and itrs-lstp devices,
             NVSim STT-MRAM sweep
    Stage 3  query model for each scenario
    Stage 5  load cost and break-even for each scenario, then the comparison
The baseline reproduces the committed results exactly.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCENARIOS = ["baseline", "lowpower", "lowpower_mram"]
STEPS = [
    ("stage2_cacti/scripts", ["run_cacti_sweep.py"]),
    ("stage2_cacti/scripts", ["run_cacti_sweep.py", "lstp"]),
    ("stage2_nvsim/scripts", ["run_nvsim_sweep.py"]),
    *[("stage3_tree/scripts", ["qram_tree_model.py", s]) for s in SCENARIOS],
    *[("stage5_loading/scripts", ["breakeven.py", s]) for s in SCENARIOS],
    ("stage5_loading/scripts", ["compare_scenarios.py"]),
]

for folder, args in STEPS:
    print(f"\n{'=' * 70}\n{folder}/{' '.join(args)}\n{'=' * 70}", flush=True)
    subprocess.run([sys.executable, *args], cwd=ROOT / folder, check=True)
print("\nAll scenarios complete. Comparison in stage5_loading/results/comparison/")
