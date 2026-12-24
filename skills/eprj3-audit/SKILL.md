---
name: eprj3-audit
description: >-
  Offline EasyEDA Pro (.eprj3) CRDT log analyzer, JLCPCB DFM/ERC/BOM/stackup auditor,
  controlled impedance solver, hardware semantic Git diff & ECO generator, and safe
  append-only auto-fixer. Zero third-party Python dependencies.
  Trigger: "体检 eprj3", "嘉立创 DFM 检查", "PCB 语义 Diff", "计算阻抗线宽", "修复叠层",
  "audit eprj3", "hardware ECO diff", "JLCPCB DFM check".
license: MIT
---

# eprj3-audit Agent Skill

面向 Google Antigravity / Claude Code / Codex / Trae / QoderWork / 嘉立创专用 Agent 的 `.eprj3` 硬件工程离线质检与语义 Diff 技能包。

## 何时调用本技能

1. **打板前离线 DFM / ERC / BOM 闭环体检**：在调用嘉立创下单前或 AI 生成电路后，快速扫描线宽、过孔、焊环、板边、同层异网间距、丝印、立创编号与原理图↔PCB 同步性。
2. **高速阻抗与 4/6 层标准叠层规划**：一键求解嘉立创 `JLC04161H-3313` / `7628` / `2116` / `JLC06161H-3313` 的 50 Ω / 90 Ω / 100 Ω 线宽，并核验板内 `USB_DP`/`USB_DM` 等高速线实测误差。
3. **改版语义级 Diff 与 ECO 报告**：把数千行 `.epcb2`/`.esch2` 追加日志降噪为清晰的器件增删换移、BOM 变更、网络布线变化与 DFM 风险回归对比。
4. **CRDT 安全自动修复**：以严格递增 `ticket` 只追加方式原地修复超标细线、过孔/焊环、丝印与缺失的 4 层 `LAYER_PHYS`，并自动复验 0 格式错误。

## 推荐调用方式

### 方式 A：CLI 直接调用（零依赖）
```bash
python3 -m eprj3_audit audit <project_dir> --profile auto --with-impedance --html report.html --json
python3 -m eprj3_audit diff <rev1_dir> <rev2_dir> --markdown eco.md --html diff.html
python3 -m eprj3_audit autofix <project_dir> --out <fixed_dir> --stackup JLC04161H-3313 --json
python3 -m eprj3_audit impedance <project_dir> --stackup JLC04161H-3313 --json
```

### 方式 B：标准 MCP Server 接入
在任意 MCP 客户端配置：
```json
{
  "mcpServers": {
    "eprj3-audit": {
      "command": "python3",
      "args": ["-m", "eprj3_audit", "mcp"]
    }
  }
}
```
暴露 7 个工具：`eprj3_inspect`、`eprj3_validate`、`eprj3_audit`、`eprj3_diff`、`eprj3_impedance`、`eprj3_autofix`、`eprj3_cli_status`。
