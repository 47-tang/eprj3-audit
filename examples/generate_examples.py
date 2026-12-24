"""Generate 4 original, schema-valid EasyEDA Pro (.eprj3) benchmark projects + fault fixtures.

Run: PYTHONPATH=src python3 examples/generate_examples.py
All projects are 100% original synthetic designs strictly adhering to the EasyEDA Pro .eprj3 format.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from eprj3_audit.impedance import build_layer_phys_records  # noqa: E402


CLIENT_ID = "a1b2c3d4e5f60718"
EXAMPLES_DIR = ROOT / "examples"


def _rec(outer: dict, inner: dict | None) -> str:
    o = json.dumps(outer, separators=(",", ":"), ensure_ascii=False)
    if inner is None:
        return f"{o}|||\n"
    return f"{o}||{json.dumps(inner, separators=(',', ':'), ensure_ascii=False)}|\n"


def _dochead(doc_type: str, uuid: str, ticket: int = 1, client: str = CLIENT_ID) -> str:
    return _rec(
        {"type": "DOCHEAD", "ticket": ticket},
        {"docType": doc_type, "client": client, "uuid": uuid, "updateTime": 1798000000000, "version": "1798000000000"},
    )


def _pcb_canvas() -> str:
    return _rec(
        {"type": "CANVAS", "ticket": 1, "id": "CANVAS"},
        {
            "originX": 0, "originY": 0, "unit": "mil",
            "gridXSize": 5, "gridYSize": 5, "snapXSize": 5, "snapYSize": 5,
            "altSnapXSize": 1, "altSnapYSize": 1, "gridType": "GRID",
            "multiGridType": "NONE", "multiGridRatio": 5,
            "highlightValue": 0.5, "layerBrightness": "NORMAL",
        },
    )


def _sch_canvas() -> str:
    return _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0})


def _make_footprint_doc(uuid: str, title: str, pads: list[tuple[str, str, float, float, float, float, float, int]]) -> str:
    """pads: [(id, num, cx, cy, w, h, hole_dia, layerId)]"""
    lines = [
        _dochead("FOOTPRINT", uuid),
        _pcb_canvas(),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": title, "description": "", "tags": [], "source": ""}),
    ]
    tk = 3
    for pid, num, cx, cy, w, h, hole_d, lid in pads:
        lines.append(
            _rec(
                {"type": "PAD", "ticket": tk, "id": pid},
                {
                    "groupId": "", "layerId": lid, "locked": False, "zIndex": tk,
                    "netName": "", "num": num, "centerX": cx, "centerY": cy, "padAngle": 0,
                    "hole": {"holeType": "ROUND", "width": hole_d, "height": hole_d},
                    "defaultPad": {"padType": "RECT", "width": w, "height": h, "radius": 0},
                    "specialPad": [], "padOffsetX": 0, "padOffsetY": 0, "relativeAngle": 0,
                    "plated": True, "padType": "NORMAL",
                    "topSolderExpansion": None, "bottomSolderExpansion": None,
                    "topPasteExpansion": None, "bottomPasteExpansion": None,
                    "connectMode": None, "spokeSpace": None, "spokeWidth": None, "spokeAngle": None,
                    "padLen": 0, "propagationDelay": 0,
                },
            )
        )
        tk += 1
    return "".join(lines)


def _make_device_doc(uuid: str, title: str, lcsc: str, mfr: str, mpn: str, fp_title: str) -> str:
    attrs = {
        "Supplier Part": lcsc,
        "Manufacturer": mfr,
        "Manufacturer Part": mpn,
        "Supplier Footprint": fp_title,
        "LCSC Part Name": f"{title} {fp_title}",
    }
    return "".join([
        _dochead("DEVICE", uuid),
        _rec(
            {"type": "META", "ticket": 2, "id": "META"},
            {"title": title, "source": "", "tags": [title], "images": [], "attributes": attrs},
        ),
    ])


def _make_symbol_doc(uuid: str, title: str, pin_count: int) -> str:
    lines = [
        _dochead("SYMBOL", uuid),
        _sch_canvas(),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": title, "description": "", "tags": [], "source": "", "docType": 2}),
        _rec({"type": "PART", "ticket": 3, "id": f"{title}.1"}, {"title": f"{title}.1"}),
    ]
    tk = 4
    for i in range(pin_count):
        lines.append(
            _rec(
                {"type": "PIN", "ticket": tk, "id": f"p{i+1}"},
                {"partId": f"{title}.1", "groupId": "", "locked": False, "zIndex": tk, "display": True, "x": -30 if i % 2 == 0 else 30, "y": -20 * (i // 2), "length": 10, "rotation": 0 if i % 2 == 0 else 180, "color": None, "pinShape": "NONE"},
            )
        )
        tk += 1
    return "".join(lines)


def _write_manifest(proj_dir: Path, name: str, desc: str, sheets: list[tuple[str, str]], pcb_uuid: str) -> None:
    manifest = {
        "name": name,
        "content": desc,
        "format": "folder",
        "ticket": 1,
        "g_ticket": 1,
        "profile": {
            "boards": {"b000000000000001": {"uuid": "b000000000000001", "title": "Board1", "zIndex": 1}},
            "schematics": {"s000000000000001": {"uuid": "s000000000000001", "name": "Schematic1", "board": "b000000000000001"}},
            "sheets": {
                suuid: {"uuid": suuid, "title": stitle, "schematic_uuid": "s000000000000001", "zIndex": idx + 1}
                for idx, (suuid, stitle) in enumerate(sheets)
            },
            "pcbs": {pcb_uuid: {"uuid": pcb_uuid, "title": "PCB1", "board": "b000000000000001"}},
            "panels": {},
        },
        "config": {"defaultSheet": sheets[0][0], "settings": {}},
    }
    (proj_dir / f"{name}.eprj3").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# Shared library definitions (clean 16-hex UUIDs)
LIB_FPS = {
    "R0603": ("f000000000000001", [("e1", "1", -30, 0, 32, 36, 0, 1), ("e2", "2", 30, 0, 32, 36, 0, 1)]),
    "C0603": ("f000000000000002", [("e1", "1", -30, 0, 32, 36, 0, 1), ("e2", "2", 30, 0, 32, 36, 0, 1)]),
    "C0805": ("f000000000000003", [("e1", "1", -40, 0, 44, 52, 0, 1), ("e2", "2", 40, 0, 44, 52, 0, 1)]),
    "SOT-23-5": (
        "f000000000000004",
        [
            ("e1", "1", -37, 45, 24, 42, 0, 1),
            ("e2", "2", 0, 45, 24, 42, 0, 1),
            ("e3", "3", 37, 45, 24, 42, 0, 1),
            ("e4", "4", 37, -45, 24, 42, 0, 1),
            ("e5", "5", -37, -45, 24, 42, 0, 1),
        ],
    ),
    "SOT-223": (
        "f000000000000005",
        [
            ("e1", "1", -90, -120, 44, 72, 0, 1),
            ("e2", "2", 0, -120, 44, 72, 0, 1),
            ("e3", "3", 90, -120, 44, 72, 0, 1),
            ("e4", "4", 0, 120, 130, 72, 0, 1),
        ],
    ),
    "USB-C-16P": (
        "f000000000000006",
        [
            ("e1", "VBUS", -100, 90, 26, 48, 0, 1),
            ("e2", "GND", -60, 90, 26, 48, 0, 1),
            ("e3", "DP", -20, 90, 18, 48, 0, 1),
            ("e4", "DM", 20, 90, 18, 48, 0, 1),
            ("e5", "CC1", 60, 90, 20, 48, 0, 1),
            ("e6", "CC2", 100, 90, 20, 48, 0, 1),
        ],
    ),
    "MICRO-USB": (
        "f000000000000007",
        [
            ("e1", "VBUS", -60, 80, 20, 50, 0, 1),
            ("e2", "DM", -30, 80, 18, 50, 0, 1),
            ("e3", "DP", 0, 80, 18, 50, 0, 1),
            ("e4", "ID", 30, 80, 18, 50, 0, 1),
            ("e5", "GND", 60, 80, 20, 50, 0, 1),
        ],
    ),
    "ESP32-C3-MINI": (
        "f000000000000008",
        [
            ("e1", "GND", -240, 180, 32, 24, 0, 1),
            ("e2", "3V3", -240, 120, 32, 24, 0, 1),
            ("e3", "EN", -240, 60, 32, 24, 0, 1),
            ("e4", "USB_DM", -240, 0, 32, 24, 0, 1),
            ("e5", "USB_DP", -240, -60, 32, 24, 0, 1),
            ("e6", "I2C_SDA", 240, 120, 32, 24, 0, 1),
            ("e7", "I2C_SCL", 240, 60, 32, 24, 0, 1),
            ("e8", "SPI_SCK", 240, 0, 32, 24, 0, 1),
            ("e9", "UART_TX", 240, -60, 32, 24, 0, 1),
            ("e10", "LED_DRV", 240, -120, 32, 24, 0, 1),
        ],
    ),
    "LGA-8-BME280": (
        "f000000000000009",
        [
            ("e1", "3V3", -45, 45, 22, 22, 0, 1),
            ("e2", "GND", -45, -45, 22, 22, 0, 1),
            ("e3", "SDA", 45, 45, 22, 22, 0, 1),
            ("e4", "SCL", 45, -45, 22, 22, 0, 1),
        ],
    ),
    "SOT-23-6": (
        "f00000000000000a",
        [
            ("e1", "1", -37, 45, 22, 40, 0, 1),
            ("e2", "2", 0, 45, 22, 40, 0, 1),
            ("e3", "3", 37, 45, 22, 40, 0, 1),
            ("e4", "4", 37, -45, 22, 40, 0, 1),
            ("e5", "5", 0, -45, 22, 40, 0, 1),
            ("e6", "6", -37, -45, 22, 40, 0, 1),
        ],
    ),
    "HDR-1x4-2.54": (
        "f00000000000000b",
        [
            ("e1", "1", -150, 0, 66, 66, 40, 12),
            ("e2", "2", -50, 0, 66, 66, 40, 12),
            ("e3", "3", 50, 0, 66, 66, 40, 12),
            ("e4", "4", 150, 0, 66, 66, 40, 12),
        ],
    ),
}

LIB_DEVICES = {
    "ESP32-C3-MINI-1": ("d000000000000001", "C2838502", "Espressif", "ESP32-C3-MINI-1-N4", "ESP32-C3-MINI"),
    "USB-C-16P": ("d000000000000002", "C165948", "Korean Hroparts", "TYPE-C-31-M-12", "USB-C-16P"),
    "ME6211C33": ("d000000000000003", "C82942", "MICRONE", "ME6211C33M5G-N", "SOT-23-5"),
    "BME280": ("d000000000000004", "C92489", "Bosch", "BME280", "LGA-8-BME280"),
    "R-10k-0603": ("d000000000000005", "C25804", "UNI-ROYAL", "0603WAF1002T5E", "R0603"),
    "R-5.1k-0603": ("d000000000000006", "C23186", "UNI-ROYAL", "0603WAF5101T5E", "R0603"),
    "C-100nF-0603": ("d000000000000007", "C14663", "YAGEO", "CC0603KRX7R9BB104", "C0603"),
    "C-10uF-0805": ("d000000000000008", "C15850", "Samsung", "CL21A106KAYNNNE", "C0805"),
    "USBLC6-2SC6": ("d000000000000009", "C7519", "STMicroelectronics", "USBLC6-2SC6", "SOT-23-6"),
    "LED-RED-0603": ("d00000000000000a", "C2286", "Hubei KENTO", "KT-0603R", "R0603"),
    "HDR-SWD-4P": ("d00000000000000b", "C492401", "Ckmtw", "B-2100S04P-A110", "HDR-1x4-2.54"),
    "AMS1117-3.3": ("d00000000000000c", "C6186", "AMS", "AMS1117-3.3", "SOT-223"),
    "MICRO-USB-5P": ("d00000000000000d", "C404969", "SHOU HAN", "MICRO-USB-5P", "MICRO-USB"),
    "R-UNMATCHED": ("d00000000000000e", "", "Generic", "R_0603_4K7", "R0603"),
}


def _emit_libs(dev_keys: list[str]) -> str:
    blocks: list[str] = []
    used_fps: set[str] = set()
    for dk in dev_keys:
        duuid, lcsc, mfr, mpn, fp_name = LIB_DEVICES[dk]
        used_fps.add(fp_name)
        blocks.append(_make_device_doc(duuid, dk, lcsc, mfr, mpn, fp_name))
        sym_uuid = "e" + duuid[1:]
        blocks.append(_make_symbol_doc(sym_uuid, dk, len(LIB_FPS[fp_name][1])))
    for fp_name in sorted(used_fps):
        fuuid, pads = LIB_FPS[fp_name]
        blocks.append(_make_footprint_doc(fuuid, fp_name, pads))
    return "".join(blocks)


def _build_sch_page(
    sheet_uuid: str,
    title: str,
    comps: list[tuple[str, str, str, float, float]],  # (cid, designator, dev_key, x, y)
    wire_nets: list[str],
) -> str:
    dev_keys = sorted({dk for _, _, dk, _, _ in comps})
    lines = [
        _emit_libs(dev_keys),
        _dochead("SCH_PAGE", sheet_uuid),
        _sch_canvas(),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"schematic": "s000000000000001", "title": title, "source": "", "zIndex": 1}),
    ]
    tk = 10
    for cid, des, dk, x, y in comps:
        duuid, _, _, _, fp_name = LIB_DEVICES[dk]
        fuuid = LIB_FPS[fp_name][0]
        suuid = "e" + duuid[1:]
        lines.append(
            _rec(
                {"type": "COMPONENT", "ticket": tk, "id": cid},
                {
                    "groupId": "", "zIndex": tk, "partId": f"{dk}.1",
                    "x": x, "y": y, "rotation": 0, "isMirror": False,
                    "attrs": {"DeviceName": json.dumps({"name": dk, "uuid": duuid, "source": ""})},
                },
            )
        )
        tk += 1
        for k, v in (
            ("Designator", des),
            ("Device", duuid),
            ("Footprint", fuuid),
            ("Symbol", suuid),
            ("Unique ID", f"gge_{des}"),
            ("Add into BOM", "yes"),
            ("Convert to PCB", "yes"),
            ("Name", dk),
        ):
            lines.append(
                _rec(
                    {"type": "ATTR", "ticket": tk, "id": f"{cid}_{k.replace(' ', '_')}"},
                    {
                        "zIndex": tk, "parentId": cid, "key": k, "value": v,
                        "keyVisible": False, "valueVisible": k == "Designator",
                        "x": x, "y": y + 20, "rotation": 0, "color": None, "fillColor": None,
                        "fontFamily": None, "fontSize": 10, "underline": False, "italic": False,
                        "fontWeight": False, "align": "LEFT_BOTTOM",
                    },
                )
            )
            tk += 1

    # Add named schematic wires
    for idx, net in enumerate(wire_nets):
        wid = f"w{idx+1:015x}"
        wx = 100 + idx * 80
        lines.append(_rec({"type": "WIRE", "ticket": tk, "id": wid}, {"zIndex": tk}))
        tk += 1
        lines.append(
            _rec(
                {"type": "LINE", "ticket": tk, "id": f"wl{idx+1:014x}"},
                {"lineGroup": wid, "startX": wx, "startY": 100, "endX": wx + 60, "endY": 100, "strokeColor": None, "strokeStyle": None, "fillColor": None, "strokeWidth": None, "fillStyle": None},
            )
        )
        tk += 1
        lines.append(
            _rec(
                {"type": "ATTR", "ticket": tk, "id": f"wa{idx+1:014x}"},
                {"zIndex": tk, "parentId": wid, "key": "NET", "value": net, "keyVisible": False, "valueVisible": True, "x": wx + 20, "y": 105, "rotation": 0, "color": None, "fillColor": None, "fontFamily": None, "fontSize": 10, "underline": False, "italic": False, "fontWeight": False, "align": "LEFT_BOTTOM"},
            )
        )
        tk += 1
    return "".join(lines)


def _build_pcb_doc(
    pcb_uuid: str,
    width_mil: float,
    height_mil: float,
    copper_layers: list[int],
    stackup_name: str | None,
    comps: list[tuple[str, str, str, float, float, float, int, dict[str, str]]],
    tracks: list[tuple[str, int, str, float, float, float, float, float]],
    vias: list[tuple[str, str, float, float, float, float]],
    silks: list[tuple[str, int, float, float, str, float, float]],
    pours: list[tuple[str, str, int, str]],
    extra_history_lines: int = 0,
    broken_2layer_phys: bool = False,
) -> str:
    dev_keys = sorted({dk for _, _, dk, _, _, _, _, _ in comps})
    lines = [
        _emit_libs(dev_keys),
        _dochead("PCB", pcb_uuid),
        _pcb_canvas(),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"board": "b000000000000001", "parent": "", "title": "PCB1", "source": "", "zIndex": 1}),
    ]
    tk = 10
    # Active layers
    base_layers = [(1, "TOP", "Top Layer"), (2, "BOTTOM", "Bottom Layer"), (3, "TOP_SILK", "Top Silkscreen"), (4, "BOT_SILK", "Bottom Silkscreen"), (11, "OUTLINE", "Board Outline"), (12, "MULTI", "Multi-Layer")]
    for lid in copper_layers:
        if lid not in (1, 2):
            base_layers.append((lid, "SIGNAL", f"Inner{lid - 14}"))
    for lid, ltype, lname in base_layers:
        lines.append(
            _rec(
                {"type": "LAYER", "ticket": tk, "id": json.dumps(["LAYER", lid], separators=(",", ":"))},
                {"layerId": lid, "layerType": ltype, "layerName": lname, "use": True, "show": True, "locked": False, "activeColor": "#ff0000", "activateTransparency": 1, "inactiveColor": "#7f0000", "inactiveTransparency": 0.5},
            )
        )
        tk += 1

    # Physical stackup
    if broken_2layer_phys:
        for line in build_layer_phys_records("JLC02161H", start_ticket=tk):
            lines.append(line)
            tk += 1
    elif stackup_name:
        for line in build_layer_phys_records(stackup_name, start_ticket=tk):
            lines.append(line)
            tk += 1

    # Board outline
    lines.append(
        _rec(
            {"type": "POLY", "ticket": tk, "id": "outline000000001"},
            {"groupId": "", "layerId": 11, "locked": False, "zIndex": 1, "netName": "", "width": 10, "path": ["R", 0, 0, width_mil, height_mil, 0, 80], "polyType": "NORMAL"},
        )
    )
    tk += 1

    # Optional realistic CRDT edit history (older lower-ticket drafts superseded by final tickets)
    for h in range(extra_history_lines):
        if tracks:
            tid, lid, net, x1, y1, x2, y2, w = tracks[h % len(tracks)]
            lines.append(
                _rec(
                    {"type": "LINE", "ticket": tk, "id": tid},
                    {"groupId": "", "layerId": lid, "locked": False, "zIndex": 1, "netName": net, "startX": x1 + 5, "startY": y1 - 5, "endX": x2 + 5, "endY": y2 - 5, "width": w},
                )
            )
            tk += 1

    # Nets
    all_nets = sorted(
        {net for _, _, net, *_ in tracks if net}
        | {net for _, net, *_ in vias if net}
        | {net for *_, pmap in comps for net in pmap.values() if net}
    )
    for net in all_nets:
        lines.append(
            _rec(
                {"type": "NET", "ticket": tk, "id": json.dumps(["NET", net], separators=(",", ":"))},
                {"netType": None, "specialColor": None, "retLine": True, "differentialName": None, "isPositiveNet": False, "equalLengthGroupName": None},
            )
        )
        tk += 1

    # Components + Designator/Footprint ATTRs + PAD_NETs
    for cid, des, dk, x, y, angle, lid, pad_net_map in comps:
        duuid, _, _, _, fp_name = LIB_DEVICES[dk]
        fuuid, fp_pads = LIB_FPS[fp_name]
        lines.append(
            _rec(
                {"type": "COMPONENT", "ticket": tk, "id": cid},
                {
                    "groupId": "", "layerId": lid, "locked": False, "zIndex": tk,
                    "x": x, "y": y, "angle": angle, "footprintPrimitives": True,
                    "attrs": {
                        "Unique ID": f"gge_{des}",
                        "DeviceName": json.dumps({"name": dk, "uuid": duuid, "source": ""}),
                    },
                },
            )
        )
        tk += 1
        silk_layer = 3 if lid == 1 else 4
        lines.append(
            _rec(
                {"type": "ATTR", "ticket": tk, "id": f"{cid}e90"},
                {
                    "locked": False, "zIndex": tk, "layerId": silk_layer, "parentId": cid,
                    "x": x, "y": y + 70, "key": "Designator", "value": des,
                    "keyVisible": False, "valueVisible": True,
                    "fontFamily": "default", "fontSize": 38, "strokeWidth": 6,
                    "bold": False, "italic": False, "origin": "CENTER_MIDDLE",
                    "angle": 0, "reverse": False, "expansion": 0, "mirror": False,
                },
            )
        )
        tk += 1
        lines.append(
            _rec(
                {"type": "ATTR", "ticket": tk, "id": f"{cid}e91"},
                {
                    "locked": False, "zIndex": tk, "layerId": silk_layer, "parentId": cid,
                    "x": None, "y": None, "key": "Footprint", "value": fuuid,
                    "keyVisible": False, "valueVisible": False,
                    "fontFamily": "default", "fontSize": 38, "strokeWidth": 6,
                    "bold": False, "italic": False, "origin": "LEFT_BOTTOM",
                    "angle": 0, "reverse": False, "expansion": 0, "mirror": False,
                },
            )
        )
        tk += 1
        for fpid, pnum, *_ in fp_pads:
            pnet = pad_net_map.get(pnum, "")
            if pnet:
                lines.append(
                    _rec(
                        {"type": "PAD_NET", "ticket": tk, "id": json.dumps(["PAD_NET", cid, pnum, fpid], separators=(",", ":"))},
                        {"padNet": pnet, "padLen": None, "propagationDelay": None, "attrsMap": {}},
                    )
                )
                tk += 1

    # Final live copper tracks (higher ticket overrides any history drafts)
    for tid, lid, net, x1, y1, x2, y2, w in tracks:
        lines.append(
            _rec(
                {"type": "LINE", "ticket": tk, "id": tid},
                {"groupId": "", "layerId": lid, "locked": False, "zIndex": tk, "netName": net, "startX": x1, "startY": y1, "endX": x2, "endY": y2, "width": w},
            )
        )
        tk += 1

    # Vias
    for vid, net, x, y, hole_d, via_d in vias:
        lines.append(
            _rec(
                {"type": "VIA", "ticket": tk, "id": vid},
                {"groupId": "", "netName": net, "ruleName": "", "centerX": x, "centerY": y, "holeDiameter": hole_d, "viaDiameter": via_d, "viaType": "NORMAL", "locked": False, "unusedInnerLayers": [], "propagationDelay": 0},
            )
        )
        tk += 1

    # Pours
    for pid, pname, lid, net in pours:
        lines.append(
            _rec(
                {"type": "POUR", "ticket": tk, "id": pid},
                {"groupId": "", "layerId": lid, "locked": False, "zIndex": tk, "netName": net, "width": 8, "name": pname, "order": 1, "path": [["R", 20, -20, width_mil - 40, height_mil - 40, 0, 0]], "pourType": {"pourType": "SOLID", "fineness": 8}, "keepIsland": False},
            )
        )
        tk += 1

    # Silkscreen STRINGs
    for sid, lid, x, y, txt, fs, sw in silks:
        lines.append(
            _rec(
                {"type": "STRING", "ticket": tk, "id": sid},
                {"groupId": "", "layerId": lid, "locked": False, "zIndex": tk, "x": x, "y": y, "text": txt, "fontFamily": "default", "fontSize": fs, "strokeWidth": sw, "bold": False, "italic": False, "origin": "CENTER_MIDDLE", "angle": 0, "reverse": False, "expansion": 0, "mirror": False},
            )
        )
        tk += 1

    return "".join(lines)


def _write_ecfg(path: Path) -> None:
    lines = [
        _dochead("SCH", "s000000000000001"),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"board": "b000000000000001", "title": "Schematic1", "source": "", "zIndex": 1}),
        _rec({"type": "RULE", "ticket": 3, "id": '["RULE","ERC","DEFAULT"]'}, {"ruleState": "DEFAULT", "ruleContext": {"floatingNet": "WARNING", "unconnectedPin": "ERROR"}}),
    ]
    path.write_text("".join(lines), encoding="utf-8")


def _reset_dir(d: Path) -> None:
    if d.exists():
        shutil.rmtree(d)
    (d / "sch" / "Schematic1").mkdir(parents=True)
    (d / "pcb").mkdir(parents=True)


def generate_case1() -> None:
    """Case 1: Clean 4-layer ESP32-C3 + USB-C + BME280 sensor board (0 errors, 90Ω USB diff PASS)."""
    d = EXAMPLES_DIR / "case1_esp32_usbc_4layer"
    _reset_dir(d)
    pcb_uuid = "1100000000000001"
    sh_uuid = "1200000000000001"
    _write_manifest(d, "case1_esp32_usbc_4layer", "4-layer ESP32-C3 USB-C IoT Sensor Reference Board (JLC04161H-3313)", [(sh_uuid, "P1")], pcb_uuid)
    _write_ecfg(d / "sch" / "Schematic1" / "Schematic1.ecfg")

    comps = [
        ("c000000000000001", "U1", "ESP32-C3-MINI-1", 1250, -780, 0, 1, {"GND": "GND", "3V3": "3V3", "EN": "EN", "USB_DM": "USB_DM", "USB_DP": "USB_DP", "I2C_SDA": "I2C_SDA", "I2C_SCL": "I2C_SCL", "SPI_SCK": "SPI_SCK", "UART_TX": "UART_TX", "LED_DRV": "LED_DRV"}),
        ("c000000000000002", "J1", "USB-C-16P", 220, -780, -90, 1, {"VBUS": "VBUS", "GND": "GND", "DP": "USB_DP", "DM": "USB_DM", "CC1": "CC1", "CC2": "CC2"}),
        ("c000000000000003", "U2", "ME6211C33", 580, -340, 0, 1, {"1": "VBUS", "2": "GND", "3": "VBUS", "4": "3V3", "5": "3V3"}),
        ("c000000000000004", "U3", "USBLC6-2SC6", 540, -780, 0, 1, {"1": "USB_DP", "2": "GND", "3": "USB_DM", "4": "USB_DM", "5": "VBUS", "6": "USB_DP"}),
        ("c000000000000005", "U4", "BME280", 1900, -520, 0, 1, {"3V3": "3V3", "GND": "GND", "SDA": "I2C_SDA", "SCL": "I2C_SCL"}),
        ("c000000000000006", "R1", "R-5.1k-0603", 400, -1080, 0, 1, {"1": "CC1", "2": "GND"}),
        ("c000000000000007", "R2", "R-5.1k-0603", 400, -1200, 0, 1, {"1": "CC2", "2": "GND"}),
        ("c000000000000008", "R3", "R-10k-0603", 1680, -400, 0, 1, {"1": "3V3", "2": "I2C_SDA"}),
        ("c000000000000009", "R4", "R-10k-0603", 1680, -520, 0, 1, {"1": "3V3", "2": "I2C_SCL"}),
        ("c00000000000000a", "R5", "R-10k-0603", 920, -420, 0, 1, {"1": "3V3", "2": "EN"}),
        ("c00000000000000b", "C1", "C-10uF-0805", 420, -340, 0, 1, {"1": "VBUS", "2": "GND"}),
        ("c00000000000000c", "C2", "C-10uF-0805", 760, -340, 0, 1, {"1": "3V3", "2": "GND"}),
        ("c00000000000000d", "C3", "C-100nF-0603", 920, -640, 0, 1, {"1": "3V3", "2": "GND"}),
        ("c00000000000000e", "C4", "C-100nF-0603", 1900, -340, 0, 1, {"1": "3V3", "2": "GND"}),
        ("c00000000000000f", "D1", "LED-RED-0603", 1900, -1080, 0, 1, {"1": "LED_DRV", "2": "GND"}),
        ("c000000000000010", "J2", "HDR-SWD-4P", 1850, -1350, 0, 1, {"1": "3V3", "2": "UART_TX", "3": "SPI_SCK", "4": "GND"}),
    ]

    sch_comps = [(cid, des, dk, 150 + (i % 4) * 200, 600 - (i // 4) * 140) for i, (cid, des, dk, *_) in enumerate(comps)]
    wire_nets = ["VBUS", "3V3", "GND", "USB_DP", "USB_DM", "I2C_SDA", "I2C_SCL", "SPI_SCK", "UART_TX", "EN", "LED_DRV", "CC1", "CC2"]
    (d / "sch" / "Schematic1" / "P1.esch2").write_text(_build_sch_page(sh_uuid, "P1", sch_comps, wire_nets), encoding="utf-8")

    # Clean, well-spaced non-crossing routing (5.5 mil for 90Ω USB diff pair on 3313, 6.5 mil for 50Ω SPI_SCK, 16 mil power)
    tracks = [
        ("t000000000000001", 1, "VBUS", 310, -640, 310, -340, 16.0),
        ("t000000000000002", 1, "VBUS", 310, -340, 543, -340, 16.0),
        ("t000000000000003", 1, "3V3", 617, -340, 760, -340, 16.0),
        ("t000000000000004", 1, "3V3", 760, -340, 760, -640, 12.0),
        ("t000000000000013", 1, "3V3", 760, -640, 1010, -640, 12.0),
        # Clean parallel non-crossing USB 90-ohm differential pair (10.5 mil center-to-center -> 5.0 mil edge gap)
        ("t000000000000005", 1, "USB_DP", 310, -810, 503, -810, 5.5),
        ("t000000000000006", 1, "USB_DP", 577, -840, 1010, -840, 5.5),
        ("t000000000000007", 1, "USB_DM", 310, -780, 503, -780, 5.5),
        ("t000000000000008", 1, "USB_DM", 577, -780, 1010, -780, 5.5),
        ("t000000000000009", 1, "I2C_SDA", 1490, -660, 1620, -400, 8.0),
        ("t00000000000000a", 1, "I2C_SDA", 1710, -400, 1945, -475, 8.0),
        ("t00000000000000b", 1, "I2C_SCL", 1490, -720, 1650, -520, 8.0),
        ("t00000000000000c", 1, "I2C_SCL", 1710, -520, 1945, -565, 8.0),
        ("t00000000000000d", 2, "SPI_SCK", 1490, -780, 1900, -1350, 6.5),
        ("t00000000000000e", 2, "UART_TX", 1490, -860, 1800, -1350, 8.0),
        ("t00000000000000f", 1, "LED_DRV", 1490, -900, 1870, -1080, 8.0),
        ("t000000000000010", 2, "EN", 950, -420, 950, -720, 8.0),
        ("t000000000000014", 2, "EN", 950, -720, 1010, -720, 8.0),
        ("t000000000000011", 1, "CC1", 310, -900, 370, -1080, 8.0),
        ("t000000000000012", 1, "CC2", 310, -980, 370, -1200, 8.0),
    ]
    vias = [
        ("v000000000000001", "GND", 520, -460, 12.0, 22.0),
        ("v000000000000002", "GND", 920, -740, 12.0, 22.0),
        ("v000000000000003", "GND", 1250, -1080, 12.0, 22.0),
        ("v000000000000004", "3V3", 860, -340, 12.0, 22.0),
        ("v000000000000005", "3V3", 1800, -340, 12.0, 22.0),
        ("v000000000000006", "SPI_SCK", 1560, -780, 12.0, 22.0),
        ("v000000000000007", "UART_TX", 1560, -840, 12.0, 22.0),
    ]
    silks = [
        ("s000000000000001", 3, 1200, -140, "ESP32-C3 SENSOR V1.0", 48.0, 7.0),
        ("s000000000000002", 3, 1850, -1460, "3V3 TX SCK GND", 36.0, 6.0),
    ]
    pours = [
        ("p000000000000001", "GND_IN1", 15, "GND"),
        ("p000000000000002", "PWR_IN2", 16, "3V3"),
    ]
    pcb_text = _build_pcb_doc(
        pcb_uuid, 2362.0, 1575.0, [1, 2, 15, 16], "JLC04161H-3313",
        comps, tracks, vias, silks, pours, extra_history_lines=40,
    )
    (d / "pcb" / "PCB1.epcb2").write_text(pcb_text, encoding="utf-8")


def generate_case2() -> None:
    """Case 2: 4-layer board with 8 injected real-world DFM/ERC/BOM/Stackup defects."""
    d = EXAMPLES_DIR / "case2_dfm_defects_board"
    _reset_dir(d)
    pcb_uuid = "2100000000000001"
    sh_uuid = "2200000000000001"
    _write_manifest(d, "case2_dfm_defects_board", "4-layer Controller with 8 Injected JLCPCB DFM/ERC/BOM/Stackup Defects", [(sh_uuid, "P1")], pcb_uuid)
    _write_ecfg(d / "sch" / "Schematic1" / "Schematic1.ecfg")

    # Note: R4 uses R-UNMATCHED (missing LCSC Part -> BOM-001); C5 exists in SCH only (-> ERC-002)
    pcb_comps = [
        ("c200000000000001", "U1", "ESP32-C3-MINI-1", 1180, -740, 0, 1, {"GND": "GND", "3V3": "3V3", "USB_DM": "USB_DM", "USB_DP": "USB_DP", "I2C_SDA": "I2C_SDA", "I2C_SCL": "I2C_SCL"}),
        ("c200000000000002", "J1", "USB-C-16P", 220, -740, -90, 1, {"VBUS": "VBUS", "GND": "GND", "DP": "USB_DP", "DM": "USB_DM"}),
        ("c200000000000003", "U2", "ME6211C33", 560, -340, 0, 1, {"1": "VBUS", "2": "GND", "3": "VBUS", "4": "3V3", "5": "3V3"}),
        ("c200000000000004", "U4", "BME280", 1840, -560, 0, 1, {"3V3": "3V3", "GND": "GND", "SDA": "I2C_SDA", "SCL": "I2C_SCL"}),
        ("c200000000000005", "R3", "R-10k-0603", 1620, -400, 0, 1, {"1": "3V3", "2": "I2C_SDA"}),
        ("c200000000000006", "R4", "R-UNMATCHED", 1620, -520, 0, 1, {"1": "3V3", "2": "I2C_SCL"}),
        ("c200000000000007", "C1", "C-10uF-0805", 400, -340, 0, 1, {"1": "VBUS", "2": "GND"}),
        ("c200000000000008", "C2", "C-10uF-0805", 740, -340, 0, 1, {"1": "3V3", "2": "GND"}),
    ]
    sch_comps = [(cid, des, dk, 150 + (i % 4) * 200, 600 - (i // 4) * 140) for i, (cid, des, dk, *_) in enumerate(pcb_comps)]
    # Defect 7 (ERC-002): C5 present in SCH, missing in PCB
    sch_comps.append(("c200000000000009", "C5", "C-100nF-0603", 950, 460))
    (d / "sch" / "Schematic1" / "P1.esch2").write_text(
        _build_sch_page(sh_uuid, "P1", sch_comps, ["VBUS", "3V3", "GND", "USB_DP", "USB_DM", "I2C_SDA", "I2C_SCL"]),
        encoding="utf-8",
    )

    tracks = [
        # Defect 1 (DFM-001): 3.0 mil trace (< 3.5 mil 4L limit) -> auto-fixable!
        ("t200000000000001", 1, "USB_DP", 310, -760, 940, -800, 3.0),
        ("t200000000000002", 1, "USB_DM", 310, -720, 940, -740, 3.0),
        # Defect 3 (DFM-005): track only 4 mil from top edge y=0 (center y=-8, width 8 -> edge dist 4 mil < 11.81 mil)
        ("t200000000000003", 1, "VBUS", 350, -8, 900, -8, 8.0),
        # Defect 4 (DFM-006): parallel different-net tracks only 2.0 mil edge gap apart (centers 8 mil apart, w=6+6)
        ("t200000000000004", 1, "I2C_SDA", 1420, -620, 1780, -620, 6.0),
        ("t200000000000005", 1, "I2C_SCL", 1420, -628, 1780, -628, 6.0),
        # Clean power traces
        ("t200000000000006", 1, "3V3", 600, -340, 940, -620, 14.0),
        ("t200000000000007", 2, "GND", 400, -500, 1180, -500, 16.0),
    ]
    vias = [
        # Defect 2 (DFM-002/003/004): tiny drill 6.0 mil, pad 9.0 mil -> 1.5 mil annular ring -> auto-fixable!
        ("v200000000000001", "GND", 700, -600, 6.0, 9.0),
        ("v200000000000002", "3V3", 820, -480, 7.0, 13.0),
        ("v200000000000003", "GND", 1400, -900, 12.0, 22.0),
    ]
    silks = [
        # Defect 5 (DFM-007): undersized silkscreen stroke=4, font=22 -> auto-fixable!
        ("s200000000000001", 3, 1150, -140, "DEFECT DEMO V0.1", 22.0, 4.0),
        ("s200000000000002", 3, 1620, -640, "I2C BUS", 24.0, 4.0),
    ]
    pours = [("p200000000000001", "GND_IN1", 15, "GND")]
    # Defect 6 (DFM-010): 4 active copper layers, but broken_2layer_phys=True -> auto-fixable!
    pcb_text = _build_pcb_doc(
        pcb_uuid, 2200.0, 1400.0, [1, 2, 15, 16], None,
        pcb_comps, tracks, vias, silks, pours, extra_history_lines=25, broken_2layer_phys=True,
    )
    (d / "pcb" / "PCB1.epcb2").write_text(pcb_text, encoding="utf-8")


def generate_case3() -> None:
    """Case 3: Paired Rev1 -> Rev2 ECO revision diff (LDO/USB upgrade, ESD added, move, resize, DFM fix)."""
    # --- Rev 1 ---
    d1 = EXAMPLES_DIR / "case3_eco_diff_rev1"
    _reset_dir(d1)
    pcb_uuid = "3100000000000001"
    sh_uuid = "3200000000000001"
    _write_manifest(d1, "case3_eco_diff_rev1", "Hardware Revision 1: AMS1117 + Micro-USB (50x35mm)", [(sh_uuid, "P1")], pcb_uuid)
    _write_ecfg(d1 / "sch" / "Schematic1" / "Schematic1.ecfg")

    comps1 = [
        ("c300000000000001", "U1", "ESP32-C3-MINI-1", 1120, -680, 0, 1, {"GND": "GND", "3V3": "3V3", "USB_DM": "USB_DM", "USB_DP": "USB_DP", "UART_TX": "UART_TX"}),
        ("c300000000000002", "J1", "MICRO-USB-5P", 220, -680, -90, 1, {"VBUS": "VBUS", "GND": "GND", "DP": "USB_DP", "DM": "USB_DM"}),
        ("c300000000000003", "U2", "AMS1117-3.3", 580, -320, 0, 1, {"1": "GND", "2": "3V3", "3": "VBUS", "4": "3V3"}),
        ("c300000000000004", "R2", "R-10k-0603", 680, -960, 0, 1, {"1": "3V3", "2": "EN"}),
        ("c300000000000005", "R5", "R-10k-0603", 920, -1080, 0, 1, {"1": "3V3", "2": "LEGACY_OPT"}),
        ("c300000000000006", "C1", "C-10uF-0805", 400, -320, 0, 1, {"1": "VBUS", "2": "GND"}),
        ("c300000000000007", "J2", "HDR-SWD-4P", 1620, -1120, 0, 1, {"1": "3V3", "2": "UART_TX", "3": "SPI_SCK", "4": "GND"}),
    ]
    (d1 / "sch" / "Schematic1" / "P1.esch2").write_text(
        _build_sch_page(sh_uuid, "P1", [(c[0], c[1], c[2], 150 + i * 160, 500) for i, c in enumerate(comps1)], ["VBUS", "3V3", "GND", "USB_DP", "USB_DM", "UART_TX"]),
        encoding="utf-8",
    )
    tracks1 = [
        ("t300000000000001", 1, "VBUS", 300, -620, 480, -320, 3.2),  # Intentional Rev1 narrow trace error!
        ("t300000000000002", 1, "3V3", 680, -320, 880, -560, 12.0),
        ("t300000000000003", 1, "USB_DP", 300, -680, 880, -740, 8.0),
        ("t300000000000004", 1, "USB_DM", 300, -650, 880, -680, 8.0),
        ("t300000000000005", 2, "UART_TX", 1360, -740, 1570, -1120, 8.0),
        ("t300000000000006", 1, "LEGACY_OPT", 950, -1080, 1120, -1080, 8.0),
    ]
    vias1 = [
        ("v300000000000001", "GND", 520, -480, 12.0, 22.0),
        ("v300000000000002", "UART_TX", 1420, -820, 12.0, 22.0),
    ]
    silks1 = [("s300000000000001", 3, 1000, -120, "CTRL BOARD REV1", 40.0, 6.0)]
    (d1 / "pcb" / "PCB1.epcb2").write_text(
        _build_pcb_doc(pcb_uuid, 1968.0, 1378.0, [1, 2, 15, 16], "JLC04161H-3313", comps1, tracks1, vias1, silks1, [("p300000000000001", "GND_IN1", 15, "GND")], extra_history_lines=120),
        encoding="utf-8",
    )

    # --- Rev 2 ---
    d2 = EXAMPLES_DIR / "case3_eco_diff_rev2"
    _reset_dir(d2)
    _write_manifest(d2, "case3_eco_diff_rev2", "Hardware Revision 2: ME6211 + USB-C + USBLC6 ESD + 90ohm Diff Pair (55x35mm)", [(sh_uuid, "P1")], pcb_uuid)
    _write_ecfg(d2 / "sch" / "Schematic1" / "Schematic1.ecfg")

    comps2 = [
        ("c300000000000001", "U1", "ESP32-C3-MINI-1", 1220, -680, 0, 1, {"GND": "GND", "3V3": "3V3", "USB_DM": "USB_DM", "USB_DP": "USB_DP", "UART_TX": "DBG_TX"}),
        ("c300000000000002", "J1", "USB-C-16P", 220, -680, -90, 1, {"VBUS": "VBUS", "GND": "GND", "DP": "USB_DP", "DM": "USB_DM"}),
        ("c300000000000003", "U2", "ME6211C33", 580, -320, 0, 1, {"1": "VBUS", "2": "GND", "3": "VBUS", "4": "3V3", "5": "3V3"}),
        ("c300000000000004", "R2", "R-10k-0603", 860, -1050, 90, 1, {"1": "3V3", "2": "EN"}),  # Moved & rotated
        ("c300000000000006", "C1", "C-10uF-0805", 400, -320, 0, 1, {"1": "VBUS", "2": "GND"}),
        ("c300000000000007", "J2", "HDR-SWD-4P", 1780, -1120, 0, 1, {"1": "3V3", "2": "DBG_TX", "3": "SPI_SCK", "4": "GND"}),
        # Added U3 ESD + C6 decoupling cap (R5 removed)
        ("c300000000000008", "U3", "USBLC6-2SC6", 540, -680, 0, 1, {"1": "USB_DP", "2": "GND", "3": "USB_DM", "4": "USB_DM", "5": "VBUS", "6": "USB_DP"}),
        ("c300000000000009", "C6", "C-100nF-0603", 760, -320, 0, 1, {"1": "3V3", "2": "GND"}),
    ]
    (d2 / "sch" / "Schematic1" / "P1.esch2").write_text(
        _build_sch_page(sh_uuid, "P1", [(c[0], c[1], c[2], 150 + i * 160, 500) for i, c in enumerate(comps2)], ["VBUS", "3V3", "GND", "USB_DP", "USB_DM", "DBG_TX"]),
        encoding="utf-8",
    )
    tracks2 = [
        ("t300000000000001", 1, "VBUS", 310, -620, 543, -275, 16.0),  # Fixed narrow VBUS trace!
        ("t300000000000002", 1, "3V3", 617, -365, 980, -560, 14.0),
        ("t300000000000003", 1, "USB_DP", 310, -700, 503, -635, 5.5),  # Tuned 90Ω diff pair
        ("t300000000000007", 1, "USB_DP", 577, -725, 980, -740, 5.5),
        ("t300000000000004", 1, "USB_DM", 310, -660, 577, -635, 5.5),
        ("t300000000000008", 1, "USB_DM", 577, -635, 980, -680, 5.5),
        ("t300000000000009", 2, "DBG_TX", 1460, -740, 1730, -1120, 8.0),
    ]
    vias2 = [
        ("v300000000000001", "GND", 520, -480, 12.0, 22.0),
        ("v300000000000003", "GND", 540, -820, 12.0, 22.0),
        ("v300000000000004", "DBG_TX", 1520, -820, 12.0, 22.0),
    ]
    silks2 = [("s300000000000001", 3, 1080, -120, "CTRL BOARD REV2", 40.0, 6.0)]
    (d2 / "pcb" / "PCB1.epcb2").write_text(
        _build_pcb_doc(pcb_uuid, 2165.0, 1378.0, [1, 2, 15, 16], "JLC04161H-3313", comps2, tracks2, vias2, silks2, [("p300000000000001", "GND_IN1", 15, "GND")], extra_history_lines=180),
        encoding="utf-8",
    )


def generate_case4() -> None:
    """Case 4: Multi-sheet schematic + .ecfg + .evar variants + deliberate fault-injection fixtures."""
    d = EXAMPLES_DIR / "case4_multisheet_variants_faults"
    _reset_dir(d)
    (d / "faults").mkdir(parents=True)
    pcb_uuid = "4100000000000001"
    sh1, sh2 = "4200000000000001", "4200000000000002"
    _write_manifest(d, "case4_multisheet_variants_faults", "Multi-sheet + Assembly Variants (.evar) + Fault-Injection Suite", [(sh1, "Power"), (sh2, "MCU")], pcb_uuid)
    _write_ecfg(d / "sch" / "Schematic1" / "Schematic1.ecfg")

    # Sheet 1: Power
    p_comps = [
        ("c400000000000001", "U2", "ME6211C33", 300, 400),
        ("c400000000000002", "C1", "C-10uF-0805", 150, 400),
        ("c400000000000003", "C2", "C-10uF-0805", 450, 400),
    ]
    # Sheet 2: MCU & LED (D1 is DNP in LowPower variant)
    m_comps = [
        ("c400000000000004", "U1", "ESP32-C3-MINI-1", 300, 400),
        ("c400000000000005", "D1", "LED-RED-0603", 550, 400),
    ]
    (d / "sch" / "Schematic1" / "Power.esch2").write_text(_build_sch_page(sh1, "Power", p_comps, ["VBUS", "3V3", "GND"]), encoding="utf-8")
    (d / "sch" / "Schematic1" / "MCU.esch2").write_text(_build_sch_page(sh2, "MCU", m_comps, ["3V3", "GND", "LED_DRV"]), encoding="utf-8")

    # .evar assembly variants file
    evar_lines = [
        _dochead("VARIANT", "4300000000000001"),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "Standard"}),
        _dochead("COMPONENT_GROUP", "4300000000000002"),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "LowPower_DNP", "schematicId": "s000000000000001", "belong": "4300000000000001"}),
        _dochead("COMPONENT_GROUP_DATA", "4300000000000002"),
        _rec({"type": "GROUP_DATA", "ticket": 3, "id": "c400000000000005"}, {"designator": "D1", "dnp": True}),
    ]
    (d / "sch" / "Schematic1" / "Schematic1.evar").write_text("".join(evar_lines), encoding="utf-8")

    pcb_comps = [
        ("c400000000000001", "U2", "ME6211C33", 460, -340, 0, 1, {"1": "VBUS", "2": "GND", "3": "VBUS", "4": "3V3", "5": "3V3"}),
        ("c400000000000002", "C1", "C-10uF-0805", 280, -340, 0, 1, {"1": "VBUS", "2": "GND"}),
        ("c400000000000003", "C2", "C-10uF-0805", 640, -340, 0, 1, {"1": "3V3", "2": "GND"}),
        ("c400000000000004", "U1", "ESP32-C3-MINI-1", 1100, -640, 0, 1, {"GND": "GND", "3V3": "3V3", "LED_DRV": "LED_DRV"}),
        ("c400000000000005", "D1", "LED-RED-0603", 1560, -760, 0, 1, {"1": "LED_DRV", "2": "GND"}),
    ]
    tracks = [
        ("t400000000000001", 1, "3V3", 640, -340, 860, -520, 12.0),
        ("t400000000000002", 1, "LED_DRV", 1340, -760, 1530, -760, 8.0),
    ]
    vias = [("v400000000000001", "GND", 520, -500, 12.0, 24.0)]
    silks = [("s400000000000001", 3, 900, -140, "MULTISHEET VARIANTS", 38.0, 6.0)]
    (d / "pcb" / "PCB1.epcb2").write_text(
        _build_pcb_doc(pcb_uuid, 1800.0, 1200.0, [1, 2], "JLC02161H", pcb_comps, tracks, vias, silks, []),
        encoding="utf-8",
    )

    # Fault fixture 1: NUL truncation
    good_pcb = (d / "pcb" / "PCB1.epcb2").read_bytes()
    (d / "faults" / "truncated_nul.epcb2").write_bytes(good_pcb + b"\x00" * 16)

    # Fault fixture 2: Dangling refs, forbidden CANVAS on DEVICE, negative VIA diameter
    bad_refs = "".join([
        _dochead("DEVICE", "4400000000000001"),
        _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0}),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "BadDev", "source": "", "tags": [], "images": [], "attributes": {}}),
        _dochead("PCB", "4400000000000002"),
        _pcb_canvas(),
        _rec({"type": "PAD_NET", "ticket": 3, "id": '["PAD_NET","nonexistent_comp","1","e1"]'}, {"padNet": "VCC"}),
        _rec({"type": "POURED", "ticket": 4, "id": '["POURED","nonexistent_pour"]'}, {"pourFill": []}),
        _rec({"type": "VIA", "ticket": 5, "id": "v_neg"}, {"netName": "GND", "centerX": 100, "centerY": -100, "holeDiameter": -4.0, "viaDiameter": 20.0}),
    ])
    (d / "faults" / "dangling_refs.epcb2").write_text(bad_refs, encoding="utf-8")

    # Fault fixture 3: CRDT equal-ticket larger-client tiebreak + tombstone + DELETE_DOC delete/revive
    crdt_edge = "".join([
        _dochead("PCB", "4500000000000001", client="1111111111111111"),
        _pcb_canvas(),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "CRDT_Edge", "board": "b", "parent": "", "source": "", "zIndex": 1}),
        _rec({"type": "POLY", "ticket": 3, "id": "out1"}, {"layerId": 11, "width": 10, "path": ["R", 0, 0, 1000, 800, 0, 0], "polyType": "NORMAL"}),
        _rec({"type": "LINE", "ticket": 10, "id": "tr_tie"}, {"layerId": 1, "netName": "CLK", "startX": 100, "startY": -200, "endX": 500, "endY": -200, "width": 3.0}),
        _rec({"type": "LINE", "ticket": 12, "id": "tr_tomb"}, {"layerId": 1, "netName": "DEAD", "startX": 100, "startY": -400, "endX": 500, "endY": -400, "width": 2.0}),
        _dochead("PCB", "4500000000000001", client="ffffffffffffffff"),
        # Larger client at SAME ticket=10 wins with safe width=8.0
        _rec({"type": "LINE", "ticket": 10, "id": "tr_tie"}, {"layerId": 1, "netName": "CLK", "startX": 100, "startY": -200, "endX": 500, "endY": -200, "width": 8.0}),
        # Tombstone deletes narrow tr_tomb
        _rec({"type": "LINE", "ticket": 15, "id": "tr_tomb"}, None),
        # Deleted doc followed by revived doc
        _dochead("PCB", "4500000000000002", client="1111111111111111"),
        _rec({"type": "DELETE_DOC", "ticket": 9}, {"isDelete": True}),
    ])
    (d / "faults" / "crdt_conflict_delete.epcb2").write_text(crdt_edge, encoding="utf-8")


def main() -> None:
    generate_case1()
    generate_case2()
    generate_case3()
    generate_case4()
    print("Generated 4 original .eprj3 benchmark cases under:", EXAMPLES_DIR)


if __name__ == "__main__":
    main()
