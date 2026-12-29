"""Offline EasyEDA Pro .eprj3 format, schema, and referential integrity validator.

Aligned with EasyEDA's official easyeda-format-skill validate-source.js rules.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .models import (
    CANVAS_FORBIDDEN_DOC_TYPES,
    CANVAS_REQUIRED_DOC_TYPES,
    STANDARD_LAYER_IDS,
    DocSegment,
    Eprj3Project,
    Finding,
    SourceFile,
)
from .parser import parse_source_file


HEX16_RE = re.compile(r"^[0-9a-f]{16}$")
# EasyEDA Pro v4.1.83+ Source APIs write tagged clients such as "<16hex>#api-source".
CLIENT_ID_RE = re.compile(r"^[0-9a-f]{16}(?:#[a-zA-Z0-9._-]+)?$")

NON_NEGATIVE_FIELDS = (
    "width",
    "height",
    "radius",
    "radiusX",
    "radiusY",
    "length",
    "holeDiameter",
    "viaDiameter",
    "strokeWidth",
    "fontSize",
    "thickness",
)


def _try_json_list(raw: str) -> list[Any] | None:
    if not raw.startswith("["):
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else None
    except Exception:
        return None


def validate_source_file_obj(sf: SourceFile, strict: bool = False) -> list[Finding]:
    """Validate an already-parsed SourceFile and return structured Findings."""
    findings: list[Finding] = []
    fname = sf.path.name

    for code, msg, line_no in sf.file_errors:
        findings.append(
            Finding(
                rule_id=f"FMT-{code}",
                severity="error",
                category="FORMAT",
                title=f"文件格式错误 ({code})",
                message=msg,
                file=f"{fname}:{line_no}",
            )
        )

    if sf.nul_padding_bytes > 0:
        findings.append(
            Finding(
                rule_id="FMT-NUL_PADDING",
                severity="error",
                category="FORMAT",
                title="文件尾部存在 NUL 截断填充字节",
                message=f"文件末尾检测到 {sf.nul_padding_bytes} 个 NUL (0x00) 字节，疑似写入或复制中断导致记录被截断。",
                file=fname,
                actual=f"{sf.nul_padding_bytes} bytes",
                limit="0 bytes",
                fix_hint="从完整备份恢复或截去损坏末尾记录后重新导出。",
            )
        )

    if sf.has_bom:
        findings.append(
            Finding(
                rule_id="FMT-BOM_DETECTED",
                severity="info",
                category="FORMAT",
                title="检测到 UTF-8 BOM 头",
                message="文件包含 UTF-8 BOM (EF BB BF)，建议写出 .eprj3 源码时使用无 BOM UTF-8。",
                file=fname,
            )
        )

    if sf.has_crlf:
        findings.append(
            Finding(
                rule_id="FMT-CRLF_DETECTED",
                severity="info",
                category="FORMAT",
                title="检测到 CRLF 行尾",
                message="官方 .eprj3 记录流协议规定行终止符为 LF ('|\\n')，建议统一转换为 LF。",
                file=fname,
            )
        )

    if sf.raw_newline_count > 0:
        findings.append(
            Finding(
                rule_id="FMT-RAW_NEWLINE_OR_GLUED",
                severity="warning",
                category="FORMAT",
                title="存在缺少 '|' 终止符的换行",
                message=f"检测到 {sf.raw_newline_count} 处未以 '|' 结尾的换行，可能导致相邻记录粘连或载荷未转义。",
                file=fname,
                actual=str(sf.raw_newline_count),
                limit="0",
            )
        )

    # Index segments by uuid and collect embedded libraries within this file
    docs_by_uuid: dict[str, DocSegment] = {}
    has_lib_docs = False
    has_footprint_docs = False
    footprint_pad_ids: set[str] = set()
    symbol_part_ids: set[str] = set()
    blob_hashes: set[str] = set()

    for seg in sf.segments:
        if seg.uuid:
            docs_by_uuid[seg.uuid] = seg
        if seg.deleted:
            continue
        if seg.doc_type in {"SYMBOL", "FOOTPRINT", "DEVICE"}:
            has_lib_docs = True
        if seg.doc_type == "FOOTPRINT":
            has_footprint_docs = True
            for aid, atom in seg.live_atoms.items():
                if atom.atom_type == "PAD":
                    footprint_pad_ids.add(aid)
        elif seg.doc_type == "SYMBOL":
            for aid, atom in seg.live_atoms.items():
                if atom.atom_type == "PART":
                    symbol_part_ids.add(aid)
        elif seg.doc_type == "BLOB":
            for aid, atom in seg.live_atoms.items():
                if atom.atom_type == "BLOB":
                    blob_hashes.add(aid)

    for seg in sf.segments:
        # 1. Raw record parse errors & META empty-payload crash guard
        for raw in seg.raw_records:
            if raw.parse_error:
                findings.append(
                    Finding(
                        rule_id="FMT-JSON_PARSE_ERROR",
                        severity="error",
                        category="FORMAT",
                        title="记录 JSON 解析失败",
                        message=f"第 {raw.line_no} 行记录 {raw.outer_type or '(unknown)'} 解析失败: {raw.parse_error}",
                        file=f"{fname}:{raw.line_no}",
                        atom_id=raw.atom_id,
                    )
                )
            if raw.outer_type == "META" and raw.deleted:
                findings.append(
                    Finding(
                        rule_id="FMT-META_EMPTY_PAYLOAD",
                        severity="error",
                        category="FORMAT",
                        title="META 记录严禁使用空载荷删除",
                        message="META 原子发空串会导致编辑器重放直接崩溃；删除文档必须使用 DELETE_DOC({\"isDelete\":true})。",
                        file=f"{fname}:{raw.line_no}",
                        atom_id=raw.atom_id,
                    )
                )

        # 2. DOCHEAD validation
        if not seg.doc_type:
            findings.append(
                Finding(
                    rule_id="FMT-INVALID_DOCHEAD",
                    severity="error",
                    category="FORMAT",
                    title="DOCHEAD 缺少 docType",
                    message=f"文档段 doc[{seg.index}] 缺少有效的 docType 字段。",
                    file=f"{fname}:{seg.start_line}",
                )
            )
        is_system_singleton = seg.doc_type in {"BLOB", "FONT"} and seg.uuid == seg.doc_type
        if seg.uuid and not is_system_singleton and not HEX16_RE.match(seg.uuid) and len(seg.uuid) != 32:
            findings.append(
                Finding(
                    rule_id="FMT-INVALID_UUID",
                    severity="warning",
                    category="FORMAT",
                    title="DOCHEAD uuid 格式非标准 16 位十六进制",
                    message=f"文档段 doc[{seg.index}] ({seg.doc_type}) 的 uuid='{seg.uuid}' 不符合 16 位小写十六进制规范。",
                    file=f"{fname}:{seg.start_line}",
                    actual=seg.uuid,
                    limit="16 lowercase hex chars",
                )
            )
        if seg.client and not CLIENT_ID_RE.match(seg.client):
            findings.append(
                Finding(
                    rule_id="FMT-INVALID_CLIENT",
                    severity="warning",
                    category="FORMAT",
                    title="DOCHEAD client 格式非标准 16 位十六进制",
                    message=f"文档段 doc[{seg.index}] ({seg.doc_type}) 的 client='{seg.client}' 不符合 16 位小写十六进制（或含 #tag）规范。",
                    file=f"{fname}:{seg.start_line}",
                    actual=seg.client,
                    limit="16 lowercase hex chars (optional #tag)",
                )
            )

        if seg.deleted:
            continue

        live = seg.live_atoms

        # 3. CANVAS presence / absence rule
        has_canvas = "CANVAS" in live
        if seg.doc_type in CANVAS_FORBIDDEN_DOC_TYPES and has_canvas:
            findings.append(
                Finding(
                    rule_id="FMT-CANVAS_FORBIDDEN",
                    severity="error",
                    category="FORMAT",
                    title=f"{seg.doc_type} 文档不应包含 CANVAS 原子",
                    message=f"文档类型 {seg.doc_type} 无画布概念，包含 CANVAS 行违反官方格式协议。",
                    file=f"{fname}:{live['CANVAS'].line_no}",
                    atom_id="CANVAS",
                )
            )
        elif seg.doc_type in CANVAS_REQUIRED_DOC_TYPES and not has_canvas and strict:
            findings.append(
                Finding(
                    rule_id="FMT-CANVAS_MISSING",
                    severity="warning",
                    category="FORMAT",
                    title=f"{seg.doc_type} 文档缺少 CANVAS 原子",
                    message=f"文档段 doc[{seg.index}] ({seg.doc_type}) 未包含 CANVAS 配置行。",
                    file=f"{fname}:{seg.start_line}",
                )
            )

        # 4. Cross-atom referential integrity & geometric sanity
        live_ids = set(live.keys())
        for aid, atom in live.items():
            data = atom.data
            if not isinstance(data, dict):
                continue
            t = atom.atom_type

            # Negative dimension checks (EasyEDA Pro SYMBOL ELLIPSE uses signed radiusX/Y for flipped arcs)
            for fld in NON_NEGATIVE_FIELDS:
                if seg.doc_type == "SYMBOL" and t == "ELLIPSE" and fld in {"radiusX", "radiusY"}:
                    continue
                val = data.get(fld)
                if isinstance(val, (int, float)) and val < 0:
                    findings.append(
                        Finding(
                            rule_id="FMT-GEOM_NEGATIVE",
                            severity="error",
                            category="FORMAT",
                            title=f"{t}.{fld} 为负值",
                            message=f"图元 {t} (id={aid}) 字段 {fld}={val} 不能为负数。",
                            file=f"{fname}:{atom.line_no}",
                            atom_id=aid,
                            actual=str(val),
                            limit=">= 0",
                        )
                    )

            # Degenerate RECT / ARC
            if t == "RECT":
                x1, y1, x2, y2 = data.get("dotX1"), data.get("dotY1"), data.get("dotX2"), data.get("dotY2")
                if all(isinstance(v, (int, float)) for v in (x1, y1, x2, y2)) and x1 == x2 and y1 == y2:
                    findings.append(
                        Finding(
                            rule_id="FMT-GEOM_DEGENERATE",
                            severity="error",
                            category="FORMAT",
                            title="RECT 矩形起点终点重合退化",
                            message=f"RECT (id={aid}) 起点 ({x1},{y1}) 与终点完全重合。",
                            file=f"{fname}:{atom.line_no}",
                            atom_id=aid,
                        )
                    )

            # Schematic rotation check (0/90/180/270)
            if seg.doc_type in {"SCH_PAGE", "SYMBOL", "SIMULATION"} and t in {"PIN", "COMPONENT"}:
                rot = data.get("rotation")
                if isinstance(rot, (int, float)) and (rot % 360) not in (0, 90, 180, 270):
                    findings.append(
                        Finding(
                            rule_id="FMT-GEOM_ROTATION",
                            severity="error",
                            category="FORMAT",
                            title=f"原理图 {t} 旋转角非法",
                            message=f"原理图图元 {t} (id={aid}) rotation={rot} 必须为 0/90/180/270。",
                            file=f"{fname}:{atom.line_no}",
                            atom_id=aid,
                            actual=str(rot),
                            limit="0 / 90 / 180 / 270",
                        )
                    )

            # PAD_NET -> COMPONENT & FOOTPRINT PAD reference check
            if t == "PAD_NET" and seg.doc_type in {"PCB", "FOOTPRINT"}:
                arr = _try_json_list(aid)
                if not arr or len(arr) < 4 or arr[0] != "PAD_NET":
                    findings.append(
                        Finding(
                            rule_id="FMT-REF_INVALID_SHAPE",
                            severity="warning",
                            category="FORMAT",
                            title="PAD_NET 键式 ID 格式异常",
                            message=f"PAD_NET id 应为 [\"PAD_NET\", compId, padNum, padId]，实际为 {aid}",
                            file=f"{fname}:{atom.line_no}",
                            atom_id=aid,
                        )
                    )
                else:
                    comp_ref = str(arr[1])
                    fp_pad_ref = str(arr[3])
                    if comp_ref not in live_ids:
                        findings.append(
                            Finding(
                                rule_id="FMT-REF_DANGLING",
                                severity="error",
                                category="FORMAT",
                                title="PAD_NET 引用了不存在的 COMPONENT",
                                message=f"PAD_NET ({aid}) 指向的元件 '{comp_ref}' 不在当前 PCB 存活原子中。",
                                file=f"{fname}:{atom.line_no}",
                                atom_id=aid,
                                fix_hint="删除元件时应同步删除关联的 PAD_NET 记录。",
                            )
                        )
                    elif has_footprint_docs and fp_pad_ref:
                        composite = f"{comp_ref}{fp_pad_ref}"
                        if fp_pad_ref not in footprint_pad_ids and composite not in live_ids:
                            findings.append(
                                Finding(
                                    rule_id="FMT-REF_DANGLING",
                                    severity="error",
                                    category="FORMAT",
                                    title="PAD_NET 引用了不存在的封装焊盘",
                                    message=f"PAD_NET ({aid}) 指向的封装内焊盘 '{fp_pad_ref}' 不存在于内嵌 FOOTPRINT 文档中。",
                                    file=f"{fname}:{atom.line_no}",
                                    atom_id=aid,
                                )
                            )

            # POURED -> POUR reference check
            if t == "POURED":
                arr = _try_json_list(aid)
                pour_ref = str(arr[1]) if (arr and len(arr) >= 2) else ""
                parent_pour = live.get(pour_ref)
                if not parent_pour or parent_pour.atom_type != "POUR":
                    findings.append(
                        Finding(
                            rule_id="FMT-REF_DANGLING",
                            severity="warning",
                            category="FORMAT",
                            title="POURED 引用了不存在的父 POUR 覆铜",
                            message=f"POURED ({aid}) 的父覆铜 '{pour_ref}' 不存在或已被删除。",
                            file=f"{fname}:{atom.line_no}",
                            atom_id=aid,
                        )
                    )

            # SCH LINE.lineGroup -> WIRE / BUS
            if t == "LINE" and seg.doc_type in {"SCH_PAGE", "SIMULATION"}:
                lg = data.get("lineGroup")
                if isinstance(lg, str) and lg and lg not in live_ids:
                    findings.append(
                        Finding(
                            rule_id="FMT-REF_DANGLING",
                            severity="error",
                            category="FORMAT",
                            title="原理图导线 LINE 引用了不存在的 lineGroup",
                            message=f"LINE (id={aid}) 的 lineGroup='{lg}' 未指向存活的 WIRE/BUS 原子。",
                            file=f"{fname}:{atom.line_no}",
                            atom_id=aid,
                        )
                    )

            # ATTR.parentId -> parent atom (skip empty parentId on SYMBOL defaults;
            # JLCEDA Pro v4.1.116+ pin overrides such as NO_CONNECT use "<compId>-<pinAtomId>")
            if t == "ATTR":
                pid = data.get("parentId")
                is_composite_pin_ref = (
                    isinstance(pid, str)
                    and "-" in pid
                    and pid.split("-", 1)[0] in live_ids
                )
                if isinstance(pid, str) and pid and pid not in live_ids and not is_composite_pin_ref:
                    findings.append(
                        Finding(
                            rule_id="FMT-REF_DANGLING",
                            severity="warning",
                            category="FORMAT",
                            title="ATTR 指向不存在的父图元",
                            message=f"ATTR (id={aid}, key={data.get('key')}) 的 parentId='{pid}' 不存在于当前文档。",
                            file=f"{fname}:{atom.line_no}",
                            atom_id=aid,
                        )
                    )
                # Library UUID references inside ATTR
                if has_lib_docs and seg.doc_type in {"PCB", "SCH_PAGE"}:
                    key = data.get("key")
                    val = data.get("value")
                    if isinstance(val, str) and HEX16_RE.match(val):
                        expected = {"Symbol": "SYMBOL", "Footprint": "FOOTPRINT", "Device": "DEVICE"}.get(str(key))
                        if expected and val != seg.uuid:
                            target_doc = docs_by_uuid.get(val)
                            if target_doc is None:
                                sev = "warning" if (key == "Symbol" and seg.doc_type == "PCB") else "error"
                                findings.append(
                                    Finding(
                                        rule_id="FMT-REF_DANGLING",
                                        severity=sev,
                                        category="FORMAT",
                                        title=f"缺少内嵌 {expected} 库文档",
                                        message=f"ATTR ({key}='{val}') 引用的 {expected} 文档不在当前文件内嵌库中。",
                                        file=f"{fname}:{atom.line_no}",
                                        atom_id=aid,
                                    )
                                )
                            elif target_doc.doc_type != expected:
                                findings.append(
                                    Finding(
                                        rule_id="FMT-REF_WRONG_TYPE",
                                        severity="warning",
                                        category="FORMAT",
                                        title="库文档类型不匹配",
                                        message=f"ATTR ({key}='{val}') 指向了 {target_doc.doc_type}，期望 {expected}。",
                                        file=f"{fname}:{atom.line_no}",
                                        atom_id=aid,
                                    )
                                )

            # PCB layerId existence check
            if seg.doc_type in {"PCB", "FOOTPRINT"} and isinstance(data.get("layerId"), int):
                lid = data["layerId"]
                if not (t == "PRIMITIVE" and lid == 0):
                    if lid not in STANDARD_LAYER_IDS and json.dumps(["LAYER", lid], separators=(",", ":")) not in live_ids:
                        findings.append(
                            Finding(
                                rule_id="FMT-REF_DANGLING",
                                severity="warning",
                                category="FORMAT",
                                title="引用了未定义的自定义层号",
                                message=f"图元 {t} (id={aid}) 使用了非标准 layerId={lid} 且缺少对应 LAYER 声明。",
                                file=f"{fname}:{atom.line_no}",
                                atom_id=aid,
                                layer_id=lid,
                            )
                        )

            # BLOB reference check
            if t == "OBJ":
                for fld in ("content", "path"):
                    v = data.get(fld)
                    if isinstance(v, str) and v.startswith("blob:"):
                        bhash = v[5:]
                        if bhash not in blob_hashes:
                            findings.append(
                                Finding(
                                    rule_id="FMT-REF_DANGLING",
                                    severity="error",
                                    category="FORMAT",
                                    title="引用的图片 BLOB 缺失",
                                    message=f"OBJ.{fld} 引用的 BLOB '{bhash}' 未随文档保存。",
                                    file=f"{fname}:{atom.line_no}",
                                    atom_id=aid,
                                )
                            )

    return findings


def validate_file(path: Path | str, strict: bool = False) -> list[Finding]:
    sf = parse_source_file(Path(path))
    return validate_source_file_obj(sf, strict=strict)


def validate_project(project: Eprj3Project, strict: bool = False) -> list[Finding]:
    """Validate every record-stream file in a loaded .eprj3 project."""
    findings: list[Finding] = []
    if project.root_path.is_dir() and project.index is None:
        findings.append(
            Finding(
                rule_id="FMT-MISSING_MANIFEST",
                severity="warning",
                category="FORMAT",
                title="工程根目录缺少 .eprj3 索引文件",
                message=f"目录 {project.root_path.name} 下未找到 *.eprj3 清单文件，嘉立创EDA专业版打开工程需要此索引文件。",
                file=str(project.root_path.name),
            )
        )
    for sf in project.source_files:
        findings.extend(validate_source_file_obj(sf, strict=strict))
    return findings
