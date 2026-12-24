"""Unified CLI entrypoint for eprj3-audit."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Sequence

from . import __version__
from .autofix import autofix_project
from .cli_bridge import detect_easyeda_cli
from .dfm import JLC_PROFILES, audit_project
from .diff_engine import diff_git_revisions, diff_projects, render_eco_markdown
from .impedance import JLC_STACKUPS, analyze_impedance
from .mcp_server import serve_stdio
from .parser import load_project
from .validator import validate_project
from .visualizer import render_audit_html, render_diff_html


def _print_json(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _cmd_inspect(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    proj = load_project(args.path)
    pms = (time.perf_counter() - t0) * 1000.0
    rep = audit_project(proj, include_format=False, parse_ms=pms)
    if args.json:
        _print_json({"project_name": proj.name, "parse_ms": round(pms, 2), "summary": rep.summary, "bom": rep.bom})
        return 0
    s = rep.summary
    print(f"=== eprj3-audit 工程概览: {proj.name} ({pms:.1f} ms) ===")
    print(f"路径       : {proj.root_path}")
    print(f"重放记录   : {s['raw_records_replayed']:,} 行")
    print(f"板框尺寸   : {s['board_width_mm']} × {s['board_height_mm']} mm ({s['board_area_cm2']} cm²)")
    print(f"铜层结构   : {s['copper_layers']} 层 ({', '.join(s['copper_layer_names'])})")
    print(f"原理图/PCB : {s['sch_sheets']} 图页 ({s['sch_bom_components']} 器件) / PCB {s['pcb_components']} 器件 / {s['pads']} 焊盘")
    print(f"布线/过孔  : {s['tracks']:,} 走线 (总长 {s['total_track_length_mm']} mm) / {s['vias']:,} 过孔 / {s['nets']} 网络")
    print(f"BOM / 变体 : {s['bom_unique_parts']} 种独立料号 / 装配变体 {s['variants'] or ['无']}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    proj = load_project(args.path)
    findings = validate_project(proj, strict=args.strict)
    counts = {"error": 0, "warning": 0, "info": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    if args.json:
        _print_json({"ok": counts["error"] == 0, "counts": counts, "findings": [f.to_dict() for f in findings]})
    else:
        mark = "✔ PASS" if counts["error"] == 0 else "✗ FAIL"
        print(f"{mark} | {proj.name} 格式与引用校验: {counts['error']} error, {counts['warning']} warning, {counts['info']} info")
        for f in findings[:30]:
            print(f"  [{f.severity.upper():7s}] {f.rule_id} ({f.file}) {f.title}: {f.message}")
    if counts["error"] > 0:
        return 1
    if args.fail_on == "warning" and counts["warning"] > 0:
        return 1
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    proj = load_project(args.path)
    pms = (time.perf_counter() - t0) * 1000.0
    rep = audit_project(
        proj,
        profile_name=args.profile,
        profile_file=args.profile_file,
        include_format=not args.no_format,
        parse_ms=pms,
    )
    imp = analyze_impedance(proj, stackup_name=args.stackup) if args.with_impedance or args.html else None

    if args.html:
        out_p = Path(args.html)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(render_audit_html(proj, rep, imp), encoding="utf-8")

    counts = rep.count_by_severity()
    if args.json:
        payload = rep.to_dict()
        if imp is not None:
            payload["impedance"] = imp.to_dict()
        _print_json(payload)
    else:
        print(f"=== eprj3-audit 嘉立创 DFM/ERC/BOM 体检: {rep.project_name} ===")
        print(f"工艺档位 : {rep.profile_name} | 成本评估: {rep.cost_tier} | 健康评分: {rep.score}/100")
        print(f"耗时     : 解析 {rep.parse_ms:.1f} ms + 体检 {rep.audit_ms:.1f} ms")
        print(f"统计     : {counts['error']} error / {counts['warning']} warning / {counts['info']} info (可自动修复 {rep.summary['fixable_findings']} 项)")
        if rep.cost_triggers:
            print(f"成本触发 : {'; '.join(rep.cost_triggers)}")
        for f in rep.findings[:35]:
            loc = f" @({f.location_mil[0]:.1f},{f.location_mil[1]:.1f})mil" if f.location_mil else ""
            fix_tag = " [可autofix]" if f.fixable else ""
            print(f"  [{f.severity.upper():7s}] {f.rule_id:10s}{fix_tag} {f.title}{loc}")
            print(f"            {f.message}")
        if args.html:
            print(f"交互式 HTML 报告已写入: {Path(args.html).resolve()}")

    if args.fail_on == "error" and counts["error"] > 0:
        return 1
    if args.fail_on == "warning" and (counts["error"] > 0 or counts["warning"] > 0):
        return 1
    return 0


def _cmd_impedance(args: argparse.Namespace) -> int:
    proj = load_project(args.path) if args.path else None
    imp = analyze_impedance(proj, stackup_name=args.stackup, diff_spacing_mil=args.spacing)
    if args.json:
        _print_json(imp.to_dict())
        return 0
    print(f"=== 嘉立创叠层阻抗求解: {imp.stackup_name} (总厚 {imp.total_thickness_mm:.2f} mm) ===")
    print(f"说明: {imp.description}")
    print("\n推荐外层微带线宽:")
    for t in imp.targets:
        sp = f" (线距 {t['spacing_mil']} mil)" if t["spacing_mil"] else ""
        print(f"  - {t['label']}{sp}: 推荐线宽 {t['recommended_width_mil']} mil ({t['recommended_width_mm']} mm) -> 实算 {t['achieved_ohm']} Ω")
    if imp.net_checks:
        print("\n板内高速网络实测阻抗核验:")
        for n in imp.net_checks:
            print(
                f"  [{n.status:4s}] {n.net_name:16s} ({n.mode}, {n.layer_name}): "
                f"实测宽 {n.actual_width_mil} mil / 推荐 {n.recommended_width_mil} mil -> {n.calculated_ohm} Ω ({n.error_pct:+.1f}%)"
            )
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    if args.git_range:
        if ".." not in args.git_range:
            print("错误: --git-range 格式须为 <refA>..<refB>", file=sys.stderr)
            return 2
        ref_a, ref_b = args.git_range.split("..", 1)
        diff = diff_git_revisions(args.repo, args.rev_a, ref_a, ref_b, profile_name=args.profile)
        proj_a = proj_b = None
    else:
        if not args.rev_b:
            print("错误: 对比本地目录时必须同时提供 rev_a 与 rev_b", file=sys.stderr)
            return 2
        proj_a = load_project(args.rev_a)
        proj_b = load_project(args.rev_b)
        diff = diff_projects(proj_a, proj_b, profile_name=args.profile)

    eco_md = render_eco_markdown(diff)
    if args.markdown:
        mp = Path(args.markdown)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(eco_md, encoding="utf-8")
    if args.html and proj_a is not None and proj_b is not None:
        hp = Path(args.html)
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(render_diff_html(proj_a, proj_b, diff), encoding="utf-8")

    if args.json:
        payload = diff.to_dict()
        payload["eco_markdown"] = eco_md
        _print_json(payload)
    else:
        print(eco_md)
        if args.html and proj_a is not None:
            print(f"可视化差异报告已写入: {Path(args.html).resolve()}")
    return 0


def _cmd_autofix(args: argparse.Namespace) -> int:
    rep = autofix_project(
        source_path=args.path,
        out_path=args.out,
        profile_name=args.profile,
        stackup_name=args.stackup,
        in_place=args.in_place,
        dry_run=args.dry_run,
        widen_to_recommended=not args.min_only,
    )
    if args.json:
        _print_json(rep.to_dict())
        return 0 if rep.post_format_errors == 0 else 1
    mode = "预览 (DRY-RUN)" if rep.dry_run else "已闭环写回并复验"
    print(f"=== eprj3-audit 安全自动修复 [{mode}] ===")
    print(f"源工程   : {rep.source_path}")
    print(f"输出路径 : {rep.output_path}")
    print(f"执行动作 : {len(rep.actions)} 项 (CRDT 高 ticket 只追加写回)")
    print(f"DFM 变化 : 错误 {rep.before_counts['error']} → {rep.after_counts['error']} | 警告 {rep.before_counts['warning']} → {rep.after_counts['warning']} | 评分 {rep.before_score} → {rep.after_score}")
    print(f"复验格式 : {rep.post_format_errors} error")
    for a in rep.actions[:25]:
        print(f"  [ticket={a.ticket}] {a.rule_id} {a.atom_type}({a.atom_id}): {a.before} -> {a.after}")
    return 0 if rep.post_format_errors == 0 else 1


def _cmd_doctor(args: argparse.Namespace) -> int:
    info = detect_easyeda_cli(probe_doctor=not args.no_probe)
    if args.json:
        _print_json(info)
    else:
        print(f"模式: {info['mode']} | 平台: {info['platform']}")
        print(info["message"])
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="eprj3-audit",
        description="嘉立创EDA专业版 (.eprj3) 离线工程质检、阻抗规划、语义级 Diff 与安全修复工具链 (#嘉立创EDA AI生态热身赛)",
    )
    p.add_argument("--version", action="version", version=f"eprj3-audit {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("inspect", help="解析并概览 .eprj3 工程或 .epcb2/.esch2 文件")
    sp.add_argument("path", help="工程目录或源码文件路径")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=_cmd_inspect)

    sp = sub.add_parser("validate", help="离线格式、Schema 与跨原子引用完整性校验")
    sp.add_argument("path", help="工程目录或源码文件路径")
    sp.add_argument("--strict", action="store_true", help="启用严格 CANVAS 检查")
    sp.add_argument("--fail-on", choices=("error", "warning"), default="error")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=_cmd_validate)

    sp = sub.add_parser("audit", help="嘉立创工艺 DFM + ERC + BOM + 原理图PCB一致性体检")
    sp.add_argument("path", help="工程目录或 .epcb2 文件路径")
    sp.add_argument("--profile", default="auto", choices=("auto", *JLC_PROFILES.keys()))
    sp.add_argument("--profile-file", help="自定义工艺规则 JSON 文件")
    sp.add_argument("--stackup", default="auto", choices=("auto", *JLC_STACKUPS.keys()))
    sp.add_argument("--with-impedance", action="store_true")
    sp.add_argument("--no-format", action="store_true", help="跳过底层格式校验，仅跑 DFM/ERC/BOM")
    sp.add_argument("--html", help="输出交互式 HTML/SVG 审查报告路径")
    sp.add_argument("--fail-on", choices=("none", "error", "warning"), default="none")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=_cmd_audit)

    sp = sub.add_parser("impedance", help="嘉立创标准叠层阻抗规划与板内高速网络核验")
    sp.add_argument("path", nargs="?", help="可选 .eprj3 工程路径")
    sp.add_argument("--stackup", default="auto", choices=("auto", *JLC_STACKUPS.keys()))
    sp.add_argument("--spacing", type=float, default=5.0, help="差分线距 (mil，默认 5.0)")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=_cmd_impedance)

    sp = sub.add_parser("diff", help="两版 .eprj3 工程硬件语义级 Diff 与 ECO 变更单生成")
    sp.add_argument("rev_a", help="旧版工程路径（配合 --git-range 时为仓库内相对路径）")
    sp.add_argument("rev_b", nargs="?", help="新版工程路径")
    sp.add_argument("--git-range", help="Git 提交区间，如 HEAD~1..HEAD")
    sp.add_argument("--repo", default=".", help="Git 仓库根目录（配合 --git-range 使用）")
    sp.add_argument("--profile", default="auto", choices=("auto", *JLC_PROFILES.keys()))
    sp.add_argument("--markdown", help="导出 ECO Markdown 文件路径")
    sp.add_argument("--html", help="导出可视化 Diff HTML 报告路径")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=_cmd_diff)

    sp = sub.add_parser("autofix", help="以 CRDT 只追加方式安全修复线宽、过孔、丝印与 4 层物理叠层")
    sp.add_argument("path", help="源工程路径")
    sp.add_argument("--out", help="修复后输出路径（默认同级 *_fixed）")
    sp.add_argument("--in-place", action="store_true", help="原地写回（默认非破坏性输出新副本）")
    sp.add_argument("--dry-run", action="store_true", help="仅预览修复计划不写文件")
    sp.add_argument("--min-only", action="store_true", help="仅修至板厂极限下限而非推荐安全值")
    sp.add_argument("--profile", default="auto", choices=("auto", *JLC_PROFILES.keys()))
    sp.add_argument("--stackup", choices=tuple(JLC_STACKUPS.keys()), help="指定写回的嘉立创标准叠层")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=_cmd_autofix)

    sp = sub.add_parser("mcp", help="启动标准 stdio JSON-RPC 2.0 MCP Server")
    sp.set_defaults(func=lambda _a: serve_stdio())

    sp = sub.add_parser("doctor", help="检测本机嘉立创EDA专业版 CLI 与离线环境状态")
    sp.add_argument("--no-probe", action="store_true")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=_cmd_doctor)

    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except FileNotFoundError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"参数或数据错误: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
