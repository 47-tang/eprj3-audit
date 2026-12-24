"""Zero-dependency self-contained interactive HTML/SVG PCB, Stackup, and Visual Diff renderer."""

from __future__ import annotations

import html
import json
from typing import Any

from .models import (
    AuditReport,
    DiffResult,
    Eprj3Project,
    ImpedanceReport,
    LayerId,
    PcbData,
    layer_name,
    mil_to_mm,
)


LAYER_COLORS = {
    1: "#f43f5e",   # Top Copper
    2: "#3b82f6",   # Bottom Copper
    15: "#10b981",  # Inner1
    16: "#a855f7",  # Inner2
    17: "#f97316",  # Inner3
    18: "#06b6d4",  # Inner4
    3: "#e2e8f0",   # Top Silk
    4: "#94a3b8",   # Bottom Silk
    11: "#fbbf24",  # Outline
    12: "#eab308",  # Multi-layer
}


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""))


def _compute_pcb_viewbox(pcb: PcbData | None) -> tuple[float, float, float, float]:
    """Compute SVG viewBox (min_x, min_y, width, height) in SVG coords (where svg_y = -pcb_y)."""
    xs: list[float] = []
    ys: list[float] = []
    if pcb is not None:
        if pcb.outline is not None:
            xs.extend([pcb.outline.xmin, pcb.outline.xmax])
            ys.extend([-pcb.outline.ymax, -pcb.outline.ymin])
        for tr in pcb.tracks:
            xs.extend([tr.start_x, tr.end_x])
            ys.extend([-tr.start_y, -tr.end_y])
        for pd in pcb.pads:
            xs.append(pd.x)
            ys.append(-pd.y)
        for v in pcb.vias:
            xs.append(v.x)
            ys.append(-v.y)
    if not xs or not ys:
        return (0.0, 0.0, 2000.0, 1200.0)
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    w = max(200.0, max_x - min_x)
    h = max(200.0, max_y - min_y)
    pad = max(w, h) * 0.06
    return (min_x - pad, min_y - pad, w + 2 * pad, h + 2 * pad)


def _render_pcb_svg_layers(pcb: PcbData | None, dim_background: bool = False) -> str:
    """Render PCB outline, pours, tracks, pads, vias, and silkscreen as SVG groups (svg_y = -pcb_y)."""
    if pcb is None:
        return '<text x="100" y="100" fill="#94a3b8" font-size="36">无 PCB 图元</text>'

    parts: list[str] = []
    base_op = "0.28" if dim_background else "0.92"

    # 1. Board Outline substrate fill & stroke
    if pcb.outline is not None:
        ol = pcb.outline
        if len(ol.points) >= 3:
            pts_s = " ".join(f"{x:.2f},{-y:.2f}" for x, y in ol.points)
            parts.append(
                f'<g data-layer="outline">'
                f'<polygon points="{pts_s}" fill="#0c261c" fill-opacity="0.92" stroke="#fbbf24" stroke-width="10" stroke-linejoin="round"/>'
                f"</g>"
            )
        else:
            rx = ol.corner_radius
            parts.append(
                f'<g data-layer="outline">'
                f'<rect x="{ol.xmin:.2f}" y="{-ol.ymax:.2f}" width="{ol.width_mil:.2f}" height="{ol.height_mil:.2f}" '
                f'rx="{rx:.2f}" fill="#0c261c" fill-opacity="0.92" stroke="#fbbf24" stroke-width="10"/>'
                f"</g>"
            )

    # 2. Copper Pours (subtle tint)
    if pcb.pours and not dim_background:
        pour_elems = []
        for pr in pcb.pours:
            if pr.bbox is not None:
                x0, y0, x1, y1 = pr.bbox
                col = LAYER_COLORS.get(pr.layer_id, "#10b981")
                pour_elems.append(
                    f'<rect x="{x0:.2f}" y="{-y1:.2f}" width="{x1-x0:.2f}" height="{y1-y0:.2f}" '
                    f'fill="{col}" fill-opacity="0.06" stroke="{col}" stroke-opacity="0.25" stroke-width="4" stroke-dasharray="16,12"/>'
                )
        if pour_elems:
            parts.append(f'<g data-layer="pours">{"".join(pour_elems)}</g>')

    # 3. Copper Tracks grouped by layer (Inner layers first, Bottom, then Top)
    layer_order = [lid for lid in sorted(pcb.copper_layer_ids) if lid not in (1, 2)] + [2, 1]
    tracks_by_layer: dict[int, list[str]] = {}
    for tr in pcb.tracks:
        col = LAYER_COLORS.get(tr.layer_id, "#38bdf8")
        w = max(2.5, tr.width)
        net_attr = _esc(tr.net_name)
        tracks_by_layer.setdefault(tr.layer_id, []).append(
            f'<line x1="{tr.start_x:.2f}" y1="{-tr.start_y:.2f}" x2="{tr.end_x:.2f}" y2="{-tr.end_y:.2f}" '
            f'stroke="{col}" stroke-width="{w:.2f}" stroke-linecap="round" stroke-opacity="{base_op}" '
            f'data-net="{net_attr}" data-atom="{_esc(tr.atom_id)}"/>'
        )
    for lid in layer_order:
        if lid in tracks_by_layer:
            parts.append(f'<g data-layer="cu-{lid}">{"".join(tracks_by_layer[lid])}</g>')

    # 4. Pads
    pad_elems: list[str] = []
    for pd in pcb.pads:
        col = "#f59e0b" if pd.layer_id == LayerId.TOP else ("#60a5fa" if pd.layer_id == LayerId.BOTTOM else "#eab308")
        sy = -pd.y
        rot = -pd.angle
        net_attr = _esc(pd.net_name)
        if pd.pad_shape in ("ELLIPSE", "OVAL"):
            pad_elems.append(
                f'<ellipse cx="{pd.x:.2f}" cy="{sy:.2f}" rx="{pd.width/2:.2f}" ry="{pd.height/2:.2f}" '
                f'transform="rotate({rot:.1f} {pd.x:.2f} {sy:.2f})" fill="{col}" fill-opacity="{base_op}" '
                f'data-net="{net_attr}" data-comp="{_esc(pd.designator)}"/>'
            )
        else:
            pad_elems.append(
                f'<rect x="{pd.x - pd.width/2:.2f}" y="{sy - pd.height/2:.2f}" width="{pd.width:.2f}" height="{pd.height:.2f}" '
                f'rx="2" transform="rotate({rot:.1f} {pd.x:.2f} {sy:.2f})" fill="{col}" fill-opacity="{base_op}" '
                f'data-net="{net_attr}" data-comp="{_esc(pd.designator)}"/>'
            )
        if pd.hole_width > 0:
            pad_elems.append(
                f'<circle cx="{pd.x:.2f}" cy="{sy:.2f}" r="{pd.hole_width/2:.2f}" fill="#0b1120"/>'
            )
    if pad_elems:
        parts.append(f'<g data-layer="pads">{"".join(pad_elems)}</g>')

    # 5. Vias
    via_elems: list[str] = []
    for v in pcb.vias:
        sy = -v.y
        via_elems.append(
            f'<circle cx="{v.x:.2f}" cy="{sy:.2f}" r="{max(4.0, v.via_diameter/2):.2f}" '
            f'fill="#fde047" fill-opacity="{base_op}" data-net="{_esc(v.net_name)}" data-atom="{_esc(v.atom_id)}"/>'
            f'<circle cx="{v.x:.2f}" cy="{sy:.2f}" r="{max(2.0, v.hole_diameter/2):.2f}" fill="#0b1120"/>'
        )
    if via_elems:
        parts.append(f'<g data-layer="vias">{"".join(via_elems)}</g>')

    # 6. Silkscreen & Component Designators
    if not dim_background:
        silk_elems: list[str] = []
        # Limit silk text density cleanly for ultra-large boards while keeping all labels crisp
        for st in pcb.silk_texts[:450]:
            sy = -st.y
            fs = max(24.0, min(65.0, st.font_size if st.font_size > 0 else 36.0))
            col = "#f1f5f9" if st.layer_id == LayerId.TOP_SILK else "#94a3b8"
            silk_elems.append(
                f'<text x="{st.x:.2f}" y="{sy:.2f}" fill="{col}" fill-opacity="0.82" '
                f'font-size="{fs:.1f}" font-family="ui-monospace,Menlo,monospace" text-anchor="middle" '
                f'dominant-baseline="middle">{_esc(st.text[:16])}</text>'
            )
        if silk_elems:
            parts.append(f'<g data-layer="silk">{"".join(silk_elems)}</g>')

    return "\n".join(parts)


def _render_stackup_svg(imp: ImpedanceReport | None) -> str:
    if imp is None or not imp.layers:
        return '<div class="muted">暂无叠层物理信息</div>'
    y = 14
    rows: list[str] = []
    for lyr in imp.layers:
        role = lyr["role"]
        if role == "COPPER":
            h, fill, stroke = 20, "#d97706", "#fbbf24"
        elif role == "SOLDER_MASK":
            h, fill, stroke = 14, "#065f46", "#34d399"
        else:
            h = 34 if lyr["thickness_mil"] > 15 else 22
            fill, stroke = "#1e293b", "#475569"
        er_txt = f"Er={lyr['er']}" if lyr["er"] is not None else "1oz/0.5oz Cu"
        rows.append(
            f'<rect x="16" y="{y}" width="380" height="{h}" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
            f'<text x="26" y="{y + h/2 + 4:.1f}" fill="#f8fafc" font-size="11" font-family="ui-monospace,monospace">{_esc(lyr["name"])}</text>'
            f'<text x="410" y="{y + h/2 + 4:.1f}" fill="#cbd5e1" font-size="11" font-family="ui-monospace,monospace">'
            f'{lyr["thickness_mm"]:.4f} mm ({lyr["thickness_mil"]:.2f} mil) · {er_txt}</text>'
        )
        y += h + 4
    total_h = y + 12
    return (
        f'<svg viewBox="0 0 650 {total_h}" width="100%" style="max-width:650px;background:#0f172a;border-radius:8px;border:1px solid #1e293b">'
        f'{"".join(rows)}</svg>'
    )


COMMON_CSS = """
:root {
  --bg: #0b1120;
  --panel: #111827;
  --panel2: #0f172a;
  --border: #1e293b;
  --text: #f1f5f9;
  --muted: #94a3b8;
  --accent: #38bdf8;
  --ok: #22c55e;
  --warn: #f59e0b;
  --err: #f43f5e;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  background: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans SC", "Segoe UI", sans-serif;
  line-height: 1.5;
  padding: 20px 24px 36px;
}
header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 14px;
  margin-bottom: 18px;
}
.brand h1 { font-size: 22px; font-weight: 700; letter-spacing: -0.02em; }
.brand .sub { font-size: 13px; color: var(--muted); margin-top: 2px; }
.tag-pill {
  display: inline-flex; align-items: center; gap: 6px;
  background: rgba(56,189,248,0.12); color: #7dd3fc;
  border: 1px solid rgba(56,189,248,0.35);
  border-radius: 999px; padding: 5px 12px; font-size: 12px; font-weight: 600;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(165px, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}
.kpi {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
}
.kpi .label { font-size: 12px; color: var(--muted); }
.kpi .val { font-size: 22px; font-weight: 700; margin-top: 2px; font-family: ui-monospace, Menlo, monospace; }
.kpi .sub { font-size: 11px; color: var(--muted); margin-top: 2px; }
.val.ok { color: var(--ok); }
.val.warn { color: var(--warn); }
.val.err { color: var(--err); }
.val.accent { color: var(--accent); }
.workspace {
  display: grid;
  grid-template-columns: 1.45fr 1fr;
  gap: 16px;
  margin-bottom: 18px;
}
@media (max-width: 1100px) { .workspace { grid-template-columns: 1fr; } }
.card {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.card-hd {
  background: var(--panel2);
  border-bottom: 1px solid var(--border);
  padding: 10px 14px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.card-hd h2 { font-size: 14px; font-weight: 600; }
.toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12px; }
.toolbar label { display: inline-flex; align-items: center; gap: 4px; color: var(--muted); cursor: pointer; }
.toolbar button, .toolbar input {
  background: #1e293b; color: var(--text); border: 1px solid #334155;
  border-radius: 6px; padding: 3px 8px; font-size: 12px;
}
.toolbar button { cursor: pointer; }
.toolbar button:hover { background: #334155; }
.svg-wrap {
  position: relative;
  height: 500px;
  background: radial-gradient(circle at center, #0f172a 0%, #070b14 100%);
  overflow: hidden;
  cursor: grab;
}
.svg-wrap svg { width: 100%; height: 100%; display: block; }
.finding-list {
  height: 500px;
  overflow-y: auto;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.finding {
  background: var(--panel2);
  border: 1px solid var(--border);
  border-left: 3px solid var(--accent);
  border-radius: 8px;
  padding: 9px 11px;
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.finding:hover { background: #162033; }
.finding.sev-error { border-left-color: var(--err); }
.finding.sev-warning { border-left-color: var(--warn); }
.finding.sev-info { border-left-color: var(--accent); }
.finding .f-top { display: flex; justify-content: space-between; gap: 8px; font-weight: 600; margin-bottom: 3px; }
.badge {
  display: inline-block; padding: 1px 6px; border-radius: 4px;
  font-size: 10px; font-weight: 700; font-family: ui-monospace, monospace;
}
.badge.error { background: rgba(244,63,94,0.2); color: #fda4af; }
.badge.warning { background: rgba(245,158,11,0.2); color: #fcd34d; }
.badge.info { background: rgba(56,189,248,0.2); color: #7dd3fc; }
.badge.pass { background: rgba(34,197,94,0.2); color: #86efac; }
.badge.fix { background: rgba(16,185,129,0.18); color: #6ee7b7; }
.finding .f-msg { color: #cbd5e1; margin-bottom: 4px; }
.finding .f-meta { color: var(--muted); font-size: 11px; font-family: ui-monospace, monospace; }
.lower-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
@media (max-width: 1100px) { .lower-grid { grid-template-columns: 1fr; } }
table { width: 100%; border-collapse: collapse; font-size: 12px; }
th, td { padding: 7px 10px; text-align: left; border-bottom: 1px solid var(--border); }
th { color: var(--muted); font-weight: 600; background: var(--panel2); position: sticky; top: 0; }
.table-scroll { max-height: 320px; overflow-y: auto; }
.mono { font-family: ui-monospace, Menlo, monospace; }
.muted { color: var(--muted); font-size: 12px; padding: 12px; }
"""


INTERACTIVE_JS = """
<script>
(function() {
  const svg = document.getElementById('pcb-svg');
  if (!svg) return;
  const origVB = svg.getAttribute('viewBox').split(' ').map(Number);
  let vb = [...origVB];
  const applyVB = () => svg.setAttribute('viewBox', vb.map(v => v.toFixed(2)).join(' '));

  window.zoomSvg = (factor) => {
    const cx = vb[0] + vb[2] / 2, cy = vb[1] + vb[3] / 2;
    vb[2] *= factor; vb[3] *= factor;
    vb[0] = cx - vb[2] / 2; vb[1] = cy - vb[3] / 2;
    applyVB();
  };
  window.resetSvg = () => { vb = [...origVB]; applyVB(); };
  window.focusPoint = (x, y) => {
    const w = Math.min(origVB[2] * 0.35, 900);
    const h = w * (origVB[3] / origVB[2]);
    vb = [x - w / 2, y - h / 2, w, h];
    applyVB();
  };

  let dragging = false, sx = 0, sy = 0, svb = null;
  const wrap = svg.parentElement;
  wrap.addEventListener('wheel', (e) => {
    e.preventDefault();
    window.zoomSvg(e.deltaY > 0 ? 1.15 : 0.87);
  }, { passive: false });
  wrap.addEventListener('mousedown', (e) => { dragging = true; sx = e.clientX; sy = e.clientY; svb = [...vb]; });
  window.addEventListener('mouseup', () => { dragging = false; });
  window.addEventListener('mousemove', (e) => {
    if (!dragging) return;
    const rect = svg.getBoundingClientRect();
    const dx = (e.clientX - sx) * (svb[2] / rect.width);
    const dy = (e.clientY - sy) * (svb[3] / rect.height);
    vb[0] = svb[0] - dx; vb[1] = svb[1] - dy;
    applyVB();
  });

  document.querySelectorAll('[data-toggle-layer]').forEach(cb => {
    cb.addEventListener('change', () => {
      const target = cb.getAttribute('data-toggle-layer');
      svg.querySelectorAll(`[data-layer="${target}"]`).forEach(el => {
        el.style.display = cb.checked ? '' : 'none';
      });
    });
  });

  const netInput = document.getElementById('net-filter');
  if (netInput) {
    netInput.addEventListener('input', () => {
      const q = netInput.value.trim().toLowerCase();
      svg.querySelectorAll('[data-net]').forEach(el => {
        if (!q) { el.style.opacity = ''; return; }
        const n = (el.getAttribute('data-net') || '').toLowerCase();
        el.style.opacity = n.includes(q) ? '1' : '0.12';
      });
    });
  }
})();
</script>
"""


def render_audit_html(
    project: Eprj3Project,
    report: AuditReport,
    impedance_report: ImpedanceReport | None = None,
) -> str:
    """Render a self-contained interactive HTML/SVG engineering audit report."""
    pcb = project.primary_pcb
    vx, vy, vw, vh = _compute_pcb_viewbox(pcb)
    pcb_svg_content = _render_pcb_svg_layers(pcb, dim_background=False)

    # Render DFM finding overlay markers on SVG
    markers: list[str] = []
    for idx, f in enumerate(report.findings):
        if f.location_mil is None:
            continue
        mx, my = f.location_mil
        sy = -my
        col = "#f43f5e" if f.severity == "error" else ("#f59e0b" if f.severity == "warning" else "#38bdf8")
        r = max(22.0, min(vw, vh) * 0.022)
        markers.append(
            f'<g class="dfm-marker" data-idx="{idx}">'
            f'<circle cx="{mx:.2f}" cy="{sy:.2f}" r="{r*1.5:.1f}" fill="{col}" fill-opacity="0.18" stroke="{col}" stroke-width="5"/>'
            f'<circle cx="{mx:.2f}" cy="{sy:.2f}" r="{r*0.5:.1f}" fill="{col}"/>'
            f"<title>[{f.rule_id}] {_esc(f.title)}: {_esc(f.message)}</title>"
            f"</g>"
        )
    marker_group = f'<g data-layer="dfm">{"".join(markers)}</g>' if markers else ""

    counts = report.count_by_severity()
    score_cls = "ok" if report.score >= 85 else ("warn" if report.score >= 60 else "err")
    s = report.summary
    dim_txt = f"{s['board_width_mm']} × {s['board_height_mm']} mm" if s.get("board_width_mm") else "未定义板框"

    # Findings list HTML
    finding_cards: list[str] = []
    for idx, f in enumerate(report.findings):
        onclick = ""
        if f.location_mil is not None:
            onclick = f' onclick="focusPoint({f.location_mil[0]:.2f}, {-f.location_mil[1]:.2f})"'
        fix_badge = '<span class="badge fix">可自动修复</span>' if f.fixable else ""
        meta_parts = [f.rule_id, f.category]
        if f.actual:
            meta_parts.append(f"实测: {f.actual}")
        if f.limit:
            meta_parts.append(f"标准: {f.limit}")
        if f.atom_id:
            meta_parts.append(f"ID: {f.atom_id[:18]}")
        finding_cards.append(
            f'<div class="finding sev-{_esc(f.severity)}"{onclick}>'
            f'<div class="f-top"><span><span class="badge {_esc(f.severity)}">{_esc(f.severity.upper())}</span> '
            f'{_esc(f.title)}</span>{fix_badge}</div>'
            f'<div class="f-msg">{_esc(f.message)}</div>'
            f'<div class="f-meta">{" · ".join(_esc(x) for x in meta_parts)}</div>'
            f"</div>"
        )
    if not finding_cards:
        finding_cards.append(
            '<div class="finding sev-info"><div class="f-top"><span><span class="badge pass">PASS</span> '
            '全部格式、DFM 与一致性检查通过</span></div>'
            '<div class="f-msg">未发现违反当前嘉立创工艺档位与电气规则的隐患。</div></div>'
        )

    # Layer checkboxes
    layer_cbs = []
    if pcb:
        for lid in pcb.copper_layer_ids:
            col = LAYER_COLORS.get(lid, "#38bdf8")
            layer_cbs.append(
                f'<label><input type="checkbox" checked data-toggle-layer="cu-{lid}"/>'
                f'<span style="color:{col}">■</span> {_esc(layer_name(lid))}</label>'
            )
    layer_cbs += [
        '<label><input type="checkbox" checked data-toggle-layer="pads"/>焊盘</label>',
        '<label><input type="checkbox" checked data-toggle-layer="vias"/>过孔</label>',
        '<label><input type="checkbox" checked data-toggle-layer="silk"/>丝印</label>',
        '<label><input type="checkbox" checked data-toggle-layer="dfm"/>DFM标记</label>',
    ]

    # Impedance section HTML
    imp_html = ""
    if impedance_report is not None:
        t_rows = "".join(
            f"<tr><td>{_esc(t['label'])}</td><td class='mono'>{t['target_ohm']:.0f} Ω</td>"
            f"<td class='mono'>{t['recommended_width_mil']} mil ({t['recommended_width_mm']} mm)</td>"
            f"<td class='mono'>{t['spacing_mil'] if t['spacing_mil'] else '-'}</td>"
            f"<td><span class='badge {'pass' if t['feasible_on_jlc'] else 'error'}'>{'可量产' if t['feasible_on_jlc'] else '超极限'}</span></td></tr>"
            for t in impedance_report.targets
        )
        n_rows = "".join(
            f"<tr><td class='mono'>{_esc(n.net_name)}</td><td>{n.mode}</td><td>{_esc(n.layer_name)}</td>"
            f"<td class='mono'>{n.actual_width_mil} / {n.recommended_width_mil} mil</td>"
            f"<td class='mono'>{n.calculated_ohm} Ω ({n.error_pct:+.1f}%)</td>"
            f"<td><span class='badge {'pass' if n.status == 'PASS' else ('warning' if n.status == 'WARN' else 'error')}'>{n.status}</span></td></tr>"
            for n in impedance_report.net_checks
        )
        imp_html = f"""
        <div class="card">
          <div class="card-hd">
            <h2>嘉立创标准叠层与阻抗规划 · {_esc(impedance_report.stackup_name)} ({impedance_report.total_thickness_mm:.2f} mm)</h2>
            <span class="muted" style="padding:0">{_esc(impedance_report.description)}</span>
          </div>
          <div style="padding:12px">
            {_render_stackup_svg(impedance_report)}
            <div class="table-scroll" style="margin-top:12px">
              <table>
                <thead><tr><th>目标阻抗类型</th><th>目标值</th><th>推荐线宽</th><th>线距(mil)</th><th>工艺评估</th></tr></thead>
                <tbody>{t_rows}</tbody>
              </table>
            </div>
            {'<div class="table-scroll" style="margin-top:10px"><table><thead><tr><th>实测高速网络</th><th>模式</th><th>层别</th><th>实际/推荐线宽</th><th>估算阻抗(误差)</th><th>结论</th></tr></thead><tbody>' + n_rows + '</tbody></table></div>' if n_rows else ''}
          </div>
        </div>
        """

    # BOM Table HTML
    bom_rows = "".join(
        f"<tr><td class='mono'>{_esc(r['supplier_part'] or '缺失')}</td>"
        f"<td>{_esc(r['device_name'])}</td><td class='mono'>{_esc(r['footprint'])}</td>"
        f"<td class='mono'>{r['qty']}</td>"
        f"<td class='mono'>{_esc(', '.join(r['designators'][:8]) + (' ...' if len(r['designators']) > 8 else ''))}</td></tr>"
        for r in report.bom[:60]
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>eprj3-audit 工程质检报告 · {_esc(report.project_name)}</title>
  <style>{COMMON_CSS}</style>
</head>
<body>
  <header>
    <div class="brand">
      <h1>eprj3-audit · 嘉立创 EDA 工程离线质检与 DFM 报告</h1>
      <div class="sub">工程: <span class="mono">{_esc(report.project_name)}</span> · 工艺档位: <span class="mono">{_esc(report.profile_name)}</span> · 重放记录: {s['raw_records_replayed']:,} 条 (解析 {report.parse_ms:.1f} ms / 体检 {report.audit_ms:.1f} ms)</div>
    </div>
    <div class="tag-pill">#嘉立创EDA AI生态热身赛</div>
  </header>

  <section class="kpi-grid">
    <div class="kpi"><div class="label">DFM 健康评分</div><div class="val {score_cls}">{report.score} / 100</div><div class="sub">{_esc(report.cost_tier)}</div></div>
    <div class="kpi"><div class="label">发现项统计</div><div class="val {'err' if counts['error'] else ('warn' if counts['warning'] else 'ok')}">{counts['error']} 错 / {counts['warning']} 警</div><div class="sub">提示 {counts['info']} · 可自动修复 {s['fixable_findings']} 项</div></div>
    <div class="kpi"><div class="label">板框与铜层</div><div class="val accent">{s['copper_layers']} 层板</div><div class="sub">{_esc(dim_txt)}</div></div>
    <div class="kpi"><div class="label">元件同步 (SCH / PCB)</div><div class="val">{s['sch_bom_components']} / {s['pcb_components']}</div><div class="sub">BOM 独立料号 {s['bom_unique_parts']} 种</div></div>
    <div class="kpi"><div class="label">走线与过孔</div><div class="val">{s['tracks']:,} / {s['vias']:,}</div><div class="sub">总铜线长 {s['total_track_length_mm']:.1f} mm · {s['nets']} 网络</div></div>
    <div class="kpi"><div class="label">焊盘与同层间距冲突</div><div class="val {'err' if s['clearance_violations_total'] else 'ok'}">{s['clearance_violations_total']}</div><div class="sub">总焊盘 {s['pads']:,} 个</div></div>
  </section>

  <section class="workspace">
    <div class="card">
      <div class="card-hd">
        <h2>交互式 2D PCB 矢量视图（点击右侧隐患可自动定位）</h2>
        <div class="toolbar">
          {"".join(layer_cbs)}
          <input id="net-filter" type="text" placeholder="高亮网络名..." style="width:110px"/>
          <button onclick="zoomSvg(0.8)">放大</button>
          <button onclick="zoomSvg(1.25)">缩小</button>
          <button onclick="resetSvg()">重置</button>
        </div>
      </div>
      <div class="svg-wrap">
        <svg id="pcb-svg" viewBox="{vx:.2f} {vy:.2f} {vw:.2f} {vh:.2f}" xmlns="http://www.w3.org/2000/svg">
          {pcb_svg_content}
          {marker_group}
        </svg>
      </div>
    </div>

    <div class="card">
      <div class="card-hd">
        <h2>DFM / ERC / BOM / 格式审查明细 ({len(report.findings)} 项)</h2>
        <span class="muted" style="padding:0">点击条目聚焦坐标</span>
      </div>
      <div class="finding-list">
        {"".join(finding_cards)}
      </div>
    </div>
  </section>

  <section class="lower-grid">
    {imp_html}
    <div class="card">
      <div class="card-hd">
        <h2>BOM 与立创商城料号汇总 ({len(report.bom)} 项)</h2>
        <span class="muted" style="padding:0">含立创编号核验</span>
      </div>
      <div class="table-scroll">
        <table>
          <thead><tr><th>立创编号</th><th>型号</th><th>封装</th><th>数量</th><th>位号</th></tr></thead>
          <tbody>{bom_rows or '<tr><td colspan="5" class="muted">无 BOM 器件</td></tr>'}</tbody>
        </table>
      </div>
    </div>
  </section>
  {INTERACTIVE_JS}
</body>
</html>
"""


def render_diff_html(
    rev_a: Eprj3Project,
    rev_b: Eprj3Project,
    diff: DiffResult,
) -> str:
    """Render a self-contained interactive Visual Diff + ECO HTML report."""
    pcb_a = rev_a.primary_pcb
    pcb_b = rev_b.primary_pcb
    vx, vy, vw, vh = _compute_pcb_viewbox(pcb_b or pcb_a)
    bg_svg = _render_pcb_svg_layers(pcb_b or pcb_a, dim_background=True)

    # Visual Diff Overlays
    overlay_elems: list[str] = []

    # Added / Removed tracks (keyed by atom_id)
    tr_a = {t.atom_id: t for t in (pcb_a.tracks if pcb_a else [])}
    tr_b = {t.atom_id: t for t in (pcb_b.tracks if pcb_b else [])}
    for aid, t in tr_b.items():
        if aid not in tr_a:
            overlay_elems.append(
                f'<line x1="{t.start_x:.2f}" y1="{-t.start_y:.2f}" x2="{t.end_x:.2f}" y2="{-t.end_y:.2f}" '
                f'stroke="#22c55e" stroke-width="{max(5.0, t.width):.2f}" stroke-linecap="round" data-net="{_esc(t.net_name)}"/>'
            )
        elif abs(t.width - tr_a[aid].width) > 0.1:
            overlay_elems.append(
                f'<line x1="{t.start_x:.2f}" y1="{-t.start_y:.2f}" x2="{t.end_x:.2f}" y2="{-t.end_y:.2f}" '
                f'stroke="#f59e0b" stroke-width="{max(5.0, t.width):.2f}" stroke-linecap="round" data-net="{_esc(t.net_name)}"/>'
            )
    for aid, t in tr_a.items():
        if aid not in tr_b:
            overlay_elems.append(
                f'<line x1="{t.start_x:.2f}" y1="{-t.start_y:.2f}" x2="{t.end_x:.2f}" y2="{-t.end_y:.2f}" '
                f'stroke="#f43f5e" stroke-width="{max(4.5, t.width):.2f}" stroke-dasharray="12,8" stroke-linecap="round" data-net="{_esc(t.net_name)}"/>'
            )

    # Component markers: Added (green), Removed (red), Changed (amber), Moved (amber vector)
    for c in diff.components_added:
        x, y = c["x_mil"], -c["y_mil"]
        overlay_elems.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="42" fill="#22c55e" fill-opacity="0.22" stroke="#22c55e" stroke-width="6"/>'
            f'<text x="{x:.2f}" y="{y-52:.2f}" fill="#86efac" font-size="38" font-weight="700" text-anchor="middle">+{_esc(c["designator"])}</text>'
        )
    for c in diff.components_removed:
        x, y = c["x_mil"], -c["y_mil"]
        overlay_elems.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="42" fill="#f43f5e" fill-opacity="0.22" stroke="#f43f5e" stroke-width="6" stroke-dasharray="10,6"/>'
            f'<text x="{x:.2f}" y="{y-52:.2f}" fill="#fda4af" font-size="38" font-weight="700" text-anchor="middle">-{_esc(c["designator"])}</text>'
        )
    for m in diff.components_moved:
        x1, y1 = m["from_mil"][0], -m["from_mil"][1]
        x2, y2 = m["to_mil"][0], -m["to_mil"][1]
        overlay_elems.append(
            f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="#f59e0b" stroke-width="8" stroke-dasharray="10,6"/>'
            f'<circle cx="{x1:.2f}" cy="{y1:.2f}" r="22" fill="none" stroke="#f59e0b" stroke-width="5"/>'
            f'<circle cx="{x2:.2f}" cy="{y2:.2f}" r="34" fill="#f59e0b" fill-opacity="0.25" stroke="#f59e0b" stroke-width="6"/>'
            f'<text x="{x2:.2f}" y="{y2-46:.2f}" fill="#fcd34d" font-size="36" font-weight="700" text-anchor="middle">⇄{_esc(m["designator"])}</text>'
        )
    for ch in diff.components_changed:
        x, y = ch["x_mil"], -ch["y_mil"]
        overlay_elems.append(
            f'<rect x="{x-42:.2f}" y="{y-42:.2f}" width="84" height="84" rx="10" fill="#f59e0b" fill-opacity="0.18" stroke="#fbbf24" stroke-width="6"/>'
            f'<text x="{x:.2f}" y="{y+70:.2f}" fill="#fde68a" font-size="34" font-weight="700" text-anchor="middle">~{_esc(ch["designator"])}</text>'
        )

    # ECO items sidebar
    eco_cards: list[str] = []
    for c in diff.components_added:
        eco_cards.append(
            f'<div class="finding" style="border-left-color:#22c55e" onclick="focusPoint({c["x_mil"]:.2f},{-c["y_mil"]:.2f})">'
            f'<div class="f-top"><span><span class="badge pass">新增器件</span> {_esc(c["designator"])}</span><span class="mono">{_esc(c["supplier_part"] or "-")}</span></div>'
            f'<div class="f-msg">{_esc(c["device_name"])} ({_esc(c["footprint"])}) · {_esc(c["layer"])}</div></div>'
        )
    for c in diff.components_removed:
        eco_cards.append(
            f'<div class="finding sev-error" onclick="focusPoint({c["x_mil"]:.2f},{-c["y_mil"]:.2f})">'
            f'<div class="f-top"><span><span class="badge error">删除器件</span> {_esc(c["designator"])}</span><span class="mono">{_esc(c["supplier_part"] or "-")}</span></div>'
            f'<div class="f-msg">{_esc(c["device_name"])} ({_esc(c["footprint"])})</div></div>'
        )
    for ch in diff.components_changed:
        desc = "；".join(f"{k}: {v[0] or '-'} → {v[1] or '-'}" for k, v in ch["changes"].items())
        eco_cards.append(
            f'<div class="finding sev-warning" onclick="focusPoint({ch["x_mil"]:.2f},{-ch["y_mil"]:.2f})">'
            f'<div class="f-top"><span><span class="badge warning">换型/改封装</span> {_esc(ch["designator"])}</span></div>'
            f'<div class="f-msg">{_esc(desc)}</div></div>'
        )
    for m in diff.components_moved:
        eco_cards.append(
            f'<div class="finding sev-warning" onclick="focusPoint({m["to_mil"][0]:.2f},{-m["to_mil"][1]:.2f})">'
            f'<div class="f-top"><span><span class="badge warning">布局位移</span> {_esc(m["designator"])}</span><span class="mono">{m["distance_mm"]} mm</span></div>'
            f'<div class="f-msg">({m["from_mil"][0]}, {m["from_mil"][1]}) → ({m["to_mil"][0]}, {m["to_mil"][1]}) · {m["angle_from"]}°→{m["angle_to"]}°</div></div>'
        )
    for r in diff.dfm_resolved:
        eco_cards.append(
            f'<div class="finding" style="border-left-color:#22c55e">'
            f'<div class="f-top"><span><span class="badge pass">DFM 已修复</span> {_esc(r["rule_id"])} {_esc(r["title"])}</span></div>'
            f'<div class="f-msg">{_esc(r["message"])}</div></div>'
        )
    for r in diff.dfm_regressions:
        eco_cards.append(
            f'<div class="finding sev-error">'
            f'<div class="f-top"><span><span class="badge error">DFM 新回归</span> {_esc(r["rule_id"])} {_esc(r["title"])}</span></div>'
            f'<div class="f-msg">{_esc(r["message"])}</div></div>'
        )

    bom_rows = "".join(
        f"<tr><td><span class='badge {'pass' if b['status']=='ADDED' else ('error' if b['status']=='REMOVED' else 'warning')}'>{b['status']}</span></td>"
        f"<td class='mono'>{_esc(b['supplier_part'] or '-')}</td><td>{_esc(b['device_name'])}</td>"
        f"<td class='mono'>{_esc(b['footprint'])}</td><td class='mono'>{b['qty_a']} → {b['qty_b']} ({b['delta']:+d})</td></tr>"
        for b in diff.bom_changes
    )
    net_rows = "".join(
        f"<tr><td class='mono'>{_esc(n['net'])}</td>"
        f"<td class='mono'>{n['length_a_mm']} → {n['length_b_mm']} ({n['length_delta_mm']:+.2f} mm)</td>"
        f"<td class='mono'>{n['min_width_a_mil']} → {n['min_width_b_mil']} mil</td>"
        f"<td class='mono'>{n['via_delta']:+d}</td></tr>"
        for n in diff.net_routing_deltas[:30]
    )

    compression = f"{diff.raw_line_diff_estimate / max(1, diff.semantic_change_count):.1f}× 降噪"
    score_delta = diff.score_b - diff.score_a

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>eprj3-audit 硬件语义 Diff · {_esc(diff.rev_a_name)} → {_esc(diff.rev_b_name)}</title>
  <style>{COMMON_CSS}</style>
</head>
<body>
  <header>
    <div class="brand">
      <h1>eprj3-audit · 硬件工程语义级 Diff & ECO 变更审查报告</h1>
      <div class="sub"><span class="mono">{_esc(diff.rev_a_name)}</span> → <span class="mono">{_esc(diff.rev_b_name)}</span> · 绿=新增 / 红虚线=删除 / 橙=换型或位移</div>
    </div>
    <div class="tag-pill">#嘉立创EDA AI生态热身赛</div>
  </header>

  <section class="kpi-grid">
    <div class="kpi"><div class="label">原始文本差异 vs 语义 ECO</div><div class="val accent">{diff.raw_line_diff_estimate} → {diff.semantic_change_count}</div><div class="sub">{compression}</div></div>
    <div class="kpi"><div class="label">DFM 健康评分演变</div><div class="val {'ok' if score_delta >= 0 else 'err'}">{diff.score_a} → {diff.score_b}</div><div class="sub">变化 {score_delta:+d} 分</div></div>
    <div class="kpi"><div class="label">器件增/删/换/移</div><div class="val">+{len(diff.components_added)} / -{len(diff.components_removed)} / ~{len(diff.components_changed)} / ⇄{len(diff.components_moved)}</div><div class="sub">BOM 变化 {len(diff.bom_changes)} 条</div></div>
    <div class="kpi"><div class="label">DFM 风险回归 / 修复</div><div class="val {'err' if diff.dfm_regressions else 'ok'}">+{len(diff.dfm_regressions)} / -{len(diff.dfm_resolved)}</div><div class="sub">存量未变 {diff.dfm_unchanged_count} 项</div></div>
    <div class="kpi"><div class="label">走线 / 过孔变化</div><div class="val">{diff.track_delta:+d} / {diff.via_delta:+d}</div><div class="sub">网络 +{len(diff.nets_added)} / -{len(diff.nets_removed)}</div></div>
  </section>

  <section class="workspace">
    <div class="card">
      <div class="card-hd">
        <h2>可视化版图差异叠加视图</h2>
        <div class="toolbar">
          <span style="color:#22c55e">■ 新增</span>
          <span style="color:#f43f5e">■ 删除</span>
          <span style="color:#f59e0b">■ 位移/修改</span>
          <button onclick="zoomSvg(0.8)">放大</button>
          <button onclick="zoomSvg(1.25)">缩小</button>
          <button onclick="resetSvg()">重置</button>
        </div>
      </div>
      <div class="svg-wrap">
        <svg id="pcb-svg" viewBox="{vx:.2f} {vy:.2f} {vw:.2f} {vh:.2f}" xmlns="http://www.w3.org/2000/svg">
          {bg_svg}
          <g data-layer="diff-overlay">{"".join(overlay_elems)}</g>
        </svg>
      </div>
    </div>

    <div class="card">
      <div class="card-hd"><h2>语义级 ECO 变更与 DFM 对比 ({len(eco_cards)} 项)</h2></div>
      <div class="finding-list">{"".join(eco_cards) or '<div class="muted">两版工程在语义层面完全一致。</div>'}</div>
    </div>
  </section>

  <section class="lower-grid">
    <div class="card">
      <div class="card-hd"><h2>BOM 物料变化明细</h2></div>
      <div class="table-scroll">
        <table>
          <thead><tr><th>状态</th><th>立创编号</th><th>型号</th><th>封装</th><th>用量变化</th></tr></thead>
          <tbody>{bom_rows or '<tr><td colspan="5" class="muted">无 BOM 变化</td></tr>'}</tbody>
        </table>
      </div>
    </div>
    <div class="card">
      <div class="card-hd"><h2>网络走线长度与线宽变化</h2></div>
      <div class="table-scroll">
        <table>
          <thead><tr><th>网络</th><th>总长变化</th><th>最小线宽</th><th>过孔变化</th></tr></thead>
          <tbody>{net_rows or '<tr><td colspan="4" class="muted">无布线变化</td></tr>'}</tbody>
        </table>
      </div>
    </div>
  </section>
  {INTERACTIVE_JS}
</body>
</html>
"""
