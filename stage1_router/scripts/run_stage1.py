"""Run all of Stage 1 for one technology.

Run from the scripts/ directory:
    python run_stage1.py hp     # PTM 45 nm 2006 card, 1.0 V (baseline)
    python run_stage1.py lp     # PTM 45 nm low-power card, 1.1 V

Steps:
  1. copy ../netlists/tech_<tech>.sp to ../netlists/tech.sp, which every
     testbench includes (model card and VDD);
  2. run the cell unit tests, the router functional test and the router
     measurement in ngspice;
  3. move the waveform files into ../results/<tech>/;
  4. plot the cell tests, check the functional test, and extract the router
     parameters into ../results/<tech>/router_params.json.
"""
import shutil
import subprocess
import sys
from pathlib import Path

TECH = sys.argv[1] if len(sys.argv) > 1 else "hp"
HERE = Path(__file__).resolve().parent
NET, RES = HERE.parent / "netlists", HERE.parent / "results"
OUT = RES / TECH
OUT.mkdir(parents=True, exist_ok=True)

tech_file = NET / f"tech_{TECH}.sp"
if not tech_file.exists():
    raise SystemExit(f"No technology file {tech_file}")
shutil.copy(tech_file, NET / "tech.sp")
print(f"Technology: {tech_file.read_text().splitlines()[0].lstrip('* ')}")

for tb, txt in [("tb_cells.sp", "tb_cells.txt"),
                ("tb_router_func.sp", "tb_router_func.txt"),
                ("tb_router_meas.sp", "tb_router_meas.txt")]:
    print(f"\n=== ngspice {tb} ===")
    run = subprocess.run(["ngspice", "-b", tb], cwd=NET, capture_output=True, text=True)
    (OUT / tb.replace(".sp", ".log")).write_text(run.stdout + run.stderr)
    if tb == "tb_cells.sp":
        for line in run.stdout.splitlines():
            if line.startswith(("PASS", "FAIL", "ALL", "SOME", "nand_tphl", "dff_clk2q")):
                print(line)
    if not (RES / txt).exists():
        raise SystemExit(f"{tb} produced no {txt}; see {OUT / tb.replace('.sp', '.log')}")
    shutil.move(RES / txt, OUT / txt)

for script in ["plot_cells.py", "check_router_func.py", "measure_router.py"]:
    print(f"\n=== {script} ===")
    subprocess.run([sys.executable, script, TECH], cwd=HERE, check=True)
