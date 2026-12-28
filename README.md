# eprj3-audit：嘉立创 EDA 离线工程质检、阻抗规划与语义级 Diff 工具链

[![CI](https://github.com/47-tang/eprj3-audit/actions/workflows/eprj3-ci.yml/badge.svg)](https://github.com/47-tang/eprj3-audit/actions/workflows/eprj3-ci.yml)
[![Interactive Demo](https://img.shields.io/badge/在线交互报告-GitHub%20Pages-0ea5e9)](https://47-tang.github.io/eprj3-audit/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab)](#三快速安装与使用)
[![Zero Deps](https://img.shields.io/badge/Dependencies-Zero-10b981)](#三快速安装与使用)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b)](LICENSE)

> **参赛话题**：`#嘉立创EDA AI生态热身赛`  
> **参赛赛道**：工具生态赛道（CLI / SDK / MCP / CI 脚本）  
> **在线交互报告**：**[https://47-tang.github.io/eprj3-audit/](https://47-tang.github.io/eprj3-audit/)**（浏览器免安装直接体验 2D PCB 体检、DFM 定位与红绿语义 Diff）  
> **开源协议**：MIT License · **运行依赖**：Python ≥ 3.10（**零第三方依赖**，纯标准库跨平台离线运行）

---

## 效果预览（纯离线零 CDN 交互式报告）

| 4 层 ESP32-C3 参考板 DFM & 阻抗体检（97/100） | 8 类缺陷板红圈精准定位（0/100 → 自动修复闭环） |
| :---: | :---: |
| [![Case 1 体检报告](docs/assets/case1_esp32_audit.png)](https://47-tang.github.io/eprj3-audit/reports/case1_esp32_audit.html) | [![Case 2 缺陷板体检](docs/assets/case2_defects_before.png)](https://47-tang.github.io/eprj3-audit/reports/case2_defects_before.html) |

| Rev1 → Rev2 硬件语义级 Diff & ECO（481 行原始差异 → 24 项语义变更，20× 降噪） |
| :---: |
| [![Case 3 语义级 Diff 视图](docs/assets/case3_eco_diff.png)](https://47-tang.github.io/eprj3-audit/reports/case3_eco_diff.html) |

> 点击上方任意图片即可在浏览器直接打开交互式 HTML 报告（支持分层显隐、缩放拖拽、网络高亮与点击缺陷定位坐标）。

---

## 一、背景与要解决的核心工程痛点

嘉立创 EDA 专业版推出的文件夹化工程格式 **`.eprj3`** 将原理图（`.esch2`）、PCB（`.epcb2`）、规则（`.ecfg`）与装配变体（`.evar`）拆分为纯文本 JSON 记录流，正式让硬件设计迈入 Git 协作与 AI Agent 自动化时代。但在实际工程落地与 CI/CD 协作中仍存在四大硬痛点：

1. **只追加 CRDT 日志导致传统 `git diff` 不可读**：一份 4 层量产板的 `.epcb2` / `.esch2` 可达 8 万行以上，哪怕微调一根走线或移动一个电阻，都会产生数百行带 `ticket` 的 JSON 追加噪声，团队无法在 PR 中审查真正的硬件改版（ECO）。
2. **缺少纯离线、毫秒级的嘉立创 DFM 工艺体检与成本预警**：在打板下单或 CI 流水线（Linux/Ubuntu 无 GUI 环境）中，需要不启动桌面客户端即可按嘉立创 2/4/6 层真实工艺能力扫描线宽、过孔、焊环、板边、同层异网间距、阻焊桥、丝印、立创料号（LCSC `Cxxxxx`）以及物理叠层 `LAYER_PHYS` 一致性。
3. **AI 自动画板后缺少客观闭环复验与安全回写机制**：AI 生成的 `.eprj3` 工程常出现 4 层板仍沿用 2 层默认 `LAYER_PHYS`、局部细线/小过孔/小丝印或原理图与 PCB 元件不同步等问题，亟需严格遵守 EasyEDA 3.0 最终一致性协议的只追加安全修复与格式复验闭环。
4. **缺少面向多 Agent 平台的标准 MCP 接入层**：Google Antigravity、Claude Code、Codex、Trae、QoderWork 与嘉立创专用 Agent 需要统一、结构化 JSON 输出的离线质检与语义 Diff 工具。

**`eprj3-audit`** 从零构建了一套纯 Python 标准库实现的 `.eprj3` 底层引擎，打通 **「CRDT 重放解析 → 格式/引用校验 → 嘉立创 DFM/ERC/BOM 体检 → 叠层阻抗求解 → 硬件语义级 Diff/ECO → CRDT 只追加安全修复 → 交互式 SVG/HTML 可视化 → 标准 MCP Server & GitHub Actions CI」** 全链路。

---

## 二、系统架构

```mermaid
flowchart LR
    A[".eprj3 工程目录 / .epcb2 / .esch2"] --> B["parser.py<br/>EasyEDA 3.0 CRDT 日志重放引擎"]
    B --> C["validator.py<br/>帧格式 / Schema / 跨原子引用校验"]
    B --> D["dfm.py<br/>嘉立创 2/4/6层 DFM + 空间网格间距 + SCH↔PCB"]
    B --> E["impedance.py<br/>嘉立创标准叠层 + Hammerstad-Jensen / IPC 阻抗求解"]
    B --> F["diff_engine.py<br/>硬件语义级 Git/目录 Diff & ECO 报告"]
    D --> G["autofix.py<br/>CRDT 高 ticket 只追加修复 + 闭环复验"]
    E --> G
    C --> H["visualizer.py<br/>零 CDN 交互式 2D SVG/HTML 审查与差异视图"]
    D --> H
    F --> H
    B --> I["cli.py / mcp_server.py / SKILL.md / GitHub CI"]
```

### 核心技术亮点
- **严格对齐 EasyEDA Pro 3.0 最终一致性协议**：按 `(doc_type, doc_uuid)` 与归一化 `atom_id` 重放只追加日志，`ticket` 大者胜出、同 `ticket` 按 `client` 字典序**大者胜出**，完整处理空载荷墓碑删除（`|||`）与 `DELETE_DOC` 文档删除/复活。
- **高性能空间哈希网格几何引擎**：内置精确 2D 线段-线段 / 过孔-线段边沿间距计算与 50 mil 空间哈希索引，在真实 80,047 行 4 层量产板（2,475 条走线、380 个过孔、719 个焊盘）上**总耗时仅 ~230 ms**（解析 ~200 ms + 全量 DFM/间距体检 ~32 ms）。
- **嘉立创标准叠层与特征阻抗求解**：内置 `JLC04161H-3313`、`JLC04161H-7628`、`JLC04161H-2116`、`JLC06161H-3313`、`JLC02161H` 物理参数，通过 Hammerstad-Jensen 涂覆微带线与 IPC-2141 带状线二分求解 50 Ω / 90 Ω / 100 Ω 推荐线宽，并直接核验板内 `USB_DP`/`USB_DM`/`SPI_SCK` 等高速走线误差。
- **非破坏性 CRDT 安全回写**：`autofix` 绝不篡改原始日志行，而是在目标 `PCB` 文档段末尾以严格递增 `ticket` 追加合规的 `LINE`、`VIA`、`STRING`/`ATTR` 与标准 `LAYER_PHYS` 记录，并自动重放校验确保 **0 格式错误**。
- **零外部依赖 + 标准 MCP Server**：无需安装任何第三方 pip 包，开箱支持 `python3 -m eprj3_audit mcp`（JSON-RPC 2.0 over stdio，暴露 7 个工具）与 `skills/eprj3-audit/SKILL.md`。

---

## 三、快速安装与使用

### 1. 环境要求与 30 秒一键上手
仅需 **Python 3.10+**（Windows / macOS / Linux 通用，**零第三方依赖**，无需配置 `PYTHONPATH`）：

```bash
# 方式 A（推荐）：一行安装全局命令 eprj3-audit，直接拿你自己的 .eprj3 工程体检
pip install git+https://github.com/47-tang/eprj3-audit.git
eprj3-audit --help

# 方式 B：克隆仓库后免安装直接运行（内含 4 套原创基准工程）
git clone https://github.com/47-tang/eprj3-audit.git
cd eprj3-audit
python3 eprj3_audit_cli.py --help
```

*(如在完全断网环境安装本地命令，可在仓库根目录执行 `pip install --no-build-isolation --no-deps -e .`。)*

### 2. 常用命令速查

```bash
# 1) 工程概览（CRDT 重放 + 层数/板框/元件/BOM/变体统计）
python3 eprj3_audit_cli.py inspect examples/case1_esp32_usbc_4layer

# 2) 格式与跨原子引用完整性校验
python3 eprj3_audit_cli.py validate examples/case1_esp32_usbc_4layer --strict

# 3) 嘉立创 DFM + ERC + BOM + 原理图PCB一致性体检 + 交互式 HTML 报告
python3 eprj3_audit_cli.py audit examples/case2_dfm_defects_board \
  --profile auto --with-impedance --html /tmp/case2_before.html

# 4) CRDT 安全自动修复（非破坏性输出至新目录并自动闭环复验）
python3 eprj3_audit_cli.py autofix examples/case2_dfm_defects_board \
  --out /tmp/case2_fixed --stackup JLC04161H-3313

# 5) 硬件语义级 Diff & ECO 报告（支持目录对比或 --git-range HEAD~1..HEAD）
python3 eprj3_audit_cli.py diff examples/case3_eco_diff_rev1 examples/case3_eco_diff_rev2 \
  --markdown /tmp/eco.md --html /tmp/diff.html

# 6) 嘉立创标准叠层阻抗规划与板内高速网络核验
python3 eprj3_audit_cli.py impedance examples/case1_esp32_usbc_4layer --stackup JLC04161H-3313

# 7) 探测本机嘉立创EDA专业版 CLI (lceda-pro / easyeda-pro) 与离线降级状态
python3 eprj3_audit_cli.py doctor
```
*(若通过方式 A 安装了全局命令，将上面 `python3 eprj3_audit_cli.py` 直接替换为 `eprj3-audit` 即可。)*

---

## 四、4 个可复现测试案例与预期输出

仓库内置 **4 套 100% 原创、符合官方 `.eprj3` 规范的可运行测试工程及异常注入样例**，支持一键全量回归复现：

```bash
# 一键运行全部单元测试（15 项）
PYTHONPATH=src python3 -m unittest discover -s tests -v

# 一键运行 4 个端到端回归测试案例并生成交互式 HTML/ECO 报告
PYTHONPATH=src python3 scripts/run_benchmarks.py
```

| 案例目录 | 测试场景 | 复现命令 | 实测预期结果 |
| :--- | :--- | :--- | :--- |
| **`examples/case1_esp32_usbc_4layer`** | 4 层 ESP32-C3 + USB-C + BME280 标准参考板（含 `JLC04161H-3313` 叠层与 90 Ω USB 差分对） | `PYTHONPATH=src python3 -m eprj3_audit audit examples/case1_esp32_usbc_4layer --with-impedance` | 格式 **0 错误**，DFM **0 错误**，评分 **97/100**，`USB_DP`/`USB_DM` 90 Ω 差分阻抗误差 **≤ 5% (PASS)**，总耗时 ~5 ms |
| **`examples/case2_dfm_defects_board`** | 注入 **8 类真实缺陷**的 4 层控制板（3 mil 细线、6 mil 小过孔、1.5 mil 窄焊环、板边违例、2 mil 异网间距、小丝印、2 层 `LAYER_PHYS` 错配、缺失 `C5` 同步与 `R4` 立创料号） | `PYTHONPATH=src python3 -m eprj3_audit autofix examples/case2_dfm_defects_board --out /tmp/c2_fixed --stackup JLC04161H-3313` | 修复前 **11 错 / 5 警 (0 分)** → `autofix` 追加 7 组高 `ticket` 记录 → 修复后所有可自动修复项（`DFM-001/002/003/004/007/010`）全部清零，降至 **4 错 / 2 警 (54 分)** 且复验 **0 格式错误**（4 项布局/原理图级问题保留供人工确认） |
| **`examples/case3_eco_diff_rev1` → `rev2`** | 电源与接口迭代改版（AMS1117+Micro-USB → ME6211+USB-C+USBLC6 ESD、增删移器件、改板框、修细线） | `PYTHONPATH=src python3 -m eprj3_audit diff examples/case3_eco_diff_rev1 examples/case3_eco_diff_rev2 --markdown /tmp/eco.md --html /tmp/diff.html` | 原始文本差异 **481 行**降噪为 **24 项**清晰语义变更（~20× 降噪），精准输出器件 `+2/-1/~2/⇄3`、板框 `50×35→55×35 mm`、引脚网络变更与 DFM 分 `78→81` 修复记录 |
| **`examples/case4_multisheet_variants_faults`** | 双图页原理图（`Power`/`MCU`）+ `.ecfg` + `.evar` 装配变体 + 3 份损坏/边界注入文件（`faults/`） | `PYTHONPATH=src python3 scripts/run_benchmarks.py` | 2 图页 + `Standard`/`LowPower_DNP` 变体解析 0 错；`truncated_nul.epcb2` 捕获 `FMT-NUL_PADDING`；`dangling_refs.epcb2` 捕获 `FMT-REF_DANGLING`/`FMT-CANVAS_FORBIDDEN`/`FMT-GEOM_NEGATIVE`；`crdt_conflict_delete.epcb2` 正确执行同 `ticket` 大 `client` 胜出、墓碑删除与 `DELETE_DOC` |

### 外部官方真实量产板复验脚本
仓库同时提供 `scripts/verify_official_samples.py`，可直接对任意官方公开 `.eprj3` 工程（如 `easyeda/using-easyeda-cli-to-design-pcb-with-ai` 中的 4 层量产板 `prompt-badge-4layer` 或 `easyeda-eprj3-format/example/eprj3-example`）进行实测复验（出于知识产权合规，本仓库不直接再分发外部未声明许可证的工程文件）：

```bash
PYTHONPATH=src python3 scripts/verify_official_samples.py <官方工程目录路径> --html-dir /tmp/official_reports
```

实测 `prompt-badge-4layer`（80,047 条原始记录，96.52×49.53 mm，4 层板）：
- **耗时**：解析 **199.8 ms** + 全量 DFM/几何间距体检 **31.7 ms**
- **重放精度**：精确还原 **294** 个原理图器件 vs **295** 个 PCB 器件（精准识别多出的 `U6` 为嘉立创二维码非电气封装，0 误报）、**2,475** 条存活走线、**380** 个存活过孔、**719** 个变换后焊盘，同层异网间距冲突 **0 误报**
- **真实缺陷发现**：自动发现该 4 层示范板的 `LAYER_PHYS` 物理叠层仍停留在默认 2 层定义（`DFM-010`）

---

## 五、AI Agent MCP 接入与 GitHub Actions CI

### 1. 标准 MCP Server 配置（Google Antigravity / Claude Code / Codex / Trae / QoderWork）
```json
{
  "mcpServers": {
    "eprj3-audit": {
      "command": "python3",
      "args": ["-m", "eprj3_audit", "mcp"],
      "env": { "PYTHONPATH": "/绝对路径/eprj3-audit/src" }
    }
  }
}
```
注册工具列表：`eprj3_inspect`、`eprj3_validate`、`eprj3_audit`、`eprj3_diff`、`eprj3_impedance`、`eprj3_autofix`、`eprj3_cli_status`。  
配套 Agent Skill 位于 [`skills/eprj3-audit/SKILL.md`](skills/eprj3-audit/SKILL.md)。

### 2. GitHub Actions 硬件 PR 门禁
仓库内置 [`.github/workflows/eprj3-ci.yml`](.github/workflows/eprj3-ci.yml)，在每次 `.eprj3`/`.epcb2`/`.esch2` PR 提交时自动运行单元测试、DFM 卡点检查与语义 ECO 差异报告并上传交互式 HTML 工件。

---

## 六、立项目标验收与现有限制说明

完整逐项验收数据见 **[`ACCEPTANCE.md`](ACCEPTANCE.md)**（全部 8 项目标均已通过自动化回归验证）。

### 现有限制（诚实说明）
1. **复杂异形圆弧板框与弧线间距**：当前 2D 间距引擎对直线段（`LINE`）、过孔（`VIA`）和矩形/圆角板框实现了精确解析几何计算；对高阶贝塞尔/复杂圆弧铜皮（`POUR` 内部挖空与 `ARC` 曲率）采用包围盒/弦段近似，最终流片前仍建议结合嘉立创 EDA 桌面端原生 DRC 与嘉立创 DFM 客户端做最终签核。
2. **阻抗模型精度边界**：涂覆微带线与带状线解析公式对标嘉立创 Polar Si9000 参数，误差通常在 ±3%–5% 内，适用于前期规划、AI 选宽与快速审核；超高频（>10 GHz）或共面波导（CPWG）场景仍需使用 2D/3D 电磁场求解器精算。
3. **自动修复安全边界**：`autofix` 刻意仅自动修复不改变布线拓扑的参数型缺陷（线宽、过孔/焊环、丝印、物理叠层 `LAYER_PHYS`），不强行做推挤改道或自动修改原理图连接，以保证回写后的 `.eprj3` 零电气破坏风险。

---

## 七、欢迎社区试用与 Issue 反馈

非常欢迎正在使用嘉立创 EDA 专业版（`.eprj3`）的硬件开发者与 AI Agent 玩家拿自己的真实工程试跑 `eprj3-audit`：
- 发现误报、漏报、特殊封装/异形板框解析问题，或有新的嘉立创 DFM 工艺规则需求，欢迎直接提交 **[GitHub Issue](https://github.com/47-tang/eprj3-audit/issues)** 或 PR；
- 如果你通过 MCP / Agent Skill 在不同大模型宿主上跑通了实测案例，也欢迎在 Issue 中分享测试反馈，我们会持续迭代并同步更新兼容性矩阵与文档。

---

`#嘉立创EDA AI生态热身赛`
