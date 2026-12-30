# 合并前验证批 V1 · 总览（2026-12-23 ~ 2026-12-24）

> 目标：T1 Win 本地 OCR 查实/修复、T2 制度 OCR 接通质量门、T3 真实 LLM 冒烟；并按用户放行完成 #272 / #271 合并发布。
> 口径：**已发布只以 GitHub Release 页可见为准**；生产仍 v0.279.0，未部署、未开调度、不跑全量、不写生产。能力地图已回写 v1.1（三轴+YAML SSOT）：`docs/plans/2026-12-23-capability-map-v1.1.md` / `.yaml`。

## T1 · Win 本地 OCR 可用性查实与修复 — **已发布 v0.282.0**

- 发布：[PR #272](https://github.com/leanmore/PilotStd/pull/272) 合并 commit `dc394796` → main push CI `51463381653` 全 success（version/exe/docker）；[Release v0.282.0](https://github.com/leanmore/PilotStd/releases/tag/v0.282.0) 已可见（published 2026-12-23T23:48:23Z）；资产 `PilotStd-v0.282.0-win64.zip` 246,219,672 bytes，sha256 `f9bd925de6bccd97b7f14a9cec474e72e0bc96488fc4c4f1c41a57144e42f58e`。记录：`docs/audits/evidence/2026-12-24-release-v0.282.0.md`。
- 缺陷：v0.281.0 exe 仅带 ddddocr；模型下载成功但 `rapidocr_onnxruntime/pypdfium2` 缺，`_create_local` 返回 None；真实旧 exe 公告域扫描 PDF 0 条（`local OCR dependencies not installed`/`无可用OCR提供商`）。旧 Release 资产 SHA256 与 API digest 一致。
- 修复：Win requirements 补 `rapidocr-onnxruntime==1.2.3`、`pypdfium2==5.14.0`；spec `collect_all` RapidOCR/ONNX Runtime/PDFium，缺依赖构建期 FATAL；本地重打包 +64,125,627 bytes（+61.2 MiB / +29.4%，<200MB）；selfcheck ok、verify 33/33、builders 14/14；真实新 exe 同一扫描公告 PDF：`OCR complete 1/1 pages 110 chars` → `attachment 1 rows` → 1 条 announcement_record。
- 证据：`D:\PilotStd-wt\win-local-ocr\docs\audits\evidence\2026-12-23-win-local-ocr\README.md`（已随 main 合并）；T1 证据截图/日志/DB/夹具均保留。
- 质量口径：T1 真实 exe 仅合成扫描公告 1 页；Win 全量 GUI/真实 OCR 质量未逐项重验；不写“全量 OCR 质量达标”。

## T2 · 制度文件 OCR 接通（P4 补口）— **质量门通过，随 v0.283.0 发布**

- 提交：`feat/legal-p5-entry@112eb193`；原 merge `4b2aae90`；rebase 后随 PR #271（head `647c0570`）合并 main `7ed26b18`。
- 实测：真实 RapidOCR（公告域工厂复用）2 页 300dpi 合成扫描制度（页眉/页脚/附表/公章/无文本层）：条款结构 **6/6=100%**；引文逐字 **6/6=100%**（仅折叠空白、硬校验未放松）；条款内干扰 token=0（去页眉页脚 5 行、附表截断 14 行）；中位 **11.744s**（≤30s）；`upload_policy` parsed/6 clauses。
- 实现：`policy_ocr.py` 复用 `create_ocr_provider`/`_ocr_pdf`；`parse_policy` 仅无文本层且注入 OCR 配置时触发；结构闸；`ocr_unavailable/failed/timeout/empty/quality_insufficient` 保留 unverifiable、0 条款、不可开审；无新设置键/迁移/调度；Win 本地运行库自 v0.282.0 已发布，代码随 v0.283.0。
- 边界：仅 2 页合成扫描制度；真实手机拍/倾斜/低清/重压缩/长文/云端/金集未验证；质量仍 unverified。证据：`docs/audits/evidence/2026-12-23-legal-p5-ocr/README.md`、`ocr-metrics.json`、`red-phase.md`、`green-phase.md`。

## T3 · 真实 LLM 冒烟（DeepSeek）— **真实调用已完成，合成样例通过；真实制度质量未验证**

- 端点/模型：`https://api.deepseek.com`（P3 派生 `/chat/completions`；实现不重复 `/v1`）、`deepseek-chat`、temperature 0、`openai_compatible`；凭据仅运行期环境变量 `PILOTSTD_LLM_API_KEY`，结束即 unset，未落文件/证据/日志/仓库；证据只记 host/model。
- 最终 r4（`docs/audits/evidence/2026-12-23-llm-real-smoke/real-deepseek-2026-12-24-r4.json`）：review `completed`；2/2 finding（conflict/high/pending），`invalid_output=0`、`failed=0`、`pending=0`、`terminal=2`；finding 引文逐字、source_url/ID 与冻结快照一致、confidence 0.95/0.95；2 条 llm_call_log `status=ok`、`usage_source=provider`、input 621/625、output 194/203、latency 2961/3347ms、`cached=false`；预算 `calls_used=2/10`、`tokens_used=1643`（=621+194+625+203）；估算预占 2816/2822 tokens（含 max_output 1024），按实际结算 1643，`token-estimate.json`。
- 过程（如实）：r1 旧非冲突 fixture/v1 → completed 但 finding=0（不足验证 finding）；r2 冲突 fixture/v1 → 2/2 `invalid_output/policy_clause_not_found`（v1 prompt 未给 `policy_clause_id`，模型猜 ID 被硬校验拒绝；**未放宽硬校验**）；修复 prompt **v2**（required `policy_clause_id` + system 逐字使用真实 ID；`PROMPT_VERSION=v2`；test_p4_prompt_v2）→ r3/r4 completed/finding 2/0 invalid。**invalid_output 率高是 prompt 缺陷信号，不是放宽校验的理由。**
- 人工质量评：`manual-quality-review-deepseek.json` 填 `pass`（2/2 判读正确、引文逐字、无越界引用、建议可操作），**reviewer 为 AI-assisted（非独立人工签字）**；仅合成冒烟；无金集 → 召回/精确/误报仍 unverified；不宣称真实制度质量。
- 证据：`docs/audits/evidence/2026-12-23-llm-real-smoke/README.md`（r1–r4、preflight-deepseek、manual-quality-review-deepseek、token-estimate、transcript）；onboarding 34 已更新。

## PR / Release 状态

- PR #272：merged，Release **v0.282.0** 已发布（2026-12-23T23:48:23Z）。
- PR #271：已合并 main `7ed26b18`（2026-12-24）；main push CI `51471074959` 全 success（含 version/exe/docker）；[Release v0.283.0](https://github.com/leanmore/PilotStd/releases/tag/v0.283.0) **已可见**（published 2026-12-24T00:37:11Z）；资产 `PilotStd-v0.283.0-win64.zip` 246,461,804 bytes，sha256 `4368a2b857894b9b4a3d6a41ae4add7ed4227e437babe74266ed16e2c1876876`；记录 `docs/audits/evidence/2026-12-24-release-v0.283.0.md`。
- 能力地图 v1.1 已按发布更新：`pr_pending` 清空，T1/T2/T3 关键行与 P5 关键行升为 `published` + `limited`；其余旧行逐行证据缺口仍 `unverified`；`check_capability_map.py` 按用户指示暂缓。
- 合并纪律：两次合并前均确认无 in_progress/queued push run；未 tag/Release 手工操作（由 main CI 自动）；生产未部署（仍 v0.279.0）。
