import json
import re
from pathlib import Path

evidence_dir = Path("reports/m0_5/evidence")
periods = ["1p10", "2p70", "2p60", "2p50", "2p40", "2p30"]

results = []

for p in periods:
    for d in ["baseline", "control"]:
        variant = f"{d}_{p}"
        rep_json_path = evidence_dir / f"{variant}_6_report.json"
        fin_rpt_path = evidence_dir / f"{variant}_6_finish.rpt"
        route_log_path = evidence_dir / f"{variant}_5_2_route.log"

        if not rep_json_path.is_file():
            print(f"MISSING {rep_json_path}")
            continue

        with open(rep_json_path) as f:
            rj = json.load(f)

        wirelength = None
        if route_log_path.is_file():
            text = route_log_path.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"Total wire length\s*=\s*(\d+)\s*um", text)
            if m:
                wirelength = int(m.group(1))

        cp_start = "N/A"
        cp_end = "N/A"
        if fin_rpt_path.is_file():
            text = fin_rpt_path.read_text(encoding="utf-8", errors="ignore")
            m_start = re.search(r"Startpoint:\s*(\S+)", text)
            m_end = re.search(r"Endpoint:\s*(\S+)", text)
            if m_start:
                cp_start = m_start.group(1)
            if m_end:
                cp_end = m_end.group(1)

        target_ns = 1.10 if p == "1p10" else float(p.replace("p", "."))
        wns = rj.get("finish__timing__setup__ws")
        tns = rj.get("finish__timing__setup__tns")
        fmax = rj.get("finish__timing__fmax")
        fmax_mhz = fmax / 1e6 if fmax else None
        min_period = 1000.0 / fmax_mhz if fmax_mhz else None
        area = rj.get("finish__design__instance__area__stdcell")
        cell_count = rj.get("finish__design__instance__count__stdcell")
        seq_count = rj.get("finish__design__instance__count__class:sequential_cell")
        buf_count = rj.get("finish__design__instance__count__class:timing_repair_buffer")
        buf_area = rj.get("finish__design__instance__area__class:timing_repair_buffer")
        power_tot = rj.get("finish__power__total")
        power_mw = power_tot * 1000.0 if power_tot else None
        drc = rj.get("finish__timing__drv__setup_violation_count")

        results.append({
            "variant": variant,
            "design": d,
            "target_ns": target_ns,
            "wns": wns,
            "tns": tns,
            "timing_closed": wns >= 0.0 if wns is not None else False,
            "min_period": min_period,
            "fmax_mhz": fmax_mhz,
            "stdcell_area": area,
            "stdcell_count": cell_count,
            "seq_count": seq_count,
            "repair_buf_count": buf_count,
            "repair_buf_area": buf_area,
            "wirelength_um": wirelength,
            "total_power_mw": power_mw,
            "setup_violations": drc,
            "cp_start": cp_start,
            "cp_end": cp_end
        })

print("%-16s | %-6s | %-9s | %-9s | %-8s | %-10s | %-7s | %-10s | %-10s | %-10s | %-8s" % (
    "Variant", "Target", "WNS(ns)", "TNS(ns)", "Closed?", "Fmax(MHz)", "MinPer", "Area(um2)", "Power(mW)", "Wire(um)", "Buffers"
))
print("-" * 125)
for r in results:
    closed_str = "MET" if r["timing_closed"] else "FAIL"
    print("%-16s | %6.2f | %9.4f | %9.4f | %-8s | %10.2f | %7.2f | %10.2f | %10.3f | %10s | %8s" % (
        r["variant"], r["target_ns"], r["wns"], r["tns"], closed_str, r["fmax_mhz"], r["min_period"],
        r["stdcell_area"], r["total_power_mw"], str(r["wirelength_um"]), str(r["repair_buf_count"])
    ))

# Save summary json
with open("reports/m0_5/evidence/sweep_summary.json", "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2)
print("\nWrote reports/m0_5/evidence/sweep_summary.json")
