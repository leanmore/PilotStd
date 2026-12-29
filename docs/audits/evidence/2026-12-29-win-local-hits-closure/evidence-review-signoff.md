# 证据复核与隐私签核（P3-05，2026-12-29）

- 复核对象：`docs/audits/evidence/2026-12-29-win-local-hits-closure/` 全部新增证据（`p1-01-packaging/`、`p1-02-p3-06-viewer.md`、`p1-03-p2-10/`、`p1-04-fatal-exception/`、`p2-03-i18n-a11y/`、`p2-06-backfill/`、`p2-07-states/`、`p3-04-atexit/`、`web-parity/`、`web-e2e/`、`win-final/`、`privacy-scan/`、`README.md`）以及 3 份收口 plan 文档（清单 v1.2、决策记录、总报告）。
- 复核人：root（执行侧；未独立第三方）。复核日期：2026-12-29。
- 方式：
  1. 脚本扫描（`privacy-scan/privacy-scan-result.json`）：对 **284 个文本证据文件**检查真实桌面账号名、`C:\Users\` 路径、Bearer/私钥/`JWT_SECRET`/`SUPERUSER_PASSWORD` 字面值、Fernet 密钥值、`desktop actor installed` 行；并对回填库文本索引抽取 **150 个 35 字符片段探针**扫描证据文本；
  2. 图片复核：Win 本地命中截图片段列黑块遮挡（`04/05/06/09/10/11/14/15`）；Web 本地命中截图片段列 `mask` + 隐藏（文件名 `*-masked.png`）；PDF 渲染截图仅保留 56px 工具栏（`06/07/23`）；空态/禁用/外部结果/站点信息/初始两标签无 OCR 正文；PDFium 渲染图仅含合成英文文本（`Article 1/2`）；
  3. 逐项证据完整性核对：清单 v1.2 §六与总报告 §3/§7。

## 1. 隐私/凭据扫描结果

| 检查项 | 命中 | 判定 |
|---|---|---|
| 真实桌面账号名（字面值） | 0 | PASS |
| `C:\Users\` 路径 | 14 | PASS（占位符 `C:\Users\<USER>`/`<真实用户>`、扫描脚本的 token 列表、构建日志脱敏后路径、本签核的检查项说明；无真实用户名） |
| Bearer 令牌 / 私钥 / Fernet 密钥值 | 0 | PASS |
| `JWT_SECRET` / `SUPERUSER_PASSWORD` 字面值 | 1+1 | PASS（web-e2e 启动脚本中的变量引用 `$sec.jwt_secret`/`$sec.password`，从临时根 secret 文件读取，无字面值） |
| `desktop actor installed` 原始行 | 0 | PASS（原始日志仅在 `C:\Temp` 临时根，未复制入证据；摘录已剔除/替换账号） |
| OCR 片段探针（回填库 150 个 35 字符片段） | 0 | PASS |
| OCR 正文/PDF 字节入仓 | 0（文本扫描+图片复核） | PASS |
| 临时口令/JWT | 仅 `C:\Temp\pilotstd-web-closure-20261229\logs\.session-secret.json`（临时根，不入证据） | PASS |

- 结论：**无 OCR 正文/片段、无 PDF 字节、无凭据/临时口令/JWT、无真实桌面账号入仓**；模式命中均为占位符或变量引用（已在 `privacy-scan-result.json` 的 `classification` 说明）。
- 说明：`superadmin` 为临时应用账号（非真实桌面账号；登录证据不含口令）；历史证据（2026-12-27/28 等）不在本次新增范围内，未修改。

## 2. 截图遮挡复核

- Win 本地命中截图：对“命中片段”列矩形黑块遮挡（列坐标取自 UIA bounds；`04/05/06/09/10/11/14/15`），遮挡覆盖全部正文/片段；保留标准号/名称/状态/页码/文件名/覆盖率/提示/按钮（元数据可复核）。
- 合成环境截图（`05`）：内容为自造英文测试文本（`sample_policy.pdf`），仍按规范遮挡片段列；PDF 渲染图 `13-pdfium-render-synthetic-page1.png` 仅含该合成文本。
- Web 截图：本地片段列通过 `mask` 隐藏；PDF 仅工具栏 56px 裁图（`06/07/23`）；登录页在填写前截图；外部站点结果无 OCR；`*-masked.png` 命名可识别。
- 原始 CUA 截图（含片段）仅存 CUA 附件区，未复制入仓库；原始 app 日志（含账号/路径）仅存 `C:\Temp` 临时根。

## 3. 证据完整性/一致性复核（23 项）

- 23/23 项在清单 v1.2 §六有闭环结论与证据路径；总报告 §3 同步；证据文件/目录存在（`p1-01-packaging/` README/final2、`p1-02-p3-06-viewer.md`、`p1-03-p2-10/`、`p1-04-fatal-exception/`、`p2-03-i18n-a11y/`、`p2-06-backfill/`、`p2-07-states/`、`p3-04-atexit/`、`web-parity/`、`web-e2e/`、`win-final/`、`privacy-scan/`）。
- 交叉核对要点：
  - Win CUA 数字（`管道材料` 本地 5、`公称直径` 6、空词 0；回填库 30/30、619 页、28 完成/2 部分；最终代码源运行 5/6/0）与证据截图/UI 树一致；打包 exe 的数字以 `p1-01` expected-local-hits 与最终代码源运行对照（exe 内 GUI 点击级 CUA 未执行，见限制）。
  - Web e2e 653/653（5 组）；bench（37/37、p95 25.021/161.209/769.380ms、短词组 1,083.737ms）；回填（30/30、28+2、619 行/514,226 字符、1575.428s）；Win 矩阵（9/9、36/36、3/3、60/60）；Python 404 passed；Web 184/1580；均与各证据原文一致。
  - 提交绑定：实现 `bc9d8a42`、修复 `04308ba1`、测试 `a256acd4`；Web e2e 绑定 `bc9d8a42`（`git diff bc9d8a42..a256acd4 -- web/ docker/` 为空；`b_search.py` 仅换行格式）；打包/DB/最终代码源运行 CUA 绑定 `04308ba1`/`a256acd4`。`p1-01-packaging/final/README-bc9d8a42.md` 的 3 处相对链接已修正（`../superseded-bfc97e18/`、`db-experiments.md`），G-056 通过。
  - 历史证据未改；旧 `2026-12-27/28` 报告/JSON 中的旧 scope_hint/旧布局保留为历史；新口径以方案 v1.29、契约 v0.8、清单 v1.2、总报告为准。
- 已记录限制（不隐藏）：打包 exe GUI 点击级 CUA 因 `APP_ACCESS_TIMED_OUT` 未执行（以 exe 构建/verify/selfcheck/CLI/DB 矩阵/真实启动 + 最终代码源运行 CUA 替代）；SumatraPDF/Edge CUA 授权超时（以进程命令行+PDFium 回读+Web Chromium 真实渲染替代）；P3-04 exe GUI 正常退出未验证；50x 短词组 p95 略超 1s 目标；timeout 仅 SQL 阶段且合成超慢单行可超调；Web 刷新/重试重跑外部；回填仅临时 30 样本库（非生产）；旧跨 Python 冻结 DB 兼容边界（同版本自愈）；Web 管理员语言设置下拉为既有缺陷（持久化偏好+reload 正常）；Web 站点信息为内联二级（Win 为二级页签）。

## 4. 签核

- **复核结论：PASS（新增证据可复核、已脱敏、与清单/总报告一致）**；以上限制已在总报告 §5 与 `08-known-boundaries.md` 如实披露。
- 本签核为执行侧复核，不等同于独立第三方审计；用户/评审如要求打包 exe 内逐项 CUA、SumatraPDF 窗口视觉或生产回填，请在授权/窗口后补做。
- 签署：root（PilotStd 执行岗），2026-12-29（Asia/Shanghai）。
