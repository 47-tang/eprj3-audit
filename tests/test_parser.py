"""Unit tests for EasyEDA Pro .eprj3 CRDT replay parser and project loader."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from eprj3_audit.models import LayerId, mil_to_mm, mm_to_mil
from eprj3_audit.parser import load_project, parse_source_file


def _rec(outer: dict, inner: dict | str | None) -> str:
    outer_s = json.dumps(outer, separators=(",", ":"))
    if inner is None:
        return f"{outer_s}||\n"
    if isinstance(inner, str):
        return f"{outer_s}||{inner}|\n"
    return f"{outer_s}||{json.dumps(inner, separators=(',', ':'))}|\n"


class TestParserCRDT(unittest.TestCase):
    def test_unit_conversions(self) -> None:
        self.assertAlmostEqual(mil_to_mm(1000.0), 25.4, places=5)
        self.assertAlmostEqual(mm_to_mil(25.4), 1000.0, places=5)

    def test_crdt_higher_ticket_and_larger_client_tiebreak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "crdt.epcb2"
            lines = [
                # Client A writes ticket 5 and ticket 10
                _rec(
                    {"type": "DOCHEAD", "ticket": 1},
                    {"docType": "PCB", "client": "1111111111111111", "uuid": "aaaaaaaaaaaaaaaa", "updateTime": 1, "version": "1"},
                ),
                _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
                _rec(
                    {"type": "LINE", "ticket": 10, "id": "e1"},
                    {"groupId": "", "layerId": 1, "locked": False, "zIndex": 1, "netName": "N1", "startX": 0, "startY": 0, "endX": 100, "endY": 0, "width": 8},
                ),
                # Older ticket 5 must NOT overwrite ticket 10
                _rec(
                    {"type": "LINE", "ticket": 5, "id": "e1"},
                    {"groupId": "", "layerId": 1, "locked": False, "zIndex": 1, "netName": "N1", "startX": 0, "startY": 0, "endX": 100, "endY": 0, "width": 3},
                ),
                # Equal ticket 20 across two clients: larger client ('ffffffff...') MUST win (EasyEDA 3.0 rule)
                _rec(
                    {"type": "VIA", "ticket": 20, "id": "v1"},
                    {"groupId": "", "netName": "GND", "centerX": 50, "centerY": -50, "holeDiameter": 8, "viaDiameter": 14, "viaType": "NORMAL"},
                ),
                _rec(
                    {"type": "DOCHEAD", "ticket": 1},
                    {"docType": "PCB", "client": "ffffffffffffffff", "uuid": "aaaaaaaaaaaaaaaa", "updateTime": 2, "version": "2"},
                ),
                _rec(
                    {"type": "VIA", "ticket": 20, "id": "v1"},
                    {"groupId": "", "netName": "GND", "centerX": 50, "centerY": -50, "holeDiameter": 12, "viaDiameter": 24, "viaType": "NORMAL"},
                ),
                # Tombstone deletion: ticket 30 empty inner deletes atom e2
                _rec(
                    {"type": "VIA", "ticket": 25, "id": "v_del"},
                    {"groupId": "", "netName": "GND", "centerX": 10, "centerY": -10, "holeDiameter": 12, "viaDiameter": 24, "viaType": "NORMAL"},
                ),
                f'{json.dumps({"type": "VIA", "ticket": 30, "id": "v_del"})}|||\n',
            ]
            # Use exact empty inner format `outer|||` (empty string between || and |)
            p.write_text("".join(lines), encoding="utf-8")
            proj = load_project(p)
            pcb = proj.primary_pcb
            self.assertIsNotNone(pcb)
            assert pcb is not None
            self.assertEqual(len(pcb.tracks), 1)
            self.assertEqual(pcb.tracks[0].width, 8.0)
            self.assertEqual(len(pcb.vias), 1)
            self.assertEqual(pcb.vias[0].atom_id, "v1")
            self.assertEqual(pcb.vias[0].hole_diameter, 12.0)

    def test_delete_doc_and_revive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "deldoc.epcb2"
            content = "".join([
                # Deleted doc
                _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "1111111111111111", "uuid": "1111111111111111"}),
                _rec({"type": "DELETE_DOC", "ticket": 5}, {"isDelete": True}),
                # Deleted then revived doc
                _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "1111111111111111", "uuid": "2222222222222222"}),
                _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "RevivedPCB", "board": "b", "parent": "", "source": "", "zIndex": 1}),
                _rec({"type": "DELETE_DOC", "ticket": 5}, {"isDelete": True}),
                _rec({"type": "DELETE_DOC", "ticket": 6}, {"isDelete": False}),
                # Empty DELETE_DOC must NOT delete doc
                _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "1111111111111111", "uuid": "3333333333333333"}),
                _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "EmptyDelStayAlive", "board": "b", "parent": "", "source": "", "zIndex": 1}),
                '{"type":"DELETE_DOC","ticket":5}|||\n',
            ])
            p.write_text(content, encoding="utf-8")
            sf = parse_source_file(p)
            self.assertTrue(sf.segments[0].deleted)
            self.assertFalse(sf.segments[1].deleted)
            self.assertFalse(sf.segments[2].deleted)
            proj = load_project(p)
            self.assertEqual(len(proj.pcbs), 2)
            self.assertEqual([x.name for x in proj.pcbs], ["RevivedPCB", "EmptyDelStayAlive"])

    def test_outline_and_pad_transform_bottom_mirror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "board.epcb2"
            content = "".join([
                _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "FOOTPRINT", "client": "1111111111111111", "uuid": "fp00000000000001"}),
                _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "R0603", "description": "", "tags": [], "source": ""}),
                _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
                _rec(
                    {"type": "PAD", "ticket": 3, "id": "e1"},
                    {"num": "1", "layerId": 1, "centerX": 30, "centerY": 0, "padAngle": 0, "defaultPad": {"padType": "RECT", "width": 32, "height": 36, "radius": 0}, "hole": {"holeType": "ROUND", "width": 0, "height": 0}, "plated": True},
                ),
                _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "1111111111111111", "uuid": "pcb0000000000001"}),
                _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "TestBoard", "board": "b", "parent": "", "source": "", "zIndex": 1}),
                _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
                _rec({"type": "POLY", "ticket": 3, "id": "out1"}, {"layerId": 11, "width": 10, "path": ["R", 0, 0, 2000, 1000, 0, 50], "polyType": "NORMAL"}),
                # Top component rotated 90 deg at (500, -500) -> local (30, 0) becomes (500, -470)
                _rec({"type": "COMPONENT", "ticket": 4, "id": "c1"}, {"layerId": 1, "x": 500, "y": -500, "angle": 90, "attrs": {"Unique ID": "gge1"}}),
                _rec({"type": "ATTR", "ticket": 5, "id": "a1"}, {"parentId": "c1", "key": "Designator", "value": "R1", "layerId": 3, "x": 500, "y": -450, "fontSize": 40, "strokeWidth": 6, "valueVisible": True}),
                _rec({"type": "ATTR", "ticket": 6, "id": "a2"}, {"parentId": "c1", "key": "Footprint", "value": "fp00000000000001", "layerId": 3}),
                _rec({"type": "PAD_NET", "ticket": 7, "id": '["PAD_NET","c1","1","e1"]'}, {"padNet": "VCC"}),
                # Bottom component angle 0 at (1000, -500) -> local (30, 0) mirrors X to (970, -500) on Bottom layer 2
                _rec({"type": "COMPONENT", "ticket": 8, "id": "c2"}, {"layerId": 2, "x": 1000, "y": -500, "angle": 0, "attrs": {"Unique ID": "gge2"}}),
                _rec({"type": "ATTR", "ticket": 9, "id": "a3"}, {"parentId": "c2", "key": "Designator", "value": "R2", "layerId": 4}),
                _rec({"type": "ATTR", "ticket": 10, "id": "a4"}, {"parentId": "c2", "key": "Footprint", "value": "fp00000000000001", "layerId": 4}),
                _rec({"type": "PAD_NET", "ticket": 11, "id": '["PAD_NET","c2","1","e1"]'}, {"padNet": "GND"}),
            ])
            p.write_text(content, encoding="utf-8")
            proj = load_project(p)
            pcb = proj.primary_pcb
            assert pcb is not None and pcb.outline is not None
            self.assertAlmostEqual(pcb.outline.width_mil, 2000.0)
            self.assertAlmostEqual(pcb.outline.height_mil, 1000.0)
            self.assertAlmostEqual(pcb.outline.ymin, -1000.0)
            self.assertAlmostEqual(pcb.outline.ymax, 0.0)
            pads_by_des = {pd.designator: pd for pd in pcb.pads}
            self.assertAlmostEqual(pads_by_des["R1"].x, 500.0, places=3)
            self.assertAlmostEqual(pads_by_des["R1"].y, -470.0, places=3)
            self.assertEqual(pads_by_des["R1"].layer_id, LayerId.TOP)
            self.assertEqual(pads_by_des["R1"].net_name, "VCC")
            self.assertAlmostEqual(pads_by_des["R2"].x, 970.0, places=3)
            self.assertAlmostEqual(pads_by_des["R2"].y, -500.0, places=3)
            self.assertEqual(pads_by_des["R2"].layer_id, LayerId.BOTTOM)
            self.assertEqual(pads_by_des["R2"].net_name, "GND")


if __name__ == "__main__":
    unittest.main()
