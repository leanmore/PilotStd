# 证据复核与隐私签核（P3-05，2026-12-29；2026-12-30 补测与第二轮增补）

- 复核对象：
  - `docs/audits/evidence/2026-12-29-win-local-hits-closure/` 全部新增证据（`p1-01-packaging/`、`p1-02-p3-06-viewer.md`、`p1-03-p2-10/`、`p1-04-fatal-exception/`、`p2-03-i18n-a11y/`、`p2-06-backfill/`、`p2-07-states/`、`p3-04-atexit/`、`web-parity/`、`web-e2e/`、`win-final/`、`privacy-scan/`、`README.md`）；
  - **2026-12-30 新增**：`win-final/17-*..21b-*`（打包 exe GUI CUA、SumatraPDF/Edge 实际窗口）、`docs/audits/evidence/2026-12-30-screen-reader/`、`docs/audits/evidence/2026-12-30-web-locale-live/`；
  - 收口 plan 文档：清单 v1.2、决策记录 v1.2、总报告、调研文档 `2026-12-30-archive-pdf-followup-research.md`。
- 复核人：root（执行侧；未独立第三方）。复核日期：2026-12-29，2026-12-30 增补。
- 方式：
  1. 脚本扫描（`privacy-scan/privacy-scan-result.json`，**302 个文本证据文件**）：对新增文本证据检查真实桌面账号名、`C:\Users\` 路径、Bearer/私钥/`JWT_SECRET`/`SUPERUSER_PASSWORD` 字面值、Fernet 密钥值、`desktop actor installed` 行；并对回填库文本索引抽取 150 个 35 字符片段探针扫描证据文本。**本轮扫描排除本签核与 `privacy-scan/` 输出自身**（避免检查项名称自匹配）。
  2. 图片复核：Win 本地命中截图片段列黑块遮挡（`04/05/06/09/10/11/14/15/17/19`）；Web 本地命中截图片段列 `mask` + 隐藏（`*-masked.png`）；Web PDF 渲染截图仅保留 56px 工具栏（`06/07/23`）；空态/禁用/外部结果/站点信息/初始两标签无 OCR 正文；PDFium 渲染图仅含合成英文文本；**2026-12-30 新增截图**：`18b/18`（SumatraPDF 窗口页 1/5、4/5）、`21b/21`（Edge 窗口页 1/5、4/5）按用户“实际窗口截取与渲染确认”要求保留真实标准样例页面（HG/T 20646.4-1999 第 1/4 页，公开样例；不含 OCR 片段列）；Narrator 语音回顾截图仅含控件朗读（标准号元数据）与 Narrator 提示，无 OCR 片段；web-locale 截图 `.user-tag` 已 mask、无口令/真实账号。
  3. 逐项证据完整性核对：清单 v1.2 §六/§七、总报告 §3/§9、调研文档 §A/§B。

## 1. 隐私/凭据扫描结果（2026-12-30 最终）

| 检查项 | 命中 | 判定 |
|---|---|---|
| 真实桌面账号名（字面值） | 0 | PASS |
| `C:\Users\` 路径 | 11 | PASS（占位符 `C:\Users\<USER>`/`<真实用户>`、扫描脚本 token 列表、构建日志脱敏后路径；无真实用户名） |
| Bearer 令牌 / 私钥 / Fernet 密钥值 | 0 | PASS |
| `JWT_SECRET` / `SUPERUSER_PASSWORD` 字面值 | 2+2 | PASS（web-e2e 与 web-locale 启动脚本中的变量引用 `$sec.jwt_secret`/`$sec.password`，从临时根 secret 文件读取，无字面值） |
| `desktop actor installed` 原始行 | 0 | PASS（原始日志仅在 `C:\Temp` 临时根，未复制入证据；摘录已剔除/替换账号） |
| OCR 片段探针（回填库 150 个 35 字符片段） | 0 | PASS |
| OCR 正文/PDF 字节入仓 | 0（文本扫描+图片复核；真实标准样例页截图按用户确认保留，见上） | PASS |
| 临时口令/JWT | 仅 `C:\Temp` 临时根（`.session-secret.json` 等，不入证据） | PASS |

- 结论：**无真实凭据/临时口令/JWT、无真实桌面账号、无 OCR 正文/片段入仓**；模式命中均为占位符或变量引用（详见 `privacy-scan-result.json` 的 `classification`）。真实标准样例页面截图仅见于用户确认的 SumatraPDF/Edge 窗口验证截图（`18/18b/21/21b`），非 OCR 片段列、非用户私有文档。
- 说明：`superadmin` 为临时应用账号（非真实桌面账号；登录证据不含口令）；历史证据（2026-12-27/28 等）不在本次新增范围内，未修改。

## 2. 截图遮挡复核

- Win 本地命中截图：对“命中片段”列矩形黑块遮挡（列坐标取自 UIA bounds；`04/05/06/09/10/11/14/15/17/19`），覆盖全部正文/片段；保留元数据/覆盖率/提示/按钮。
- 合成环境截图（`05`）：自造英文测试文本（`sample_policy.pdf`），仍按规范遮挡片段列；PDFium 渲染图 `13-pdfium-render-synthetic-page1.png` 仅含该合成文本。
- Web 截图：本地片段列通过 `mask` 隐藏；PDF 仅工具栏 56px 裁图（`06/07/23`）；登录页在填写前截图；外部站点结果无 OCR；`*-masked.png` 命名可识别；2026-12-30 web-locale 截图对用户标签 `.user-tag` mask、临时用户测试后删除。
- **2026-12-30 新增**：`18/18b`、`21/21b` 为用户确认的“SumatraPDF/Edge 实际窗口截取与渲染确认”；内容为公开标准样例 HGT 20646.4-1999 的页 1/4（含标题/正文）；`2026-12-30-screen-reader/narrator-speech-recap-local-results.png` 为 Narrator 语音回顾（朗读文本含标准号 HG/T 20646.4-1999 与控件描述，无片段正文）。
- 原始 CUA 截图（含片段）仅存 CUA 附件区，未复制入仓库；原始 app 日志（含账号/路径）仅存 `C:\Temp` 临时根。

## 3. 证据完整性/一致性复核（23 项 + 2026-12-30 补测）

- 23/23 项在清单 v1.2 §六有闭环结论与证据路径；总报告 §3 同步；证据文件/目录存在。
- 2026-12-30 增补核对：
  - 打包 exe GUI CUA（`win-final/17-*..21b-*`、`win-cua-report.md` §B.1）：本地 5/6/0、覆盖率 2/2、SumatraPDF 页 1/5→4/5、Edge 页 1/5→4/5、exit 0/atexit 0/fatal 0；与 `p1-01` README/证据一致；外部本轮 0/6 仅应用口径。
  - 屏幕阅读器 Narrator（`2026-12-30-screen-reader/`）：真实朗读转录与语音回顾截图一致；限制已列（静态计数/覆盖率未朗读、NVDA/JAWS 未测等）。
  - Web locale（`2026-12-30-web-locale-live/`）：Vitest 186/1592、真实浏览器 133/133（管理员/非管理员/三语/无刷新/持久化/`<html lang>`）；README 与 live-results 一致；`npm run test:native` 既有失败已记录（非本次引入，不在四件套）。
  - 调研（`docs/plans/2026-12-30-archive-pdf-followup-research.md`）：A/B 结论基于代码核查与已归档 bench 数值；未执行生产回填/FTS 实现。
  - 提交绑定：2026-12-29 实现 `bc9d8a42`、修复 `04308ba1`、测试 `a256acd4`、文档证据 `00beaa0c`；2026-12-30 Web 修复与补测文档提交见 `git log`。Web e2e 绑定 `bc9d8a42`（`web/ docker/` 无差异；`b_search.py` 仅换行格式）。
- 已记录限制（不隐藏）：打包 exe GUI CUA 已补测（限制消除）；SumatraPDF/Edge 窗口已补测；**仍待**：Firefox/Acrobat 等其它查看器/版本；Narrator 的静态计数/覆盖率朗读、NVDA/JAWS、en/zh_TW；生产真实库回填未执行（主动启动）；FTS 仅阈值/评估触发；50x 短词组 p95 1.0837ms 略超 1s（<1.5s，用户接受）；timeout 仅 SQL 阶段且合成超慢单行可超调；Web 刷新/重试重跑外部；Web `document.title` 静态中文（既有，未在本次范围）；`npm run test:native` 既有失败；UIA `0x8001010d` 仍记录；外部站点仅应用口径（D-05）。

## 4. 签核

- **复核结论：PASS（新增证据可复核、已脱敏、与清单/总报告/调研一致）**；限制已在总报告 §5/§9 与 `08-known-boundaries.md` 如实披露。
- 本签核为执行侧复核，不等同于独立第三方审计。
- 签署：root（PilotStd 执行岗），2026-12-29；2026-12-30 增补（补测/屏幕阅读器/Web 语言/调研）。


## 5. 2026-12-30 第二轮增补（FTS 埋点、遗留项）

- 复核对象新增：`docs/audits/evidence/2026-12-30-fts-telemetry/`、`docs/audits/evidence/2026-12-30-legacy-items/`；新增分析 `docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md`、决策 v1.3、清单 v1.3、收口报告 v1.3、方案 v1.31、research §B.5、边界/实施日志/测试基线/架构/契约附注。
- 隐私：`2026-12-30-fts-telemetry/privacy-check.json` 确认真实指标/合成指标/CLI 输出不含查询原文/词面/文件名/临时路径；记录键仅 13 个词长/特征/计数/耗时/来源/outcome 字段。`legacy-items-evidence.json` 只含归档计数/时间/错误码/相对来源引用，不含账号、凭据、查询原文或正文。`source-changes.txt`、日志不含真实桌面账号。未新增真实桌面账号/凭据/OCR 正文或片段入仓。组合扫描 `2026-12-30-fts-telemetry/privacy-scan.json`：29 个文件待检，真实账号/凭据/OCR 0 命中；`C:\Users\` 2 处与 `desktop actor installed` 1 处均为本签核检查项或脚本自检条件字面量（无真实路径/账号），结论 PASS。
- 图片：本轮未新增图片。
- 判定：新增证据为脱敏计数/时间/阈值产物；真实记录不含查询原文；`2026-12-30-legacy-items` 数据来自既有证据与临时日志计数，未复制临时日志/3.15GB DB。复核结论：PASS（执行侧）。
- 说明：既有目录隐私扫描（302 文本文件）继续有效；本增补未重扫旧证据，只复核本轮新增与变更文档。
