"""Verify eprj3-audit against external real-world EasyEDA Pro .eprj3 boards (e.g. official samples)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from eprj3_audit.dfm import audit_project  # noqa: E402
from eprj3_audit.impedance import analyze_impedance  # noqa: E402
from eprj3_audit.parser import load_project  # noqa: E402
from eprj3_audit.visualizer import render_audit_html  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="在外部真实嘉立创EDA .eprj3 工程上运行端到端实测验证")
    parser.add_argument("paths", nargs="+", help="一个或多个外部 .eprj3 工程目录路径")
    parser.add_argument("--html-dir", help="可选目录：为每个外部工程输出交互式 HTML 报告")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    results = []
    for raw_p in args.paths:
        target = Path(raw_p).resolve()
        t0 = time.perf_counter()
        proj = load_project(target)
        pms = (time.perf_counter() - t0) * 1000.0
        rep = audit_project(proj, profile_name="auto", parse_ms=pms)
        imp = analyze_impedance(proj, stackup_name="auto")
        if args.html_dir:
            out_dir = Path(args.html_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{proj.name}_audit.html").write_text(render_audit_html(proj, rep, imp), encoding="utf-8")

        non_fmt = [f for f in rep.findings if f.category != "FORMAT"]
        row = {
            "project": proj.name,
            "parse_ms": round(rep.parse_ms, 1),
            "audit_ms": round(rep.audit_ms, 1),
            "raw_records": rep.summary["raw_records_replayed"],
            "copper_layers": rep.summary["copper_layers"],
            "size_mm": f"{rep.summary['board_width_mm']}x{rep.summary['board_height_mm']}",
            "sch_vs_pcb_comps": f"{rep.summary['sch_bom_components']} / {rep.summary['pcb_components']}",
            "tracks_vias_pads": f"{rep.summary['tracks']} / {rep.summary['vias']} / {rep.summary['pads']}",
            "clearance_violations": rep.summary["clearance_violations_total"],
            "non_format_findings": [{"rule": f.rule_id, "severity": f.severity, "title": f.title} for f in non_fmt],
        }
        results.append(row)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for r in results:
            print(f"=== 外部真实工程实测: {r['project']} ===")
            print(f"  解析/体检耗时 : {r['parse_ms']} ms / {r['audit_ms']} ms (重放 {r['raw_records']:,} 条记录)")
            print(f"  板子规格      : {r['copper_layers']} 层 | {r['size_mm']} mm | SCH/PCB 器件: {r['sch_vs_pcb_comps']}")
            print(f"  图元统计      : 走线 {r['tracks_vias_pads']} (走线/过孔/焊盘) | 同层间距冲突: {r['clearance_violations']}")
            print(f"  核心工程发现  : {len(r['non_format_findings'])} 项")
            for nf in r["non_format_findings"]:
                print(f"    - [{nf['severity'].upper()}] {nf['rule']} {nf['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
