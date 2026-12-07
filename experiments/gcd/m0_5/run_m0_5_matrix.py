import json
import shutil
import subprocess
import time
from pathlib import Path

WORKSPACE_ROOT = Path("C:/Users/User/Documents/Projects/AutoSilix")
M0_5_DIR = WORKSPACE_ROOT / "experiments" / "gcd" / "m0_5"
ORFS_WORK = M0_5_DIR / "orfs_work"
EVIDENCE_DIR = WORKSPACE_ROOT / "reports" / "m0_5" / "evidence"

EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
ORFS_WORK.mkdir(parents=True, exist_ok=True)

RUNS = [
    # Baseline runs
    ("baseline", "1p10", "1.10"),
    ("baseline", "2p70", "2.70"),
    ("baseline", "2p60", "2.60"),
    ("baseline", "2p50", "2.50"),
    ("baseline", "2p40", "2.40"),
    ("baseline", "2p30", "2.30"),
    # Control runs
    ("control", "1p10", "1.10"),
    ("control", "2p70", "2.70"),
    ("control", "2p60", "2.60"),
    ("control", "2p50", "2.50"),
    ("control", "2p40", "2.40"),
    ("control", "2p30", "2.30"),
]

def run_single(design: str, tag: str, period_ns: str):
    variant = f"{design}_{tag}"
    print("\n=======================================================")
    print(f"Starting run: {variant} (design={design}, target={period_ns}ns)")
    print("=======================================================")
    t0 = time.time()

    cmd_inner = (
        "source /OpenROAD-flow-scripts/env.sh && "
        "cd /OpenROAD-flow-scripts/flow && "
        "make clean_all && "
        f"make DESIGN_CONFIG=/workspace/experiments/gcd/m0_5/configs/config_{design}.mk "
        f"CLK_TAG={tag} FLOW_VARIANT={variant} finish && "
        "mkdir -p /workspace/experiments/gcd/m0_5/orfs_work/logs/sky130hd/gcd && "
        "mkdir -p /workspace/experiments/gcd/m0_5/orfs_work/reports/sky130hd/gcd && "
        "mkdir -p /workspace/experiments/gcd/m0_5/orfs_work/results/sky130hd/gcd && "
        f"cp -r logs/sky130hd/gcd/{variant} /workspace/experiments/gcd/m0_5/orfs_work/logs/sky130hd/gcd/ && "
        f"cp -r reports/sky130hd/gcd/{variant} /workspace/experiments/gcd/m0_5/orfs_work/reports/sky130hd/gcd/ && "
        f"cp -r results/sky130hd/gcd/{variant} /workspace/experiments/gcd/m0_5/orfs_work/results/sky130hd/gcd/"
    )

    docker_cmd = [
        "docker", "run", "--rm",
        "-v", f"{WORKSPACE_ROOT}:/workspace",
        "openroad/orfs:latest",
        "bash", "-c", cmd_inner
    ]

    proc = subprocess.run(docker_cmd, capture_output=True, text=True)
    duration = time.time() - t0
    print(f"Completed {variant} in {duration:.1f}s, exit code: {proc.returncode}")

    # Check output directories
    log_dir = ORFS_WORK / "logs" / "sky130hd" / "gcd" / variant
    report_dir = ORFS_WORK / "reports" / "sky130hd" / "gcd" / variant
    results_dir = ORFS_WORK / "results" / "sky130hd" / "gcd" / variant

    report_json = log_dir / "6_report.json"
    finish_rpt = report_dir / "6_finish.rpt"
    yosys_v = results_dir / "1_2_yosys.v"
    route_log = log_dir / "5_2_route.log"
    finish_log = log_dir / "6_finish.log"

    status = "SUCCESS" if proc.returncode == 0 and report_json.is_file() else "FAILED"

    # Copy to evidence directory
    if report_json.is_file():
        shutil.copy2(report_json, EVIDENCE_DIR / f"{variant}_6_report.json")
    if finish_rpt.is_file():
        shutil.copy2(finish_rpt, EVIDENCE_DIR / f"{variant}_6_finish.rpt")
    if yosys_v.is_file():
        shutil.copy2(yosys_v, EVIDENCE_DIR / f"{variant}_1_2_yosys.v")
    if route_log.is_file():
        shutil.copy2(route_log, EVIDENCE_DIR / f"{variant}_5_2_route.log")
    if finish_log.is_file():
        shutil.copy2(finish_log, EVIDENCE_DIR / f"{variant}_6_finish.log")

    # If failed, also save stdout/stderr
    if status == "FAILED":
        fail_log = EVIDENCE_DIR / f"{variant}_failure.log"
        with open(fail_log, "w", encoding="utf-8") as f:
            f.write(f"STDOUT:\n{proc.stdout}\n\nSTDERR:\n{proc.stderr}\n")

    return {
        "design": design,
        "clk_tag": tag,
        "target_period_ns": float(period_ns),
        "variant": variant,
        "status": status,
        "exit_code": proc.returncode,
        "duration_s": round(duration, 1),
    }

if __name__ == "__main__":
    import sys
    filter_tag = sys.argv[1] if len(sys.argv) > 1 else None
    summary = []
    for d, t, p in RUNS:
        if filter_tag and filter_tag not in f"{d}_{t}":
            continue
        res = run_single(d, t, p)
        summary.append(res)
    print("\nBatch execution finished:")
    print(json.dumps(summary, indent=2))
