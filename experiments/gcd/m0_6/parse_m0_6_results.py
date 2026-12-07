import json
import re
from pathlib import Path

WORKSPACE_ROOT = Path("C:/Users/User/Documents/Projects/AutoSilix")
EVIDENCE_DIR = WORKSPACE_ROOT / "reports" / "m0_6" / "evidence"

PERIODS = ["2p80", "2p90", "3p00"]
DESIGNS = ["baseline", "control"]


def parse_finish_rpt(rpt_path: Path):
    if not rpt_path.is_file():
        return []
    with open(rpt_path, encoding="utf-8", errors="ignore") as fp:
        lines = fp.readlines()
    max_paths = []
    curr = {}
    for line in lines:
        if "Startpoint:" in line:
            curr["start"] = line.split("Startpoint:")[1].strip()
        elif "Endpoint:" in line:
            curr["end"] = line.split("Endpoint:")[1].strip()
        elif "Path Group:" in line:
            curr["group"] = line.split("Path Group:")[1].strip()
        elif "Path Type:" in line:
            curr["type"] = line.split("Path Type:")[1].strip()
        elif "slack (" in line:
            parts = line.split()
            curr["slack_ns"] = float(parts[0])
            curr["met"] = "MET" in line
            if curr.get("type") == "max":
                max_paths.append(dict(curr))
            curr = {}
    return max_paths


def parse_drc_rpt(drc_path: Path):
    if not drc_path.is_file():
        return 0
    # Search for DRC violation count
    content = drc_path.read_text(encoding="utf-8", errors="ignore")
    # standard format: "violation count = 0"
    m = re.search(r"violation count = (\d+)", content)
    if m:
        return int(m.group(1))
    return 0


def main():
    results = []
    for d in DESIGNS:
        for p in PERIODS:
            var = f"{d}_{p}"
            target_ns = float(p.replace("p", "."))
            rpt_json = EVIDENCE_DIR / f"{var}_6_report.json"
            fin_rpt = EVIDENCE_DIR / f"{var}_6_finish.rpt"

            if not rpt_json.is_file():
                print(f"Missing {rpt_json}")
                continue

            with open(rpt_json, encoding="utf-8") as f:
                rj = json.load(f)

            wns = rj.get("finish__timing__setup__ws", 0.0)
            tns = rj.get("finish__timing__setup__tns", 0.0)
            setup_viols = rj.get("finish__timing__drv__setup_violation_count", 0)

            timing_closed = (wns >= 0.0) and (tns == 0.0) and (setup_viols == 0)

            # Internal clock metrics from OpenROAD
            fmax_internal_raw = rj.get("finish__timing__fmax__clock:core_clock", 0.0)
            fmax_internal_mhz = (
                round(fmax_internal_raw / 1e6, 2) if fmax_internal_raw else None
            )
            min_period_internal_ns = (
                round(1000.0 / fmax_internal_mhz, 4) if fmax_internal_mhz else None
            )

            # True overall constrained timing metrics
            # If wns < 0, required period = target_ns - wns
            overall_min_period_ns = round(target_ns - wns, 4)
            overall_fmax_mhz = round(1000.0 / overall_min_period_ns, 2)

            paths = parse_finish_rpt(fin_rpt)
            worst_path = paths[0] if paths else {}

            # Extract wirelength from route log
            wirelength_um = 0
            route_log = EVIDENCE_DIR / f"{var}_5_2_route.log"
            if route_log.is_file():
                content = route_log.read_text(encoding="utf-8", errors="ignore")
                matches = re.findall(r"Total wire length = (\d+) um\.", content)
                if matches:
                    wirelength_um = int(matches[-1])

            entry = {
                "variant": var,
                "design": d,
                "target_period_ns": target_ns,
                "target_freq_mhz": round(1000.0 / target_ns, 2),
                "wns_ns": round(wns, 4),
                "tns_ns": round(tns, 4),
                "setup_violations": setup_viols,
                "timing_closed": timing_closed,
                "internal_min_period_ns": min_period_internal_ns,
                "internal_fmax_mhz": fmax_internal_mhz,
                "overall_min_period_ns": overall_min_period_ns,
                "overall_fmax_mhz": overall_fmax_mhz,
                "stdcell_area_um2": rj.get("finish__design__instance__area__stdcell"),
                "stdcell_count": rj.get("finish__design__instance__count__stdcell"),
                "sequential_count": rj.get(
                    "finish__design__instance__count__class:sequential_cell"
                ),
                "repair_buffer_count": rj.get(
                    "finish__design__instance__count__class:timing_repair_buffer", 0
                ),
                "repair_buffer_area_um2": rj.get(
                    "finish__design__instance__area__class:timing_repair_buffer", 0.0
                ),
                "wirelength_um": wirelength_um,
                "total_power_mw": round(
                    (rj.get("finish__power__total", 0.0) or 0.0) * 1000.0, 4
                ),
                "internal_power_mw": round(
                    (rj.get("finish__power__internal__total", 0.0) or 0.0) * 1000.0, 4
                ),
                "switching_power_mw": round(
                    (rj.get("finish__power__switching__total", 0.0) or 0.0) * 1000.0, 4
                ),
                "leakage_power_mw": round(
                    (rj.get("finish__power__leakage__total", 0.0) or 0.0) * 1000.0, 6
                ),
                "drc_errors": rj.get("finish__flow__errors__count", 0),
                "worst_setup_path": worst_path,
                "all_setup_paths": paths[:3],
            }
            results.append(entry)

    summary_file = EVIDENCE_DIR / "m0_6_sweep_summary.json"
    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"Wrote {len(results)} run results to {summary_file}")
    for r in results:
        status_str = "MET" if r["timing_closed"] else "FAIL"
        print(
            f"{r['variant']:14} Target={r['target_period_ns']}ns WNS={r['wns_ns']:+7.4f}ns Status={status_str:4} Area={r['stdcell_area_um2']}um2 Buffers={r['repair_buffer_count']} Overall_Fmax={r['overall_fmax_mhz']}MHz"
        )


if __name__ == "__main__":
    main()
