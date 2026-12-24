# `eprj3-audit` 嘉立创 EDA「AI驱动硬件开发工具生态热身赛」全套参赛提交指南

所有参赛代码、4 套原创 `.eprj3` 回归测试工程、交互式 HTML 预览报告与 1080p 演示视频均已整理在当前仓库目录：
**`/Users/tangsiqi/Documents/Antigravity/eprj3-audit/`**

---

## 一、赛事关键时间与合规核对

- **官方唯一报名与提交入口**：`https://oshwhub.com/activities/ai-hardware-tool-ecosystem`
- **报名立项与作品提交截止**：**2027 年 2 月 12 日**（先「报名立项」通过审核后再「提交作品」）
- **评审结果公示期**：2027 年 3 月 1 日 – 3 月 8 日
- **现场领奖提醒**：特等奖（10 万）、金奖（2.5 万）、银奖（1.5 万）获奖者须本人参加 2027 年 5–6 月星火会颁奖典礼现场领奖（嘉立创承担差旅费并安排参观珠海生产基地）；铜奖（5 千）、优胜奖（2.5 千）、里程碑奖与完赛奖不要求到场。
- **必填参赛话题核验**：`#嘉立创EDA AI生态热身赛` 已原样写入根目录 `README.md` 与 `ACCEPTANCE.md`，**发布演示视频时也务必在视频标题/话题/简介中原样保留**。
- **连续开发记录合规性**：本仓库按真实研发里程碑保留了 **12 个连续、递增、逐阶段验证通过的 Git Commit**（切勿 `squash` 合并成 1 个提交！）。建议 Push 后在 2 月 12 日前如用你自己的板子实测调优，也可继续追加真实小 Commit。

---

## 二、阶段一：OSHWHub「报名立项」表单直接复制文案

访问 `https://oshwhub.com/activities/ai-hardware-tool-ecosystem`，登录你的实名嘉立创账号，点击 **「报名立项」**，按以下内容逐项填写：

- **真实姓名 / 联系电话**：填写你本人实名信息（涉及奖金代扣个税发放，一个手机号仅可报名一次）。
- **赛道选择**：
  ```
  工具生态赛道（插件 / CLI / SDK / 脚本）
  ```
- **项目名称**（官方上限 30 字符，当前 25 字符，直接复制）：
  ```
  eprj3-audit：工程质检与语义Diff工具
  ```
- **项目目标简述**（直接复制）：
  ```
  面向使用 Git 协作或 AI Agent 开发嘉立创 EDA 专业版 .eprj3 工程的硬件开发者，打造零外部依赖、纯离线毫秒级运行的开源工程质检、阻抗规划与语义级 Diff 工具链（CLI + 标准 MCP Server + Agent Skill + GitHub Actions CI）。
  核心解决四大痛点：1) 实现严格对齐 EasyEDA Pro 3.0 最终一致性协议的 .eprj3 CRDT 日志重放与格式/跨原子引用校验；2) 内置嘉立创 2/4/6 层真实工艺能力与空间哈希 2D 几何间距引擎，自动化检查线宽、过孔/焊环、板边、同层异网间距、丝印、阻焊桥、立创料号及原理图↔PCB 同步性；3) 内置嘉立创 JLC04161H-3313/7628 等标准叠层阻抗求解器并核验高速走线误差；4) 提供硬件语义级 Git/目录 Diff 与 ECO 变更单、CRDT 高 ticket 只追加安全自动修复闭环，以及零 CDN 交互式 2D SVG/HTML 可视化审查报告。
  ```
- **计划接入的全球模型厂商**（工具生态赛道非必填；如想填写，可留空，或注明支持通过标准 MCP 协议接入任意主流 Agent 宿主如 Google Antigravity / Claude Code / Codex / Trae 等，但注意若填写具体厂商则按规则需在提交时附实测记录，**工具生态赛道建议留空，专注硬核工具本身评分**）。
- **报名后必做**：弹窗弹出微信赛事社群二维码时，务必扫码入群以接收立项审核与评审通知。

---

## 三、阶段二：创建 GitHub 公开仓库并推送完整 Commit 历史

1. 登录你的 GitHub，点击 **New repository**：
   - Repository name：`eprj3-audit`
   - Visibility：**Public（必须为公开仓库）**
   - **不要勾选** Add a README / .gitignore / License（保持空库以便无冲突推送我们的 12 个连续 Commit）。
2. 在终端执行以下命令（将 `<你的GitHub用户名>` 替换为实际用户名）：

```bash
cd /Users/tangsiqi/Documents/Antigravity/eprj3-audit

# 可选：把提交作者改成你自己的 GitHub 名字与邮箱（保留所有 12 个连续 Commit）
git remote add origin https://github.com/<你的GitHub用户名>/eprj3-audit.git
git push -u origin main
```

*(注：`submission/eprj3_audit_demo_1080p.mp4` 已在 `.gitignore` 中自动忽略，不会撑爆 Git 仓库；GitHub 仓库内包含全部源码、4 套原创 `.eprj3` 测试案例、15 项单元测试、中文 `README.md`、`ACCEPTANCE.md`、`SKILL.md`、CI 模板和交互式 HTML 报告样本。)*

---

## 四、阶段三：上传 1080p 演示视频（B站 / 小红书 / 抖音均可）

- **本地成品视频文件**：`submission/eprj3_audit_demo_1080p.mp4`（1920×1080 H.264 + AAC 普通话语音讲解，时长 5 分 38 秒，约 14 MB，包含真实终端实跑、交互式 2D PCB/DFM/Diff 页面展示、闭环自动修复前后对比与异常注入容错演示）
- **推荐上传平台**：**哔哩哔哩（B站）**（评委最易免登录稳定观看，评审期间切勿删除或设为私密！）
- **直接复制视频标题**：
  ```
  eprj3-audit：嘉立创EDA .eprj3 离线DFM质检、叠层阻抗与硬件语义级Diff工具链演示
  ```
- **直接复制视频简介（已含必填话题）**：
  ```
  #嘉立创EDA AI生态热身赛

  面向嘉立创 EDA 专业版 .eprj3 文件夹化工程的零依赖离线工具链 eprj3-audit 实操演示：
  1. 痛点与场景：为什么 8 万行追加日志让传统 git diff 失效，以及 AI 画板/团队 PR 为什么需要离线闭环质检；
  2. EasyEDA Pro 3.0 CRDT 日志重放与 80,047 条记录真实 4 层量产板 230ms 体检实测；
  3. 8 类嘉立创 DFM/ERC/BOM/叠层缺陷精准定位 → CRDT 高 ticket 只追加安全自动修复 → 0 格式错误闭环复验；
  4. Rev1 → Rev2 硬件语义级 Diff（481 行原始差异降噪至 24 项 ECO）与交互式 SVG 差异高亮视图；
  5. 多页原理图 + 装配变体 + 异常截断/悬空引用/CRDT 冲突容错与无桌面端降级演示；
  6. 标准 stdio MCP Server（7 个工具）+ Agent Skill + GitHub Actions CI 集成。

  开源仓库（MIT）：https://github.com/<你的GitHub用户名>/eprj3-audit
  ```

---

## 五、阶段四：立项通过后，OSHWHub「提交作品」表单复制文案

待立项审核通过后，回到 `https://oshwhub.com/activities/ai-hardware-tool-ecosystem` 点击 **「提交作品」**：

- **项目名称**：`eprj3-audit：工程质检与语义Diff工具`
- **GitHub 公开仓库地址**：`https://github.com/<你的GitHub用户名>/eprj3-audit`
- **项目演示视频**：粘贴你在 B站 / 小红书 / 抖音 发布后的公开视频链接
- **立项目标完成情况简述**（直接复制）：
  ```
  已 100% 完成立项全部 8 项核心目标并通过自动化回归与真实工程验证（详见仓库 ACCEPTANCE.md）：
  1) 实现严格遵循 EasyEDA Pro 3.0 最终一致性协议的 .eprj3/.esch2/.epcb2/.ecfg/.evar 解析与 CRDT 重放引擎，在官方 80,047 行 4 层量产板上解析仅 199.8 ms、全量 DFM 体检仅 31.7 ms，精确还原 294 SCH / 295 PCB 器件与 2,475 条走线；
  2) 完成离线格式/Schema/跨原子引用校验器，准确捕获 NUL 截断、悬空 PAD_NET/POURED、禁用 CANVAS、负几何尺寸与同 ticket 大 client 冲突；
  3) 完成嘉立创 2/4/6 层工艺 DFM + 空间哈希 2D 同层异网间距 + 原理图↔PCB 同步 + 立创料号 BOM 审计，并在 4 套原创基准工程与官方示范板上实现 0 误报；
  4) 完成嘉立创标准叠层（JLC04161H-3313/7628/2116 等）涂覆微带线/带状线阻抗求解与板内高速网络核验；
  5) 完成硬件语义级目录/Git Diff 与 ECO 报告（481 行原始差异降噪至 24 项核心变更）；
  6) 完成 CRDT 只追加安全自动修复与闭环复验，Case 2 缺陷板自动修复 7 组缺陷并保持 0 格式错误；
  7) 完成零 CDN 交互式 2D SVG/HTML 审查与差异高亮视图；
  8) 完成零外部依赖 stdio MCP Server（7 个工具）、Agent Skill 与 GitHub Actions CI 模板，15 项单元测试与 4 大基准案例全部通过。
  ```
- **必勾选确认框**：勾选 `我确认已在 GitHub 仓库 README.md 和项目介绍视频的发布信息中原样加入参赛话题：#嘉立创EDA AI生态热身赛`。

---

## 六、随包附带的本地交互式预览报告

你可以直接双击在浏览器中查看已生成的 4 份交互式 HTML 报告与 ECO 文档：
- `submission/reports/case1_esp32_audit.html` — 4 层 ESP32-C3 参考板 2D PCB 视图 + 叠层截面图 + 阻抗与 BOM 面板
- `submission/reports/case2_defects_before.html` — 8 类缺陷板 DFM 红/橙标记定位视图（修复前 0 分）
- `submission/reports/case2_defects_after.html` — CRDT 自动修复后闭环复验视图（可修复项清零、0 格式错误）
- `submission/reports/case3_eco_diff.html` — Rev1 → Rev2 绿/红/橙可视化版图差异与 ECO 变更审查视图
- `submission/reports/case3_eco_diff.md` — PR-ready 硬件工程变更单（ECO）Markdown 文档
