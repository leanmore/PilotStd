# T1 · Win 本地 OCR 可用性查实与修复（2026-12-23）

> 结论：**证实 v0.281.0 已发布 Win exe 的本地 OCR 不可用（运行库漏打包）**；修复分支 `fix/win-local-ocr`（基于 `origin/main@4d55d4ef`）补 Win 依赖/spec 后本地重打包，真实新 exe 对无文本层扫描 PDF 出了 OCR 文本并解析入库。**T1 PR 停在合并前等放行；未合并/未 Release。** 仅 Win 打包修复；不启用制度 OCR（由 T2 另案质量门决定）。

## 1. 已发布缺陷证据（v0.281.0 Release）

- Release 资产：`PilotStd-v0.281.0-win64.zip`，size `217,442,399`，API `digest=sha256:fece871b5429d97c228eb8b1ab54917c7d050b38013826c1782efce7a95f96eb`；下载后本地 SHA256 **完全一致**（`FECE871B...5F96EB`）。解压后 `PilotStd.exe` = `218,222,124` bytes，SHA256 `319A9D913F5A22C726D6F4F51FADB2F34F4727D68BCF6D2A8C47C570C482E63F`。隔离目录：`C:\Temp\p5-win-ocr-release\extracted`（便携模式，config/data/logs 都在该目录下）。
- Release 依赖/打包事实：`desktop/requirements-win.txt` 只有 `-r ../requirements.txt` / PyQt6 / responses；根 requirements 与 pyproject 无 `rapidocr-onnxruntime` / `pypdfium2`；`desktop/PilotStd.spec` 只 `collect_submodules("ddddocr")` + ddddocr onnx。Docker 有这两个库（`docker/requirements-docker.txt`）。
- 真实 exe 操作与结果：
  1. 启动隔离 exe（欢迎页→开始使用；无生产数据写入）；
  2. 设置 → OCR 识别设置：识别方式选择 **本地（CPU）优先**；本地模型显示 `未安装：...models\ocr\rapidocr\1.2.3` → 点“下载本地 OCR 模型”，等待 12MB wheel 下载/校验/解压后显示 **已安装**（`00-released-exe-ocr-model-installed.png`）；即“模型下载”本身成功（纯 Python 解 wheel），但模型不等于运行库；
  3. 以本地 TLS 夹具（仅隔离测试；代理见 `harness/proxy.py`）把 `std.samr.gov.cn` 公告列表/详情/附件指向**真实合成扫描公告 PDF**（`harness/scan_announcement.pdf`，95,725 bytes，`pypdf` 提取 textlen=0；含“GB/T 99999-2026 测试标准”，同模型在项目 venv 下 OCR 出 110 chars 并可 `parse_text_table` 出 1 条）。原 exe 公告检查真实请求了列表、详情、附件（见 `03-...-proxy-requests.log`）；
  4. 原 exe 日志：`local OCR dependencies not installed: rapidocr_onnxruntime/pypdfium2` → 三云未配置 → `无可用OCR提供商` → `公告详情页未能解析出标准列表` → `announcement count mismatch ... parsed=0 diff=-1` → `公告解析为空 ... items=0`；`announcement_record` = **0**（`03-...-app.log` / `03-...-db-count.txt` / `03-...-tree.txt`）。同一次扫描的截图/树保留在 `03-released-exe-scan-announcement-*`；此前以扫描制度 PDF 夹具也复现 `local OCR dependencies not installed`（`01-released-exe-*`、`02-released-exe-*`）。
- 根因判断（代码+实机双证）：`pilotstd/announcement/ocr/__init__.py::_create_local` 先 `find_spec("rapidocr_onnxruntime")` / `find_spec("pypdfium2")`，缺库 warning 并返回 None；设置页下载模型不会安装 Python 包；spec 未收集运行库/模型，故 **Win 本地 OCR 永远不可用，仅云端**。Docker/Web 运行库在镜像里，不受影响。

## 2. 修复（分支 `fix/win-local-ocr`，基于 origin/main 4d55d4ef）

- `desktop/requirements-win.txt`：补 `rapidocr-onnxruntime==1.2.3`、`pypdfium2==5.14.0`（与 Docker 同版本；版本由 `tests/test_win_ocr_packaging.py` 锁同源）。
- `desktop/PilotStd.spec`：对 `rapidocr_onnxruntime` / `pypdfium2` / `onnxruntime` 做 `collect_all`，并并入 `datas` / `binaries` / `hiddenimports`；缺任一包构建期 `[BUILD][FATAL]`（防止再次产出“可下载模型但运行时静默不可用”的 exe）。
  - 实测构建日志：`rapidocr_onnxruntime` datas=20 hidden=12；`pypdfium2` datas=23 hidden=21；`onnxruntime` datas=317 binaries=2 hidden=168；`collect_submodules(pilotstd)=629`。
- `tests/test_win_ocr_packaging.py`：锁 Win requirements 两个包版本=Docker，且 spec 使用 collect_all/并入 datas/binaries、缺依赖 FATAL；2 passed。
- 文档同步：`docs/reference/announcement-pipeline.md`、`docs/reference/ui-components.md`、`docs/onboarding/08-known-boundaries.md`、`docs/onboarding/27-implementation-log.md`（修正“Win 可用”表述/记录修复）。
- **本地重打包**：`PYTHONPATH=<worktree> python -m PyInstaller desktop/PilotStd.spec --noconfirm --clean` → exit 0；`scripts/verify_win_bundle.py dist/PilotStd.exe --expect-builders 14` → **PASS 33/33 关键模块，构建器 14/14**；`dist/PilotStd.exe --selfcheck` → exit 0 / ok=true（`10-fixed-exe-selfcheck.json`）。

### 体积增量
| | 旧 v0.281.0 exe | 新修复 exe | 增量 |
|---|---:|---:|---:|
| bytes | 218,222,124 | 282,347,751 | **+64,125,627**（+29.4%） |
| MiB | 208.1 | 269.3 | **+61.2 MiB** |

<200MB 阈值（+61.2 MiB）；未超限。新 exe SHA256 `5DA25150A6BF1692CF49EB2CAA7D47E75C8876F6E936755D44EBCE63DB89A586`。

## 3. 修复后真实 exe 重测（同一扫描公告 PDF / 同一本地公告夹具）

- 新 exe 复制到同一已批准隔离运行路径（`C:\Temp\p5-win-ocr-release\extracted`），清空临时 data/config/logs（保留已由旧 exe 下载的模型文件），config：`ocr.provider=local`、`announcement.enabled=true`、`skip_welcome=true`，`.env` 指向本地 TLS 夹具代理（仅 `std.samr.gov.cn`/`std.sacinfo.org.cn` 的合成公告/附件；无真实来源、无生产写入）。
- 启动新 exe → 公告检查（自动后台抓取）真实请求了 `/noc/search/nocGBPage` → `/gnoc/queryInfo?id=P5-OCR-0001` → `/attachments/scan_announcement.pdf`；**无** `local OCR dependencies not installed`；日志：
  - `OCR complete: 1/1 pages, 110 chars`
  - `attachment 1 rows > HTML 0 rows; use attachment as primary`
  - `公告解析成功: type=gb code=2026年第1号 items=1`
  - `announcement_record 入库: inserted=1 duplicates=0 (items=1)`
- 隔离 DB 的 `announcement_record` = 1：`standard_number=GB/T99999-2026`、`std_name=测试标准 ...`、`source_site=announcement_gb`（`10-fixed-exe-announcement_record.json`）；截图 `10-fixed-exe-scan-pdf-ocr-success.png`，日志/树 `10-fixed-exe-app.log`/`10-fixed-exe-tree.txt`，代理请求 `10-fixed-exe-proxy-requests.log`。
- 结论：**修复有效**——同一“无文本层扫描公告 PDF”路径，旧 exe 0 条且 provider 缺失，新 exe OCR 出 110 chars 并解析出 1 条公告记录。该测试仅证明 Win 打包+本地 OCR 链路可用，不声称 OCR 质量/全量公告；制度 OCR 质量门见 T2 证据。

## 4. 边界 / 未验证

- 测试夹具为**本地合成**公告/扫描 PDF（经本地 TLS 代理注入），不是真实 SAMR/真实业务公告；不发送真实制度文件；不产生生产数据。代理/证书/PDF/脚本只在 `harness/` 证据目录和 `%TEMP%` 测试目录，不入产品代码。
- 未做 OCR 多页/低质量/表格/公章质量评估（T2 制度域另测；公告域本次仅 1 页合成扫描件）；未验证真实云端 OCR；未做 Win 全量 GUI 回归（仅真实 exe OCR 路径 + selfcheck + 打包验证）；CI 以 PR 结果为准。
- 修复仅进 `fix/win-local-ocr` 分支与独立 PR；**未合并 main、未 Release**；已发布版本仍为 v0.281.0 的缺陷状态，直到后续放行/发布。Release 只以 Release 页可见为准。
