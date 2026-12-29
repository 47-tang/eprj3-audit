"""Unit tests for the offline .eprj3 format & referential integrity validator."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from eprj3_audit.validator import validate_file


def _rec(outer: dict, inner: dict | None) -> str:
    o = json.dumps(outer, separators=(",", ":"))
    if inner is None:
        return f"{o}|||\n"
    return f"{o}||{json.dumps(inner, separators=(',', ':'))}|\n"


class TestValidator(unittest.TestCase):
    def test_valid_minimal_pcb_passes_zero_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ok.epcb2"
            p.write_text(
                "".join([
                    _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "1111111111111111", "uuid": "aaaaaaaaaaaaaaaa"}),
                    _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
                    _rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "OK", "board": "b", "parent": "", "source": "", "zIndex": 1}),
                    _rec({"type": "LINE", "ticket": 3, "id": "e1"}, {"groupId": "", "layerId": 1, "locked": False, "zIndex": 1, "netName": "GND", "startX": 0, "startY": 0, "endX": 100, "endY": 0, "width": 8}),
                ]),
                encoding="utf-8",
            )
            findings = validate_file(p, strict=True)
            errors = [f for f in findings if f.severity == "error"]
            self.assertEqual(errors, [])

    def test_detects_nul_padding_and_meta_empty_and_canvas_forbidden(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.epcb2"
            raw = (
                _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "DEVICE", "client": "1111111111111111", "uuid": "bbbbbbbbbbbbbbbb"})
                + _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0})
                + _rec({"type": "META", "ticket": 2, "id": "META"}, None)
            ).encode("utf-8") + b"\x00\x00\x00\x00"
            p.write_bytes(raw)
            findings = validate_file(p)
            codes = {f.rule_id for f in findings}
            self.assertIn("FMT-NUL_PADDING", codes)
            self.assertIn("FMT-CANVAS_FORBIDDEN", codes)
            self.assertIn("FMT-META_EMPTY_PAYLOAD", codes)

    def test_detects_dangling_pad_net_and_negative_geom_and_bad_sch_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "dangling.epcb2"
            p.write_text(
                "".join([
                    _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "1111111111111111", "uuid": "cccccccccccccccc"}),
                    _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
                    _rec({"type": "PAD_NET", "ticket": 2, "id": '["PAD_NET","missing_comp","1","e1"]'}, {"padNet": "VCC"}),
                    _rec({"type": "VIA", "ticket": 3, "id": "v1"}, {"layerId": 12, "centerX": 0, "centerY": 0, "holeDiameter": -5, "viaDiameter": 20}),
                    _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "SCH_PAGE", "client": "1111111111111111", "uuid": "dddddddddddddddd"}),
                    _rec({"type": "COMPONENT", "ticket": 2, "id": "c1"}, {"x": 0, "y": 0, "rotation": 45, "isMirror": False, "attrs": {}}),
                ]),
                encoding="utf-8",
            )
            findings = validate_file(p)
            codes = {f.rule_id for f in findings}
            self.assertIn("FMT-REF_DANGLING", codes)
            self.assertIn("FMT-GEOM_NEGATIVE", codes)
            self.assertIn("FMT-GEOM_ROTATION", codes)

    def test_accepts_v4_1_140_source_api_client_tag_and_composite_pin_no_connect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "v41140.esch2"
            p.write_text(
                "".join([
                    _rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "SCH_PAGE", "client": "204de9bd80ffc9f4#api-source", "uuid": "eeeeeeeeeeeeeeee"}),
                    _rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
                    _rec({"type": "COMPONENT", "ticket": 2, "id": "45094a4573fb7fbe"}, {"x": 240, "y": 500, "rotation": 0, "isMirror": False}),
                    _rec({"type": "ATTR", "ticket": 3, "id": "416911230ef23ee2"}, {"parentId": "45094a4573fb7fbe-e12", "key": "NO_CONNECT", "value": "true"}),
                ]),
                encoding="utf-8",
            )
            findings = validate_file(p, strict=True)
            self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
