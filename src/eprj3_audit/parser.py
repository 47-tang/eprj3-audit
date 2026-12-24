"""EasyEDA Pro (.eprj3 / .esch2 / .epcb2 / .ecfg / .evar) CRDT replay parser and project loader."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .models import (
    COPPER_LAYER_IDS,
    SILK_LAYER_IDS,
    AtomRecord,
    BoardOutline,
    ComponentRecord,
    DeviceInfo,
    DocSegment,
    Eprj3Project,
    LayerId,
    PadGeometry,
    PcbData,
    PourRecord,
    ProjectIndex,
    RawRecord,
    SchSheetData,
    SilkText,
    SourceFile,
    StackupLayer,
    TrackSegment,
    ViaRecord,
    layer_name,
)


def _safe_json_loads(raw: str) -> tuple[Any, str | None]:
    try:
        return json.loads(raw), None
    except Exception as exc:
        return None, str(exc)


def _as_bool_yes(val: Any, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in {"yes", "true", "1"}:
        return True
    if s in {"no", "false", "0", ""}:
        return False
    return default


def _as_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _extract_poly_points_and_bbox(
    path_data: Any,
) -> tuple[list[tuple[float, float]], tuple[float, float, float, float] | None, float]:
    """Parse EasyEDA Pro POLY / POUR path definitions into vertices and bounding box (in mil).

    EasyEDA PCB Y-axis points UP:
    ['R', x, y, w, h, rotation, cornerRadius] covers x in [x, x+w] and y in [y-h, y].
    """
    if not isinstance(path_data, list) or not path_data:
        return [], None, 0.0

    # Handle nested list of sub-paths (e.g. POUR: [['R', ...]])
    if isinstance(path_data[0], list):
        best_pts: list[tuple[float, float]] = []
        best_bbox: tuple[float, float, float, float] | None = None
        best_area = -1.0
        best_r = 0.0
        for sub in path_data:
            pts, bbox, cr = _extract_poly_points_and_bbox(sub)
            if bbox is not None:
                area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
                if area > best_area:
                    best_area = area
                    best_pts, best_bbox, best_r = pts, bbox, cr
        return best_pts, best_bbox, best_r

    first = path_data[0]
    if first == "R" and len(path_data) >= 5:
        x = _as_float(path_data[1])
        y = _as_float(path_data[2])
        w = _as_float(path_data[3])
        h = _as_float(path_data[4])
        rot = _as_float(path_data[5]) if len(path_data) > 5 else 0.0
        corner_r = _as_float(path_data[6]) if len(path_data) > 6 else 0.0
        corners = [
            (x, y),
            (x + w, y),
            (x + w, y - h),
            (x, y - h),
        ]
        if abs(rot) > 1e-6:
            rad = math.radians(rot)
            ca, sa = math.cos(rad), math.sin(rad)
            rot_corners = []
            for cx, cy in corners:
                dx, dy = cx - x, cy - y
                rot_corners.append((x + dx * ca - dy * sa, y + dx * sa + dy * ca))
            corners = rot_corners
        xs = [p[0] for p in corners]
        ys = [p[1] for p in corners]
        return corners, (min(xs), min(ys), max(xs), max(ys)), corner_r

    if first == "CIRCLE" and len(path_data) >= 4:
        cx = _as_float(path_data[1])
        cy = _as_float(path_data[2])
        r = abs(_as_float(path_data[3]))
        pts = [
            (cx + r * math.cos(2 * math.pi * k / 24), cy + r * math.sin(2 * math.pi * k / 24))
            for k in range(24)
        ]
        return pts, (cx - r, cy - r, cx + r, cy + r), r

    # Generic command stream: ['L', x1, y1, x2, y2, ...] or ['M', x, y, 'L', x2, y2, ...] or flat numbers
    pts: list[tuple[float, float]] = []
    i = 0
    n = len(path_data)
    while i < n:
        token = path_data[i]
        if isinstance(token, str):
            cmd = token.upper()
            i += 1
            if cmd in {"M", "L", "LINE"}:
                while i + 1 < n and isinstance(path_data[i], (int, float)) and isinstance(path_data[i + 1], (int, float)):
                    pts.append((float(path_data[i]), float(path_data[i + 1])))
                    i += 2
            elif cmd in {"ARC", "A"}:
                # EasyEDA path arc: ['ARC', angle, endX, endY] or similar
                nums: list[float] = []
                while i < n and isinstance(path_data[i], (int, float)):
                    nums.append(float(path_data[i]))
                    i += 1
                if len(nums) >= 3:
                    pts.append((nums[-2], nums[-1]))
                elif len(nums) == 2:
                    pts.append((nums[0], nums[1]))
            elif cmd == "C":
                nums = []
                while i < n and isinstance(path_data[i], (int, float)):
                    nums.append(float(path_data[i]))
                    i += 1
                for k in range(0, len(nums) - 1, 2):
                    pts.append((nums[k], nums[k + 1]))
            else:
                # Skip unknown command token
                continue
        elif isinstance(token, (int, float)) and i + 1 < n and isinstance(path_data[i + 1], (int, float)):
            pts.append((float(token), float(path_data[i + 1])))
            i += 2
        else:
            i += 1

    if not pts:
        return [], None, 0.0
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return pts, (min(xs), min(ys), max(xs), max(ys)), 0.0


def parse_source_file(path: Path) -> SourceFile:
    """Parse an EasyEDA Pro record-stream file (.epcb2/.esch2/.ecfg/.evar/.epan2) with CRDT replay."""
    raw_bytes = path.read_bytes()
    sf = SourceFile(path=path, byte_size=len(raw_bytes))

    if not raw_bytes:
        sf.file_errors.append(("EMPTY_INPUT", "文件为空", 1))
        return sf

    # Check binary / non-text ratio in first 4KB
    probe = raw_bytes[:4096]
    ctrl_count = sum(1 for b in probe if b == 0 or (b < 9) or (13 < b < 32))
    # Detect trailing NUL padding separately before binary rejection
    stripped_nul = raw_bytes.rstrip(b"\x00")
    nul_pad = len(raw_bytes) - len(stripped_nul)
    if nul_pad > 0:
        sf.nul_padding_bytes = nul_pad
        raw_bytes = stripped_nul
        probe = raw_bytes[:4096]
        ctrl_count = sum(1 for b in probe if b == 0 or (b < 9) or (13 < b < 32))

    if len(probe) > 0 and ctrl_count / len(probe) > 0.02:
        sf.file_errors.append(("UNSUPPORTED_FORMAT", "内容疑似二进制文件，不是 .eprj3 记录流", 1))
        return sf

    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        sf.has_bom = True
        raw_bytes = raw_bytes[3:]

    if b"\r\n" in raw_bytes:
        sf.has_crlf = True

    text = raw_bytes.decode("utf-8", errors="replace")
    if not text.strip():
        sf.file_errors.append(("EMPTY_INPUT", "文件内容仅含空白字符", 1))
        return sf

    # Normalize CRLF to LF for splitting
    norm_text = text.replace("\r\n", "\n")

    # Split into logical lines and track raw newlines not ending with '|'
    raw_lines = norm_text.split("\n")
    # Remove final empty line from trailing LF
    if raw_lines and raw_lines[-1] == "":
        raw_lines.pop()

    records: list[tuple[int, str]] = []
    for idx, line in enumerate(raw_lines, start=1):
        if not line.strip():
            continue
        if line.endswith("|||"):
            records.append((idx, line[:-1]))
        elif line.endswith("||") and "||" not in line[:-2]:
            # Tombstone line missing its trailing '|' terminator (seen in legacy exports)
            if idx < len(raw_lines):
                sf.raw_newline_count += 1
            records.append((idx, line))
        elif line.endswith("|"):
            records.append((idx, line[:-1]))
        else:
            # Last line might omit trailing '|' or glued newline
            if idx < len(raw_lines):
                sf.raw_newline_count += 1
            records.append((idx, line))

    sf.total_records = len(records)
    if sf.total_records == 0:
        sf.file_errors.append(("NO_RECORDS", "未解析到任何有效记录", 1))
        return sf

    # Group by (docType, doc_uuid) and merge segments sharing the same document when replaying CRDT
    segments_by_key: dict[tuple[str, str], DocSegment] = {}
    cur_seg: DocSegment | None = None
    cur_client = ""

    for rec_idx, (line_no, body) in enumerate(records):
        if "||" not in body:
            err_rec = RawRecord(
                line_no=line_no,
                record_index=rec_idx,
                outer_type="",
                atom_id="",
                ticket=0,
                inner_raw=body,
                inner=None,
                parse_error="缺少外壳/载荷分隔符 '||'",
            )
            if cur_seg is not None:
                cur_seg.raw_records.append(err_rec)
            else:
                sf.file_errors.append(("JSON_PARSE_ERROR", f"第 {line_no} 行缺少 '||' 分隔符", line_no))
            continue

        outer_s, inner_s = body.split("||", 1)
        outer, outer_err = _safe_json_loads(outer_s)
        if outer_err or not isinstance(outer, dict):
            err_msg = f"外层 JSON 解析失败: {outer_err or '非对象'}"
            err_rec = RawRecord(
                line_no=line_no,
                record_index=rec_idx,
                outer_type="",
                atom_id="",
                ticket=0,
                inner_raw=inner_s,
                inner=None,
                parse_error=err_msg,
            )
            if cur_seg is not None:
                cur_seg.raw_records.append(err_rec)
            else:
                sf.file_errors.append(("JSON_PARSE_ERROR", err_msg, line_no))
            continue

        outer_type = str(outer.get("type", ""))
        raw_ticket = outer.get("ticket", 0)
        try:
            ticket = int(raw_ticket)
        except (TypeError, ValueError):
            ticket = 0

        inner_stripped = inner_s.strip()
        if inner_stripped == "":
            inner_data: Any = None
            is_empty_payload = True
            inner_err = None
        else:
            inner_data, inner_err = _safe_json_loads(inner_stripped)
            is_empty_payload = False

        if outer_type == "DOCHEAD":
            doc_type = ""
            doc_uuid = ""
            client = ""
            update_time = None
            version = None
            if isinstance(inner_data, dict):
                doc_type = str(inner_data.get("docType", ""))
                doc_uuid = str(inner_data.get("uuid", ""))
                client = str(inner_data.get("client", ""))
                update_time = inner_data.get("updateTime")
                ver = inner_data.get("version")
                version = str(ver) if ver is not None else None
            cur_client = client
            seg_key = (doc_type, doc_uuid)
            if doc_uuid and seg_key in segments_by_key:
                cur_seg = segments_by_key[seg_key]
                if ticket > cur_seg.max_ticket:
                    cur_seg.max_ticket = ticket
            else:
                cur_seg = DocSegment(
                    index=len(sf.segments),
                    doc_type=doc_type,
                    uuid=doc_uuid,
                    client=client,
                    update_time=update_time if isinstance(update_time, int) else None,
                    version=version,
                    head_ticket=ticket,
                    start_line=line_no,
                    max_ticket=ticket,
                )
                sf.segments.append(cur_seg)
                if doc_uuid:
                    segments_by_key[seg_key] = cur_seg

            cur_seg.raw_records.append(
                RawRecord(
                    line_no=line_no,
                    record_index=rec_idx,
                    outer_type=outer_type,
                    atom_id="DOCHEAD",
                    ticket=ticket,
                    inner_raw=inner_s,
                    inner=inner_data,
                    deleted=False,
                    parse_error=inner_err,
                )
            )
            continue

        if cur_seg is None:
            # Record appeared before any DOCHEAD
            cur_seg = DocSegment(
                index=len(sf.segments),
                doc_type="",
                uuid="",
                client="",
                update_time=None,
                version=None,
                head_ticket=0,
                start_line=line_no,
                max_ticket=ticket,
            )
            sf.segments.append(cur_seg)
            sf.file_errors.append(("MISSING_DOCHEAD", f"第 {line_no} 行在 DOCHEAD 之前出现记录 {outer_type}", line_no))

        atom_id_raw = outer.get("id")
        atom_id = str(atom_id_raw) if atom_id_raw is not None and str(atom_id_raw) != "" else outer_type
        if ticket > cur_seg.max_ticket:
            cur_seg.max_ticket = ticket

        # Empty inner payload deletes normal atoms; DELETE_DOC uses {"isDelete": true/false}
        is_atom_deleted = is_empty_payload and outer_type != "DELETE_DOC"
        raw_rec = RawRecord(
            line_no=line_no,
            record_index=rec_idx,
            outer_type=outer_type,
            atom_id=atom_id,
            ticket=ticket,
            inner_raw=inner_s,
            inner=inner_data,
            deleted=is_atom_deleted,
            parse_error=inner_err,
        )
        cur_seg.raw_records.append(raw_rec)

        if inner_err is not None:
            continue

        # Official EasyEDA 3.0 CRDT conflict resolution:
        # Key = (doc, atom_id) — type does NOT partition keys.
        # Higher ticket wins; equal ticket -> lexicographically LARGER client wins.
        prev = cur_seg.atoms.get(atom_id)
        if prev is None or (ticket, cur_client) > (prev.ticket, prev.client) or (
            ticket == prev.ticket and cur_client == prev.client
        ):
            cur_seg.atoms[atom_id] = AtomRecord(
                atom_id=atom_id,
                atom_type=outer_type,
                ticket=ticket,
                client=cur_client,
                data=inner_data,
                deleted=is_atom_deleted,
                line_no=line_no,
                record_index=rec_idx,
            )

    # Evaluate document-level DELETE_DOC after full replay
    for seg in sf.segments:
        del_atom = seg.atoms.get("DELETE_DOC")
        if del_atom is not None and isinstance(del_atom.data, dict) and del_atom.data.get("isDelete") is True:
            seg.deleted = True
        else:
            seg.deleted = False

    return sf


def _extract_embedded_libraries(project: Eprj3Project, sf: SourceFile) -> None:
    """Index DEVICE, FOOTPRINT, and SYMBOL document segments from any parsed source file."""
    for seg in sf.segments:
        if seg.deleted or not seg.uuid:
            continue
        live = seg.live_atoms
        if seg.doc_type == "DEVICE":
            meta_rec = live.get("META")
            meta = meta_rec.data if (meta_rec and isinstance(meta_rec.data, dict)) else {}
            attrs = meta.get("attributes") if isinstance(meta.get("attributes"), dict) else {}
            project.devices[seg.uuid] = DeviceInfo(
                uuid=seg.uuid,
                title=str(meta.get("title", "")),
                supplier_part=str(attrs.get("Supplier Part", "") or "").strip(),
                manufacturer=str(attrs.get("Manufacturer", "") or "").strip(),
                manufacturer_part=str(attrs.get("Manufacturer Part", "") or "").strip(),
                lcsc_part_name=str(attrs.get("LCSC Part Name", "") or "").strip(),
                supplier_footprint=str(attrs.get("Supplier Footprint", "") or "").strip(),
                tags=list(meta.get("tags", [])) if isinstance(meta.get("tags"), list) else [],
                attributes=attrs,
            )
        elif seg.doc_type == "FOOTPRINT":
            meta_rec = live.get("META")
            meta = meta_rec.data if (meta_rec and isinstance(meta_rec.data, dict)) else {}
            pads: list[dict[str, Any]] = []
            for aid, atom in live.items():
                if atom.atom_type == "PAD" and isinstance(atom.data, dict):
                    pads.append({"id": aid, "data": atom.data})
            project.footprints[seg.uuid] = {
                "uuid": seg.uuid,
                "title": str(meta.get("title", "")),
                "pads": pads,
                "atom_ids": set(live.keys()),
            }
        elif seg.doc_type == "SYMBOL":
            meta_rec = live.get("META")
            meta = meta_rec.data if (meta_rec and isinstance(meta_rec.data, dict)) else {}
            parts = [aid for aid, a in live.items() if a.atom_type == "PART"]
            pins = [aid for aid, a in live.items() if a.atom_type == "PIN"]
            project.symbols[seg.uuid] = {
                "uuid": seg.uuid,
                "title": str(meta.get("title", "")),
                "parts": parts,
                "pin_count": len(pins),
            }


def _parse_device_name_field(raw_val: Any) -> tuple[str, str]:
    """Extract (uuid, name) from COMPONENT.attrs['DeviceName'] JSON string or dict."""
    if isinstance(raw_val, dict):
        return str(raw_val.get("uuid", "")), str(raw_val.get("name", ""))
    if isinstance(raw_val, str) and raw_val.strip().startswith("{"):
        parsed, err = _safe_json_loads(raw_val)
        if not err and isinstance(parsed, dict):
            return str(parsed.get("uuid", "")), str(parsed.get("name", ""))
    return "", str(raw_val or "")


def _transform_footprint_pad(
    comp: ComponentRecord,
    fp_pad_id: str,
    pad_data: dict[str, Any],
    net_name: str,
) -> PadGeometry:
    """Transform a footprint-local PAD into PCB world coordinates (mil)."""
    px = _as_float(pad_data.get("centerX"))
    py = _as_float(pad_data.get("centerY"))
    pad_layer = int(pad_data.get("layerId", 1))
    pad_angle = _as_float(pad_data.get("padAngle"))

    # Bottom-side component mirrors footprint along local X and flips top/bottom layer
    if comp.layer_id == LayerId.BOTTOM:
        px = -px
        if pad_layer == LayerId.TOP:
            pad_layer = LayerId.BOTTOM
        elif pad_layer == LayerId.BOTTOM:
            pad_layer = LayerId.TOP
        pad_angle = -pad_angle

    rad = math.radians(comp.angle)
    ca, sa = math.cos(rad), math.sin(rad)
    wx = comp.x + px * ca - py * sa
    wy = comp.y + px * sa + py * ca

    default_pad = pad_data.get("defaultPad") if isinstance(pad_data.get("defaultPad"), dict) else {}
    pad_shape = str(default_pad.get("padType", "RECT"))
    pw = _as_float(default_pad.get("width"), 20.0)
    ph = _as_float(default_pad.get("height"), 20.0)
    if pad_shape == "POLYGON" and isinstance(default_pad.get("path"), list):
        _, bbox, _ = _extract_poly_points_and_bbox(default_pad.get("path"))
        if bbox is not None:
            pw = max(1.0, bbox[2] - bbox[0])
            ph = max(1.0, bbox[3] - bbox[1])

    hole = pad_data.get("hole") if isinstance(pad_data.get("hole"), dict) else {}
    hw = _as_float(hole.get("width"))
    hh = _as_float(hole.get("height"))
    htype = str(hole.get("holeType", "ROUND"))

    return PadGeometry(
        atom_id=f"{comp.atom_id}{fp_pad_id}",
        comp_id=comp.atom_id,
        designator=comp.designator,
        pad_num=str(pad_data.get("num", "")),
        layer_id=pad_layer,
        x=wx,
        y=wy,
        width=pw,
        height=ph,
        angle=(comp.angle + pad_angle) % 360.0,
        pad_shape=pad_shape,
        hole_width=hw,
        hole_height=hh,
        hole_type=htype,
        plated=bool(pad_data.get("plated", True)),
        net_name=net_name,
    )


def _extract_pcb_data(project: Eprj3Project, sf: SourceFile, seg: DocSegment) -> PcbData:
    live = seg.live_atoms
    meta_rec = live.get("META")
    meta = meta_rec.data if (meta_rec and isinstance(meta_rec.data, dict)) else {}
    pcb_title = str(meta.get("title") or sf.path.stem)

    canvas_rec = live.get("CANVAS")
    unit = "mil"
    if canvas_rec and isinstance(canvas_rec.data, dict) and canvas_rec.data.get("unit"):
        unit = str(canvas_rec.data["unit"])

    pcb = PcbData(
        name=pcb_title,
        source_path=sf.path,
        doc_uuid=seg.uuid,
        max_ticket=seg.max_ticket,
        raw_record_count=len(seg.raw_records),
        live_atom_count=len(live),
        unit=unit,
    )

    # Index ATTR by parentId in O(N)
    attrs_by_parent: dict[str, dict[str, Any]] = {}
    for aid, atom in live.items():
        if atom.atom_type == "ATTR" and isinstance(atom.data, dict):
            pid = str(atom.data.get("parentId", ""))
            key = str(atom.data.get("key", ""))
            if pid and key:
                attrs_by_parent.setdefault(pid, {})[key] = atom.data
            # Visible silkscreen ATTR (e.g. Designator on TopSilk/BottomSilk)
            lid = atom.data.get("layerId")
            if lid in SILK_LAYER_IDS and atom.data.get("x") is not None and atom.data.get("y") is not None:
                val_vis = bool(atom.data.get("valueVisible", False))
                key_vis = bool(atom.data.get("keyVisible", False))
                txt = str(atom.data.get("value", "") or "")
                if (val_vis or key_vis) and txt:
                    pcb.silk_texts.append(
                        SilkText(
                            atom_id=aid,
                            kind="ATTR",
                            layer_id=int(lid),
                            x=_as_float(atom.data.get("x")),
                            y=_as_float(atom.data.get("y")),
                            text=txt,
                            font_size=_as_float(atom.data.get("fontSize"), 0.0),
                            stroke_width=_as_float(atom.data.get("strokeWidth"), 0.0),
                            parent_id=pid,
                            angle=_as_float(atom.data.get("angle")),
                        )
                    )

    # PAD_NET mapping: id = ["PAD_NET", comp_id, pad_num, fp_pad_id]
    pad_net_by_comp_fpid: dict[tuple[str, str], str] = {}
    pad_net_by_comp_num: dict[tuple[str, str], str] = {}
    for aid, atom in live.items():
        if atom.atom_type == "PAD_NET" and isinstance(atom.data, dict):
            parsed_id, err = _safe_json_loads(aid)
            net = str(atom.data.get("padNet", "") or "")
            if not err and isinstance(parsed_id, list) and len(parsed_id) >= 4:
                cid = str(parsed_id[1])
                pnum = str(parsed_id[2])
                fpid = str(parsed_id[3])
                pcb.pad_nets[(cid, pnum, fpid)] = net
                pad_net_by_comp_fpid[(cid, fpid)] = net
                pad_net_by_comp_num[(cid, pnum)] = net

    best_outline_area = -1.0
    for aid, atom in live.items():
        data = atom.data
        if not isinstance(data, dict):
            continue
        t = atom.atom_type
        if t == "LAYER":
            lid = data.get("layerId")
            if lid is None:
                parsed_id, err = _safe_json_loads(aid)
                if not err and isinstance(parsed_id, list) and len(parsed_id) >= 2:
                    lid = parsed_id[1]
            if isinstance(lid, int) and data.get("use"):
                pcb.active_layers[lid] = data
        elif t == "LAYER_PHYS":
            parsed_id, err = _safe_json_loads(aid)
            lid = parsed_id[1] if (not err and isinstance(parsed_id, list) and len(parsed_id) >= 2 and isinstance(parsed_id[1], int)) else -1
            pcb.stackup.append(
                StackupLayer(
                    layer_id=lid,
                    name=layer_name(lid),
                    material=data.get("material"),
                    thickness_mil=_as_float(data.get("thickness")),
                    permittivity=float(data["permittivity"]) if data.get("permittivity") is not None else None,
                    loss_tangent=float(data["lossTangent"]) if data.get("lossTangent") is not None else None,
                    z_index=int(data.get("zIndex", 0)),
                )
            )
        elif t == "POLY":
            lid = data.get("layerId")
            if lid == LayerId.OUTLINE or data.get("polyType") == "BOARD_OUTLINE":
                pts, bbox, cr = _extract_poly_points_and_bbox(data.get("path"))
                if bbox is not None:
                    area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
                    if area > best_outline_area:
                        best_outline_area = area
                        pcb.outline = BoardOutline(
                            atom_id=aid,
                            points=pts,
                            xmin=bbox[0],
                            ymin=bbox[1],
                            xmax=bbox[2],
                            ymax=bbox[3],
                            corner_radius=cr,
                            closed=len(pts) >= 3,
                        )
        elif t == "LINE":
            lid = int(data.get("layerId", 0))
            if lid in COPPER_LAYER_IDS:
                pcb.tracks.append(
                    TrackSegment(
                        atom_id=aid,
                        layer_id=lid,
                        net_name=str(data.get("netName", "") or ""),
                        start_x=_as_float(data.get("startX")),
                        start_y=_as_float(data.get("startY")),
                        end_x=_as_float(data.get("endX")),
                        end_y=_as_float(data.get("endY")),
                        width=_as_float(data.get("width")),
                        locked=bool(data.get("locked", False)),
                    )
                )
        elif t == "ARC":
            lid = int(data.get("layerId", 0))
            if lid in COPPER_LAYER_IDS:
                pcb.tracks.append(
                    TrackSegment(
                        atom_id=aid,
                        layer_id=lid,
                        net_name=str(data.get("netName", "") or ""),
                        start_x=_as_float(data.get("startX")),
                        start_y=_as_float(data.get("startY")),
                        end_x=_as_float(data.get("endX")),
                        end_y=_as_float(data.get("endY")),
                        width=_as_float(data.get("width")),
                        locked=bool(data.get("locked", False)),
                        is_arc=True,
                        arc_angle=_as_float(data.get("angle")),
                    )
                )
        elif t == "VIA":
            pcb.vias.append(
                ViaRecord(
                    atom_id=aid,
                    net_name=str(data.get("netName", "") or ""),
                    x=_as_float(data.get("centerX")),
                    y=_as_float(data.get("centerY")),
                    hole_diameter=_as_float(data.get("holeDiameter")),
                    via_diameter=_as_float(data.get("viaDiameter")),
                    via_type=str(data.get("viaType", "NORMAL")),
                    locked=bool(data.get("locked", False)),
                )
            )
        elif t == "POUR":
            _, bbox, _ = _extract_poly_points_and_bbox(data.get("path"))
            pcb.pours.append(
                PourRecord(
                    atom_id=aid,
                    name=str(data.get("name", "")),
                    layer_id=int(data.get("layerId", 1)),
                    net_name=str(data.get("netName", "") or ""),
                    width=_as_float(data.get("width")),
                    keep_island=bool(data.get("keepIsland", False)),
                    bbox=bbox,
                )
            )
        elif t == "STRING":
            lid = int(data.get("layerId", 0))
            if lid in SILK_LAYER_IDS:
                pcb.silk_texts.append(
                    SilkText(
                        atom_id=aid,
                        kind="STRING",
                        layer_id=lid,
                        x=_as_float(data.get("x")),
                        y=_as_float(data.get("y")),
                        text=str(data.get("text", "")),
                        font_size=_as_float(data.get("fontSize"), 0.0),
                        stroke_width=_as_float(data.get("strokeWidth"), 0.0),
                        angle=_as_float(data.get("angle")),
                    )
                )
        elif t == "NET":
            parsed_id, err = _safe_json_loads(aid)
            net_key = str(parsed_id[1]) if (not err and isinstance(parsed_id, list) and len(parsed_id) >= 2) else aid
            pcb.nets[net_key] = data
        elif t == "RULE":
            pcb.rules[aid] = data
        elif t == "PANELIZE":
            pcb.panelized = bool(data.get("on", False))
        elif t == "PAD":
            # Standalone PCB pad (not inside a component footprint)
            dp = data.get("defaultPad") if isinstance(data.get("defaultPad"), dict) else {}
            hole = data.get("hole") if isinstance(data.get("hole"), dict) else {}
            pcb.pads.append(
                PadGeometry(
                    atom_id=aid,
                    comp_id="",
                    designator="FREE_PAD",
                    pad_num=str(data.get("num", "")),
                    layer_id=int(data.get("layerId", 1)),
                    x=_as_float(data.get("centerX")),
                    y=_as_float(data.get("centerY")),
                    width=_as_float(dp.get("width"), 20.0),
                    height=_as_float(dp.get("height"), 20.0),
                    angle=_as_float(data.get("padAngle")),
                    pad_shape=str(dp.get("padType", "RECT")),
                    hole_width=_as_float(hole.get("width")),
                    hole_height=_as_float(hole.get("height")),
                    hole_type=str(hole.get("holeType", "ROUND")),
                    plated=bool(data.get("plated", True)),
                    net_name=str(data.get("netName", "") or ""),
                )
            )
        elif t == "COMPONENT":
            c_attrs = data.get("attrs") if isinstance(data.get("attrs"), dict) else {}
            child_attrs = attrs_by_parent.get(aid, {})
            designator = str((child_attrs.get("Designator") or {}).get("value", "") or "").strip()
            fp_uuid = str((child_attrs.get("Footprint") or {}).get("value", "") or "").strip()
            dev_uuid, dev_name = _parse_device_name_field(c_attrs.get("DeviceName"))
            if not dev_uuid:
                dev_uuid = str((child_attrs.get("Device") or {}).get("value", "") or "").strip()

            dev_info = project.devices.get(dev_uuid)
            fp_info = project.footprints.get(fp_uuid)
            comp = ComponentRecord(
                atom_id=aid,
                source_kind="PCB",
                designator=designator,
                unique_id=str(c_attrs.get("Unique ID", "") or ""),
                x=_as_float(data.get("x")),
                y=_as_float(data.get("y")),
                angle=_as_float(data.get("angle")),
                layer_id=int(data.get("layerId", 1)),
                device_uuid=dev_uuid,
                device_name=dev_name or (dev_info.title if dev_info else ""),
                footprint_uuid=fp_uuid,
                footprint_name=fp_info["title"] if fp_info else "",
                supplier_part=dev_info.supplier_part if dev_info else str((child_attrs.get("Supplier Part") or {}).get("value", "") or ""),
                manufacturer=dev_info.manufacturer if dev_info else "",
                manufacturer_part=dev_info.manufacturer_part if dev_info else "",
                attrs={k: str(v.get("value", "")) for k, v in child_attrs.items() if isinstance(v, dict)},
            )
            pcb.components.append(comp)

            if fp_info:
                for fp_pad in fp_info["pads"]:
                    fp_pid = fp_pad["id"]
                    pdata = fp_pad["data"]
                    pnum = str(pdata.get("num", ""))
                    net = (
                        pad_net_by_comp_fpid.get((aid, fp_pid))
                        or pad_net_by_comp_num.get((aid, pnum))
                        or str(pdata.get("netName", "") or "")
                    )
                    pcb.pads.append(_transform_footprint_pad(comp, fp_pid, pdata, net))

    pcb.copper_layer_ids = sorted(lid for lid in pcb.active_layers if lid in COPPER_LAYER_IDS)
    if not pcb.copper_layer_ids:
        # Infer from tracks if LAYER lines omitted in synthetic minimal file
        inferred = sorted({tr.layer_id for tr in pcb.tracks if tr.layer_id in COPPER_LAYER_IDS})
        pcb.copper_layer_ids = inferred if inferred else [LayerId.TOP, LayerId.BOTTOM]
    pcb.stackup.sort(key=lambda s: s.z_index)
    return pcb


def _extract_sch_sheet(
    project: Eprj3Project,
    sf: SourceFile,
    seg: DocSegment,
    schematic_name: str,
) -> SchSheetData:
    live = seg.live_atoms
    meta_rec = live.get("META")
    meta = meta_rec.data if (meta_rec and isinstance(meta_rec.data, dict)) else {}
    title = str(meta.get("title") or sf.path.stem)

    sheet = SchSheetData(
        name=title,
        schematic_name=schematic_name,
        source_path=sf.path,
        doc_uuid=seg.uuid,
        raw_record_count=len(seg.raw_records),
        live_atom_count=len(live),
    )

    attrs_by_parent: dict[str, dict[str, str]] = {}
    for _, atom in live.items():
        if atom.atom_type == "ATTR" and isinstance(atom.data, dict):
            pid = str(atom.data.get("parentId", ""))
            key = str(atom.data.get("key", ""))
            val = atom.data.get("value")
            if pid and key:
                attrs_by_parent.setdefault(pid, {})[key] = "" if val is None else str(val)

    for aid, atom in live.items():
        if atom.atom_type == "WIRE":
            sheet.wire_count += 1
            w_attrs = attrs_by_parent.get(aid, {})
            net_val = w_attrs.get("NET", "").strip()
            if net_val:
                sheet.wire_nets.add(net_val)
        elif atom.atom_type == "COMPONENT" and isinstance(atom.data, dict):
            c_attrs = atom.data.get("attrs") if isinstance(atom.data.get("attrs"), dict) else {}
            child = attrs_by_parent.get(aid, {})
            designator = child.get("Designator", "").strip()
            has_bom_key = "Add into BOM" in child
            has_pcb_key = "Convert to PCB" in child
            add_bom = _as_bool_yes(child.get("Add into BOM"), default=bool(designator))
            conv_pcb = _as_bool_yes(child.get("Convert to PCB"), default=bool(designator))

            # Filter out title blocks and power net flags (neither BOM nor PCB)
            if (has_bom_key or has_pcb_key) and not (add_bom or conv_pcb):
                continue
            if not designator and not (add_bom or conv_pcb):
                continue

            dev_uuid = child.get("Device", "").strip()
            dev_uuid_fb, dev_name = _parse_device_name_field(c_attrs.get("DeviceName"))
            if not dev_uuid:
                dev_uuid = dev_uuid_fb
            fp_uuid = child.get("Footprint", "").strip()
            sym_uuid = child.get("Symbol", "").strip()

            dev_info = project.devices.get(dev_uuid)
            fp_info = project.footprints.get(fp_uuid)

            sheet.components.append(
                ComponentRecord(
                    atom_id=aid,
                    source_kind="SCH",
                    designator=designator,
                    unique_id=child.get("Unique ID", "").strip(),
                    x=_as_float(atom.data.get("x")),
                    y=_as_float(atom.data.get("y")),
                    angle=_as_float(atom.data.get("rotation")),
                    layer_id=0,
                    device_uuid=dev_uuid,
                    device_name=dev_name or child.get("Name", "") or (dev_info.title if dev_info else ""),
                    footprint_uuid=fp_uuid,
                    footprint_name=fp_info["title"] if fp_info else "",
                    symbol_uuid=sym_uuid,
                    supplier_part=(dev_info.supplier_part if dev_info else "") or child.get("Supplier Part", "").strip(),
                    manufacturer=dev_info.manufacturer if dev_info else "",
                    manufacturer_part=dev_info.manufacturer_part if dev_info else "",
                    add_into_bom=add_bom,
                    convert_to_pcb=conv_pcb,
                    sheet_name=f"{schematic_name}/{title}",
                    attrs=child,
                )
            )

    return sheet


def _extract_variants(project: Eprj3Project, sf: SourceFile) -> None:
    """Parse .evar variant metadata and DNP component assignments."""
    group_names: dict[str, str] = {}
    for seg in sf.segments:
        if seg.deleted:
            continue
        live = seg.live_atoms
        if seg.doc_type == "VARIANT":
            meta_rec = live.get("META")
            if meta_rec and isinstance(meta_rec.data, dict):
                vname = str(meta_rec.data.get("title", seg.uuid))
                project.variants.setdefault(vname, {"uuid": seg.uuid, "groups": [], "dnp_items": []})
        elif seg.doc_type == "COMPONENT_GROUP":
            meta_rec = live.get("META")
            if meta_rec and isinstance(meta_rec.data, dict):
                gtitle = str(meta_rec.data.get("title", seg.uuid))
                group_names[seg.uuid] = gtitle
                project.variants.setdefault(gtitle, {"uuid": seg.uuid, "groups": [], "dnp_items": []})
        elif seg.doc_type == "COMPONENT_GROUP_DATA":
            for aid, atom in live.items():
                if atom.atom_type == "GROUP_DATA" and isinstance(atom.data, dict):
                    gname = group_names.get(seg.uuid, seg.uuid)
                    v_entry = project.variants.setdefault(gname, {"uuid": seg.uuid, "groups": [], "dnp_items": []})
                    v_entry["dnp_items"].append({"id": aid, "data": atom.data})


def load_project(path: Path | str) -> Eprj3Project:
    """Load a full EasyEDA Pro .eprj3 folder project OR a single .epcb2/.esch2 file."""
    target = Path(path).resolve()
    if not target.exists():
        raise FileNotFoundError(f"工程路径不存在: {target}")

    # Allow passing either the folder or the *.eprj3 manifest file directly
    if target.is_file() and target.suffix.lower() == ".eprj3":
        root_dir = target.parent
    elif target.is_file():
        # Single record-stream file mode (.epcb2 / .esch2 / .ecfg / .evar / .epan2)
        sf = parse_source_file(target)
        project = Eprj3Project(root_path=target, name=target.stem, source_files=[sf])
        _extract_embedded_libraries(project, sf)
        for seg in sf.segments:
            if seg.deleted:
                continue
            if seg.doc_type == "PCB":
                project.pcbs.append(_extract_pcb_data(project, sf, seg))
            elif seg.doc_type == "SCH_PAGE":
                project.sheets.append(_extract_sch_sheet(project, sf, seg, "SingleSheet"))
            elif seg.doc_type == "SCH":
                for aid, atom in seg.live_atoms.items():
                    if atom.atom_type == "RULE" and isinstance(atom.data, dict):
                        project.sch_rules.append({"id": aid, "data": atom.data})
        _extract_variants(project, sf)
        return project
    else:
        root_dir = target

    # Folder project mode
    index: ProjectIndex | None = None
    manifest_files = sorted(root_dir.glob("*.eprj3"))
    proj_name = root_dir.name
    if manifest_files:
        mpath = manifest_files[0]
        raw_manifest, err = _safe_json_loads(mpath.read_text(encoding="utf-8", errors="replace"))
        if not err and isinstance(raw_manifest, dict):
            prof = raw_manifest.get("profile") if isinstance(raw_manifest.get("profile"), dict) else {}
            cfg = raw_manifest.get("config") if isinstance(raw_manifest.get("config"), dict) else {}
            proj_name = str(raw_manifest.get("name") or mpath.stem)
            index = ProjectIndex(
                name=proj_name,
                path=mpath,
                content=str(raw_manifest.get("content", "")),
                format_kind=str(raw_manifest.get("format", "folder")),
                boards=prof.get("boards", {}) if isinstance(prof.get("boards"), dict) else {},
                schematics=prof.get("schematics", {}) if isinstance(prof.get("schematics"), dict) else {},
                sheets=prof.get("sheets", {}) if isinstance(prof.get("sheets"), dict) else {},
                pcbs=prof.get("pcbs", {}) if isinstance(prof.get("pcbs"), dict) else {},
                panels=prof.get("panels", {}) if isinstance(prof.get("panels"), dict) else {},
                settings=cfg.get("settings", {}) if isinstance(cfg.get("settings"), dict) else {},
            )

    project = Eprj3Project(root_path=root_dir, name=proj_name, index=index)

    # Collect official .eprj3 record-stream files (sch/, pcb/, panel/, or root fallback)
    exts = {".esch2", ".epcb2", ".ecfg", ".evar", ".epan2"}
    discovered: list[Path] = []
    official_dirs = [root_dir / d for d in ("sch", "pcb", "panel") if (root_dir / d).is_dir()]
    if official_dirs:
        for sub in official_dirs:
            for p in sorted(sub.rglob("*")):
                if p.is_file() and p.suffix.lower() in exts:
                    discovered.append(p)
    else:
        for p in sorted(root_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in exts:
                discovered.append(p)

    # First pass: parse all files and index embedded libraries across the project
    parsed_files: list[SourceFile] = []
    for fpath in discovered:
        sf = parse_source_file(fpath)
        parsed_files.append(sf)
        project.source_files.append(sf)
        _extract_embedded_libraries(project, sf)

    # Second pass: extract schematics, PCBs, rules, and variants using full library index
    for sf in parsed_files:
        suffix = sf.path.suffix.lower()
        for seg in sf.segments:
            if seg.deleted:
                continue
            if seg.doc_type == "PCB":
                project.pcbs.append(_extract_pcb_data(project, sf, seg))
            elif seg.doc_type == "SCH_PAGE":
                sch_name = sf.path.parent.name
                project.sheets.append(_extract_sch_sheet(project, sf, seg, sch_name))
            elif seg.doc_type == "SCH":
                for aid, atom in seg.live_atoms.items():
                    if atom.atom_type == "RULE" and isinstance(atom.data, dict):
                        project.sch_rules.append({"id": aid, "data": atom.data})
        if suffix == ".evar":
            _extract_variants(project, sf)

    return project
