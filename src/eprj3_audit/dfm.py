"""JLCPCB (嘉立创) manufacturing capability DFM, copper clearance, BOM, and SCH-PCB cross-check engine."""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .models import (
    COPPER_LAYER_IDS,
    AuditReport,
    BoardOutline,
    Eprj3Project,
    Finding,
    LayerId,
    PcbData,
    layer_name,
    mil_to_mm,
)
from .validator import validate_project


LCSC_PART_RE = re.compile(r"^C\d{4,}$", re.IGNORECASE)
NON_ELECTRONIC_PREFIXES = ("TP", "H", "MH", "FID", "MNT", "QR", "LOGO")


@dataclass(frozen=True)
class ProcessProfile:
    name: str
    label: str
    copper_layers: int
    trace_min_err_mil: float
    trace_min_warn_mil: float
    space_min_err_mil: float
    space_min_warn_mil: float
    via_drill_err_mil: float
    via_drill_warn_mil: float
    via_pad_err_mil: float
    via_pad_warn_mil: float
    annular_err_mil: float
    annular_warn_mil: float
    edge_cnc_mil: float
    edge_vcut_mil: float
    silk_stroke_mil: float
    silk_font_mil: float
    solder_bridge_mil: float


JLC_PROFILES: dict[str, ProcessProfile] = {
    "jlc-2layer-standard": ProcessProfile(
        name="jlc-2layer-standard",
        label="嘉立创 2 层板标准工艺 (1oz FR4)",
        copper_layers=2,
        trace_min_err_mil=4.0,
        trace_min_warn_mil=6.0,
        space_min_err_mil=4.0,
        space_min_warn_mil=6.0,
        via_drill_err_mil=11.81,   # 0.30 mm
        via_drill_warn_mil=11.81,  # 0.30 mm
        via_pad_err_mil=17.72,     # 0.45 mm
        via_pad_warn_mil=23.62,    # 0.60 mm
        annular_err_mil=2.0,       # 0.05 mm
        annular_warn_mil=4.0,      # 0.10 mm
        edge_cnc_mil=11.81,        # 0.30 mm
        edge_vcut_mil=15.75,       # 0.40 mm
        silk_stroke_mil=6.0,       # 0.15 mm
        silk_font_mil=32.0,        # 0.81 mm
        solder_bridge_mil=3.94,    # 0.10 mm
    ),
    "jlc-4layer-standard": ProcessProfile(
        name="jlc-4layer-standard",
        label="嘉立创 4 层板标准工艺 (1oz/0.5oz FR4)",
        copper_layers=4,
        trace_min_err_mil=3.5,
        trace_min_warn_mil=5.0,
        space_min_err_mil=3.5,
        space_min_warn_mil=5.0,
        via_drill_err_mil=7.87,    # 0.20 mm
        via_drill_warn_mil=11.81,  # 0.30 mm
        via_pad_err_mil=17.72,     # 0.45 mm
        via_pad_warn_mil=20.0,     # 0.508 mm
        annular_err_mil=2.0,       # 0.05 mm
        annular_warn_mil=4.0,      # 0.10 mm
        edge_cnc_mil=11.81,        # 0.30 mm
        edge_vcut_mil=15.75,       # 0.40 mm
        silk_stroke_mil=6.0,
        silk_font_mil=32.0,
        solder_bridge_mil=3.94,
    ),
    "jlc-6layer-hdi": ProcessProfile(
        name="jlc-6layer-hdi",
        label="嘉立创 6 层及以上高精密工艺",
        copper_layers=6,
        trace_min_err_mil=3.0,
        trace_min_warn_mil=4.0,
        space_min_err_mil=3.0,
        space_min_warn_mil=4.0,
        via_drill_err_mil=5.91,    # 0.15 mm
        via_drill_warn_mil=7.87,   # 0.20 mm
        via_pad_err_mil=13.78,     # 0.35 mm
        via_pad_warn_mil=17.72,    # 0.45 mm
        annular_err_mil=2.0,
        annular_warn_mil=3.5,
        edge_cnc_mil=11.81,
        edge_vcut_mil=15.75,
        silk_stroke_mil=6.0,
        silk_font_mil=32.0,
        solder_bridge_mil=3.5,
    ),
}


def resolve_profile(
    profile_name: str,
    pcb: PcbData | None,
    profile_file: Path | str | None = None,
) -> ProcessProfile:
    if profile_file is not None:
        raw = json.loads(Path(profile_file).read_text(encoding="utf-8"))
        base = JLC_PROFILES["jlc-4layer-standard"]
        merged = {f: raw.get(f, getattr(base, f)) for f in ProcessProfile.__dataclass_fields__}
        return ProcessProfile(**merged)
    if profile_name != "auto":
        if profile_name not in JLC_PROFILES:
            raise ValueError(f"未知工艺配置 '{profile_name}'，可选: {', '.join(JLC_PROFILES)}")
        return JLC_PROFILES[profile_name]
    n_layers = len(pcb.copper_layer_ids) if pcb else 2
    if n_layers >= 6:
        return JLC_PROFILES["jlc-6layer-hdi"]
    if n_layers >= 4:
        return JLC_PROFILES["jlc-4layer-standard"]
    return JLC_PROFILES["jlc-2layer-standard"]


# ---------------- Exact 2D Computational Geometry Helpers ---------------- #

def _pt_seg_dist_sq(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx = x2 - x1
    dy = y2 - y1
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return (px - x1) ** 2 + (py - y1) ** 2
    t = ((px - x1) * dx + (py - y1) * dy) / l2
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    cx = x1 + t * dx
    cy = y1 + t * dy
    return (px - cx) ** 2 + (py - cy) ** 2


def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _segments_intersect(
    ax1: float, ay1: float, ax2: float, ay2: float,
    bx1: float, by1: float, bx2: float, by2: float,
) -> bool:
    eps = 1e-9
    o1 = _orient(ax1, ay1, ax2, ay2, bx1, by1)
    o2 = _orient(ax1, ay1, ax2, ay2, bx2, by2)
    o3 = _orient(bx1, by1, bx2, by2, ax1, ay1)
    o4 = _orient(bx1, by1, bx2, by2, ax2, ay2)
    straddle_a = (o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)
    straddle_b = (o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)
    if straddle_a and straddle_b:
        return True
    # Collinear endpoint-on-segment checks
    if abs(o1) <= eps and min(ax1, ax2) - eps <= bx1 <= max(ax1, ax2) + eps and min(ay1, ay2) - eps <= by1 <= max(ay1, ay2) + eps:
        return True
    if abs(o2) <= eps and min(ax1, ax2) - eps <= bx2 <= max(ax1, ax2) + eps and min(ay1, ay2) - eps <= by2 <= max(ay1, ay2) + eps:
        return True
    if abs(o3) <= eps and min(bx1, bx2) - eps <= ax1 <= max(bx1, bx2) + eps and min(by1, by2) - eps <= ay1 <= max(by1, by2) + eps:
        return True
    if abs(o4) <= eps and min(bx1, bx2) - eps <= ax2 <= max(bx1, bx2) + eps and min(by1, by2) - eps <= ay2 <= max(by1, by2) + eps:
        return True
    return False


def _seg_seg_dist(
    ax1: float, ay1: float, ax2: float, ay2: float,
    bx1: float, by1: float, bx2: float, by2: float,
) -> float:
    if _segments_intersect(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2):
        return 0.0
    d2 = min(
        _pt_seg_dist_sq(ax1, ay1, bx1, by1, bx2, by2),
        _pt_seg_dist_sq(ax2, ay2, bx1, by1, bx2, by2),
        _pt_seg_dist_sq(bx1, by1, ax1, ay1, ax2, ay2),
        _pt_seg_dist_sq(bx2, by2, ax1, ay1, ax2, ay2),
    )
    return math.sqrt(d2)


def _min_dist_to_outline(px: float, py: float, outline: BoardOutline) -> float:
    pts = outline.points
    if len(pts) < 2:
        return min(
            abs(px - outline.xmin),
            abs(outline.xmax - px),
            abs(py - outline.ymin),
            abs(outline.ymax - py),
        )
    best = float("inf")
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        d = math.sqrt(_pt_seg_dist_sq(px, py, x1, y1, x2, y2))
        if d < best:
            best = d
    return best


def _point_inside_bbox(px: float, py: float, outline: BoardOutline, tol: float = 1e-6) -> bool:
    return (outline.xmin - tol <= px <= outline.xmax + tol) and (outline.ymin - tol <= py <= outline.ymax + tol)


def _check_copper_clearance(
    pcb: PcbData,
    profile: ProcessProfile,
    fname: str,
) -> tuple[list[Finding], int]:
    """Spatial-grid accelerated same-layer different-net copper-to-copper clearance check."""
    findings: list[Finding] = []
    cell_size = 50.0
    search_margin = profile.space_min_warn_mil + 2.0

    tracks_by_layer: dict[int, list[int]] = defaultdict(list)
    for idx, tr in enumerate(pcb.tracks):
        if tr.width > 0:
            tracks_by_layer[tr.layer_id].append(idx)

    total_violations = 0
    cluster_seen: set[tuple[int, str, str, int, int]] = set()
    max_reported = 40

    for lid, idxs in tracks_by_layer.items():
        grid: dict[tuple[int, int], list[int]] = defaultdict(list)
        aabbs: dict[int, tuple[float, float, float, float]] = {}

        for i in idxs:
            tr = pcb.tracks[i]
            pad = tr.width * 0.5 + search_margin
            x0 = min(tr.start_x, tr.end_x) - pad
            x1 = max(tr.start_x, tr.end_x) + pad
            y0 = min(tr.start_y, tr.end_y) - pad
            y1 = max(tr.start_y, tr.end_y) + pad
            aabbs[i] = (x0, y0, x1, y1)
            gx0, gx1 = int(math.floor(x0 / cell_size)), int(math.floor(x1 / cell_size))
            gy0, gy1 = int(math.floor(y0 / cell_size)), int(math.floor(y1 / cell_size))
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    grid[(gx, gy)].append(i)

        checked_pairs: set[tuple[int, int]] = set()
        for bucket in grid.values():
            bn = len(bucket)
            if bn < 2:
                continue
            for bi in range(bn):
                i = bucket[bi]
                ta = pcb.tracks[i]
                ax0, ay0, ax1, ay1 = aabbs[i]
                for bj in range(bi + 1, bn):
                    j = bucket[bj]
                    pair = (i, j) if i < j else (j, i)
                    if pair in checked_pairs:
                        continue
                    checked_pairs.add(pair)
                    tb = pcb.tracks[j]
                    # Same net (both non-empty) -> legal connection
                    if ta.net_name and tb.net_name and ta.net_name == tb.net_name:
                        continue
                    bx0, by0, bx1, by1 = aabbs[j]
                    if ax1 < bx0 or bx1 < ax0 or ay1 < by0 or by1 < ay0:
                        continue
                    center_dist = _seg_seg_dist(
                        ta.start_x, ta.start_y, ta.end_x, ta.end_y,
                        tb.start_x, tb.start_y, tb.end_x, tb.end_y,
                    )
                    edge_gap = center_dist - 0.5 * (ta.width + tb.width)
                    if edge_gap < profile.space_min_warn_mil - 0.05:
                        total_violations += 1
                        sev = "error" if edge_gap < profile.space_min_err_mil - 0.05 else "warning"
                        mx = 0.25 * (ta.start_x + ta.end_x + tb.start_x + tb.end_x)
                        my = 0.25 * (ta.start_y + ta.end_y + tb.start_y + tb.end_y)
                        n1, n2 = sorted([ta.net_name or "(未命名)", tb.net_name or "(未命名)"])
                        ckey = (lid, n1, n2, int(mx // 25), int(my // 25))
                        if ckey in cluster_seen or len(findings) >= max_reported:
                            continue
                        cluster_seen.add(ckey)
                        lim = profile.space_min_err_mil if sev == "error" else profile.space_min_warn_mil
                        findings.append(
                            Finding(
                                rule_id="DFM-006",
                                severity=sev,
                                category="DFM",
                                title="同层异网走线间距不足",
                                message=(
                                    f"{layer_name(lid)} 上网络 '{n1}' ({ta.atom_id}) 与 '{n2}' ({tb.atom_id}) "
                                    f"边沿间距仅 {edge_gap:.2f} mil ({mil_to_mm(edge_gap):.3f} mm)，低于 {lim:.2f} mil。"
                                ),
                                file=fname,
                                atom_id=ta.atom_id,
                                layer_id=lid,
                                location_mil=(mx, my),
                                actual=f"{edge_gap:.2f} mil ({mil_to_mm(edge_gap):.3f} mm)",
                                limit=f">= {lim:.2f} mil",
                                cost_impact="低于板厂极限易短路报废；4~5 mil 区间将触发高精密加价" if sev == "error" else "接近极限，建议加大间距提升良率",
                                fixable=False,
                                fix_hint="推挤或微调其中一条走线，将同层异网边沿间距拉开至 >= 6 mil。",
                            )
                        )

        # Also check via-to-track different-net clearance on this copper layer
        for v in pcb.vias:
            vr = v.via_diameter * 0.5
            gx0 = int(math.floor((v.x - vr - search_margin) / cell_size))
            gx1 = int(math.floor((v.x + vr + search_margin) / cell_size))
            gy0 = int(math.floor((v.y - vr - search_margin) / cell_size))
            gy1 = int(math.floor((v.y + vr + search_margin) / cell_size))
            cand_tracks: set[int] = set()
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    cand_tracks.update(grid.get((gx, gy), ()))
            for ti in cand_tracks:
                tr = pcb.tracks[ti]
                if v.net_name and tr.net_name and v.net_name == tr.net_name:
                    continue
                cd = math.sqrt(_pt_seg_dist_sq(v.x, v.y, tr.start_x, tr.start_y, tr.end_x, tr.end_y))
                gap = cd - vr - tr.width * 0.5
                if gap < profile.space_min_err_mil - 0.05:
                    total_violations += 1
                    n1, n2 = sorted([v.net_name or "(未命名)", tr.net_name or "(未命名)"])
                    ckey = (lid, n1, n2, int(v.x // 25), int(v.y // 25))
                    if ckey in cluster_seen or len(findings) >= max_reported:
                        continue
                    cluster_seen.add(ckey)
                    findings.append(
                        Finding(
                            rule_id="DFM-006",
                            severity="error",
                            category="DFM",
                            title="过孔与异网走线间距不足",
                            message=(
                                f"{layer_name(lid)} 上过孔 {v.atom_id} ('{v.net_name}') 与走线 {tr.atom_id} ('{tr.net_name}') "
                                f"边沿间距仅 {gap:.2f} mil ({mil_to_mm(gap):.3f} mm)，低于极限 {profile.space_min_err_mil:.2f} mil。"
                            ),
                            file=fname,
                            atom_id=v.atom_id,
                            layer_id=lid,
                            location_mil=(v.x, v.y),
                            actual=f"{gap:.2f} mil",
                            limit=f">= {profile.space_min_err_mil:.2f} mil",
                            cost_impact="极易在蚀刻/阻焊阶段导致孔线短路",
                            fixable=False,
                            fix_hint="平移过孔或绕开走线，确保过孔外环距异网铜线 >= 6 mil。",
                        )
                    )

    return findings, total_violations


def _check_solder_bridge(pcb: PcbData, profile: ProcessProfile, fname: str) -> list[Finding]:
    """Detect tight different-net SMD pad gaps (< 0.10 mm) that risk solder mask bridge peeling."""
    findings: list[Finding] = []
    pads_by_layer: dict[int, list[int]] = defaultdict(list)
    for idx, pd in enumerate(pcb.pads):
        if pd.layer_id in (LayerId.TOP, LayerId.BOTTOM):
            pads_by_layer[pd.layer_id].append(idx)

    cell = 60.0
    reported_comps: set[tuple[str, int]] = set()
    for lid, idxs in pads_by_layer.items():
        grid: dict[tuple[int, int], list[int]] = defaultdict(list)
        for i in idxs:
            p = pcb.pads[i]
            hx, hy = max(p.width, p.height) * 0.5 + 8.0, max(p.width, p.height) * 0.5 + 8.0
            for gx in range(int((p.x - hx) // cell), int((p.x + hx) // cell) + 1):
                for gy in range(int((p.y - hy) // cell), int((p.y + hy) // cell) + 1):
                    grid[(gx, gy)].append(i)
        seen: set[tuple[int, int]] = set()
        for bucket in grid.values():
            for bi in range(len(bucket)):
                i = bucket[bi]
                pa = pcb.pads[i]
                for bj in range(bi + 1, len(bucket)):
                    j = bucket[bj]
                    pair = (i, j) if i < j else (j, i)
                    if pair in seen:
                        continue
                    seen.add(pair)
                    pb = pcb.pads[j]
                    if pa.net_name and pb.net_name and pa.net_name == pb.net_name:
                        continue
                    # Axis-aligned conservative gap using effective rotated half-extents
                    ra_rad = math.radians(pa.angle)
                    rb_rad = math.radians(pb.angle)
                    aw = abs(pa.width * math.cos(ra_rad)) + abs(pa.height * math.sin(ra_rad))
                    ah = abs(pa.width * math.sin(ra_rad)) + abs(pa.height * math.cos(ra_rad))
                    bw = abs(pb.width * math.cos(rb_rad)) + abs(pb.height * math.sin(rb_rad))
                    bh = abs(pb.width * math.sin(rb_rad)) + abs(pb.height * math.cos(rb_rad))
                    dx = max(0.0, abs(pa.x - pb.x) - 0.5 * (aw + bw))
                    dy = max(0.0, abs(pa.y - pb.y) - 0.5 * (ah + bh))
                    gap = math.hypot(dx, dy)
                    if 0.01 < gap < profile.solder_bridge_mil - 0.05:
                        ckey = (pa.designator or pa.comp_id, lid)
                        if ckey in reported_comps or len(findings) >= 15:
                            continue
                        reported_comps.add(ckey)
                        findings.append(
                            Finding(
                                rule_id="DFM-008",
                                severity="warning",
                                category="DFM",
                                title="密间距焊盘阻焊桥不足风险",
                                message=(
                                    f"{layer_name(lid)} 上焊盘 {pa.designator}.{pa.pad_num} 与 {pb.designator}.{pb.pad_num} "
                                    f"边沿间隙约 {gap:.2f} mil ({mil_to_mm(gap):.3f} mm)，低于绿油阻焊桥阈值 {profile.solder_bridge_mil:.2f} mil。"
                                ),
                                file=fname,
                                atom_id=pa.atom_id,
                                layer_id=lid,
                                location_mil=(0.5 * (pa.x + pb.x), 0.5 * (pa.y + pb.y)),
                                actual=f"{gap:.2f} mil ({mil_to_mm(gap):.3f} mm)",
                                limit=f">= {profile.solder_bridge_mil:.2f} mil (0.10 mm)",
                                cost_impact="贴片回流焊可能连锡，建议采用绿油阻焊+钢网适当内缩",
                                fixable=False,
                                fix_hint="检查封装焊盘宽度是否过宽，或在钢网开口设计时缩减引脚间距方向开口。",
                            )
                        )
    return findings


def _build_bom(project: Eprj3Project) -> list[dict[str, Any]]:
    """Aggregate BOM rows from schematic components (or PCB components when single-file)."""
    sch_comps = [c for s in project.sheets for c in s.components if c.add_into_bom]
    source_comps = sch_comps if sch_comps else (project.primary_pcb.components if project.primary_pcb else [])
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for c in source_comps:
        key = (c.supplier_part or "", c.device_name or "", c.footprint_name or "")
        row = grouped.get(key)
        if row is None:
            row = {
                "supplier_part": c.supplier_part,
                "device_name": c.device_name,
                "footprint": c.footprint_name,
                "manufacturer": c.manufacturer,
                "manufacturer_part": c.manufacturer_part,
                "qty": 0,
                "designators": [],
            }
            grouped[key] = row
        row["qty"] += 1
        if c.designator:
            row["designators"].append(c.designator)
    rows = list(grouped.values())
    for r in rows:
        r["designators"].sort()
    rows.sort(key=lambda r: (-r["qty"], r["device_name"]))
    return rows


def audit_project(
    project: Eprj3Project,
    profile_name: str = "auto",
    profile_file: Path | str | None = None,
    include_format: bool = True,
    parse_ms: float = 0.0,
) -> AuditReport:
    """Run complete JLCPCB DFM + ERC + BOM + SCH-PCB cross-check audit on a loaded project."""
    t0 = time.perf_counter()
    pcb = project.primary_pcb
    profile = resolve_profile(profile_name, pcb, profile_file=profile_file)
    findings: list[Finding] = []

    if include_format:
        findings.extend(validate_project(project, strict=False))

    cost_triggers: list[str] = []
    clearance_total = 0

    if pcb is not None:
        fname = pcb.source_path.name

        # DFM-001: Copper track widths
        narrow_err_count = 0
        narrow_warn_count = 0
        for tr in pcb.tracks:
            if tr.width <= 0:
                continue
            if tr.width < profile.trace_min_err_mil - 0.01:
                narrow_err_count += 1
                if narrow_err_count <= 25:
                    findings.append(
                        Finding(
                            rule_id="DFM-001",
                            severity="error",
                            category="DFM",
                            title="走线宽度低于嘉立创工艺极限",
                            message=(
                                f"{layer_name(tr.layer_id)} 走线 {tr.atom_id} (网络 '{tr.net_name}') 线宽 "
                                f"{tr.width:.2f} mil ({mil_to_mm(tr.width):.3f} mm) 低于极限 {profile.trace_min_err_mil:.2f} mil。"
                            ),
                            file=fname,
                            atom_id=tr.atom_id,
                            layer_id=tr.layer_id,
                            location_mil=(0.5 * (tr.start_x + tr.end_x), 0.5 * (tr.start_y + tr.end_y)),
                            actual=f"{tr.width:.2f} mil ({mil_to_mm(tr.width):.3f} mm)",
                            limit=f">= {profile.trace_min_err_mil:.2f} mil",
                            cost_impact="低于标准极限，无法经济打样或触发高精密加价",
                            fixable=True,
                            fix_hint=f"使用 autofix 将该走线加粗至 >= {profile.trace_min_warn_mil:.1f} mil。",
                        )
                    )
            elif tr.width < profile.trace_min_warn_mil - 0.01:
                narrow_warn_count += 1
                if narrow_warn_count <= 15:
                    findings.append(
                        Finding(
                            rule_id="DFM-001",
                            severity="warning",
                            category="DFM",
                            title="走线宽度处于加价/偏细区间",
                            message=(
                                f"{layer_name(tr.layer_id)} 走线 {tr.atom_id} (网络 '{tr.net_name}') 线宽 "
                                f"{tr.width:.2f} mil，低于常规推荐值 {profile.trace_min_warn_mil:.2f} mil。"
                            ),
                            file=fname,
                            atom_id=tr.atom_id,
                            layer_id=tr.layer_id,
                            location_mil=(0.5 * (tr.start_x + tr.end_x), 0.5 * (tr.start_y + tr.end_y)),
                            actual=f"{tr.width:.2f} mil",
                            limit=f">= {profile.trace_min_warn_mil:.2f} mil",
                            cost_impact="双面板 4~5 mil 区间将失去免费/经济打样资格",
                            fixable=True,
                            fix_hint=f"建议加粗至 {profile.trace_min_warn_mil:.1f} mil 以上以保证良率与低价档。",
                        )
                    )
        if narrow_err_count > 0:
            cost_triggers.append(f"存在 {narrow_err_count} 条超极限细线 (<{profile.trace_min_err_mil} mil)")
        elif narrow_warn_count > 0 and profile.copper_layers == 2:
            cost_triggers.append(f"存在 {narrow_warn_count} 条 4~6 mil 偏细走线（可能影响 2 层经济档）")

        # DFM-002, DFM-003, DFM-004: Via drill, outer diameter, annular ring
        small_drill_cnt = 0
        for v in pcb.vias:
            if v.hole_diameter < profile.via_drill_err_mil - 0.05:
                small_drill_cnt += 1
                if small_drill_cnt <= 20:
                    findings.append(
                        Finding(
                            rule_id="DFM-002",
                            severity="error",
                            category="DFM",
                            title="过孔钻孔直径低于嘉立创工艺极限",
                            message=(
                                f"过孔 {v.atom_id} (网络 '{v.net_name}') 孔径 {v.hole_diameter:.2f} mil "
                                f"({mil_to_mm(v.hole_diameter):.3f} mm) 低于极限 {profile.via_drill_err_mil:.2f} mil "
                                f"({mil_to_mm(profile.via_drill_err_mil):.2f} mm)。"
                            ),
                            file=fname,
                            atom_id=v.atom_id,
                            layer_id=LayerId.MULTI,
                            location_mil=(v.x, v.y),
                            actual=f"{v.hole_diameter:.2f} mil ({mil_to_mm(v.hole_diameter):.3f} mm)",
                            limit=f">= {profile.via_drill_err_mil:.2f} mil ({mil_to_mm(profile.via_drill_err_mil):.2f} mm)",
                            cost_impact="小孔径触发精密钻孔加价或不可制造",
                            fixable=True,
                            fix_hint=f"通过 autofix 将过孔孔径提升至 >= {profile.via_drill_err_mil:.2f} mil。",
                        )
                    )
            if v.via_diameter < profile.via_pad_err_mil - 0.05:
                findings.append(
                    Finding(
                        rule_id="DFM-003",
                        severity="error",
                        category="DFM",
                        title="过孔焊盘外径偏小",
                        message=(
                            f"过孔 {v.atom_id} 外径 {v.via_diameter:.2f} mil ({mil_to_mm(v.via_diameter):.3f} mm) "
                            f"低于最小要求 {profile.via_pad_err_mil:.2f} mil ({mil_to_mm(profile.via_pad_err_mil):.2f} mm)。"
                        ),
                        file=fname,
                        atom_id=v.atom_id,
                        layer_id=LayerId.MULTI,
                        location_mil=(v.x, v.y),
                        actual=f"{v.via_diameter:.2f} mil",
                        limit=f">= {profile.via_pad_err_mil:.2f} mil",
                        cost_impact="外径不足易钻破焊环导致断路",
                        fixable=True,
                        fix_hint=f"通过 autofix 将过孔外径增大至 >= {profile.via_pad_err_mil:.2f} mil。",
                    )
                )
            ar = v.annular_ring_mil
            if ar < profile.annular_err_mil - 0.05:
                findings.append(
                    Finding(
                        rule_id="DFM-004",
                        severity="error",
                        category="DFM",
                        title="过孔单边焊环宽度低于极限",
                        message=(
                            f"过孔 {v.atom_id} 单边焊环 {ar:.2f} mil ({mil_to_mm(ar):.3f} mm) "
                            f"低于最小工艺极限 {profile.annular_err_mil:.2f} mil (0.05 mm)。"
                        ),
                        file=fname,
                        atom_id=v.atom_id,
                        layer_id=LayerId.MULTI,
                        location_mil=(v.x, v.y),
                        actual=f"{ar:.2f} mil ({mil_to_mm(ar):.3f} mm)",
                        limit=f">= {profile.annular_err_mil:.2f} mil (0.05 mm)",
                        cost_impact="钻孔偏位极易破环开路",
                        fixable=True,
                        fix_hint="将过孔外径增大至 孔径 + 8 mil (单边焊环 4 mil)。",
                    )
                )
            elif ar < profile.annular_warn_mil - 0.05:
                findings.append(
                    Finding(
                        rule_id="DFM-004",
                        severity="warning",
                        category="DFM",
                        title="过孔单边焊环偏窄",
                        message=(
                            f"过孔 {v.atom_id} 单边焊环 {ar:.2f} mil ({mil_to_mm(ar):.3f} mm)，"
                            f"低于推荐安全值 {profile.annular_warn_mil:.2f} mil (0.10 mm)。"
                        ),
                        file=fname,
                        atom_id=v.atom_id,
                        layer_id=LayerId.MULTI,
                        location_mil=(v.x, v.y),
                        actual=f"{ar:.2f} mil",
                        limit=f">= {profile.annular_warn_mil:.2f} mil",
                        fixable=True,
                        fix_hint="建议过孔单边焊环保持 >= 4 mil。",
                    )
                )
        if small_drill_cnt > 0:
            cost_triggers.append(f"存在 {small_drill_cnt} 个超极限小过孔 (<{mil_to_mm(profile.via_drill_err_mil):.2f} mm)")

        # DFM-009 & DFM-005: Board outline integrity & copper-to-outline clearance
        if pcb.outline is None:
            findings.append(
                Finding(
                    rule_id="DFM-009",
                    severity="error",
                    category="DFM",
                    title="缺少有效的板框轮廓 (Layer 11)",
                    message="未在 Board Outline (Layer 11) 检测到闭合板框，无法计算板子尺寸与板边安全距。",
                    file=fname,
                    layer_id=LayerId.OUTLINE,
                    fix_hint="在 Layer 11 绘制闭合矩形或多边形板框。",
                )
            )
        else:
            ol = pcb.outline
            if ol.width_mm > 100.0 or ol.height_mm > 100.0:
                cost_triggers.append(f"板尺寸 {ol.width_mm:.1f}×{ol.height_mm:.1f} mm 超出 100×100 mm 经济优惠范围")
            edge_limit = profile.edge_vcut_mil if pcb.panelized else profile.edge_cnc_mil
            edge_kind = "V-CUT 拼板边" if pcb.panelized else "CNC 锣边"
            edge_hits = 0
            for tr in pcb.tracks:
                for px, py in ((tr.start_x, tr.start_y), (tr.end_x, tr.end_y)):
                    if not _point_inside_bbox(px, py, ol, tol=1.0):
                        continue
                    d_edge = _min_dist_to_outline(px, py, ol) - tr.width * 0.5
                    if d_edge < edge_limit - 0.05:
                        edge_hits += 1
                        if edge_hits <= 15:
                            findings.append(
                                Finding(
                                    rule_id="DFM-005",
                                    severity="error",
                                    category="DFM",
                                    title=f"走线距{edge_kind}安全距离不足",
                                    message=(
                                        f"{layer_name(tr.layer_id)} 走线 {tr.atom_id} (网络 '{tr.net_name}') "
                                        f"距板边仅 {d_edge:.2f} mil ({mil_to_mm(d_edge):.3f} mm)，低于{edge_kind}要求 {edge_limit:.2f} mil "
                                        f"({mil_to_mm(edge_limit):.2f} mm)。"
                                    ),
                                    file=fname,
                                    atom_id=tr.atom_id,
                                    layer_id=tr.layer_id,
                                    location_mil=(px, py),
                                    actual=f"{d_edge:.2f} mil ({mil_to_mm(d_edge):.3f} mm)",
                                    limit=f">= {edge_limit:.2f} mil ({mil_to_mm(edge_limit):.2f} mm)",
                                    cost_impact="铣边/分板易割伤露铜导致短路",
                                    fixable=False,
                                    fix_hint=f"将铜线向板内收缩至距板边 >= {mil_to_mm(edge_limit):.2f} mm。",
                                )
                            )
                        break
            for v in pcb.vias:
                if not _point_inside_bbox(v.x, v.y, ol, tol=1.0):
                    continue
                d_edge = _min_dist_to_outline(v.x, v.y, ol) - v.via_diameter * 0.5
                if d_edge < edge_limit - 0.05:
                    edge_hits += 1
                    if edge_hits <= 20:
                        findings.append(
                            Finding(
                                rule_id="DFM-005",
                                severity="error",
                                category="DFM",
                                title=f"过孔距{edge_kind}安全距离不足",
                                message=(
                                    f"过孔 {v.atom_id} 距板边仅 {d_edge:.2f} mil ({mil_to_mm(d_edge):.3f} mm)，"
                                    f"低于 {edge_limit:.2f} mil ({mil_to_mm(edge_limit):.2f} mm)。"
                                ),
                                file=fname,
                                atom_id=v.atom_id,
                                layer_id=LayerId.MULTI,
                                location_mil=(v.x, v.y),
                                actual=f"{d_edge:.2f} mil",
                                limit=f">= {edge_limit:.2f} mil",
                                fixable=False,
                                fix_hint="将过孔向板内移动至少 0.4 mm。",
                            )
                        )

        # DFM-006: Same-layer copper clearance
        clr_findings, clearance_total = _check_copper_clearance(pcb, profile, fname)
        findings.extend(clr_findings)

        # DFM-007: Silkscreen legibility
        silk_hits = 0
        for st in pcb.silk_texts:
            bad_stroke = st.stroke_width > 0 and st.stroke_width < profile.silk_stroke_mil - 0.05
            bad_font = st.font_size > 0 and st.font_size < profile.silk_font_mil - 0.05
            if bad_stroke or bad_font:
                silk_hits += 1
                if silk_hits <= 20:
                    findings.append(
                        Finding(
                            rule_id="DFM-007",
                            severity="warning",
                            category="DFM",
                            title="丝印字符线宽或字高低于清晰印刷标准",
                            message=(
                                f"{layer_name(st.layer_id)} 丝印 '{st.text}' ({st.atom_id}) "
                                f"线宽={st.stroke_width:.1f} mil / 字高={st.font_size:.1f} mil，"
                                f"建议线宽 >= {profile.silk_stroke_mil:.0f} mil、字高 >= {profile.silk_font_mil:.0f} mil。"
                            ),
                            file=fname,
                            atom_id=st.atom_id,
                            layer_id=st.layer_id,
                            location_mil=(st.x, st.y),
                            actual=f"stroke={st.stroke_width:.1f} / font={st.font_size:.1f} mil",
                            limit=f"stroke>={profile.silk_stroke_mil:.0f} / font>={profile.silk_font_mil:.0f} mil",
                            fixable=True,
                            fix_hint="通过 autofix 将丝印线宽调整至 6 mil、字高调整至 32 mil。",
                        )
                    )

        # DFM-008: Solder mask bridge
        findings.extend(_check_solder_bridge(pcb, profile, fname))

        # DFM-010: Physical stackup consistency (LAYER vs LAYER_PHYS)
        active_cu = set(pcb.copper_layer_ids)
        phys_cu = {s.layer_id for s in pcb.stackup if s.layer_id in COPPER_LAYER_IDS}
        if len(active_cu) > 2:
            cost_triggers.append(f"{len(active_cu)} 层板（非 2 层基础档）")
        if len(active_cu) != len(phys_cu):
            missing_cu = sorted(active_cu - phys_cu)
            findings.append(
                Finding(
                    rule_id="DFM-010",
                    severity="error" if len(active_cu) >= 4 else "warning",
                    category="STACKUP",
                    title="物理叠层 LAYER_PHYS 与启用铜层数不一致",
                    message=(
                        f"工程 LAYER 定义了 {len(active_cu)} 层铜 ({[layer_name(x) for x in sorted(active_cu)]})，"
                        f"但 LAYER_PHYS 仅包含 {len(phys_cu)} 层铜 ({[layer_name(x) for x in sorted(phys_cu)]})，"
                        f"缺失 {[layer_name(x) for x in missing_cu]}。这将导致阻抗计算和板厂叠层导出失真。"
                    ),
                    file=fname,
                    actual=f"LAYER_PHYS={len(phys_cu)} 铜层",
                    limit=f"匹配 {len(active_cu)} 铜层标准嘉立创叠层",
                    cost_impact="板厂需人工确认叠层，高速阻抗线可能偏离目标值",
                    fixable=True,
                    fix_hint="使用 autofix --stackup JLC04161H-7628 或 JLC04161H-3313 写回标准 4 层物理叠层。",
                )
            )

        # ERC-001: Unnamed copper traces & single-pad floating nets
        unnamed_traces = [tr for tr in pcb.tracks if not tr.net_name]
        if unnamed_traces:
            for tr in unnamed_traces[:10]:
                findings.append(
                    Finding(
                        rule_id="ERC-001",
                        severity="warning",
                        category="ERC",
                        title="存在未分配网络名的铜走线",
                        message=f"{layer_name(tr.layer_id)} 走线 {tr.atom_id} 的 netName 为空，可能是游离孤立铜线。",
                        file=fname,
                        atom_id=tr.atom_id,
                        layer_id=tr.layer_id,
                        location_mil=(tr.start_x, tr.start_y),
                        fix_hint="确认是否应绑定到具体网络，或删除悬空铜线避免天线效应。",
                    )
                )

        # Single-pin floating nets on PCB
        pads_per_net: dict[str, list[str]] = defaultdict(list)
        for pd in pcb.pads:
            if pd.net_name:
                pads_per_net[pd.net_name].append(f"{pd.designator}.{pd.pad_num}")
        for net, pad_refs in sorted(pads_per_net.items()):
            if len(pad_refs) == 1:
                des = pad_refs[0].split(".")[0].upper()
                if any(des.startswith(pfx) for pfx in NON_ELECTRONIC_PREFIXES):
                    continue
                findings.append(
                    Finding(
                        rule_id="ERC-001",
                        severity="warning",
                        category="ERC",
                        title="检测到单端悬空网络 (仅 1 个焊盘)",
                        message=f"网络 '{net}' 仅连接了 1 个焊盘 ({pad_refs[0]})，请核对原理图是否漏连线或网络标号拼写错误。",
                        file=fname,
                        actual="1 pad",
                        limit=">= 2 pads",
                        fix_hint="检查原理图网络标号拼写，确认若为预留脚可挂接 NC 标识。",
                    )
                )

        # BOM-002: Duplicate designators on PCB
        pcb_des_counts = Counter(c.designator for c in pcb.components if c.designator)
        for des, cnt in sorted(pcb_des_counts.items()):
            if cnt > 1:
                findings.append(
                    Finding(
                        rule_id="BOM-002",
                        severity="error",
                        category="BOM",
                        title="PCB 存在重复位号",
                        message=f"位号 '{des}' 在 PCB 中重复出现 {cnt} 次，将导致贴片坐标与 BOM 错位。",
                        file=fname,
                        actual=f"{cnt} 次",
                        limit="1 次",
                    )
                )

    # ERC-002: Schematic <-> PCB cross-check
    sch_comps = [c for s in project.sheets for c in s.components]
    if sch_comps and pcb is not None:
        sch_by_des = {c.designator: c for c in sch_comps if c.designator and c.convert_to_pcb}
        pcb_by_des = {c.designator: c for c in pcb.components if c.designator}

        for des, sc in sorted(sch_by_des.items()):
            if des not in pcb_by_des:
                findings.append(
                    Finding(
                        rule_id="ERC-002",
                        severity="error",
                        category="ERC",
                        title="原理图器件未同步到 PCB",
                        message=f"原理图器件 {des} ({sc.device_name or sc.footprint_name}) 标记为转入 PCB，但在 PCB 中未找到。",
                        file=sc.sheet_name,
                        atom_id=sc.atom_id,
                        fix_hint="在嘉立创 EDA 中执行「设计 -> 更新/转换原理图到 PCB」并完成布局布线。",
                    )
                )
            else:
                pc = pcb_by_des[des]
                if sc.footprint_uuid and pc.footprint_uuid and sc.footprint_uuid != pc.footprint_uuid:
                    findings.append(
                        Finding(
                            rule_id="ERC-002",
                            severity="error",
                            category="ERC",
                            title="原理图与 PCB 封装不一致",
                            message=(
                                f"器件 {des} 原理图封装为 '{sc.footprint_name or sc.footprint_uuid}'，"
                                f"而 PCB 封装为 '{pc.footprint_name or pc.footprint_uuid}'。"
                            ),
                            file=pcb.source_path.name,
                            atom_id=pc.atom_id,
                            location_mil=(pc.x, pc.y),
                        )
                    )

        for des, pc in sorted(pcb_by_des.items()):
            if des not in sch_by_des:
                is_mark = any(k in (pc.footprint_name + pc.device_name).upper() for k in ("QRCODE", "FIDUCIAL", "LOGO", "MOUNT"))
                findings.append(
                    Finding(
                        rule_id="ERC-002",
                        severity="info" if is_mark else "warning",
                        category="ERC",
                        title="PCB 存在原理图外的独立器件",
                        message=(
                            f"PCB 器件 {des} ({pc.device_name or pc.footprint_name}) 未出现在原理图 BOM/PCB 清单中"
                            + ("（识别为工艺标记/二维码类非电气封装）。" if is_mark else "，请核对是否漏画或残留。")
                        ),
                        file=pcb.source_path.name,
                        atom_id=pc.atom_id,
                        location_mil=(pc.x, pc.y),
                    )
                )

    # BOM-001: Missing LCSC Supplier Part
    bom_check_comps = [c for c in sch_comps if c.add_into_bom] if sch_comps else (pcb.components if pcb else [])
    for c in bom_check_comps:
        des_u = c.designator.upper()
        if any(des_u.startswith(p) for p in NON_ELECTRONIC_PREFIXES):
            continue
        if any(k in (c.footprint_name + c.device_name).upper() for k in ("QRCODE", "FIDUCIAL", "LOGO")):
            continue
        if not c.supplier_part or not LCSC_PART_RE.match(c.supplier_part):
            findings.append(
                Finding(
                    rule_id="BOM-001",
                    severity="warning",
                    category="BOM",
                    title="器件缺少有效立创商城编号 (LCSC Part)",
                    message=(
                        f"器件 {c.designator or c.atom_id} ({c.device_name or '未命名'}) "
                        f"立创编号='{c.supplier_part or '空'}'，嘉立创 SMT 贴片下单时需手动匹配料号。"
                    ),
                    file=c.sheet_name or (pcb.source_path.name if pcb else ""),
                    atom_id=c.atom_id,
                    location_mil=(c.x, c.y) if c.source_kind == "PCB" else None,
                    actual=c.supplier_part or "(缺失)",
                    limit="C + 数字 (如 C25804)",
                    fix_hint="在器件属性中补充有效的立创商城 Supplier Part 编号（如 C25804）。",
                )
            )

    # Compute cost tier & health score
    err_cnt = sum(1 for f in findings if f.severity == "error")
    warn_cnt = sum(1 for f in findings if f.severity == "warning")
    if err_cnt > 0 or (pcb and len(pcb.copper_layer_ids) >= 6):
        cost_tier = "高精密/需整改档"
    elif cost_triggers:
        cost_tier = "标准量产档"
    else:
        cost_tier = "经济型/免费打样友好档"

    # Weighted score (0..100) capped per rule so score is meaningful even on huge boards
    penalty_by_rule: dict[str, int] = defaultdict(int)
    for f in findings:
        if f.severity == "error":
            penalty_by_rule[f.rule_id] = min(20, penalty_by_rule[f.rule_id] + 10)
        elif f.severity == "warning":
            penalty_by_rule[f.rule_id] = min(10, penalty_by_rule[f.rule_id] + 3)
    score = max(0, 100 - sum(penalty_by_rule.values()))

    bom = _build_bom(project)
    total_track_len_mm = sum(mil_to_mm(tr.length_mil) for tr in pcb.tracks) if pcb else 0.0
    summary = {
        "pcb_name": pcb.name if pcb else None,
        "copper_layers": len(pcb.copper_layer_ids) if pcb else 0,
        "copper_layer_names": [layer_name(x) for x in pcb.copper_layer_ids] if pcb else [],
        "board_width_mm": round(pcb.outline.width_mm, 2) if (pcb and pcb.outline) else None,
        "board_height_mm": round(pcb.outline.height_mm, 2) if (pcb and pcb.outline) else None,
        "board_area_cm2": round(pcb.outline.area_cm2, 2) if (pcb and pcb.outline) else None,
        "sch_sheets": len(project.sheets),
        "sch_bom_components": sum(len(s.components) for s in project.sheets),
        "pcb_components": len(pcb.components) if pcb else 0,
        "pads": len(pcb.pads) if pcb else 0,
        "tracks": len(pcb.tracks) if pcb else 0,
        "total_track_length_mm": round(total_track_len_mm, 2),
        "vias": len(pcb.vias) if pcb else 0,
        "pours": len(pcb.pours) if pcb else 0,
        "nets": len(pcb.nets) if pcb else 0,
        "bom_unique_parts": len(bom),
        "variants": list(project.variants.keys()),
        "raw_records_replayed": sum(sf.total_records for sf in project.source_files),
        "clearance_violations_total": clearance_total,
        "fixable_findings": sum(1 for f in findings if f.fixable),
    }

    sev_rank = {"error": 0, "warning": 1, "info": 2}
    cat_rank = {"DFM": 0, "STACKUP": 1, "IMPEDANCE": 2, "ERC": 3, "BOM": 4, "FORMAT": 5}
    findings.sort(key=lambda f: (sev_rank.get(f.severity, 9), cat_rank.get(f.category, 9), f.rule_id))

    audit_ms = (time.perf_counter() - t0) * 1000.0
    return AuditReport(
        project_name=project.name,
        project_path=str(project.root_path),
        profile_name=profile.name,
        score=score,
        cost_tier=cost_tier,
        cost_triggers=cost_triggers,
        summary=summary,
        findings=findings,
        bom=bom,
        parse_ms=parse_ms,
        audit_ms=audit_ms,
    )
