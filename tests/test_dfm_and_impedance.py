"""Unit tests for JLCPCB DFM engine and controlled impedance solver."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from eprj3_audit.dfm import audit_project
from eprj3_audit.impedance import (
    JLC_STACKUPS,
    analyze_impedance,
    build_layer_phys_records,
    microstrip_z0,
    microstrip_zdiff,
    solve_microstrip_width,
    stripline_z0,
    stripline_zdiff,
)
from eprj3_audit.parser import load_project


def _rec(outer: dict, inner: dict) -> str:
    return f"{json.dumps(outer, separators=(',', ':'))}||{json.dumps(inner, separators=(',', ':'))}|\n"


class TestImpedanceAndDFM(unittest.TestCase):
    def test_jlc_stackup_impedance_benchmarks(self) -> None:
        # JLC04161H-3313: 50 Ohm SE should land around 5.8 - 7.5 mil
        s3313 = JLC_STACKUPS["JLC04161H-3313"]
        w50, z50 = solve_microstrip_width(50.0, s3313.prepreg_mil, s3313.outer_cu_mil, s3313.prepreg_er)
        self.assertAlmostEqual(z50, 50.0, places=1)
        self.assertTrue(5.5 <= w50 <= 7.8, f"Unexpected 3313 50-ohm width: {w50}")

        # JLC04161H-3313: 90 Ohm USB diff @ 5 mil spacing should land around 4.5 - 6.5 mil
        w90, z90 = solve_microstrip_width(
            90.0, s3313.prepreg_mil, s3313.outer_cu_mil, s3313.prepreg_er, differential=True, spacing_mil=5.0
        )
        self.assertAlmostEqual(z90, 90.0, places=1)
        self.assertTrue(4.2 <= w90 <= 6.8, f"Unexpected 3313 90-ohm diff width: {w90}")

        # JLC04161H-7628: thicker prepreg -> wider 50 Ohm trace (12 - 16 mil)
        s7628 = JLC_STACKUPS["JLC04161H-7628"]
        w7628, z7628 = solve_microstrip_width(50.0, s7628.prepreg_mil, s7628.outer_cu_mil, s7628.prepreg_er)
        self.assertAlmostEqual(z7628, 50.0, places=1)
        self.assertTrue(11.5 <= w7628 <= 16.5, f"Unexpected 7628 50-ohm width: {w7628}")

        # Sanity: wider trace lowers Z0; stripline monotonic
        self.assertLess(
            microstrip_z0(10.0, 4.0, 1.378, 4.1),
            microstrip_z0(5.0, 4.0, 1.378, 4.1),
        )
        self.assertLess(
            microstrip_zdiff(6.0, 5.0, 4.0, 1.378, 4.1),
            2.0 * microstrip_z0(6.0, 4.0, 1.378, 4.1),
        )
        z_sl = stripline_z0(5.0, 7.0, 7.0, 0.689, 4.2)
        z_sl_diff = stripline_zdiff(5.0, 5.0, 7.0, 7.0, 0.689, 4.2)
        self.assertTrue(30.0 < z_sl < 80.0)
        self.assertLess(z_sl_diff, 2.0 * z_sl)

    def test_layer_phys_record_generation(self) -> None:
        lines = build_layer_phys_records("JLC04161H-3313", start_ticket=100)
        self.assertEqual(len(lines), 9)
        self.assertTrue(all(l.endswith("|\n") and "LAYER_PHYS" in l for l in lines))

    def test_dfm_catches_all_key_violation_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "defects.epcb2"
            lines = [
                _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "1111111111111111", "uuid": "aaaaaaaaaaaaaaaa"}),
                _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "DefectBoard", "board": "b", "parent": "", "source": "", "zIndex": 1}),
                _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
                # 4 copper layers active, but only 2 copper LAYER_PHYS -> DFM-010
                _rec({"type": "LAYER", "ticket": 3, "id": '["LAYER",1]'}, {"layerId": 1, "layerType": "TOP", "layerName": "Top Layer", "use": True, "show": True, "locked": False}),
                _rec({"type": "LAYER", "ticket": 4, "id": '["LAYER",2]'}, {"layerId": 2, "layerType": "BOTTOM", "layerName": "Bottom Layer", "use": True, "show": True, "locked": False}),
                _rec({"type": "LAYER", "ticket": 5, "id": '["LAYER",15]'}, {"layerId": 15, "layerType": "SIGNAL", "layerName": "Inner1", "use": True, "show": True, "locked": False}),
                _rec({"type": "LAYER", "ticket": 6, "id": '["LAYER",16]'}, {"layerId": 16, "layerType": "SIGNAL", "layerName": "Inner2", "use": True, "show": True, "locked": False}),
                _rec({"type": "LAYER_PHYS", "ticket": 7, "id": '["LAYER_PHYS",1]'}, {"material": None, "thickness": 1.378, "permittivity": None, "lossTangent": None, "isKeepIsland": True, "zIndex": 1000}),
                _rec({"type": "LAYER_PHYS", "ticket": 8, "id": '["LAYER_PHYS",2]'}, {"material": None, "thickness": 1.378, "permittivity": None, "lossTangent": None, "isKeepIsland": True, "zIndex": 9000}),
                # 1000 x 1000 mil outline
                _rec({"type": "POLY", "ticket": 9, "id": "out1"}, {"layerId": 11, "width": 10, "path": ["R", 0, 0, 1000, 1000, 0, 0], "polyType": "NORMAL"}),
                # DFM-001: 3.0 mil trace (< 3.5 mil 4L limit)
                _rec({"type": "LINE", "ticket": 10, "id": "tr_narrow"}, {"layerId": 1, "netName": "SIG_A", "startX": 200, "startY": -200, "endX": 400, "endY": -200, "width": 3.0}),
                # DFM-006: parallel different-net trace only 2.0 mil edge gap away (centers 8 mil apart, widths 6+6 -> 2 mil gap)
                _rec({"type": "LINE", "ticket": 11, "id": "tr_clr1"}, {"layerId": 1, "netName": "NET1", "startX": 200, "startY": -400, "endX": 500, "endY": -400, "width": 6.0}),
                _rec({"type": "LINE", "ticket": 12, "id": "tr_clr2"}, {"layerId": 1, "netName": "NET2", "startX": 200, "startY": -408, "endX": 500, "endY": -408, "width": 6.0}),
                # DFM-005: track only 3 mil from top edge y=0
                _rec({"type": "LINE", "ticket": 13, "id": "tr_edge"}, {"layerId": 1, "netName": "EDGE_NET", "startX": 200, "startY": -6, "endX": 400, "endY": -6, "width": 6.0}),
                # DFM-002 & DFM-003 & DFM-004: tiny via (6 mil drill, 9 mil pad -> 1.5 mil annular ring)
                _rec({"type": "VIA", "ticket": 14, "id": "v_tiny"}, {"netName": "GND", "centerX": 500, "centerY": -500, "holeDiameter": 6.0, "viaDiameter": 9.0, "viaType": "NORMAL"}),
                # DFM-007: undersized silkscreen
                _rec({"type": "STRING", "ticket": 15, "id": "s_small"}, {"layerId": 3, "x": 300, "y": -300, "text": "U1", "fontSize": 22, "strokeWidth": 4, "angle": 0}),
                # USB diff pair track for impedance verification
                _rec({"type": "LINE", "ticket": 16, "id": "tr_usb"}, {"layerId": 1, "netName": "USB_DP", "startX": 200, "startY": -600, "endX": 600, "endY": -600, "width": 5.5}),
            ]
            p.write_text("".join(lines), encoding="utf-8")
            proj = load_project(p)
            rep = audit_project(proj, profile_name="auto")
            rule_ids = {f.rule_id for f in rep.findings}
            for expected in ("DFM-001", "DFM-002", "DFM-003", "DFM-004", "DFM-005", "DFM-006", "DFM-007", "DFM-010"):
                self.assertIn(expected, rule_ids, f"Missing expected finding {expected}")

            imp = analyze_impedance(proj, stackup_name="JLC04161H-3313")
            self.assertEqual(len(imp.net_checks), 1)
            self.assertEqual(imp.net_checks[0].net_name, "USB_DP")
            self.assertEqual(imp.net_checks[0].status, "PASS")


if __name__ == "__main__":
    unittest.main()
