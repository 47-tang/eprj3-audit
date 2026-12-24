"""Unit tests for hardware semantic diff, ECO Markdown rendering, and CRDT-safe autofix."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from eprj3_audit.autofix import autofix_project
from eprj3_audit.diff_engine import diff_projects, render_eco_markdown
from eprj3_audit.parser import load_project


def _rec(outer: dict, inner: dict) -> str:
    return f"{json.dumps(outer, separators=(',', ':'))}||{json.dumps(inner, separators=(',', ':'))}|\n"


def _make_board(path: Path, *, trace_w: float, via_hole: float, via_dia: float, silk_stroke: float, silk_font: float, add_c2: bool = False, r1_x: float = 400.0, width_mil: float = 2000.0) -> None:
    lines = [
        _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "FOOTPRINT", "client": "1111111111111111", "uuid": "fp00000000000001"}),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "R0603", "description": "", "tags": [], "source": ""}),
        _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
        _rec({"type": "PAD", "ticket": 3, "id": "e1"}, {"num": "1", "layerId": 1, "centerX": -30, "centerY": 0, "padAngle": 0, "defaultPad": {"padType": "RECT", "width": 30, "height": 34, "radius": 0}, "hole": {"holeType": "ROUND", "width": 0, "height": 0}, "plated": True}),
        _rec({"type": "PAD", "ticket": 4, "id": "e2"}, {"num": "2", "layerId": 1, "centerX": 30, "centerY": 0, "padAngle": 0, "defaultPad": {"padType": "RECT", "width": 30, "height": 34, "radius": 0}, "hole": {"holeType": "ROUND", "width": 0, "height": 0}, "plated": True}),
        _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "DEVICE", "client": "1111111111111111", "uuid": "dv00000000000001"}),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "10k-0603", "tags": ["Resistor"], "source": "", "images": [], "attributes": {"Supplier Part": "C25804", "Manufacturer": "UNI-ROYAL", "Manufacturer Part": "0603WAF1002T5E"}}),
        _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "1111111111111111", "uuid": "pcb0000000000001"}),
        _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "Board", "board": "b", "parent": "", "source": "", "zIndex": 1}),
        _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
        _rec({"type": "LAYER", "ticket": 3, "id": '["LAYER",1]'}, {"layerId": 1, "layerType": "TOP", "layerName": "Top Layer", "use": True, "show": True, "locked": False}),
        _rec({"type": "LAYER", "ticket": 4, "id": '["LAYER",2]'}, {"layerId": 2, "layerType": "BOTTOM", "layerName": "Bottom Layer", "use": True, "show": True, "locked": False}),
        _rec({"type": "LAYER", "ticket": 5, "id": '["LAYER",15]'}, {"layerId": 15, "layerType": "SIGNAL", "layerName": "Inner1", "use": True, "show": True, "locked": False}),
        _rec({"type": "LAYER", "ticket": 6, "id": '["LAYER",16]'}, {"layerId": 16, "layerType": "SIGNAL", "layerName": "Inner2", "use": True, "show": True, "locked": False}),
        _rec({"type": "LAYER_PHYS", "ticket": 7, "id": '["LAYER_PHYS",1]'}, {"material": None, "thickness": 1.378, "permittivity": None, "lossTangent": None, "isKeepIsland": True, "zIndex": 1000}),
        _rec({"type": "LAYER_PHYS", "ticket": 8, "id": '["LAYER_PHYS",2]'}, {"material": None, "thickness": 1.378, "permittivity": None, "lossTangent": None, "isKeepIsland": True, "zIndex": 9000}),
        _rec({"type": "POLY", "ticket": 9, "id": "out1"}, {"layerId": 11, "width": 10, "path": ["R", 0, 0, width_mil, 1200, 0, 40], "polyType": "NORMAL"}),
        _rec({"type": "COMPONENT", "ticket": 10, "id": "c1"}, {"layerId": 1, "x": r1_x, "y": -400, "angle": 0, "attrs": {"Unique ID": "gge1", "DeviceName": '{"name":"10k-0603","uuid":"dv00000000000001"}'}}),
        _rec({"type": "ATTR", "ticket": 11, "id": "a1"}, {"parentId": "c1", "key": "Designator", "value": "R1", "layerId": 3, "x": r1_x, "y": -340, "fontSize": silk_font, "strokeWidth": silk_stroke, "valueVisible": True}),
        _rec({"type": "ATTR", "ticket": 12, "id": "a2"}, {"parentId": "c1", "key": "Footprint", "value": "fp00000000000001", "layerId": 3}),
        _rec({"type": "PAD_NET", "ticket": 13, "id": '["PAD_NET","c1","1","e1"]'}, {"padNet": "VCC"}),
        _rec({"type": "PAD_NET", "ticket": 14, "id": '["PAD_NET","c1","2","e2"]'}, {"padNet": "GND"}),
        _rec({"type": "LINE", "ticket": 15, "id": "tr1"}, {"layerId": 1, "netName": "VCC", "startX": 370, "startY": -400, "endX": 800, "endY": -400, "width": trace_w}),
        _rec({"type": "VIA", "ticket": 16, "id": "v1"}, {"netName": "GND", "centerX": 600, "centerY": -600, "holeDiameter": via_hole, "viaDiameter": via_dia, "viaType": "NORMAL"}),
        _rec({"type": "STRING", "ticket": 17, "id": "s1"}, {"layerId": 3, "x": 500, "y": -200, "text": "REV1", "fontSize": silk_font, "strokeWidth": silk_stroke, "angle": 0}),
    ]
    if add_c2:
        lines += [
            _rec({"type": "COMPONENT", "ticket": 18, "id": "c2"}, {"layerId": 1, "x": 900, "y": -500, "angle": 90, "attrs": {"Unique ID": "gge2", "DeviceName": '{"name":"10k-0603","uuid":"dv00000000000001"}'}}),
            _rec({"type": "ATTR", "ticket": 19, "id": "a3"}, {"parentId": "c2", "key": "Designator", "value": "R2", "layerId": 3, "x": 900, "y": -440, "fontSize": 36, "strokeWidth": 6, "valueVisible": True}),
            _rec({"type": "ATTR", "ticket": 20, "id": "a4"}, {"parentId": "c2", "key": "Footprint", "value": "fp00000000000001", "layerId": 3}),
            _rec({"type": "PAD_NET", "ticket": 21, "id": '["PAD_NET","c2","1","e1"]'}, {"padNet": "VCC"}),
            _rec({"type": "PAD_NET", "ticket": 22, "id": '["PAD_NET","c2","2","e2"]'}, {"padNet": "SIG_NEW"}),
        ]
    path.write_text("".join(lines), encoding="utf-8")


class TestDiffAndAutofix(unittest.TestCase):
    def test_autofix_closed_loop_remediation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "defective.epcb2"
            out = Path(tmp) / "remediated.epcb2"
            _make_board(src, trace_w=2.8, via_hole=6.0, via_dia=10.0, silk_stroke=4.0, silk_font=24.0)

            dry = autofix_project(src, dry_run=True)
            self.assertTrue(dry.dry_run)
            self.assertGreaterEqual(len(dry.actions), 4)

            fixed = autofix_project(src, out_path=out, stackup_name="JLC04161H-3313")
            self.assertFalse(fixed.dry_run)
            self.assertEqual(fixed.post_format_errors, 0)
            self.assertEqual(fixed.after_counts["error"], 0)
            self.assertGreater(fixed.after_score, fixed.before_score)

            # Verify original lines were preserved append-only
            self.assertTrue(out.read_text(encoding="utf-8").startswith(src.read_text(encoding="utf-8")))

    def test_semantic_diff_and_eco_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pa = Path(tmp) / "rev1.epcb2"
            pb = Path(tmp) / "rev2.epcb2"
            _make_board(pa, trace_w=3.0, via_hole=10.0, via_dia=20.0, silk_stroke=6.0, silk_font=36.0, add_c2=False, r1_x=400.0, width_mil=2000.0)
            _make_board(pb, trace_w=6.0, via_hole=10.0, via_dia=20.0, silk_stroke=6.0, silk_font=36.0, add_c2=True, r1_x=480.0, width_mil=2200.0)

            diff = diff_projects(load_project(pa), load_project(pb))
            self.assertEqual(len(diff.components_added), 1)
            self.assertEqual(diff.components_added[0]["designator"], "R2")
            self.assertEqual(len(diff.components_moved), 1)
            self.assertEqual(diff.components_moved[0]["designator"], "R1")
            self.assertIsNotNone(diff.outline_change)
            self.assertGreaterEqual(len(diff.dfm_resolved), 1)

            md = render_eco_markdown(diff)
            self.assertIn("硬件工程变更单 (ECO)", md)
            self.assertIn("`R2`", md)
            self.assertIn("已修复 DFM 风险", md)


if __name__ == "__main__":
    unittest.main()
