"""Integration tests for the stdio MCP server and unified CLI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_cli(*cli_args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "eprj3_audit", *cli_args],
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )


def _write_minimal_pcb(path: Path) -> None:
    def rec(o: dict, i: dict) -> str:
        return f"{json.dumps(o, separators=(',', ':'))}||{json.dumps(i, separators=(',', ':'))}|\n"

    path.write_text(
        "".join([
            rec({"type": "DOCHEAD", "ticket": 1}, {"docType": "PCB", "client": "1111111111111111", "uuid": "aaaaaaaaaaaaaaaa"}),
            rec({"type": "META", "ticket": 2, "id": "META"}, {"title": "Mini", "board": "b", "parent": "", "source": "", "zIndex": 1}),
            rec({"type": "CANVAS", "ticket": 1, "id": "CANVAS"}, {"originX": 0, "originY": 0, "unit": "mil"}),
            rec({"type": "LAYER", "ticket": 3, "id": '["LAYER",1]'}, {"layerId": 1, "layerType": "TOP", "layerName": "Top Layer", "use": True, "show": True, "locked": False}),
            rec({"type": "LAYER", "ticket": 4, "id": '["LAYER",2]'}, {"layerId": 2, "layerType": "BOTTOM", "layerName": "Bottom Layer", "use": True, "show": True, "locked": False}),
            rec({"type": "LAYER_PHYS", "ticket": 5, "id": '["LAYER_PHYS",1]'}, {"material": None, "thickness": 1.378, "permittivity": None, "lossTangent": None, "isKeepIsland": True, "zIndex": 1000}),
            rec({"type": "LAYER_PHYS", "ticket": 6, "id": '["LAYER_PHYS",2]'}, {"material": None, "thickness": 1.378, "permittivity": None, "lossTangent": None, "isKeepIsland": True, "zIndex": 9000}),
            rec({"type": "POLY", "ticket": 7, "id": "out1"}, {"layerId": 11, "width": 10, "path": ["R", 0, 0, 1500, 1000, 0, 40], "polyType": "NORMAL"}),
            rec({"type": "LINE", "ticket": 8, "id": "tr1"}, {"layerId": 1, "netName": "GND", "startX": 200, "startY": -200, "endX": 600, "endY": -200, "width": 8.0}),
        ]),
        encoding="utf-8",
    )


class TestMcpAndCli(unittest.TestCase):
    def test_cli_doctor_and_impedance_and_missing_file(self) -> None:
        doc = _run_cli("doctor", "--no-probe", "--json")
        self.assertEqual(doc.returncode, 0, doc.stderr)
        data = json.loads(doc.stdout)
        self.assertIn("mode", data)

        imp = _run_cli("impedance", "--stackup", "JLC04161H-3313", "--json")
        self.assertEqual(imp.returncode, 0, imp.stderr)
        idata = json.loads(imp.stdout)
        self.assertEqual(idata["stackup_name"], "JLC04161H-3313")
        self.assertEqual(len(idata["targets"]), 3)

        missing = _run_cli("audit", "/nonexistent/path/to/board")
        self.assertEqual(missing.returncode, 2)

    def test_cli_audit_and_html_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pcb = Path(tmp) / "mini.epcb2"
            html_out = Path(tmp) / "mini.html"
            _write_minimal_pcb(pcb)
            proc = _run_cli("audit", str(pcb), "--html", str(html_out), "--json", "--fail-on", "error")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["score"], 100)
            self.assertTrue(html_out.exists())
            self.assertIn("#嘉立创EDA AI生态热身赛", html_out.read_text(encoding="utf-8"))

    def test_mcp_stdio_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pcb = Path(tmp) / "mcp_test.epcb2"
            _write_minimal_pcb(pcb)
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "eprj3_audit", "arguments": {"path": str(pcb)}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "eprj3_cli_status", "arguments": {}}},
            ]
            stdin_payload = "\n".join(json.dumps(r) for r in reqs) + "\n"
            env = dict(os.environ)
            env["PYTHONPATH"] = str(REPO_ROOT / "src")
            proc = subprocess.run(
                [sys.executable, "-m", "eprj3_audit", "mcp"],
                input=stdin_payload,
                capture_output=True,
                text=True,
                env=env,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            resps = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            self.assertEqual(len(resps), 4)  # notification produces no response
            self.assertEqual(resps[0]["result"]["serverInfo"]["name"], "eprj3-audit")
            self.assertEqual(len(resps[1]["result"]["tools"]), 7)
            audit_json = json.loads(resps[2]["result"]["content"][0]["text"])
            self.assertEqual(audit_json["score"], 100)
            self.assertFalse(resps[2]["result"]["isError"])
            cli_json = json.loads(resps[3]["result"]["content"][0]["text"])
            self.assertIn("mode", cli_json)


if __name__ == "__main__":
    unittest.main()
