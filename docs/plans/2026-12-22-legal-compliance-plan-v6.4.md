# PilotStd 法规合规扩展方案 v6.4（定稿：两层重写 + `usable_until` 单标量 + generation 失效协议）

> 2026-12-22 ｜ **v6.4 定稿**：在 v6.3 单标量 `usable_until` 上补 **失效协议（S1）**：来源级 `state_generation`（任何 drift_mode / task_state / 窗口参数变更在同一事务里 +1）＋ 每文档结论 `based_on_generation`；使用层要求 `based_on_generation == 当前 state_generation`，不等（stale）即不可信、走兜底。**「喂（活性喂养）且信（当前态可信）且失效（源态一变旧结论立即作废）」三件套齐。** 同版补：S2 `coverage_annotation` 的效力（非 null → finding 必须人工复核 / confidence 降档）；S3 宽限窗加硬上界 `min(覆盖时刻, 降级时刻 + detail_rotation_days)`，超界告警转人工；S4 证据闸 = 存在性（不看新鲜）、新鲜度全交新鲜闸。**本版不再引入任何新状态维度（generation 只是版本号），补完即这套 freshness 设计的终态。**
> **唯一现行版本**。旧版 v5.1–v5.14、v6.0、v6.1 只作历史记录；凡冲突以本文为准。

## 0. 已定口径

1. **自动采集是主线**。flk 的 robots 风险用户知情并承担；只用公开官方入口、低速、留痕，不绕过验证码/登录。
2. **两条平行的数据能力**：标准（已有：查询/下载/归档/公告/时效）；**法规 / 部门规章 / 规范性文件**（新：独立数据域 `legal_*`，不注册 `ALL_ADAPTERS` / 标准能力书 / 标准路由）。
3. **合规审查建在这两条数据线之上**：取数可以用本地库，也**可以联网查询、复用项目现有查询适配器**；本地库是为了更快、更准。
4. **两种审核（本方案用词，不是 ISO 管理体系「有效性」）**：
   - **合规性审核**：公司制度/产品/行为 ↔ 适用要求（法律、行政法规、地方性法规、部门规章、规范性文件、标准、合同、内部制度等）→ 违反什么、漏掉什么义务；
   - **有效性审核**：被引用 / 作为依据的法规、标准是否**现行有效**（状态、版本、是否废止/被代替/改版、编号名称年份是否正确、引用是否最新）。
5. **标准依据不止「强制性」**：强制性国家标准必须；被法律法规/强制性标准引用、企业自我声明采用、合同约定、企业文件自己引用的**推荐性标准**同样有约束力；前提是标准库是最新的。
6. **采集不设限**：不预设行业/地区/企业类型（全量采集）。scope 是**每次审核时用户给的输入参数**，用来筛，不预先砍能力；依据的适用性元数据从来源采集/回填，允许暂空。
7. **复核**：至少每年一次全面复核 + 事件驱动（依据变了 / 公司自己变了就重审）。
8. **能做成适配器的做成适配器**：法规来源、依据提供器（法规 / 标准 / 在线查询）、LLM Provider 走可插拔适配器 + 注册表。
9. **全量没有退路 = 代码里不许有「抓不全也能过」的路径**（不是开发阶段去下载全量）。
10. **开发与合并纪律（2026-12-21）**：P1-A/P1-B 提前合入 main（v0.281.0，未部署）——不 revert、不动 main；整项开发完成并验证前，**不再往 main 合任何东西**，不部署、不写生产。
11. **全量周期是运行期的事，不是开发放行闸门**：开发只验能力；运行期看两条不变量——A 全量收敛性、B 吞吐预算（§9）。
12. **两层分开**（本次重写的第一原则）：
    - **数据抓取层**只产出「事实」：抓回来的文档/条款、状态、证据、时间戳、来源质量、留痕；**不回答「能不能被引用 / 放不放行」**。
    - **数据使用层**（合规审查）消费这些事实 + 可联网查询，**由它**判断「这条依据能不能引用」，出 finding、出报告。
    - 「闸门 / 放行」是使用层的规则；抓取层不替使用层判。

## 1. 两层架构（先看这张图）

```
┌─ 数据抓取层（产出事实）────────────────────────────────────────────┐
│  标准线（已有）：标准库 / standard_validity / 标准公告 / 文件        │
│  法规线（新）  ：flk、部委来源 → 全量 / 增量 / 对账 → 解析 → 入库     │
│                                                                    │
│  做：抓取、解析、入库、时效与状态维护、复检、抽样、配额、熔断、留痕   │
│  产出：legal_document / legal_clause / validity(status/evidence)    │
│        list_at / detail_at / next_check_at / last_sampled_at        │
│        drift_mode / task_state、legal_source_snapshot、失败清单      │
│  不做：这条能不能被引用、要不要放行                                │
└────────────────────────────────────────────────────────────────────┘
                          │ 事实 / 状态 / 证据 / 时间戳 / 来源质量
                          ▼
┌─ 数据使用层（消费事实）────────────────────────────────────────────┐
│  合规审查 / 有效性审核                                             │
│  · 用户给 scope 和对象（制度/产品/…）                               │
│  · 取适用依据：本地库 + 联网查询 / 现有查询适配器                    │
│  · 准入判断（闸门）：现行有效、有 L2 证据、见证可接受、适用性命中    │
│  · 对照 → finding → 报告；事件驱动重审 / 年度复核                  │
└────────────────────────────────────────────────────────────────────┘
```

- **抓取层只回答「事实是什么、什么时候的事实、来源质量如何」**。
- **使用层才回答「这条事实能不能作为依据被引用」**。
- **两层的接口是 §5.8 的可信结论契约**：抓取层对外只给已折算的 `witness_conclusion = {type, usable_until, at, coverage_annotation, based_on_generation}` 和已仲裁的唯一 `status`；使用层**不认识** `drift_mode` / `task_state` / 窗口天数 / flip。使用层的兜底现查只作本次审查的一次性快照，不回写抓取层。

## 2. 当前状态（2026-12-21）

- main `4d55d4ef`（v0.281.0，schema 96）；生产 `/api/health` 实测仍 `8564f649` = v0.279.0 / schema 94（未部署新版）。
- P1-A（`01338f4e`）：法规域 5 表 `legal_document` / `legal_version` / `legal_clause` / `legal_validity` / `legal_source_snapshot`；flk 客户端、DOCX 解析、规范化、持久化、采集器。
- P1-B（`04b1067d`）：`legal_sync_run` / `legal_ingest_job`；full / incremental / reconcile；断点续抓；`gbrq` 增量；CLI `legal sync` / `legal runs`；Docker scheduler 接线；`legal.*` 配置。
- **P1 待修正**：增量前置基线、删 lookback 首次覆盖、全量完成后追平、§9 验收对齐、配置偏差、状态漂移检测（reconcile 的 sxx 对比 + `next_check_at` 到期复检）、**§5.7 新鲜度模型**（双见证 `{list_at, detail_at}` / 逐文档可接受见证 / 稳态-迁移双不变量 / task_state 枚举 / property test）。
- P2（广域来源：部委规章 + 规范性文件、标准依据提供器）、P3（LLM）、P4（合规审查 MVP）、P5（入口收尾）未做。

## 3. 数据源与实测事实

### 3.1 flk（全国法律法规数据库）

- 列表 `POST /law-search/search/list`，无过滤全量；返回 `total`、`rows`，每页 50（1..200）。
- 行字段 12 个：`bbbs`、`title`、`titleHightLightList`、`gbrq`/`sxrq`（深页可能 null）、`sxx`（**1 已废止 / 2 已修改 / 3 有效 / 4 尚未生效**）、`zdjgName`/`zdjgCodeId`、`flxz`、`flfgCodeId`、`score` 等。
- 详情 `GET /law-search/search/flfgDetails?bbbs=…`；**`content.children` 只有目录标题，没有条文正文**（实测证伪 v4.3 假设）。
- 正文：`GET /law-search/download/pc?format=docx&bbbs=…` → 签名 `data.url` → 下载 DOCX → python-docx 解析。
  - `content=null` **不得**作为「无正文 / 解析失败」判据。
  - `ossFile` → 下载对象路径必须与详情对应字段一致（docx→`ossWordPath`，pdf→`ossPdfPath`）；`ossFile` 无哈希 → `raw_file_sha256` 由下载字节本地算。
  - 决定类文书无「第X条」→ 按大写序号/全文回退；无文本 → `unparsed`/`failed`，不造条款。
- 量级：无过滤 `total` 实测 31,868→31,869（动态，不写死）；全量约 **96,245 次 HTTP**；`daily_cap=5000` 下约 **19.3 天 → 约 20 个日历日**；1 QPS 长跑未验——周期是估算、**非工期承诺**。
- 节流：`qps=1`、`daily_cap=5000`（按 `legal_source_snapshot` 当日计数，含失败响应）；不复用 `DailyQuotaTracker`（其全局上限 1000）。
- 状态映射（见 §4.3）。
- **`sxx=2 已修改` 存疑**：不直接判「被代替、不作依据」；先按 `lsyg` 找最新版本；`lsyg/xgwj` 语义验证前标 `unverifiable`。**宁可暂缺，不引用存疑**。
- 其他来源（部委 / 规范性文件）尚未接入（P2-A），不宣称已知其字段。

### 3.2 标准依据

- 只读既有 `standards` / `standard_validity` / 标准公告 / `standard_info_cache` / 本地标准文件；**不修改**标准主表。
- 范围：强制性国家标准 + 被法律法规/强标引用、企业声明采用、合同约定、企业文件自己引用的推荐性标准。
- **前提：标准库的有效性数据最新**（标准公告 / 时效更新正常工作）。
- 无法确认「强制/被引用/现行有效」或无文本 → `unverifiable`，不引用。

## 4. 数据模型（按两层）

### 4.1 抓取层 `legal_*`

- `legal_document`：`source_site + source_doc_id(bbbs)` 唯一身份；`title, doc_no, doc_type, issuing_authority, publish_date, effective_date, validity_status, raw_status_code, source_url, content_status(pending/parsed/unparsed/failed), content_hash, raw_file_sha256, jurisdiction, applicability_tags_json, meta_json, fetched_at, updated_at` 等。
- `legal_version`：`lsyg`（`legal_document_id, version_key, publish_date, status, is_current, source_doc_id`）；`xgwj` 只作 L1 否定证据线索。
- `legal_clause`：`legal_document_id, clause_no（第X条 / 第X条之一）, parent_id, text, text_hash, source_url`；按条聚合续段/表格；章节标题仅结构。
- `legal_validity`：`legal_document_id PK, status, last_status, evidence, evidence_level, last_checked_at, last_swept_at, next_check_at, check_count, manual_confirmed_at, list_at, detail_at, last_sampled_at`。
  - **`list_at`** = 最近一次 reconcile 列表 sxx 比对成功时刻（抓取层维护）；
  - **`detail_at`** = 最近一次 detail 复检成功（L2 证据）时刻；
  - **`last_sampled_at`** = 最近一次被 drift 抽样（校验性 detail）命中（仅审计，不参与使用层判定）；
  - `last_checked_at` / `last_swept_at` 仅审计列（**由 `list_at`/`detail_at` 派生的历史镜像，仅旧审计查询用；判定一律用 `list_at`/`detail_at`**）；`manual_confirmed_at` 只记录有证据的人工确认。
- `legal_source_snapshot`：`id, source_site, request_url, method, request_params_json, response_sha256, http_status, fetched_at, fetch_mode`；每个收到响应的请求一行（含失败；签名 URL 去 query）。索引 `(source_site, fetched_at)` 当日计数。
- `legal_sync_run`：`id, source_site, mode(full/incremental/reconcile), status(listing/ingesting/paused/completed/completed_with_failures/failed), started_at, updated_at, finished_at, window_start, window_end, total_at_start, page_size, next_page, list_complete, notes_json, last_error, pause_reason`。
  - **`pause_reason` 独立列**：`daily_cap / circuit_break / max_jobs` 等。`daily_cap`、`max_jobs` 可自动/手动 resume；**`circuit_break` 不自动 resume**，须人工确认。
- `legal_ingest_job`：`run_id, source_site, source_doc_id, row_json, status(pending/running/done/failed), attempts, last_error, created_at, updated_at`；`UNIQUE(run_id, source_doc_id)`。
- **来源级运行态（可审计，存 DB / config 均可）**：`drift_mode ∈ {healthy, degraded, pending_healthy}`、`task_state ∈ {scheduled, paused_daily_cap, paused_circuit_break, skipped, disabled}`、`reconcile_period_days`（默认 7）、`detail_rotation_days`（默认 30）。
  - **窗口值一律由这两个周期派生**（见 §5.7），不出现第二处独立阈值。

### 4.2 使用层（合规审查 / LLM）

- `compliance_review`、`compliance_review_item`、`compliance_finding`、`compliance_basis_snapshot`（逐条依据全文 + hash）、`compliance_basis_text`（**内容寻址**：正文按 `text_hash` 存一份，不可变、永不删；快照存 hash + metadata）、`legal_obligation`、`compliance_obligation_check`、`llm_call_log` 等（后续阶段建）。
- **哈希不等于内容**：哈希只作完整性校验；正文必须落库（内容寻址库）；内容库的 `text_hash` 必须与 `legal_clause` / 快照同一 `normalization.py` 口径。
- 引用关系来自 `compliance_basis_snapshot`（review ↔ basis）；报告/复核以快照为准。

### 4.3 状态映射与证据口径（抓取层事实）

- 复用 `pilotstd/core/status.py::Status` 既有限面值与 `normalize_status()`，不另写字面量。
- flk `sxx`：`3 有效` → `现行`（`sxrq>今天` → `即将实施`）；`4 尚未生效` → `即将实施`；`1 已废止` → `废止`；`缺失/空` → `待确认`；未知 → `未知`。
- **`sxx=2 已修改`**：不直接判「被代替、不作依据」——先按 `lsyg` 找最新版本；`lsyg/xgwj` 语义验证前标 `unverifiable`。**宁可暂缺，不引用存疑**。
- 证据分层：flk 官方库实时返回值（`sxx`）属 L2 正面证据；`xgwj` 中废止/修改决定属 L1 否定证据（只信否定、需正确解析范围）；本地历史 L3 不得把未知变现行。

## 5. 数据抓取层（只产出事实，不做放行）

### 5.1 全量（full）

- `legal sync --source flk --mode full`：run 以 `total_at_start` 快照为基准，无过滤列表分页到 `ceil(total/page_size)`；`list_seen == total_at_start`；跨页 bbbs 去重，重复数=0；运行中 total 变化只写 notes，**不与 20 天后的 total 比零误差**。
- 先写 jobs 再推进 `next_page`；崩溃可重放该页。`UNIQUE(run_id, source_doc_id)`。
- 每文档：document + validity → detail 元数据/版本 → 签名链接 → 官方 DOCX → 解析 → 条款/哈希/路径校验/`raw_file_sha256`。
- 短页 / 去重后数量不足 → `failed`，不冒充抓满。job 失败保留 `last_error`；不写「全部成功」。
- 续抓：`pending→running`（attempts+1）；`ok/unchanged→done`；坏档/空正文/协议错→failed；`DailyCapReached`→job 回 pending、run `paused`；resume 时 stale `running`→pending（记 notes）；`done` 不重做。`completed_with_failures` 单独标。
- 水位只认 `completed`（completed_with_failures / paused / failed 不推进）。
- **全量后追平**：full completed 后、进入日常增量前，必须 `reconcile`（无日期全量列表，只补缺失 bbbs）或从 full 快照日到今天的增量窗口（覆盖整段填充期，不是 today−30）。
- **两类一次性峰值**：**首次 sxx 对比追平**与**填充期追平**——串行、分日、各占当日剩余配额、各留熔断余量；一般先完成填充追平，再开首次 sxx 对比追平，不得同窗叠加。
- 首轮 sxx 对比/填充期追平分日执行时**逐文档**推进 `list_at`；未比对文档保留旧值，不得当本周期已扫（使用层的 freshness 读 `list_at`，不看「来源 reconcile 整体成功」）。

### 5.2 增量（incremental）

- **前置**：该 source 必须已有 `mode='full'` 且 `status='completed'` 的 run；没有 → **拒绝启动增量**（CLI 非 0，提示先 full），不自动改跑、不降级。`completed_with_failures / paused / failed` 的 full 不算基线；reconcile 不算基线。
- **删掉「无 completed 增量历史 → today − lookback_days」的首次覆盖兜底**；`lookback_days` 只在已有全量基线之后作首次增量窗口。
- 窗口：`gbrq=[window_start, window_end]`；无历史用 lookback=30；有历史用 `last completed window_end − overlap(30) + 1` → today；失败/暂停不推进水位；不因「整页已知」提前停。
- 日常：每日增量 window = [上次 completed 窗口尾 − overlap + 1, today]；中间几天没跑 → 窗口自然覆盖整段（end 总是 today）；周期 reconcile（周）补 `gbrq=null` 与缺失。
- 调度默认：`legal.incremental.enabled=false`、`legal.reconcile.enabled=false`、**不设 `full_sync_on_init`**。`legal.incremental.enabled` 是「每日同步心跳」：full 未完成时先 resume 那个 paused full（既有行为），full completed 后才做增量；**full 存在且首次因 daily_cap 进 paused 之后才开**；`legal.reconcile.enabled` 在 full completed 后才开。

### 5.3 对账 reconcile 与状态漂移（抓取层）

- `mode=reconcile`：无日期全量列表（≈638 页/次，不是数万请求）；**缺失 bbbs → 入 job**；**已存在文档要比较列表行 `sxx`/`sxrq` 与本地 status** → 不一致 → detail 复核 → 写 `legal_validity` + 证据 → 状态漂移事实落库。
- **null-safe**：`sxx` 或 `sxrq` 为 null/缺失 → 该字段无信息、不作变更依据（不可当伪漂移）；**但 null 不等于忽略**：列表 `sxx` 为 null/缺失的文档 → 进 **detail 复检队列**（按文档 `next_check_at` 兜底）。
- **next_check_at**：主要服务 `sxx=4 即将实施` → 按生效日到期复检、到期转现行要重判；正常现行不另设轮询（靠 reconcile 周扫）。null-sxx 例外走 detail 队列。
- **列表比对绝不刷新 `detail_at` / evidence**；未变更文档的「新」来自 `list_at` 前进，而非伪造 detail 证据。
- 当前 main 代码的现状（P1 修正要做）：reconcile 对已存在文档是 `continue`；`next_check_at` 从未写入；**没有状态复检队列**（连 sxx=4 到期复检也没有）。

### 5.4 统一 detail 复检队列

- 三股流量**合成一条队列**：`sxx=4` 到期复检、null-sxx 文档复检、degraded 轮转 detail。按 `legal_document_id` 去重、统一 `next_check_at` 调度；同一文档不重复发 detail。
- **优先级**：**① sxx=4 到期（按生效日，最优先；预留配额）＞ ② null-sxx（按窗口临期度）＞ ③ degraded 轮转（bulk，可摊）**；同档按到期先后；aging 防长尾；sxx=4 先扣预留配额，不得被 bulk 饿死。
- healthy 源 null-sxx 文档：每篇 **≤30 天**（= detail_rotation_days）必须被 detail 复检命中一次。
- 抽样 detail 属**校验性**：只记 `last_sampled_at`，**不刷新 `detail_at` / evidence**。
- 复检（除抽样外）写 `detail_at=now`；到期转现行要重判。

### 5.5 来源可靠性、drift_mode 生命周期

**抽样（持续检测，不是一次性）**：
- 每周分层抽样 **≥50 篇**（随机 + 有意覆盖深页 / 曾出现 sxx=null 段）；深页池不足 → 不足量随机补足，并在周报记「样本代表性下降」、不得因池小直接判「0 不一致=可靠」。
- **滚动 4 周**：累计样本 **≥200 篇**、累计不一致率 **≥5%**、且**连续 ≥2 个窗口有检出** → **自动**置 `degraded` + 告警。
- 滚动 4 周 0 不一致 → **自动**进入 `pending_healthy`（不设人工申请 / 签核，留痕告警）。
- 抽样请求计入 `daily_cap`。

**三态生命周期：`healthy → degraded → pending_healthy → healthy`**

- **healthy → degraded**：判据命中 → 置 degraded；同刻起 detail 轮转（≤`detail_rotation_days` 全覆盖）；reconcile 的 sxx 比对停用。**宽限**：首轮 detail 轮转期内，旧 list 见证的 `usable_until` 按 §5.8 的宽限分支折算（= 该文档被首轮 detail 轮转覆盖到的时刻，独立宽限窗）；该时刻一过 list 禁入。**绝不把 degraded 按 7 天窗宣称新鲜**。
- **degraded → pending_healthy**：滚动 4 周 0 不一致 → 自动进入。
- **pending_healthy 双跑**：detail 轮转继续（旧尺不断）+ reconcile 恢复做 sxx 比对（写 `list_at`）；**逐文档 flip**：`list_at > detail_at` → 该文档转 list；全部文档 flip 完 → `drift_mode=healthy`，停 degraded 轮转。
- **状态机不变量**：见 §5.7。`current_type` 是派生展示，不能手工改。

### 5.6 速率、预算与熔断

- `qps=1`、`daily_cap=5000`（按 `legal_source_snapshot` 当日计数，含失败响应）；**单一采集进程串行（单飞）或原子递增计数器**，不得「各自 SELECT COUNT 再决定」；02:00 增量 / resume 与 03:00 reconcile 共享同一个 daily_cap 池（错峰 + 共享池）。
- **熔断**：连续 N 次 307/429/封禁 → 自动暂停该来源（`pause_reason=circuit_break`）、告警、转人工；**不自动 resume**。熔断告警优先并抑制「超 1.5×周期无成功 reconcile」告警。
- **reconcile 兼三职**（补缺失 / total 对账 / 状态漂移主检测）：paused / failed / skipped / 熔断 → 必须告警；>1.5×`reconcile_period_days`（约 10 天）无成功 reconcile → 告警。**检测延迟 ≈ reconcile 周期（最坏约 7 天）**。
- **运行期预算（全请求池，不只 detail）**：

```
当日请求 = 日增量（含其 detail）
         + 当日 reconcile（03:00；无日期全量列表 ≈ ceil(total/page_size) 页/次）
         + 追平批次 + 首次 sxx 对比追平
         + 状态复检（detail 队列：sxx=4 到期 + Σ healthy 源 ceil(该源 null-sxx 文档数/30)
                      + Σ degraded 源 ceil(该源现行数/30)）
         + drift 抽样（≥50/周）
         + 重试
         ≤ 可持续吞吐

且  日增量吞吐 ≥ 各源实测日均变更量
分母：两次 reconcile 的 bbbs 差集 ÷ 间隔天数（再以 total_at_start 交叉核对）
```

- **多源同降**：Σ 各 degraded 源轮转量计入预算；合计超可持续吞吐 → 按「先保主力源（flk 等）」排降级顺序、顺延写入该源轮转窗口；不得让「多源降级→超预算→熔断→更多源停摆」正反馈。**过渡期双跑峰值**（pending_healthy 的 detail 轮转 + sxx 比对）亦计入预算。
- **周期长短不作为对外承诺**；实测吞吐变了重算。

### 5.7 新鲜度数据模型（抓取层产出；供使用层取用）

**这是「事实」模型，不是放行规则**——使用层怎么用见 §6.2。

1. **双见证（每文档两个独立时刻，互不覆盖、互不借用）**：
   `witness(d) = { list_at, detail_at }`
   - `list_at`：最近一次 reconcile 列表 sxx 比对成功确认；
   - `detail_at`：最近一次 detail 复检成功（L2 证据）。
   - `current_type := (list_at > detail_at) ? list : detail`（相等归 detail）——**抓取层内部派生/展示用**；使用层不读它（对外只给 §5.8 的结论）。
   - **`flip(d) := (list_at > detail_at)`（唯一 flip 定义；相等不算 flip）。后文「已 flip / 未 flip」全部引用这条。**
2. **唯一窗口表（只在此处定义，全部由周期派生）**：

| drift_mode | list 窗口 | detail 窗口 |
|---|---|---|
| healthy | 7+1=8 天（reconcile_period_days+1） | 30+1=31 天（detail_rotation_days+1） |
| degraded | **禁入**（宽限分支见 §5.8：旧 list 的 usable_until = min(该文档被首轮 detail 轮转覆盖到的时刻, 降级时刻 + detail_rotation_days)，上界见 §5.8） | 31 天 |
| pending_healthy | flip(d)=true 的文档：8 天；flip(d)=false：走 detail 窗 | flip(d)=false 的文档：31 天；**flip(d)=true 的文档 detail 窗仍为 31 天** |

   `expected_type(d)`（喂养目标，**只用于抓取层的喂养义务，不用于放行**）：
   - healthy 常规 → list；healthy 且 `sxx=null` → detail；
   - degraded → detail；
   - pending_healthy → flip(d)=false → detail；flip(d)=true → list。
3. **task_state**：`scheduled / paused_daily_cap / paused_circuit_break / skipped / disabled`。
   - 只有 `paused_circuit_break` 与 `disabled` 会让 list 喂养路径判定为不可用；
   - `paused_daily_cap`、`skipped` 只是延后，不是失效。
4. **抓取层不变量（property test 分别断言）**：
   - **稳态 I-steady**：`expected_type(d)` 对应的喂养任务活性（周期 ≤ 对应窗口） ∧ **至少一把**（可用）见证在窗口内。
     **不再要求 `current_type == expected_type`**——健康文档多了一把更新的 detail 尺不是违规。
   - **迁移 I-transition**（pending_healthy / 刚降级宽限）：不要求 `current_type == expected_type`；只要求「旧类型见证仍在旧窗 ∨ 新类型见证已到手」。
   - **枚举维度**：`mode × witness{list_at, detail_at} × expected_type × sxx-null × task_state（含 circuit_break / skipped / paused）× 过渡态 × state_generation{一致, 结论落后}`；含 `list_at == detail_at` 行（归 detail，展示用，不影响合法性）。**「源态已翻、结论 generation 落后、使用层仍放行」必须 fail。**
   - **任一状态「某 type 无活性喂养任务」即测试 fail**；无活性 → 必须告警；使用层那边见 §6.2 的兜底（现查 / unverifiable）。
5. **不变量是抓取层自检**（确认「事实被持续、正确地产出」）；**不是**「这条能不能引用」的商业规则——后者在 §6。
6. **status 仲裁归抓取层（v6.2）**：两把见证 status 冲突 → 保守（非现行 / 待核）、否定优先；degraded 只认 detail；仲裁后写**唯一** `legal_validity.status`（冲突证据留抓取层）。**使用层只读这个 status，不做仲裁。**

### 5.8 抓取层 → 使用层：可信结论契约（v6.4 定稿；唯一出口：`usable_until` 单标量 + generation 失效协议）

**使用层不认识抓取层的任何内部状态。** `drift_mode` / `task_state` / `sxx=null` / 首轮轮转进度 / 窗口天数 / flip 判定 / status 冲突仲裁——**全部只在抓取层内使用**。抓取层对外只给「已折算的可信结论」：

**每文档每见证一条 `witness_conclusion`（单一权威标量）：**

```
witness_conclusion = {
  type: list | detail,
  usable_until: ISO ts | null,     # 唯一判定字段：now ≤ usable_until 才可用；null 或已过期 = 不可用
  at: ISO ts,                      # 该见证发生时刻（list_at / detail_at），审计用
  coverage_annotation: str | null, # 抓取层覆盖标注（例「部分覆盖·降级轮转中·有漏检窗口」），无则 null
  based_on_generation: int         # 算此结论时的来源 state_generation（见下「失效协议」）
}
```

- `usable_until` = 「这把见证在当前抓取层状态下可被依赖的**截止时刻**」。**所有语义折进这一个标量**：该尺时间窗到期、degraded（list 不可信）、`circuit_break` / `disabled`（断供）、pending_healthy 的逐文档 flip、degraded 首轮轮转宽限、null-sxx（走 detail 尺）。
- **不信任 / 断供 → `usable_until = null`（或 ≤ now 的过去时刻）**；**放行只做 `now ≤ usable_until` 的比较**（取代原来的 `trustworthy + trusted_until` 两字段 AND）。usable_until 是物化派生值、依赖易变源态，所以**另加失效协议（见下）**；单行单字段原子写只保证单行，源态变更用 generation 保证全源结论同时失效。
- 折算举例（**只是抓取层内部折算；使用层不看枚举**）：
  - healthy 常规：`list.usable_until = list_at + window(healthy,list)`（+8 天）；
  - pending_healthy，flip(d)=true（`list_at > detail_at`）：`list.usable_until = list_at + 8 天`；
  - **pending_healthy，flip(d)=false：`list.usable_until = null`，同时 `detail.usable_until = detail_at + 31 天`**——未 flip 文档**靠 detail 放行**（这条必须实现，不能只把 list 置空）；
  - degraded 首轮 detail 轮转宽限：旧 list 的 `usable_until = min(该文档被首轮 detail 轮转覆盖到的时刻, 降级时刻 + detail_rotation_days)`（**独立宽限窗的硬上界**；不套原 8 天窗、不取 min(原到期, 宽限结束)）。**到上界仍未被 detail 覆盖 → 到期 null + 告警「来源实质停摆，请人工介入」**（多源顺延不得让非主力源饥饿超过一个轮转周期）；常态 degraded → list = null；
  - `task_state = paused_circuit_break` 或 `disabled`：list `usable_until = null`（即使时间未到）；
  - detail：有见证且未超窗 → `usable_until = detail_at + 31 天`；无见证 → null。
- **`usable_until` 是派生结论，抓取层状态一变即重算**（单字段原子更新）；使用层读最新值即可，无需事务拼两个字段。
- **失效协议（v6.4，S1；`state_generation` + `based_on_generation`）**

  - 每个来源一个单调递增的 **`state_generation`**（整数；只是版本号，不是新的 freshness 尺）。
  - **凡是改变折算结果的来源级事实**——`drift_mode` 任何转移、`task_state` 任何变化、`reconcile_period_days` / `detail_rotation_days` / 宽限参数变化——**在同一事务里 `state_generation += 1`**（与该来源状态同一行原子更新）。
  - 每文档每条 `witness_conclusion` 带 **`based_on_generation`**（算该结论时的 generation）。
  - **使用层读结论时同时读该来源当前 `state_generation`；`based_on_generation != 当前 state_generation` → 该结论 stale，视为不可信**（不得拿旧 `usable_until` 放行）→ 走兜底（现查 / unverifiable）。
  - 抓取层在 generation 变化后**负责重算**：**重算须覆盖该来源全部文档、全部见证（含 usable_until 未变的 detail——只刷新 generation 戳，bulk UPDATE）**（`usable_until` + `based_on_generation=G`，同一行原子写）；重算可分批、**可中断/幂等重跑**（crash 从断点继续；重算期间 stale → 兜底，安全）。**重算完成前使用层看到 stale → 不可信**，不是旧值为真。**源级 stale 窗口 = bulk 写时延，不是逐条重算时长。**
  - 效果：源态一变 → 全源结论**立即**失效（一次 `state_generation += 1`，不等 3.2 万行逐行 UPDATE）；**不存在「部分行没更新还在放行」的窗口**。重算期间代价是现查 / unverifiable（不误放行）。
  - 抓取层不得在 state_generation 变后仍写旧 generation 的结论（写结论时必须带当前 G）。
- **status 已仲裁**：抓取层按保守 / 否定优先算出唯一 `legal_validity.status`；使用层只读这个单一 status，不再自己仲裁。
- **detail 证据文本时刻**：抓取层提供 `detail_at`（报告展示用）；使用层可读它、不必知道窗口。
- **`coverage_annotation`**：文档级覆盖标注（部分覆盖 / 降级轮转中 / 有漏检窗口，无则 null），由抓取层给；使用层只读它、**不得读写 `drift_mode` 字面值**。
- **抓取层以后新增任何枚举 / 状态，只要在抓取层内折算进 `usable_until`，使用层零改动。**

## 6. 数据使用层（合规审查 / 有效性审核）

### 6.1 输入与取数

- **用户给的**：审核对象（制度文件/产品/…）、scope（行业/地区/企业类型/产品/业务等）、要审的问题。
- **取数**：本地库（标准库 + 法规库）+ **联网查询 / 项目现有查询适配器**（可随时现查）；本地库是为了更快、更准。
- **标准依据范围**：强制国标 + 被法规/强标引用、企业声明采用、合同约定、企业文件自己引用的推荐性标准（§3.2）；不限于强制。
- **取数的证据要落快照**（URL / 时间 / 响应哈希 / 条款原文）→ 报告可复现。

### 6.2 使用层的准入判断（「闸门」在这里）

要引用一条法规 / 标准依据，**使用层**只做固定几条判断（**全部读抓取层 §5.8 的可信结论，不读内部枚举**）：

1. **状态闸**：`legal_validity.status == 现行`——这是抓取层已仲裁的唯一 status；非现行 / 待核 / 即将实施未生效一律不引用。
2. **证据闸（只判存在，不判新鲜）**：存在有效 **L2 正面证据**（条款正文来自 detail 取得的官方文档）；列表信息不构成可引用的条款正面证据，只用于状态确认。**「有效」= 证据存在且来自 L2，不看 `detail_at` 是否过期**；新鲜度一律交给第 3 条新鲜闸。
3. **新鲜闸**：读 §5.8 的 `witness_conclusion`——

   ```
   fresh = ∃ w ∈ {list, detail}: w.usable_until ≠ null
                                    ∧ now ≤ w.usable_until
                                    ∧ w.based_on_generation == 当前来源 state_generation
          （usable_until 为 null / 已过期 / generation 落后 → 不可用）
   ```

   （使用层**不读** `drift_mode` / `task_state` / 窗口天数 / flip——这些已折算进结论。）
4. **适用性**：scope 过滤命中；来源属于启用依据范围。

**coverage_annotation 的效力（v6.4，S2）**：若被采用的见证 `coverage_annotation` 非 null（部分覆盖 / 降级轮转中 / 有漏检窗口）→ 可引用，但使用层必须：该依据对应的 finding **标 `partial_coverage`、confidence 降一档、必须人工复核**，报告显式披露；不得标「已完全核验」。annotation 不改闸门「能不能引用」，但改变引用后的处置（不得自动 confirmed）。

**兜底（仅本次审查的一次性证据，不回写）**：新鲜闸不过 → 使用层可**联网现查**（在线查询适配器）：
- 成功 → 只写 `compliance_basis_snapshot`（URL / 时间 / 响应哈希 / 条款原文 + `live_checked_at`），标「审查时现查」；**不回写**抓取层的 `detail_at` / `list_at` / `legal_validity.status` / evidence，**也不进入下一次新鲜闸**（一次性，仅本审查）。
- 失败 → 标 `unverifiable` 并显式披露；不静默引用。
- 现查请求留痕于 compliance 域（使用层自己的限速 / 预算 / 留痕），不占抓取层 daily_cap、不写抓取层表。
- **现查对 status 只加严、绝不放宽**：现查显示现行而抓取层 status 非现行（/待核）→ 不放行；现查显示废止而抓取层 status 现行 → 不放行（取更保守的结论）。

**审计**：报告每条依据注明 status 来源与时间（list `list_at` / detail `detail_at` / 审查时现查）、detail 文本时刻（可能早于状态确认）、是否审查时现查、以及抓取层给出的覆盖标注（部分覆盖 / 漏检窗口，如有）。**使用层不再复述窗口天数或 drift_mode 枚举。**

### 6.3 合规性审核 / 有效性审核（定义）

- **合规性审核**：公司制度/产品/行为 ↔ 适用要求（法律、行政法规、地方性法规、部门规章、规范性文件、标准、合同、内部制度等）→ 违反什么、漏掉什么义务。
- **有效性审核**：被引用 / 作为依据的法规、标准是否**现行有效**（状态、版本、废止/被代替/改版、编号名称年份是否正确、引用是否最新）。
- 公司制度要符合适用的上位要求；标准范围见 §0.5；推荐性标准被引用/采用/约定后对该企业亦有约束力。

### 6.4 审查流程（应用）

- 上传制度（docx/pdf/txt；扫描件复用公告域 OCR **未验证**，先标 `unverifiable` / 解析失败）→ 切条款树 → 每条 item(pending) → BasisRetriever（按适用性 + 来源 + 现行/新鲜度筛候选；可用本地库 + 联网）→ 冻结依据快照（内容寻址）→ LLM 审查（只读、结构化硬校验、预算/审计）→ finding(pending) → 人工复核 → 报告。
- 报告必须逐条列出制度条款结果与覆盖统计；未终态不得标 completed；非现行/未生效/被代替/未知/过期/无适用性证据 → 不进依据；`finding.legal_clause_id` 可 null，不伪造。
- **义务反查标灰**：`obligation_missing` / `procedure_gap` 未验证前不计入已覆盖；无金集时报告召回/误报显示「未验证」。
- **事件驱动重审链路**：状态变（reconcile 的 sxx 对比 / `next_check_at` 到期复检 / 标准公告）→ 从 `compliance_basis_snapshot` 反查引用它的历史 review/finding/制度条款 → 旧报告标 `basis_outdated` + 待复核 / 发起重审。**每年至少一次全面复核**；引用关系与状态快照要可查。
- 某次审查冻结的 `compliance_basis_snapshot` 不受后续新鲜度影响，可长期引用——但依据变了，旧报告标「依据可能过期」。

## 7. 适配器与目录

```
pilotstd/legal/            models / normalization / docx_clauses / collector / repository / sync / sync_repository / flk_client …
pilotstd/legal/sources/    registry + source adapters（flk、部委）同协议，按 source_site 注册 → 不进 ALL_ADAPTERS
pilotstd/compliance/       ingest / policy_parser / basis_retriever / basis providers / reviewer / structured / report
pilotstd/llm/              provider / openai_compatible / mock / registry / structured / budget / audit / prompts
```

- **法规来源适配器**：`sources/registry` + 各自实现；**不得**注册 `ALL_ADAPTERS` / 标准能力书。
- **依据提供器适配器**：`LegalBasisProvider` / `StandardBasisProvider` / `OnlineQueryBasisProvider`（复用项目现有查询适配器）同协议可插拔，由注册表选。
- **LLM Provider**：`LlmProvider`（mock / openai_compatible …）。
- 适配器只做「取数/给依据」；闸门、快照、报告完整性在统一服务层。
- 纯逻辑层受 G-057（新包进 `CORE_PACKAGES`，禁 import：PyQt6/PySide6/fastapi/starlette/docker/pilotstd.ui/pilotstd.platform）。
- 数量/版本/计数不写死；每批先任务包分析、先红后绿、文档回写、副本库 apply+rollback。

## 8. 配置（实际键名）

```yaml
legal:
  collector: {enabled: true}
  flk: {qps: 1, daily_cap: 5000, page_size: 50}
  incremental:
    enabled: false
    cron: "0 2 * * *"
    lookback_days: 30      # 只作已 completed full 基线后的首次增量起点
    overlap_days: 30
  reconcile:
    enabled: false
    cron: "0 3 * * 0"
  reconcile_period_days: 7
  detail_rotation_days: 30
# 不设 full_sync_on_init；v5.1 的 legal.collector.sources.flk.* / incremental_interval_hours /
# verify_total / content_parse_required 等未落地，以本节实现键为准。
llm:
  enabled: false
  provider: mock
  base_url: ""
  model: ""
  api_key: ""
  temperature: 0
  max_tokens: 4096
  max_calls_per_day: 200
  max_tokens_per_day: 2000000
compliance:
  basis_status_whitelist: [现行]
  max_basis_per_clause: 8
  conclusion_mode: evidence_only
  review_scope: {jurisdiction: "", industries: [], subjects: []}   # 每次审核由用户输入
```

- **窗口不单列阈值**：全部由 `reconcile_period_days` / `detail_rotation_days` 派生（v5.x 的 48h/192h 不再存在）。
- 密钥走 `secrets.py` 的 `EXPLICIT_SECRET_KEYS`/`ENV_NAMES`；G-018 只管前端 UI 敏感字段；新敏感写端点按 G-043 `write_audit`。
- **开关时机**：`legal.incremental.enabled` 等 full 已存在且首次因 daily_cap paused 之后；`legal.reconcile.enabled` 等 full completed 之后。full 前不开 incremental。全量由部署后手动发起。

## 9. 验收标准

### 9.1 抓取层（开发 / 能力）

1. `list_seen == total_at_start`（启动快照）；跨页 bbbs 重复=0；失败/待重试清单可查；每个收到响应的 HTTP 请求都有 `legal_source_snapshot`。
2. 正文以官方 DOCX/PDF 解析的 `legal_clause` 为准；`content.children` 不作正文/入库率依据；`content=null` 不作失败判据；下载对象路径与 `ossFile` 一致；`raw_file_sha256` 本地算；按类别统计 parsed/unparsed/failed。
3. sxx 映射（含 null/未来生效/未知）；`sxx=4` 写 `next_check_at`；到期复检能转现行；`sxx=2` 验证前 `unverifiable`。
4. 迁移：副本库 apply + 备份恢复（rollback）；旧表不变；旧迁移不改；不写死 schema 号。
5. 测试：目标用例先红后绿；门禁 `check_all.sh --fast --guards --local` 与 `--ci`；ruff/format；G-012/G-064 等。
6. **§5.7 property test**：枚举 `mode × witness{list_at, detail_at} × expected_type × sxx-null × task_state（含 circuit_break / skipped / paused）× 过渡态`；**分别断言稳态 / 迁移不变量**；flip 只能由见证推进；**任一状态「某 type 无活性喂养任务」即 fail**；`list_at == detail_at` 行纳入。
7. **状态漂移检测**：reconcile 列表 sxx 对比 + next_check_at 到期；测 bbbs/gbrq 不变而 sxx 3→1 → 旧增量/reconcile 抓不到（红）→ 新对比能抓到（绿）。
8. **首次 sxx 对比追平**：分日限流、与填充追平串行（先填充追平）。
9. 抽样/生命周期测试：滚动 4 周窗口、最小样本 200、连续≥2 周有检出；池不足退化；pending_healthy 双跑、逐文档 flip。

### 9.2 使用层（合规审查）

- 100% 制度条款有状态；非现行/过期/未生效/未知依据引用次数=0；快照可还原；无金集标「未验证」；义务反查标灰。
- 闸门测试（**只喂已折算结论，不用抓取层枚举**）：`usable_until = null / 已过期` → 不放行；`now ≤ usable_until` 且 status=现行 → 放行；两把见证冲突已由抓取层 status 仲裁为保守值；超窗 → 现查 / unverifiable；现查只加严、不回写。
- 失效协议测试：来源态变更（`state_generation += 1`）后，`based_on_generation` 落后的结论 → 不可信、不得放行；重算写 `based_on_generation == G` 后才按 `usable_until` 判。
- `coverage_annotation` 非 null 的见证 → finding 必须 `partial_coverage`、confidence 降档、人工复核。
- 报告每条依据注明 status 来源与时间、detail 文本时间、**抓取层结论的 `coverage_annotation`（部分覆盖 / 漏检窗口）**；**不得直接写 `drift_mode` 字面值**（使用层不认识它）。

### 9.3 运行期（不是开发闸门）

11. **A 全量收敛性**：限流 + 重试 + 中断下，中断→续采→completed；不丢不重。
12. **B 吞吐预算 ≥ 需求**：§5.6 的总预算式；日增量 ≥ 各源实测日均变更量；分母 = 两次 reconcile 的 bbbs 差集 ÷ 间隔天数。上线判据看这张预算。
13. **采集熔断**：N 次 307/429/封禁 → `pause_reason=circuit_break` 暂停、告警、转人工，不自动 resume。
14. 能力边界标灰（obligation_missing / procedure_gap 未验证不计覆盖；无金集报告显示未验证）。

## 10. 实施计划与现状

| 阶段 | 交付 | 状态 / 验收 |
|---|---|---|
| P1-A 法规域基础 | 5 张 legal 表；flk 客户端、DOCX 解析、持久化、采集器 | 已做（01338f4e） |
| P1-B 同步台账/续抓/增量/CLI/调度 | legal_sync_run / ingest_job；full/incremental/reconcile；断点续抓；CLI；scheduler | 已做（04b1067d）；待修正见下 |
| **P1 修正** | 基线闸、删 lookback 首次覆盖、追平、状态漂移检测、统一 detail 队列、**§5.7 新鲜度模型**（双见证 / 可接受见证 / 双态不变量 / task_state / property test） | 待做；§9 验收逐条 |
| P2 广域来源 | 部委规章 + 规范性文件（来源适配器；首期试点 **国家市场监督管理总局**，Task 0 不可用则按 工信部→应急管理部→生态环境部→国家税务总局→人社部 次序自查换一个）；**标准依据提供器**（强制 + 被引用/采用推荐性） | 待做；先 Task 0 真实取证 |
| P3 LLM 接口 | Provider / Mock / 结构化校验 / 双预算 / 密钥 / 设置页 | 待做 |
| P4 合规审查 MVP | 上传/解析、逐条 item、依据检索（义务反查标灰）、快照、finding、人工复核、报告、完整性闸门 | 待做；先 Task 0 |
| P5 入口与收尾 | CLI/Win/Web 入口、文档回写、全链路回归 | 待做 |

- **P1 待修正清单**：增量前置（需 completed full 基线）、删 lookback 首次覆盖兜底、full completed 后的追平、§9 验收对齐、配置偏差登记、状态漂移检测（reconcile 的 sxx 对比 + next_check_at 到期复检；当前代码没有）、**§5.7 新鲜度模型**。
- **Task 0（实测后再写已验证）**：① flk 1 QPS 持续有界测试与 307/空退避；② **（P2 前置·最高优先）`lsyg` 多类文书当前版/旧版/状态语义、`xgwj` 是否可靠提取废止**；③ DOCX/PDF 多类法规/决定解析覆盖率；④ 部委来源栏目真实列表/详情/分页/发布字段；⑤ 标准库筛选与条款文本可得性；⑥ LLM 标注金集；⑦ 动态读实际 schema/计数/门禁版本；⑧ 制度扫描件复用公告域 OCR 可行性；⑨ `legal_source_snapshot` 索引与归档（`(source_site, fetched_at)` 当日计数；约 9.6 万行起）；⑩ `compliance_basis_snapshot` 反查索引 `(source_id)`、`(legal_clause_id)`；⑪ **列表行 `sxx` 与 detail 一致性/及时性（漂移设计前置关卡）**——若不可靠 → 置来源 `drift_mode=degraded` 并启动首轮 detail 全覆盖轮转（≤30 天）+ 报告标部分覆盖；⑫ 标定深页 `sxx/sxrq` null 的真实分布与占比，据此估 §5.6 的 null-sxx 复检量级；⑬ 实测吞吐校准 `reconcile_period_days` 与 `detail_rotation_days`（二者为唯一窗口来源）；⑭ 交 **freshness 字段—维护路径—闸门读取三方映射表**，任一见证无活性喂养路径即设计未完成。
- **红线**：不改标准链、不改旧迁移、不开生产调度、不写生产；真实 HTTP 只做小样本（个位数请求、1 QPS、临时库）；不绕过验证码。

## 11. 风险与边界（不得写成已验证）

- 全量未跑过；1 QPS 长跑未验；其他法规类别/决定类 DOCX 覆盖未验；`lsyg`/`xgwj` 全语义未验；部委来源 0 个（P2）；强制国标依据未接（P2）；LLM/合规审查未做（P3/P4）；全量后端/前端测试到整合点再跑。
- 官方 list sxx 的权威性 / null 分布 / 多源同降频率：**只能 Task 0 实测 + 运行期监控**，不可纸面归零。
- robots/条款风险：用户知情承担；低速、留痕、不绕验证码；来源可用性熔断。
- `sxx=2` 验证前 `unverifiable`（宁缺不误）；`sxx=4` 到期复检；`content=null` 不是失败判据。
- 数量/版本/计数动态，绝不写死。
- **两层不混**：抓取层只产出事实与 §5.8 的已折算可信结论（`usable_until` + 唯一 status + `coverage_annotation`），不替使用层做「可不可以引用」的判定；使用层只读结论 + 自己的闸门/兜底（§6.2），不认识 `drift_mode` / `task_state` / 窗口天数 / flip。
- **喂且信且失效（v6.4）**：`usable_until` 是物化派生值；源级状态变化必须 `state_generation += 1`（同事务），使用层 `based_on_generation != 当前 state_generation` → 该结论不可信、不得放行；抓取层随后重算并写新 generation。
- 所有旧文与本文件冲突处以本文件为准。

---

**附：版本**｜v6.1（2026-12-22）——按「数据抓取层 / 数据使用层」两层重排；吸收千问 v6.0 的单一窗口来源、`last_sampled_at`、滚动 4 周最小样本 200、三方映射表、检查清单，并修正它 7 处问题；旧版 v5.1–v5.14、v6.0 仅作历史。
