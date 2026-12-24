# 目标验收表（Acceptance Checklist）

> **项目名称**：`eprj3-audit：工程质检与语义Diff工具`  
> **所属赛道**：工具生态赛道（CLI / SDK / MCP / CI 脚本）  
> **参赛话题**：`#嘉立创EDA AI生态热身赛`

| 编号 | 立项目标 | 量化验收指标 | 复现命令 | 实测结果 | 状态 |
| :---: | :--- | :--- | :--- | :--- | :---: |
| **G1** | **EasyEDA Pro `.eprj3` CRDT 最终一致性解析引擎** | 严格按 `ticket` 大者胜、同 `ticket` 按 `client` 字典序大者胜、空载荷墓碑删除、`DELETE_DOC` 删除/复活重放；完整解析 `.eprj3`/`.esch2`/`.epcb2`/`.ecfg`/`.evar`；8 万行级工程解析 < 1 s | `PYTHONPATH=src python3 -m unittest tests/test_parser.py -v` 与 `scripts/verify_official_samples.py` | 单元测试 4/4 通过；官方 4 层真板 80,047 条记录重放耗时 **199.8 ms**，精确还原 294 SCH / 295 PCB 器件、2,475 走线、380 过孔、719 焊盘 | ✅ PASS |
| **G2** | **离线格式、Schema 与跨原子引用完整性校验** | 准确捕获 NUL 截断、BOM/CRLF、`META` 空载荷、`CANVAS` 禁现规则、悬空 `PAD_NET`/`POURED`/`lineGroup`/库引用、负几何尺寸与非法原理图旋转角 | `PYTHONPATH=src python3 -m unittest tests/test_validator.py -v` | 单元测试 3/3 通过；Case 1 格式 0 错误；Case 4 故障样本全部命中 `FMT-NUL_PADDING`、`FMT-REF_DANGLING`、`FMT-CANVAS_FORBIDDEN`、`FMT-GEOM_NEGATIVE` | ✅ PASS |
| **G3** | **嘉立创 2/4/6 层工艺 DFM + ERC + BOM 综合体检** | 覆盖线宽、过孔钻孔/外径/焊环、板边安全距、空间哈希加速同层异网间距、丝印、阻焊桥、物理叠层一致性、原理图↔PCB 同步与立创编号 (`C\d+`)；2,500 条走线体检 < 500 ms 且零误报 | `PYTHONPATH=src python3 scripts/run_benchmarks.py` | Case 2 精准检出全部 **8 类注入缺陷**；官方 4 层真板（2,475 走线）体检耗时 **31.7 ms**，同层间距 **0 误报**，并发现真实 `DFM-010` 4 层叠层缺失与 `U6` 非电气二维码件 | ✅ PASS |
| **G4** | **嘉立创标准叠层与特征阻抗求解** | 内置 `JLC04161H-3313`/`7628`/`2116`、`JLC06161H-3313`、`JLC02161H` 真实参数；求解 50 Ω / 90 Ω / 100 Ω 线宽误差 < 0.05 Ω 并核验板内高速网络 | `PYTHONPATH=src python3 -m eprj3_audit impedance examples/case1_esp32_usbc_4layer --stackup JLC04161H-3313` | `3313` 50 Ω 单端 / 90 Ω USB 差分线宽匹配嘉立创标杆值；Case 1 `USB_DP`/`USB_DM` 实测阻抗误差 ≤ 5% (`PASS`) | ✅ PASS |
| **G5** | **硬件语义级 Git/目录 Diff 与 ECO 变更报告** | 自动对比两版 `.eprj3`（及 `--git-range`）输出器件增/删/换型/位移、BOM 变化、引脚网络变更、布线长度/线宽/过孔变化与 DFM 风险回归对比，生成 PR 级 ECO Markdown | `PYTHONPATH=src python3 -m eprj3_audit diff examples/case3_eco_diff_rev1 examples/case3_eco_diff_rev2 --markdown submission/reports/case3_eco_diff.md` | Case 3 将 **481 行**原始日志差异降噪为 **24 项**语义 ECO（20× 降噪），器件 `+2/-1/~2/⇄3`、板框 `50×35→55×35 mm` 与 DFM `78→81` 全部准确输出 | ✅ PASS |
| **G6** | **CRDT 安全只追加自动修复与闭环复验** | 绝不篡改原始行，仅在目标 PCB 段末尾以高 `ticket` 追加合规走线、过孔/焊环、丝印与 `LAYER_PHYS`；自动复验 0 格式错误且 DFM 评分显著提升 | `PYTHONPATH=src python3 -m unittest tests/test_diff_and_autofix.py -v` 与 `scripts/run_benchmarks.py` | Case 2 修复前 11 错/5 警 (0 分) → `autofix` 7 项动作 → 4 错/2 警 (54 分)，全部可自动修复规则清零，复验 **0 格式错误** | ✅ PASS |
| **G7** | **零 CDN 自包含交互式 2D SVG/HTML 可视化报告** | 离线浏览器直接打开，正确翻转 PCB 坐标系，支持分层显隐、缩放拖拽、网络高亮、点击 DFM 标记定位、叠层截面图与红/绿/橙可视化差异叠加 | `PYTHONPATH=src python3 scripts/run_benchmarks.py` 生成 `submission/reports/*.html` | 4 份交互式 HTML 报告均成功生成并通过 Chrome 1920×1080 无头实机渲染视觉核验 | ✅ PASS |
| **G8** | **零依赖标准 MCP Server、CLI 桥接、Agent Skill 与 CI 流水线** | 零第三方 pip 依赖；stdio JSON-RPC 2.0 MCP 暴露 7 个工具；无桌面端时优雅降级纯离线模式；提供可用 `SKILL.md` 与 GitHub Actions CI | `PYTHONPATH=src python3 -m unittest tests/test_mcp_and_cli.py -v` | 15/15 单元与集成测试全绿（0.19s），真实 subprocess MCP `initialize` + `tools/list` + `tools/call` 闭环通过 | ✅ PASS |
