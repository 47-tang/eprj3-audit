"""One-command benchmark regression suite covering all 4 original .eprj3 test cases + fault fixtures."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from eprj3_audit.autofix import autofix_project  # noqa: E402
from eprj3_audit.dfm import audit_project  # noqa: E402
from eprj3_audit.diff_engine import diff_projects, render_eco_markdown  # noqa: E402
from eprj3_audit.impedance import analyze_impedance  # noqa: E402
from eprj3_audit.parser import load_project  # noqa: E402
from eprj3_audit.validator import validate_file, validate_project  # noqa: E402
from eprj3_audit.visualizer import render_audit_html, render_diff_html  # noqa: E402


def main() -> int:
    ex = ROOT / "examples"
    reports_dir = ROOT / "submission" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary_rows: list[dict] = []

    # ---- Case 1: Clean 4-layer ESP32-C3 USB-C board ----
    t0 = time.perf_counter()
    p1 = load_project(ex / "case1_esp32_usbc_4layer")
    pms1 = (time.perf_counter() - t0) * 1000.0
    fmt1 = validate_project(p1, strict=True)
    rep1 = audit_project(p1, profile_name="auto", parse_ms=pms1)
    imp1 = analyze_impedance(p1, stackup_name="JLC04161H-3313")
    (reports_dir / "case1_esp32_audit.html").write_text(render_audit_html(p1, rep1, imp1), encoding="utf-8")

    fmt1_err = sum(1 for f in fmt1 if f.severity == "error")
    rep1_cnt = rep1.count_by_severity()
    usb_ok = all(n.status == "PASS" for n in imp1.net_checks if "USB" in n.net_name)
    assert fmt1_err == 0, f"Case 1 format errors: {fmt1}"
    assert rep1_cnt["error"] == 0, f"Case 1 unexpected DFM errors: {[f.to_dict() for f in rep1.findings if f.severity == 'error']}"
    assert usb_ok and len(imp1.net_checks) >= 2, f"Case 1 USB impedance check failed: {imp1.net_checks}"
    summary_rows.append({
        "case": "Case 1 (4层 ESP32-C3 USB-C 参考板)",
        "result": "PASS",
        "metrics": f"格式0错 | DFM {rep1_cnt['error']}错/{rep1_cnt['warning']}警 | 评分 {rep1.score}/100 | 90Ω USB差分误差≤5% | 耗时 {pms1 + rep1.audit_ms:.1f} ms",
    })

    # ---- Case 2: 8-defect board -> closed-loop autofix -> re-verify ----
    t0 = time.perf_counter()
    p2 = load_project(ex / "case2_dfm_defects_board")
    pms2 = (time.perf_counter() - t0) * 1000.0
    rep2_before = audit_project(p2, profile_name="auto", parse_ms=pms2)
    imp2_before = analyze_impedance(p2, stackup_name="JLC04161H-3313")
    (reports_dir / "case2_defects_before.html").write_text(render_audit_html(p2, rep2_before, imp2_before), encoding="utf-8")

    rules_before = {f.rule_id for f in rep2_before.findings}
    expected_rules = {"DFM-001", "DFM-002", "DFM-003", "DFM-004", "DFM-005", "DFM-006", "DFM-007", "DFM-010", "ERC-002", "BOM-001"}
    missing = expected_rules - rules_before
    assert not missing, f"Case 2 missed defects: {missing}"

    with tempfile.TemporaryDirectory() as tmp:
        fixed_dir = Path(tmp) / "case2_fixed"
        fix_rep = autofix_project(ex / "case2_dfm_defects_board", out_path=fixed_dir, stackup_name="JLC04161H-3313")
        p2_after = load_project(fixed_dir)
        rep2_after = audit_project(p2_after, profile_name="auto")
        imp2_after = analyze_impedance(p2_after, stackup_name="JLC04161H-3313")
        (reports_dir / "case2_defects_after.html").write_text(render_audit_html(p2_after, rep2_after, imp2_after), encoding="utf-8")

    rules_after = {f.rule_id for f in rep2_after.findings}
    for cleared in ("DFM-001", "DFM-002", "DFM-003", "DFM-004", "DFM-007", "DFM-010"):
        assert cleared not in rules_after, f"Case 2 autofix failed to clear {cleared}"
    assert fix_rep.post_format_errors == 0, f"Case 2 post-fix format errors: {fix_rep.post_format_errors}"
    assert fix_rep.after_score > fix_rep.before_score
    summary_rows.append({
        "case": "Case 2 (8类缺陷板闭环修复)",
        "result": "PASS",
        "metrics": f"修复前 {fix_rep.before_counts['error']}错/{fix_rep.before_counts['warning']}警 ({fix_rep.before_score}分) → autofix({len(fix_rep.actions)}项) → {fix_rep.after_counts['error']}错/{fix_rep.after_counts['warning']}警 ({fix_rep.after_score}分), 复验0格式错",
    })

    # ---- Case 3: Rev1 -> Rev2 Hardware Semantic Diff & ECO ----
    p3a = load_project(ex / "case3_eco_diff_rev1")
    p3b = load_project(ex / "case3_eco_diff_rev2")
    diff3 = diff_projects(p3a, p3b)
    eco_md = render_eco_markdown(diff3)
    (reports_dir / "case3_eco_diff.md").write_text(eco_md, encoding="utf-8")
    (reports_dir / "case3_eco_diff.html").write_text(render_diff_html(p3a, p3b, diff3), encoding="utf-8")

    assert len(diff3.components_added) == 2  # U3, C6
    assert len(diff3.components_removed) == 1  # R5
    assert len(diff3.components_changed) >= 2  # U2, J1
    assert len(diff3.components_moved) >= 1  # R2
    assert diff3.outline_change is not None
    assert len(diff3.dfm_resolved) >= 1
    assert diff3.raw_line_diff_estimate > diff3.semantic_change_count
    summary_rows.append({
        "case": "Case 3 (Rev1→Rev2 语义Diff与ECO)",
        "result": "PASS",
        "metrics": f"原始差异 {diff3.raw_line_diff_estimate} 行 → 语义 {diff3.semantic_change_count} 项 | 器件 +{len(diff3.components_added)}/-{len(diff3.components_removed)}/~{len(diff3.components_changed)}/⇄{len(diff3.components_moved)} | DFM分 {diff3.score_a}→{diff3.score_b}",
    })

    # ---- Case 4: Multi-sheet + Variants + Fault-Injection Edge Cases ----
    c4_dir = ex / "case4_multisheet_variants_faults"
    p4 = load_project(c4_dir)
    rep4 = audit_project(p4)
    assert len(p4.sheets) == 2
    assert "LowPower_DNP" in p4.variants
    assert rep4.count_by_severity()["error"] == 0

    f_nul = {f.rule_id for f in validate_file(c4_dir / "faults" / "truncated_nul.epcb2")}
    assert "FMT-NUL_PADDING" in f_nul

    f_dang = {f.rule_id for f in validate_file(c4_dir / "faults" / "dangling_refs.epcb2")}
    assert {"FMT-REF_DANGLING", "FMT-CANVAS_FORBIDDEN", "FMT-GEOM_NEGATIVE"} <= f_dang

    p_crdt = load_project(c4_dir / "faults" / "crdt_conflict_delete.epcb2")
    assert len(p_crdt.pcbs) == 1
    assert len(p_crdt.primary_pcb.tracks) == 1
    assert p_crdt.primary_pcb.tracks[0].width == 8.0  # larger client won at equal ticket
    summary_rows.append({
        "case": "Case 4 (多页变体+3类异常注入)",
        "result": "PASS",
        "metrics": f"2图页/2变体解析0错 | NUL截断/悬空引用/负尺寸/同ticket大client裁决/墓碑删除/DELETE_DOC 全部精准捕获",
    })

    # Print clean Markdown summary
    print("| 回归基准案例 | 状态 | 实测关键指标 |")
    print("| :--- | :---: | :--- |")
    for r in summary_rows:
        print(f"| {r['case']} | ✅ {r['result']} | {r['metrics']} |")
    (reports_dir / "benchmark_summary.json").write_text(json.dumps(summary_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
