# PilotStd 能力地图 v1.1（三轴 + 证据；YAML SSOT 视图）

> 2026-12-24 08:40（Asia/Shanghai）｜ **v0.283.0 已发布**（Release 页可见）。本版用**发布状态 / 质量状态 / 范围-可用性**三轴，补证据、验证日期与验证 commit。  
> **SSOT**：`docs/plans/2026-12-23-capability-map-v1.1.yaml`（本文由它渲染，冲突以 YAML 为准；`check_capability_map.py` 按用户指示暂缓，尚未接 CI）。  
> 依据：main `7ed26b18`；Release **v0.283.0**（P1–P5 + T2 + T3；含 v0.282.0 T1 修复）、**v0.282.0**（T1 Win OCR）；PR #271 merged 7ed26b18、PR #272 merged dc394796。v1.0 保留为历史快照并修正 L4-18 残留。

## 0. 读法

- **发布状态**：`published`（Release 页可见）/ `pr_pending`（未合并未发布候选；现为空）/ `not_released` / `out_of_scope` / `not_done`。  
- **质量状态**：`verified` / `limited`（有证据但样本/场景受限）/ `unverified`（未逐行验证或真实质量未验）/ `blocked` / `n/a`（范围外）。  
- **范围/可用性**：入口/端/默认开关/受限范围；`未细分` 表示 v1.0 未记录，v1.1 迁移如实留空待补证。  
- **证据字段**：`evidence`、`verified_at`、`verified_commit`、`known_limits`、`legacy_status`。**v1.0 未逐行附证据的旧行，v1.1 一律 `quality_state=unverified`；不把旧 tag/旧文字当逐行验证。**

## 1. 四张清单（由 YAML 生成）

### A · 当前可对外承诺（`published` 且质量有逐行证据：verified/limited）

L1-07、L4-18、L4-21、L4-28、L5-01、L5-03、L5-05

> A 现在 7 行，不说明产品只有 7 个能力——v1.0 的 77 个已发布行尚无逐行证据（见 D/证据缺口）；补证前不能算逐行已验证。

### B · 仅候选 / 未发布（0 行）

无。PR #271 已合并、v0.283.0 已发布；不再有候选未发布行。

### C · 已发布但受限 / 有已知缺陷

L1-07、L4-18、L4-21、L4-28、L5-01、L5-03、L5-05

- **L5-01**：`published` v0.282.0；`limited`。v0.281.0 曾有本地 OCR 运行库漏打包缺陷（仅云端），**已随 v0.282.0 修复并发布**（资产 sha256 `f9bd925d…f58e`）；限制：T1 仅真实 exe 合成扫描公告 1 页 OCR + selfcheck/打包验证；Win 全量 GUI/真实 OCR 质量未逐项重验；无合规 UI。  
- **L4-28**：`published` v0.283.0；`limited`。仅 2 页 300dpi 合成扫描制度；结构 6/6、逐字 6/6、干扰 0、中位 11.74s；真实手机拍/倾斜/低清/长文/云端未验；质量 unverified。  
- **L4-21**：`published` v0.283.0；`limited`。已发布 v0.283.0；真实 LLM 仅 DeepSeek 合成 2 条样例冒烟（2/2 finding 过硬校验、0 invalid_output）；无金集/真实制度质量 unverified；长文/重试/限流/缓存命中未验。  
- **L4-18**：`published` v0.283.0；`limited`。OCR 仅 2 页合成扫描制度；无金集；真实扫描件/长文未验证。  
- **L1-07**：`published` v0.283.0；`limited`。真实 DeepSeek 仅合成 2 条；长文/重试/限流/成本/数据保留未验；默认 disabled。  
- **L5-03**：`published` v0.283.0；`limited`。真实浏览器仅合成样例/临时 DB；无金集；Win 不做合规 UI。  
- **L5-05**：`published` v0.283.0；`limited`。CLI 证据为合成样例；真实制度质量 unverified。  

### D · 阻塞 / 未验证 / 范围外（79 行）

- 范围外/未做：L3-09、L4-27

- 质量 `unverified`/`blocked`：L0-01、L0-02、L0-03、L0-04、L0-05、L0-06、L0-07、L0-08、L0-09、L0-10、L0-11、L0-12、L0-13、L1-01、L1-02、L1-03、L1-04、L1-05、L1-06、L1-08、L2-01、L2-02、L2-03、L2-04、L2-05、L2-06、L2-07、L2-08、L2-09、L2-10、L2-11、L2-12、L2-13、L2-14、L2-15、L3-01、L3-02、L3-03、L3-04、L3-05、L3-06、L3-07、L3-08、L3-10、L3-11、L3-12、L3-13、L3-14、L4-01、L4-02、L4-03、L4-04、L4-05、L4-06、L4-07、L4-08、L4-09、L4-10、L4-11、L4-12、L4-13、L4-14、L4-15、L4-16、L4-17、L4-19、L4-20、L4-22、L4-23、L4-24、L4-25、L4-26、L5-02、L5-04、L5-06、L5-07、L5-08

- **已发布但逐行证据缺口（77 行）**：L0-01、L0-02、L0-03、L0-04、L0-05、L0-06、L0-07、L0-08、L0-09、L0-10、L0-11、L0-12、L0-13、L1-01、L1-02、L1-03、L1-04、L1-05、L1-06、L1-08、L2-01、L2-02、L2-03、L2-04、L2-05、L2-06、L2-07、L2-08、L2-09、L2-10、L2-11、L2-12、L2-13、L2-14、L2-15、L3-01、L3-02、L3-03、L3-04、L3-05、L3-06、L3-07、L3-08、L3-10、L3-11、L3-12、L3-13、L3-14、L4-01、L4-02、L4-03、L4-04、L4-05、L4-06、L4-07、L4-08、L4-09、L4-10、L4-11、L4-12、L4-13、L4-14、L4-15、L4-16、L4-17、L4-19、L4-20、L4-22、L4-23、L4-24、L4-25、L4-26、L5-02、L5-04、L5-06、L5-07、L5-08

> 这不是说这些能力不可用；是说 v1.0 只有整批文字/旧证据，没有逐行 `evidence + verified_at + verified_commit`；v1.1 不把它们当“逐行已验证”。补证前只在 `legacy_status` 保留旧 claim。

## 2. T1 / T2 / T3 逐行回写（发布后最终）

| 行 | 能力 | 发布状态/版本 | 质量 | 范围/可用性 | 证据/验证 | 已知限制 |
|---|---|---|---|---|---|---|
| L5-01 | Win 客户端（PyQt6） | `published`；v0.282.0（含 T1 Win OCR 修复；v0.281.0 曾有本地 OCR 缺陷） | `limited` | Win 桌面全量；无合规审查 UI；v0.282.0 起本地 OCR 运行库已随包 | `docs/audits/evidence/2026-12-23-win-local-ocr/README.md`, `docs/audits/evidence/2026-12-24-release-v0.282.0.md`；2026-12-24 / `dc394796` | T1 仅真实 exe 合成扫描公告 1 页 OCR + selfcheck/打包验证；Win 全量 GUI/真实 OCR 质量未逐项重验；无合规 UI |
| L4-18 | 制度上传与解析 | `published`；v0.283.0（2026-12-24 已发布；PR #271 merged 7ed26b18） | `limited` | Web/Docker 制度上传解析（v0.283.0 已发布）；无文本层 PDF 仅注入 OCR 配置时走 L4-28；Win 本地运行库自 v0.282.0、制度 OCR 自 v0.283.0 可用 | `docs/audits/evidence/2026-12-23-legal-p5-ocr/README.md`, `docs/audits/evidence/2026-12-23-legal-p5-ocr/ocr-metrics.json`；2026-12-24 / `647c0570` | OCR 仅 2 页合成扫描制度；无金集；真实扫描件/长文未验证 |
| L4-28 | 制度扫描件 OCR 复用 | `published`；v0.283.0（2026-12-24 已发布；PR #271 merged 7ed26b18） | `limited` | Web/Docker 与 Win 本地制度扫描 PDF OCR（v0.283.0 已发布；Win 运行库 v0.282.0 起已随包）；发布后 Win 本地可用，仅云端需配置云 OCR | `docs/audits/evidence/2026-12-23-legal-p5-ocr/README.md`, `docs/audits/evidence/2026-12-23-legal-p5-ocr/ocr-metrics.json`；2026-12-24 / `647c0570` | 仅 2 页 300dpi 合成扫描制度；结构 6/6、逐字 6/6、干扰 0、中位 11.74s；真实手机拍/倾斜/低清/长文/云端未验；质量 unverified |
| L4-21 | 合规性审核 | `published`；v0.283.0（2026-12-24 已发布；PR #271 merged 7ed26b18） | `limited` | Web `/compliance` / CLI `compliance`（v0.283.0 已发布）；LLM 默认关闭，真实 provider 需显式配置凭据 | `docs/audits/evidence/2026-12-23-llm-real-smoke/README.md`, `docs/audits/evidence/2026-12-23-llm-real-smoke/real-deepseek-2026-12-24-r4.json`, `docs/audits/evidence/2026-12-23-llm-real-smoke/manual-quality-review-deepseek.json`；2026-12-24 / `647c0570` | 已发布 v0.283.0；真实 LLM 仅 DeepSeek 合成 2 条样例冒烟（2/2 finding 过硬校验、0 invalid_output）；无金集/真实制度质量 unverified；长文/重试/限流/缓存命中未验 |
| L1-07 | LLM Provider 接入 | `published`；v0.283.0（2026-12-24 已发布；PR #271 merged 7ed26b18） | `limited` | Disabled/Mock 默认；OpenAI 兼容 provider（v0.283.0 已发布）；真实 DeepSeek 仅合成冒烟 | `docs/audits/evidence/2026-12-23-llm-real-smoke/README.md`, `docs/audits/evidence/2026-12-23-llm-real-smoke/real-deepseek-2026-12-24-r4.json`, `docs/audits/evidence/2026-12-23-llm-real-smoke/manual-quality-review-deepseek.json`；2026-12-24 / `647c0570` | 真实 DeepSeek 仅合成 2 条；长文/重试/限流/成本/数据保留未验；默认 disabled |
| L5-03 | Web `/compliance` | `published`；v0.283.0（2026-12-24 已发布；PR #271 merged 7ed26b18） | `limited` | Web `/compliance`，admin-only（v0.283.0 已发布） | `docs/audits/evidence/2026-12-23-legal-p5/README.md`；2026-12-23 / `647c0570` | 真实浏览器仅合成样例/临时 DB；无金集；Win 不做合规 UI |
| L5-05 | CLI `compliance ...` | `published`；v0.283.0（2026-12-24 已发布；PR #271 merged 7ed26b18） | `limited` | CLI `compliance ...`（v0.283.0 已发布） | `docs/audits/evidence/2026-12-23-legal-p5/README.md`；2026-12-23 / `647c0570` | CLI 证据为合成样例；真实制度质量 unverified |

### 发布记录（Release 页核对）

- **v0.283.0**（2026-12-24T00:37:11Z）：https://github.com/leanmore/PilotStd/releases/tag/v0.283.0；资产 `PilotStd-v0.283.0-win64.zip` 246461804 bytes，sha256 `4368a2b857894b9b4a3d6a41ae4add7ed4227e437babe74266ed16e2c1876876`；main CI `51471074959` success；内容：P1-P5 + T2 policy OCR + T3 real LLM smoke/prompt v2 (includes v0.282.0 T1 fix)。  
- **v0.282.0**（2026-12-23T23:48:23Z）：https://github.com/leanmore/PilotStd/releases/tag/v0.282.0；资产 `PilotStd-v0.282.0-win64.zip` 246219672 bytes，sha256 `f9bd925de6bccd97b7f14a9cec474e72e0bc96488fc4c4f1c41a57144e42f58e`；main CI `51463381653` success；内容：T1 Win local OCR fix。  

### 关键结论（可直接引用）

- **T1**：v0.281.0 Win 本地 OCR 不可用（运行库漏打包，真实 exe 证实）；v0.282.0 已修复发布；真实新 exe 合成扫描公告 OCR 出 110 chars/1 条记录；质量 `limited`（仅合成公告 1 页，不是全量 OCR 质量）。  
- **T2**：制度 OCR 已接通并随 v0.283.0 发布（结构 6/6、逐字 6/6、干扰 0、中位 11.74s）；无金集→质量 `limited`/真实质量 unverified；真实手机拍/倾斜/长文/云端未验。  
- **T3**：DeepSeek 真实冒烟通过合成样例（r4：2/2 finding 过硬校验、0 invalid_output、2 ok 调用、预算 2/1643、cached=false）；v1 缺 `policy_clause_id` 致 r2 2/2 invalid_output，已修 prompt v2（未放宽硬校验）；人工质量评为 AI-assisted 仅合成冒烟；真实制度质量 unverified。  
- **Win 本地 OCR 状态**：修复已发布 v0.282.0 后，L5-01 的“已发布缺陷”改为“历史缺陷已修复”；制度扫描 OCR（L4-28）随 v0.283.0 发布后 Win 本地可用。  

## 3. 有效性缺口与本轮没做的部分

- 77 个已发布行只有 v1.0 legacy claim，缺逐行证据；YAML 已如实标 `unverified` → 下一步优先补 `evidence/verified_at/commit`（入口/安全/数据类 L0/L3/L4 优先）。  
- `check_capability_map.py`（schema/枚举/证据路径/Release 一致性/禁用词校验）按用户指示**暂缓**；YAML 字段已按未来校验器设计；落地前本文仍是人工视图，不能宣称“自动防失真”。  
- 更新流程：PR 改受影响行 → 仅 Release 页可见才把 `pr_pending` 升 `published`；缺陷/事故当日回写 `known_limits`；无金集永不升 `verified`；状态/PR 过期行进 D/复核。  
- 未验证边界照旧：无金集；真实制度 OCR/LLM 长文、adoption/在线、义务灰显；Win 合规 UI 范围外；生产仍 v0.279.0 未部署/未开调度/不跑全量。
