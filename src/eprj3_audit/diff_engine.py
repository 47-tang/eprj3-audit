"""Hardware semantic Git/revision diff and Engineering Change Order (ECO) report generator."""

from __future__ import annotations

import difflib
import math
import subprocess
import tarfile
import tempfile
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from typing import Any

from .dfm import audit_project
from .models import (
    DiffResult,
    Eprj3Project,
    Finding,
    PcbData,
    layer_name,
    mil_to_mm,
)
from .parser import load_project


def _estimate_raw_line_diff(rev_a: Eprj3Project, rev_b: Eprj3Project) -> int:
    """Count raw text diff lines across matching .epcb2/.esch2 files to measure noise reduction."""
    files_a = {sf.path.name: sf.path for sf in rev_a.source_files}
    files_b = {sf.path.name: sf.path for sf in rev_b.source_files}
    all_names = sorted(set(files_a) | set(files_b))
    total_changed = 0
    for name in all_names:
        la = files_a[name].read_text(encoding="utf-8", errors="replace").splitlines() if name in files_a else []
        lb = files_b[name].read_text(encoding="utf-8", errors="replace").splitlines() if name in files_b else []
        if len(la) + len(lb) > 60000:
            # Fast symmetric set-difference approximation on huge logs
            sa, sb = set(la), set(lb)
            total_changed += len(sa ^ sb)
        else:
            sm = difflib.SequenceMatcher(None, la, lb, autojunk=False)
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag != "equal":
                    total_changed += max(i2 - i1, j2 - j1)
    return total_changed


def _net_routing_stats(pcb: PcbData | None) -> dict[str, dict[str, Any]]:
    stats: dict[str, dict[str, Any]] = {}
    if pcb is None:
        return stats
    tracks_by_net: dict[str, list[Any]] = defaultdict(list)
    vias_by_net: dict[str, int] = defaultdict(int)
    for tr in pcb.tracks:
        if tr.net_name:
            tracks_by_net[tr.net_name].append(tr)
    for v in pcb.vias:
        if v.net_name:
            vias_by_net[v.net_name] += 1
    for net in set(tracks_by_net) | set(vias_by_net) | set(pcb.nets):
        trs = tracks_by_net.get(net, [])
        length_mm = sum(mil_to_mm(t.length_mil) for t in trs)
        min_w = min((t.width for t in trs if t.width > 0), default=0.0)
        stats[net] = {
            "length_mm": round(length_mm, 3),
            "min_width_mil": round(min_w, 2),
            "track_count": len(trs),
            "via_count": vias_by_net.get(net, 0),
        }
    return stats


def _finding_sig(f: Finding) -> tuple[str, str, str, str]:
    return (f.rule_id, f.severity, f.category, f.atom_id or f.title)


def diff_projects(
    rev_a: Eprj3Project,
    rev_b: Eprj3Project,
    profile_name: str = "auto",
) -> DiffResult:
    """Compute full hardware semantic diff & DFM delta between two .eprj3 revisions."""
    pcb_a = rev_a.primary_pcb
    pcb_b = rev_b.primary_pcb

    rep_a = audit_project(rev_a, profile_name=profile_name)
    rep_b = audit_project(rev_b, profile_name=profile_name)

    comps_a = {
        (c.designator or c.unique_id or c.atom_id): c
        for c in (pcb_a.components if pcb_a else [c for s in rev_a.sheets for c in s.components])
    }
    comps_b = {
        (c.designator or c.unique_id or c.atom_id): c
        for c in (pcb_b.components if pcb_b else [c for s in rev_b.sheets for c in s.components])
    }

    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    moved: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []

    for key in sorted(set(comps_b) - set(comps_a)):
        c = comps_b[key]
        added.append(
            {
                "designator": c.designator or key,
                "device_name": c.device_name,
                "footprint": c.footprint_name,
                "supplier_part": c.supplier_part,
                "layer": layer_name(c.layer_id) if c.layer_id else "SCH",
                "x_mil": round(c.x, 2),
                "y_mil": round(c.y, 2),
            }
        )

    for key in sorted(set(comps_a) - set(comps_b)):
        c = comps_a[key]
        removed.append(
            {
                "designator": c.designator or key,
                "device_name": c.device_name,
                "footprint": c.footprint_name,
                "supplier_part": c.supplier_part,
                "layer": layer_name(c.layer_id) if c.layer_id else "SCH",
                "x_mil": round(c.x, 2),
                "y_mil": round(c.y, 2),
            }
        )

    for key in sorted(set(comps_a) & set(comps_b)):
        ca, cb = comps_a[key], comps_b[key]
        dx = cb.x - ca.x
        dy = cb.y - ca.y
        dist_mil = math.hypot(dx, dy)
        dangle = (cb.angle - ca.angle) % 360.0
        if dangle > 180.0:
            dangle -= 360.0
        if dist_mil > 1.0 or abs(dangle) > 0.1 or ca.layer_id != cb.layer_id:
            moved.append(
                {
                    "designator": cb.designator or key,
                    "from_mil": [round(ca.x, 2), round(ca.y, 2)],
                    "to_mil": [round(cb.x, 2), round(cb.y, 2)],
                    "dx_mm": round(mil_to_mm(dx), 3),
                    "dy_mm": round(mil_to_mm(dy), 3),
                    "distance_mm": round(mil_to_mm(dist_mil), 3),
                    "angle_from": round(ca.angle, 1),
                    "angle_to": round(cb.angle, 1),
                    "layer_from": layer_name(ca.layer_id),
                    "layer_to": layer_name(cb.layer_id),
                }
            )
        diffs: dict[str, Any] = {}
        if ca.device_name != cb.device_name:
            diffs["device_name"] = [ca.device_name, cb.device_name]
        if ca.footprint_name != cb.footprint_name:
            diffs["footprint"] = [ca.footprint_name, cb.footprint_name]
        if ca.supplier_part != cb.supplier_part:
            diffs["supplier_part"] = [ca.supplier_part, cb.supplier_part]
        if diffs:
            changed.append(
                {
                    "designator": cb.designator or key,
                    "changes": diffs,
                    "x_mil": round(cb.x, 2),
                    "y_mil": round(cb.y, 2),
                }
            )

    # BOM diff
    bom_a = {(r["supplier_part"], r["device_name"], r["footprint"]): r for r in rep_a.bom}
    bom_b = {(r["supplier_part"], r["device_name"], r["footprint"]): r for r in rep_b.bom}
    bom_changes: list[dict[str, Any]] = []
    for k in sorted(set(bom_a) | set(bom_b)):
        qa = bom_a[k]["qty"] if k in bom_a else 0
        qb = bom_b[k]["qty"] if k in bom_b else 0
        if qa != qb:
            status = "ADDED" if qa == 0 else ("REMOVED" if qb == 0 else "QTY_CHANGED")
            bom_changes.append(
                {
                    "status": status,
                    "supplier_part": k[0],
                    "device_name": k[1],
                    "footprint": k[2],
                    "qty_a": qa,
                    "qty_b": qb,
                    "delta": qb - qa,
                }
            )

    # Nets & Pad-to-net reassignments
    stats_a = _net_routing_stats(pcb_a)
    stats_b = _net_routing_stats(pcb_b)
    nets_added = sorted(set(stats_b) - set(stats_a))
    nets_removed = sorted(set(stats_a) - set(stats_b))

    pad_map_a = {(p.designator, p.pad_num): p.net_name for p in (pcb_a.pads if pcb_a else []) if p.designator}
    pad_map_b = {(p.designator, p.pad_num): p.net_name for p in (pcb_b.pads if pcb_b else []) if p.designator}
    pad_net_changes: list[dict[str, Any]] = []
    for pk in sorted(set(pad_map_a) & set(pad_map_b)):
        if pad_map_a[pk] != pad_map_b[pk]:
            pad_net_changes.append(
                {
                    "designator": pk[0],
                    "pad": pk[1],
                    "net_from": pad_map_a[pk] or "(NC)",
                    "net_to": pad_map_b[pk] or "(NC)",
                }
            )

    net_routing_deltas: list[dict[str, Any]] = []
    for net in sorted(set(stats_a) | set(stats_b)):
        sa = stats_a.get(net, {"length_mm": 0.0, "min_width_mil": 0.0, "track_count": 0, "via_count": 0})
        sb = stats_b.get(net, {"length_mm": 0.0, "min_width_mil": 0.0, "track_count": 0, "via_count": 0})
        len_d = round(sb["length_mm"] - sa["length_mm"], 3)
        w_d = round(sb["min_width_mil"] - sa["min_width_mil"], 2)
        v_d = sb["via_count"] - sa["via_count"]
        if abs(len_d) > 0.1 or abs(w_d) > 0.1 or v_d != 0:
            net_routing_deltas.append(
                {
                    "net": net,
                    "length_a_mm": sa["length_mm"],
                    "length_b_mm": sb["length_mm"],
                    "length_delta_mm": len_d,
                    "min_width_a_mil": sa["min_width_mil"],
                    "min_width_b_mil": sb["min_width_mil"],
                    "via_delta": v_d,
                }
            )

    # Outline & stackup changes
    outline_change: dict[str, Any] | None = None
    if pcb_a and pcb_b and pcb_a.outline and pcb_b.outline:
        oa, ob = pcb_a.outline, pcb_b.outline
        if abs(oa.width_mm - ob.width_mm) > 0.05 or abs(oa.height_mm - ob.height_mm) > 0.05:
            outline_change = {
                "from_mm": [round(oa.width_mm, 2), round(oa.height_mm, 2)],
                "to_mm": [round(ob.width_mm, 2), round(ob.height_mm, 2)],
                "area_delta_cm2": round(ob.area_cm2 - oa.area_cm2, 2),
            }

    stackup_change: dict[str, Any] | None = None
    if pcb_a and pcb_b:
        if pcb_a.copper_layer_ids != pcb_b.copper_layer_ids or len(pcb_a.stackup) != len(pcb_b.stackup):
            stackup_change = {
                "copper_layers_from": len(pcb_a.copper_layer_ids),
                "copper_layers_to": len(pcb_b.copper_layer_ids),
                "layer_phys_from": len(pcb_a.stackup),
                "layer_phys_to": len(pcb_b.stackup),
            }

    # DFM regression vs resolved
    sigs_a = {_finding_sig(f): f for f in rep_a.findings}
    sigs_b = {_finding_sig(f): f for f in rep_b.findings}
    dfm_regressions = [sigs_b[k].to_dict() for k in sorted(set(sigs_b) - set(sigs_a))]
    dfm_resolved = [sigs_a[k].to_dict() for k in sorted(set(sigs_a) - set(sigs_b))]
    dfm_unchanged = len(set(sigs_a) & set(sigs_b))

    semantic_cnt = (
        len(added)
        + len(removed)
        + len(moved)
        + len(changed)
        + len(nets_added)
        + len(nets_removed)
        + len(pad_net_changes)
        + len(net_routing_deltas)
        + (1 if outline_change else 0)
        + (1 if stackup_change else 0)
    )

    return DiffResult(
        rev_a_name=rev_a.name,
        rev_b_name=rev_b.name,
        raw_line_diff_estimate=_estimate_raw_line_diff(rev_a, rev_b),
        semantic_change_count=semantic_cnt,
        components_added=added,
        components_removed=removed,
        components_moved=moved,
        components_changed=changed,
        bom_changes=bom_changes,
        nets_added=nets_added,
        nets_removed=nets_removed,
        pad_net_changes=pad_net_changes,
        net_routing_deltas=net_routing_deltas,
        outline_change=outline_change,
        stackup_change=stackup_change,
        pour_delta=(len(pcb_b.pours) - len(pcb_a.pours)) if (pcb_a and pcb_b) else 0,
        via_delta=(len(pcb_b.vias) - len(pcb_a.vias)) if (pcb_a and pcb_b) else 0,
        track_delta=(len(pcb_b.tracks) - len(pcb_a.tracks)) if (pcb_a and pcb_b) else 0,
        dfm_regressions=dfm_regressions,
        dfm_resolved=dfm_resolved,
        dfm_unchanged_count=dfm_unchanged,
        score_a=rep_a.score,
        score_b=rep_b.score,
    )


def diff_git_revisions(
    repo_path: Path | str,
    project_rel_path: str,
    ref_a: str,
    ref_b: str,
    profile_name: str = "auto",
) -> DiffResult:
    """Compare a .eprj3 project directory across two Git commits/branches using `git archive`."""
    repo = Path(repo_path).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        dir_a = Path(tmp) / "rev_a"
        dir_b = Path(tmp) / "rev_b"
        for ref, out_dir in ((ref_a, dir_a), (ref_b, dir_b)):
            out_dir.mkdir(parents=True, exist_ok=True)
            cmd = ["git", "-C", str(repo), "archive", ref, "--", project_rel_path]
            proc = subprocess.run(cmd, check=True, capture_output=True)
            with tarfile.open(fileobj=BytesIO(proc.stdout), mode="r:*") as tf:
                tf.extractall(out_dir)
        proj_a = load_project(dir_a / project_rel_path)
        proj_b = load_project(dir_b / project_rel_path)
        proj_a.name = f"{proj_a.name}@{ref_a}"
        proj_b.name = f"{proj_b.name}@{ref_b}"
        return diff_projects(proj_a, proj_b, profile_name=profile_name)


def render_eco_markdown(diff: DiffResult) -> str:
    """Render a clean, PR-comment-ready Chinese Engineering Change Order (ECO) Markdown report."""
    lines: list[str] = [
        f"# 硬件工程变更单 (ECO) · `{diff.rev_a_name}` → `{diff.rev_b_name}`",
        "",
        "## 1. 变更总览",
        "",
        "| 指标 | 数值 |",
        "| :--- | :--- |",
        f"| 原始文本差异估算 | **{diff.raw_line_diff_estimate}** 行 (传统 git diff 噪声) |",
        f"| 语义级工程变更项 | **{diff.semantic_change_count}** 项 |",
        f"| DFM 健康分变化 | **{diff.score_a} → {diff.score_b}** ({diff.score_b - diff.score_a:+d}) |",
        f"| 器件变更 | 新增 {len(diff.components_added)} / 删除 {len(diff.components_removed)} / 换型 {len(diff.components_changed)} / 位移 {len(diff.components_moved)} |",
        f"| 布线与过孔变化 | 走线 {diff.track_delta:+d} 段 / 过孔 {diff.via_delta:+d} 个 / 覆铜 {diff.pour_delta:+d} 块 |",
        f"| DFM 风险变化 | 新增回归 **{len(diff.dfm_regressions)}** / 已修复 **{len(diff.dfm_resolved)}** / 存量 {diff.dfm_unchanged_count} |",
        "",
    ]

    if diff.outline_change:
        oc = diff.outline_change
        lines += [
            "## 2. 板框与叠层变更",
            f"- **板框尺寸**: `{oc['from_mm'][0]}×{oc['from_mm'][1]} mm` → `{oc['to_mm'][0]}×{oc['to_mm'][1]} mm` (面积变化 `{oc['area_delta_cm2']:+.2f} cm²`)",
            "",
        ]
    if diff.stackup_change:
        sc = diff.stackup_change
        lines += [
            f"- **叠层变化**: 铜层数 `{sc['copper_layers_from']} → {sc['copper_layers_to']}`，物理叠层记录 `{sc['layer_phys_from']} → {sc['layer_phys_to']}`",
            "",
        ]

    if diff.components_added or diff.components_removed or diff.components_changed:
        lines += [
            "## 3. 器件与换型变更",
            "",
            "| 变更类型 | 位号 | 型号 / 变更详情 | 封装 | 立创编号 |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ]
        for c in diff.components_added:
            lines.append(f"| 🟢 新增 | `{c['designator']}` | {c['device_name']} | {c['footprint']} | `{c['supplier_part'] or '-'}` |")
        for c in diff.components_removed:
            lines.append(f"| 🔴 删除 | `{c['designator']}` | {c['device_name']} | {c['footprint']} | `{c['supplier_part'] or '-'}` |")
        for c in diff.components_changed:
            desc = "; ".join(f"{k}: `{v[0] or '-'}`→`{v[1] or '-'}`" for k, v in c["changes"].items())
            lines.append(f"| 🟡 换型 | `{c['designator']}` | {desc} | — | — |")
        lines.append("")

    if diff.components_moved:
        lines += [
            "## 4. 器件布局位移",
            "",
            "| 位号 | 原坐标 (mil) | 新坐标 (mil) | 位移 (mm) | 旋转角 | 所在层 |",
            "| :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
        for m in diff.components_moved:
            lines.append(
                f"| `{m['designator']}` | ({m['from_mil'][0]}, {m['from_mil'][1]}) | ({m['to_mil'][0]}, {m['to_mil'][1]}) | "
                f"{m['distance_mm']} mm | {m['angle_from']}° → {m['angle_to']}° | {m['layer_from']} → {m['layer_to']} |"
            )
        lines.append("")

    if diff.bom_changes:
        lines += [
            "## 5. BOM 物料清单变更",
            "",
            "| 状态 | 立创编号 | 器件型号 | 封装 | 原用量 | 新用量 | 差值 |",
            "| :--- | :--- | :--- | :--- | :---: | :---: | :---: |",
        ]
        for b in diff.bom_changes:
            lines.append(
                f"| {b['status']} | `{b['supplier_part'] or '-'}` | {b['device_name']} | {b['footprint']} | {b['qty_a']} | {b['qty_b']} | {b['delta']:+d} |"
            )
        lines.append("")

    if diff.pad_net_changes or diff.net_routing_deltas:
        lines += ["## 6. 网络连接与布线变更", ""]
        if diff.nets_added:
            lines.append(f"- **新增网络**: {', '.join(f'`{n}`' for n in diff.nets_added)}")
        if diff.nets_removed:
            lines.append(f"- **删除网络**: {', '.join(f'`{n}`' for n in diff.nets_removed)}")
        if diff.pad_net_changes:
            lines += ["", "| 引脚 | 原网络 | 新网络 |", "| :--- | :--- | :--- |"]
            for p in diff.pad_net_changes:
                lines.append(f"| `{p['designator']}.{p['pad']}` | `{p['net_from']}` | `{p['net_to']}` |")
        if diff.net_routing_deltas:
            lines += [
                "",
                "| 网络 | 线长变化 (mm) | 最小线宽变化 (mil) | 过孔变化 |",
                "| :--- | :--- | :--- | :---: |",
            ]
            for nr in diff.net_routing_deltas[:25]:
                lines.append(
                    f"| `{nr['net']}` | {nr['length_a_mm']} → {nr['length_b_mm']} ({nr['length_delta_mm']:+.2f}) | "
                    f"{nr['min_width_a_mil']} → {nr['min_width_b_mil']} | {nr['via_delta']:+d} |"
                )
        lines.append("")

    lines += ["## 7. DFM 风险回归对比", ""]
    if diff.dfm_regressions:
        lines.append(f"### ⚠️ 新增 DFM 风险 ({len(diff.dfm_regressions)} 项)")
        for r in diff.dfm_regressions:
            lines.append(f"- **[{r['severity'].upper()}] `{r['rule_id']}`** {r['title']}：{r['message']}")
        lines.append("")
    if diff.dfm_resolved:
        lines.append(f"### ✅ 已修复 DFM 风险 ({len(diff.dfm_resolved)} 项)")
        for r in diff.dfm_resolved:
            lines.append(f"- **[{r['severity'].upper()}] `{r['rule_id']}`** {r['title']}：{r['message']}")
        lines.append("")
    if not diff.dfm_regressions and not diff.dfm_resolved:
        lines.append("- 本次改版未引入新增 DFM 风险，存量状态无变化。")
        lines.append("")

    return "\n".join(lines)
