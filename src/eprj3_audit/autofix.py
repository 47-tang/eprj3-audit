"""CRDT-safe append-only .eprj3 auto-fix engine with closed-loop post-fix verification."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

from .dfm import audit_project, resolve_profile
from .impedance import JLC_STACKUPS, build_layer_phys_records
from .models import (
    COPPER_LAYER_IDS,
    SILK_LAYER_IDS,
    FixAction,
    FixReport,
)
from .parser import load_project
from .validator import validate_project


def _format_record(outer: dict, inner: dict) -> str:
    return (
        f"{json.dumps(outer, separators=(',', ':'), ensure_ascii=False)}||"
        f"{json.dumps(inner, separators=(',', ':'), ensure_ascii=False)}|\n"
    )


def _find_pcb_segment_insert_index(lines: list[str], pcb_doc_uuid: str) -> int:
    """Find line index immediately after the end of the target PCB DOCHEAD segment."""
    in_target = False
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if '"DOCHEAD"' in stripped and "||" in stripped:
            outer_s, inner_s = stripped.rstrip("|").split("||", 1)
            try:
                outer = json.loads(outer_s)
                inner = json.loads(inner_s)
            except Exception:
                continue
            if outer.get("type") == "DOCHEAD":
                if in_target:
                    return idx
                if inner.get("docType") == "PCB" and (not pcb_doc_uuid or inner.get("uuid") == pcb_doc_uuid):
                    in_target = True
    return len(lines)


def autofix_project(
    source_path: Path | str,
    out_path: Path | str | None = None,
    profile_name: str = "auto",
    stackup_name: str | None = None,
    in_place: bool = False,
    dry_run: bool = False,
    widen_to_recommended: bool = True,
) -> FixReport:
    """Safely remediate fixable DFM/Stackup violations by appending higher-ticket CRDT records.

    Never mutates prior log lines; preserves complete EasyEDA Pro eventual-consistency history
    and verifies zero format errors + reduced DFM violations after writing.
    """
    src = Path(source_path).resolve()
    proj = load_project(src)
    pcb = proj.primary_pcb
    if pcb is None:
        raise ValueError(f"未在 {src} 中检测到 PCB (.epcb2) 文档，无法执行版图自动修复。")

    profile = resolve_profile(profile_name, pcb)
    before_report = audit_project(proj, profile_name=profile.name)
    before_counts = before_report.count_by_severity()

    # Locate the live PCB DocSegment from parsed source_files
    pcb_sf = next(sf for sf in proj.source_files if sf.path.resolve() == pcb.source_path.resolve())
    pcb_seg = next(s for s in pcb_sf.segments if not s.deleted and s.doc_type == "PCB" and s.uuid == pcb.doc_uuid)
    live = pcb_seg.live_atoms

    tk = pcb_seg.max_ticket + 1
    actions: list[FixAction] = []
    appended_lines: list[str] = []

    target_trace = profile.trace_min_warn_mil if widen_to_recommended else profile.trace_min_err_mil

    # 1. Fix under-minimum copper tracks (LINE & ARC)
    for aid, atom in sorted(live.items()):
        if atom.atom_type in ("LINE", "ARC") and isinstance(atom.data, dict):
            lid = atom.data.get("layerId")
            w = atom.data.get("width")
            if lid in COPPER_LAYER_IDS and isinstance(w, (int, float)) and 0 < w < target_trace - 0.01:
                new_inner = copy.deepcopy(atom.data)
                new_w = round(target_trace, 2)
                new_inner["width"] = new_w
                outer = {"type": atom.atom_type, "ticket": tk, "id": aid}
                appended_lines.append(_format_record(outer, new_inner))
                actions.append(
                    FixAction(
                        rule_id="DFM-001",
                        atom_id=aid,
                        atom_type=atom.atom_type,
                        description=f"加粗网络 '{atom.data.get('netName', '')}' 铜走线至嘉立创安全线宽",
                        before=f"width={w:.2f} mil",
                        after=f"width={new_w:.2f} mil",
                        ticket=tk,
                    )
                )
                tk += 1

    # 2. Fix under-minimum vias (drill, outer diameter, annular ring)
    for aid, atom in sorted(live.items()):
        if atom.atom_type == "VIA" and isinstance(atom.data, dict):
            hole = float(atom.data.get("holeDiameter", 0) or 0)
            dia = float(atom.data.get("viaDiameter", 0) or 0)
            ar = (dia - hole) / 2.0
            need_fix = (
                hole < profile.via_drill_err_mil - 0.05
                or dia < profile.via_pad_err_mil - 0.05
                or ar < profile.annular_warn_mil - 0.05
            )
            if need_fix:
                new_hole = round(max(hole, profile.via_drill_err_mil), 2)
                new_dia = round(
                    max(dia, profile.via_pad_err_mil, new_hole + 2.0 * profile.annular_warn_mil),
                    2,
                )
                new_inner = copy.deepcopy(atom.data)
                new_inner["holeDiameter"] = new_hole
                new_inner["viaDiameter"] = new_dia
                outer = {"type": "VIA", "ticket": tk, "id": aid}
                appended_lines.append(_format_record(outer, new_inner))
                actions.append(
                    FixAction(
                        rule_id="DFM-002/003/004",
                        atom_id=aid,
                        atom_type="VIA",
                        description=f"调整过孔 '{atom.data.get('netName', '')}' 孔径/外径与焊环至嘉立创合规标准",
                        before=f"drill={hole:.2f} / dia={dia:.2f} / ring={ar:.2f} mil",
                        after=f"drill={new_hole:.2f} / dia={new_dia:.2f} / ring={(new_dia - new_hole)/2.0:.2f} mil",
                        ticket=tk,
                    )
                )
                tk += 1

    # 3. Fix undersized silkscreen (STRING and visible silkscreen ATTR)
    for aid, atom in sorted(live.items()):
        if not isinstance(atom.data, dict):
            continue
        lid = atom.data.get("layerId")
        if lid not in SILK_LAYER_IDS:
            continue
        if atom.atom_type == "STRING":
            sw = float(atom.data.get("strokeWidth", 0) or 0)
            fs = float(atom.data.get("fontSize", 0) or 0)
            if (sw > 0 and sw < profile.silk_stroke_mil - 0.05) or (fs > 0 and fs < profile.silk_font_mil - 0.05):
                new_inner = copy.deepcopy(atom.data)
                new_sw = round(max(sw, profile.silk_stroke_mil), 1)
                new_fs = round(max(fs, profile.silk_font_mil), 1)
                new_inner["strokeWidth"] = new_sw
                new_inner["fontSize"] = new_fs
                outer = {"type": "STRING", "ticket": tk, "id": aid}
                appended_lines.append(_format_record(outer, new_inner))
                actions.append(
                    FixAction(
                        rule_id="DFM-007",
                        atom_id=aid,
                        atom_type="STRING",
                        description=f"放大丝印字符 '{atom.data.get('text', '')}' 满足清晰印刷标准",
                        before=f"stroke={sw:.1f} / font={fs:.1f} mil",
                        after=f"stroke={new_sw:.1f} / font={new_fs:.1f} mil",
                        ticket=tk,
                    )
                )
                tk += 1
        elif atom.atom_type == "ATTR" and (atom.data.get("valueVisible") or atom.data.get("keyVisible")):
            if atom.data.get("x") is None or atom.data.get("y") is None:
                continue
            sw = float(atom.data.get("strokeWidth", 0) or 0)
            fs = float(atom.data.get("fontSize", 0) or 0)
            if (sw > 0 and sw < profile.silk_stroke_mil - 0.05) or (fs > 0 and fs < profile.silk_font_mil - 0.05):
                new_inner = copy.deepcopy(atom.data)
                new_sw = round(max(sw, profile.silk_stroke_mil), 1)
                new_fs = round(max(fs, profile.silk_font_mil), 1)
                new_inner["strokeWidth"] = new_sw
                new_inner["fontSize"] = new_fs
                outer = {"type": "ATTR", "ticket": tk, "id": aid}
                appended_lines.append(_format_record(outer, new_inner))
                actions.append(
                    FixAction(
                        rule_id="DFM-007",
                        atom_id=aid,
                        atom_type="ATTR",
                        description=f"放大丝印属性 '{atom.data.get('value', '')}' 满足清晰印刷标准",
                        before=f"stroke={sw:.1f} / font={fs:.1f} mil",
                        after=f"stroke={new_sw:.1f} / font={new_fs:.1f} mil",
                        ticket=tk,
                    )
                )
                tk += 1

    # 4. Repair or write standard JLCPCB LAYER_PHYS stackup if mismatched or explicitly requested
    active_cu = set(pcb.copper_layer_ids)
    phys_cu = {s.layer_id for s in pcb.stackup if s.layer_id in COPPER_LAYER_IDS}
    if stackup_name is not None or len(active_cu) != len(phys_cu):
        chosen = stackup_name
        if chosen is None:
            if len(active_cu) >= 6:
                chosen = "JLC06161H-3313"
            elif len(active_cu) >= 4:
                chosen = "JLC04161H-3313"
            else:
                chosen = "JLC02161H"
        if chosen not in JLC_STACKUPS:
            raise ValueError(f"未知嘉立创叠层 '{chosen}'，可选: {', '.join(JLC_STACKUPS)}")
        phys_lines = build_layer_phys_records(chosen, start_ticket=tk)
        appended_lines.extend(phys_lines)
        actions.append(
            FixAction(
                rule_id="DFM-010",
                atom_id="LAYER_PHYS[*]",
                atom_type="LAYER_PHYS",
                description=f"写入嘉立创标准物理叠层 {chosen} ({len(phys_lines)} 条 LAYER_PHYS 记录)",
                before=f"{len(phys_cu)} 铜层物理定义",
                after=f"{JLC_STACKUPS[chosen].copper_layers} 铜层标准叠层 {chosen}",
                ticket=tk,
            )
        )
        tk += len(phys_lines)

    # Determine destination path
    if dry_run:
        return FixReport(
            source_path=str(src),
            output_path="(dry-run)",
            dry_run=True,
            profile_name=profile.name,
            actions=actions,
            before_counts=before_counts,
            after_counts=before_counts,
            before_score=before_report.score,
            after_score=before_report.score,
            post_format_errors=0,
        )

    if in_place:
        dest_root = src
    else:
        if out_path is not None:
            dest_root = Path(out_path).resolve()
        elif src.is_dir():
            dest_root = src.parent / f"{src.name}_fixed"
        else:
            dest_root = src.parent / f"{src.stem}_fixed{src.suffix}"
        if dest_root.exists():
            if dest_root.is_dir():
                shutil.rmtree(dest_root)
            else:
                dest_root.unlink()
        if src.is_dir():
            shutil.copytree(src, dest_root)
        else:
            dest_root.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest_root)

    # Locate target .epcb2 file inside dest_root
    if src.is_dir():
        rel_pcb = pcb.source_path.resolve().relative_to(src)
        dest_pcb_path = dest_root / rel_pcb
    else:
        dest_pcb_path = dest_root

    # Insert appended CRDT records at the end of the PCB DOCHEAD section with LF line endings
    orig_text = dest_pcb_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    orig_lines = orig_text.splitlines(keepends=True)
    if orig_lines and not orig_lines[-1].endswith("\n"):
        orig_lines[-1] = orig_lines[-1] + "\n"
    insert_at = _find_pcb_segment_insert_index(orig_lines, pcb.doc_uuid)
    new_lines = orig_lines[:insert_at] + appended_lines + orig_lines[insert_at:]
    dest_pcb_path.write_text("".join(new_lines), encoding="utf-8", newline="\n")

    # Closed-loop post-fix re-validation & re-audit
    fixed_proj = load_project(dest_root)
    fmt_findings = validate_project(fixed_proj, strict=False)
    post_fmt_errors = sum(1 for f in fmt_findings if f.severity == "error")
    after_report = audit_project(fixed_proj, profile_name=profile.name)

    return FixReport(
        source_path=str(src),
        output_path=str(dest_root),
        dry_run=False,
        profile_name=profile.name,
        actions=actions,
        before_counts=before_counts,
        after_counts=after_report.count_by_severity(),
        before_score=before_report.score,
        after_score=after_report.score,
        post_format_errors=post_fmt_errors,
    )
