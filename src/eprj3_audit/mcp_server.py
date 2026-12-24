"""Zero-dependency Model Context Protocol (MCP) Server over stdio (JSON-RPC 2.0)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .autofix import autofix_project
from .cli_bridge import detect_easyeda_cli
from .dfm import audit_project
from .diff_engine import diff_projects, render_eco_markdown
from .impedance import analyze_impedance
from .parser import load_project
from .validator import validate_project


PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "eprj3_inspect",
        "description": "使用 EasyEDA Pro 3.0 最终一致性重放引擎解析 .eprj3 工程或 .epcb2/.esch2 文件，返回层数、尺寸、器件数、BOM、网络与过孔统计。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": ".eprj3 工程目录或单个 .epcb2/.esch2 文件路径"}
            },
            "required": ["path"],
        },
    },
    {
        "name": "eprj3_validate",
        "description": "离线校验 .eprj3 工程的记录帧格式、DOCHEAD/CANVAS 规则、几何合法性与跨原子引用完整性。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "工程目录或源码文件路径"},
                "strict": {"type": "boolean", "default": False, "description": "是否启用严格 CANVAS 检查"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "eprj3_audit",
        "description": "执行嘉立创工艺 DFM（线宽/过孔/焊环/板边/同层异网间距/阻焊桥/丝印/叠层）+ 原理图PCB一致性 + 立创料号 BOM 综合体检。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": ".eprj3 工程目录或 .epcb2 路径"},
                "profile": {
                    "type": "string",
                    "default": "auto",
                    "enum": ["auto", "jlc-2layer-standard", "jlc-4layer-standard", "jlc-6layer-hdi"],
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "eprj3_diff",
        "description": "对两版 .eprj3 工程执行硬件语义级 Diff，输出器件增删换移、BOM 变化、网络布线变化、DFM 回归对比及 ECO Markdown。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "rev_a": {"type": "string", "description": "旧版 .eprj3 工程路径"},
                "rev_b": {"type": "string", "description": "新版 .eprj3 工程路径"},
                "profile": {"type": "string", "default": "auto"},
            },
            "required": ["rev_a", "rev_b"],
        },
    },
    {
        "name": "eprj3_impedance",
        "description": "基于嘉立创标准叠层 (JLC04161H-3313/7628/2116 等) 求解 50Ω/90Ω/100Ω 推荐线宽，并核验 PCB 高速网络实测阻抗误差。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "可选 .eprj3 工程路径（为空则仅输出叠层参考线宽）"},
                "stackup": {"type": "string", "default": "auto"},
                "diff_spacing_mil": {"type": "number", "default": 5.0},
            },
        },
    },
    {
        "name": "eprj3_autofix",
        "description": "以 CRDT 只追加高 ticket 记录的方式安全修复线宽、过孔/焊环、丝印与 4 层物理叠层，并自动闭环复验格式与 DFM 改善结果。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "源 .eprj3 工程路径"},
                "out_path": {"type": "string", "description": "输出修复后的目录或文件路径（默认不覆盖原工程）"},
                "profile": {"type": "string", "default": "auto"},
                "stackup": {"type": "string", "description": "可选强制写入的标准叠层名，如 JLC04161H-3313"},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["path"],
        },
    },
    {
        "name": "eprj3_cli_status",
        "description": "探测本机嘉立创EDA专业版 CLI (lceda-pro/easyeda-pro) 安装与桥接状态；未安装时返回纯离线降级状态。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def execute_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Dispatch an MCP tool invocation and return JSON-serializable structured payload."""
    if name == "eprj3_inspect":
        t0 = time.perf_counter()
        proj = load_project(arguments["path"])
        pms = (time.perf_counter() - t0) * 1000.0
        rep = audit_project(proj, include_format=False, parse_ms=pms)
        return {
            "project_name": proj.name,
            "parse_ms": round(pms, 2),
            "summary": rep.summary,
            "bom_preview": rep.bom[:20],
        }

    if name == "eprj3_validate":
        proj = load_project(arguments["path"])
        findings = validate_project(proj, strict=bool(arguments.get("strict", False)))
        counts = {"error": 0, "warning": 0, "info": 0}
        for f in findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1
        return {
            "ok": counts["error"] == 0,
            "counts": counts,
            "findings": [f.to_dict() for f in findings[:100]],
        }

    if name == "eprj3_audit":
        t0 = time.perf_counter()
        proj = load_project(arguments["path"])
        pms = (time.perf_counter() - t0) * 1000.0
        rep = audit_project(proj, profile_name=str(arguments.get("profile", "auto")), parse_ms=pms)
        return rep.to_dict()

    if name == "eprj3_diff":
        proj_a = load_project(arguments["rev_a"])
        proj_b = load_project(arguments["rev_b"])
        diff = diff_projects(proj_a, proj_b, profile_name=str(arguments.get("profile", "auto")))
        out = diff.to_dict()
        out["eco_markdown"] = render_eco_markdown(diff)
        return out

    if name == "eprj3_impedance":
        proj = load_project(arguments["path"]) if arguments.get("path") else None
        imp = analyze_impedance(
            proj,
            stackup_name=str(arguments.get("stackup", "auto")),
            diff_spacing_mil=float(arguments.get("diff_spacing_mil", 5.0)),
        )
        return imp.to_dict()

    if name == "eprj3_autofix":
        fix = autofix_project(
            source_path=arguments["path"],
            out_path=arguments.get("out_path"),
            profile_name=str(arguments.get("profile", "auto")),
            stackup_name=arguments.get("stackup"),
            dry_run=bool(arguments.get("dry_run", False)),
        )
        return fix.to_dict()

    if name == "eprj3_cli_status":
        return detect_easyeda_cli(probe_doctor=False)

    raise ValueError(f"Unknown MCP tool: {name}")


def handle_jsonrpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 request/notification and return response or None."""
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications (no id) do not get a response
    if req_id is None and method in ("notifications/initialized", "notifications/cancelled"):
        return None

    try:
        if method == "initialize":
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "eprj3-audit", "version": __version__},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": MCP_TOOLS}
        elif method == "tools/call":
            tname = str(params.get("name", ""))
            targs = params.get("arguments") or {}
            payload = execute_tool(tname, targs)
            result = {
                "content": [
                    {"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}
                ],
                "isError": False,
            }
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    except Exception as exc:
        if method == "tools/call":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32000, "message": str(exc)},
        }


def serve_stdio(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    """Run MCP JSON-RPC 2.0 server reading newline-delimited JSON messages from stdio."""
    inp = stdin or sys.stdin
    out = stdout or sys.stdout
    for raw_line in inp:
        line = raw_line.strip()
        if not line:
            continue
        # Ignore optional HTTP-style Content-Length headers if a client sends them
        if line.lower().startswith("content-length:"):
            continue
        try:
            msg = json.loads(line)
        except Exception as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            out.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
            out.flush()
            continue

        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            out.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out.flush()
    return 0
