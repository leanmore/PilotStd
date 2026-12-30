# 归档 PDF 双层化与检索 · 数据模型契约（v0.8 草案）

- 日期：2026-12-29（Asia/Shanghai；本轮回写 v0.8）
- 状态：**契约 v0.8（v0.7 + Win 残余收口增量：`stats.local_pdf_state`/`stats.local_pdf_coverage` 响应字段、`archive-pdf-backfill` 回填 CLI 语义、Win/Web 两主标签与站点二级信息架构、全量候选/每页最新版本/取消超时检索语义；无 schema 迁移/新表/列/配置键；生产回填未执行；未 push/合并/部署）**
- 依据：`2026-12-27-archive-pdf-double-layer-top-level.md`（v1.29，§5.12）；Win 残余清单 v1.2、closure report、决策记录 D-01..D-05、证据目录 `docs/audits/evidence/2026-12-29-win-local-hits-closure/`。
- 说明：本文的实体/字段名是**契约层命名**，最终 SQL 表名/列名在迁移设计中确定；本文先冻结语义、键、枚举、组合与空值规则。
- 本轮纳入：稳定血缘键、三维度合法组合表、幂等键/重试、阈值快照、空值与缺省语义（5 点全部纳入）。
- v0.2 增补（评审建议）：`lineage_id`/`job_id`/`attempt_id` 采用 **ULID**；`job_key` 唯一索引落 DB；增加状态迁移白名单；修正旧混合指纹长度为 64 hex（不是 128）。
- v0.3 增补（2026-12-27）：`BLANK` 页型/`blank_page` 豁免/`EXEMPT_BLANK` 标签（由阈值 v2 验证）；非空白页 OCR 0 行不得自动豁免，记 `OCR_EMPTY_UNEXPECTED`；`page_kind` 的 DB CHECK 尚未含 `BLANK`（本批原型只写证据 JSON；生产落库前需下一次迁移；当前可映射 `page_kind=OTHER, decision=EXEMPT, exempt_reason=blank_page`）。
- v0.4 增补（2026-12-27）：B 通道第一实现切片（只读抽取/OCR/文本索引/状态收口）落库口径见 §7；不新增迁移；签名/加密 guard、配置快照字段、失败分类、索引文本来源与重试语义均以 §7 为准。
- v0.5 增补（2026-12-27）：本地正文检索入口（Web `/aggregate`）与归档后异步队列口径见 §8；队列复用 `archive_pdf_job` PENDING 行，不新增表/迁移；新增配置键集中在 `FACTORY_DEFAULTS`。
- v0.5 验证（2026-12-27，v1.21）：§8 口径未变；临时实例上真实 `archive_standards`→自动入队→worker→本地检索/聚合/本地 PDF 打开已通过，详见方案 v1.21 §5.6 与 `archive-e2e-*` 证据；契约层字段/状态/语义无修改。
- v0.6 验证（2026-12-27，v1.22）：B 全量 30 样本/630 页页型豁免评估完成；**不采纳 DRAWING/TABLE/FORM/OTHER 页型豁免**，维持 §7 现行 B；候选分析仅离线证据、不写 DB/索引；数据模型/字段/状态/索引/空白豁免口径均无变化。见 §9 与方案 v1.22 §5.7。
- v0.7 增补（2026-12-28，方案 v1.26 §5.11 / M4 规格 v1.1）：队列可靠性落库口径——自动重试（最多 3 次、总尝试 4、间隔 30/60/120s）、lease（1800s/续期 600s）、启动时过期 lease 回收、收口 fencing、终态通知复用 `archive_failed`、Win 关闭停 B worker；**不新增 schema/迁移/表/列/事件/接口/配置键**；不改变现有状态枚举、合法组合、终态时间与失败分类语义。见 §10。
- v0.7 验证（2026-12-28，v1.26）：M4 单元/契约测试（21 例新增 + 既有回归 125 passed）、真实窗口关闭测试、真实临时实例验证 17/17 断言；仅开发机临时实例，未做生产部署/真实外部通知渠道投递。见 §10 与 `m4/m4-queue-reliability-report.md`。
- v0.8 增补（2026-12-29，方案 v1.29 §5.12 / 残余清单 v1.2）：新增响应字段 `stats.local_pdf_state`/`stats.local_pdf_coverage`、`archive-pdf-backfill` 回填语义、Win/Web 两主标签与站点二级信息架构、全量候选/每页最新版本/取消超时检索语义；**无 schema/迁移/表/列/配置键/事件变化**；旧“历史文件未索引”提示与“合并结果/站点明细/本地正文命中”三页签口径被取代（见 §11；v0.5–v0.7 历史记录保留）。
- v0.8 验证（2026-12-29）：Win CUA + pytest-qt 矩阵、Web 真实浏览器 653/653 断言、bench、临时历史库 30/30 回填、打包 exe 与 DB checksum 矩阵；证据 `docs/audits/evidence/2026-12-29-win-local-hits-closure/` 与 closure report；生产回填未执行。见 §11.6。

## 0. 不变量（Contract Invariants）

1. **路径不是身份**：任何键、唯一约束、去重、血缘关联都不能使用绝对路径/相对路径/挂载路径；路径只是当前环境的定位属性。
2. **原始身份稳定**：`(original_sha256, original_size)` 是原始文件的稳定身份标识；原始字节/大小不因 A 转换、移动、重命名、跨实例路径变化而变。
3. **当前身份真实对应磁盘**：`current_sha256/current_size/current_legacy_file_hash` 必须对应当前磁盘文件；A 原子替换成功后一起更新；不能出现“文件已换、记录还是旧值”的不可恢复状态。
4. **原始/当前两套身份都要有**：`original_*` 保留；`current_*` 更新；去重/对账同时覆盖两套身份。
5. **A 硬门槛不可配置**：`N = original_size`，校验覆盖整个原始文件（`sha256(new[:original_size]) == original_sha256`），不得用全局 N 或采样前缀。
6. **签名/受保护一律不进 A**；A PoC/契约不包含改写签名样本。
7. **没有静默默认**：阈值/豁免/验证参数缺配置或无效 → 显式失败；不允许代码内兜底。
8. **三个维度不混用**：最终状态 / 结果类型 / 文本索引状态分别枚举、显式取值，不用 SQL NULL 或空串表达“无（不适用）”。

## 1. 身份、血缘与路径

### 1.1 稳定标识

| 概念 | 契约定义 | 是否可变 | 说明 |
|---|---|---|---|
| 原始身份键 `original_key` | `(original_sha256, original_size)` | 不变 | 原始文件的内容事实；用于血缘/追溯/去重；**不含路径** |
| 血缘 ID `lineage_id` | **ULID**（26 位 Crockford Base32，时间前缀可排序） | 不变 | 用于关联 job/尝试/页结果/索引；**不由路径派生**；移动、A 替换都不变 |
| 当前身份键 `current_key` | `(current_sha256, current_size)` | 随 A 转换可变 | 当前磁盘文件的内容身份；用于当前完整性/索引关联 |
| 当前路径 `current_path` | 当前实例内的文件定位属性 | 可随移动更新 | **仅 locator**，不参与任何身份键/唯一约束；不跨环境推断 |
| 原始路径 `original_path_at_ingest` | 首次登记时的路径（可选，审计用） | 历史属性 | 不作为身份、不作为去重键、不保证可访问 |

字段约定：

| 字段 | 类型/格式 | 必填 | 说明 |
|---|---|---|---|
| `lineage_id` | 不可变 ID | 是 | 一条 lineage 对应一次“登记归档文件实例”；同一原始内容在不同位置出现时是否共享 lineage 见 §5 |
| `original_sha256` | 64 位小写 hex（真正全文件 SHA-256） | 是 | 转换前原始文件**全量** SHA-256；不能用 `hash_file_content()` 的混合指纹充当 |
| `original_size` | 正整数（bytes） | 是 | 原始文件字节数；A 的 `N` 必须是它 |
| `original_legacy_file_hash` | 64 位 hex（现有 `hash_file_content()`） | 是 | 兼容旧去重/对账；**不是标准 SHA-256**，命名必须避免与 `original_sha256` 混淆 |
| `current_sha256` | 64 位小写 hex（真正全文件 SHA-256） | 是 | 当前磁盘文件全量 SHA-256；无需改写/B 时等于 `original_sha256`；A 后为新值 |
| `current_size` | 正整数 | 是 | 当前磁盘文件大小；A 后更新 |
| `current_legacy_file_hash` | 64 位 hex | 是 | 当前文件的旧混合指纹；必须与 `hash_file_content(current_path)` 一致；与 `file_index.file_hash`/`standards.sha256` 同步 |
| `current_path` | 非空文本（当前实例解析） | 是（active） | 仅定位；路径变化只更新它，不改 `original_key`/`lineage_id`；不得存成代码常量或跨实例夹具 |
| `file_status` | `ACTIVE` / `MISSING`（或复用现有） | 是 | 文件缺失/软删与处理状态分开；missing 不等于 skip/失败 |
| `created_at` / `updated_at` | 时间戳（带时区或统一 UTC） | 是 | 审计；不用路径/本机时区假设 |

### 1.2 身份的唯一性与重复

- `original_key` 是稳定**业务身份**，但不强制唯一：同一原始字节可能在不同归档位置出现；出现时按重复/冲突记录（现有归档去重/冲突策略处理），不能把路径当身份。
- 第一版默认一条 lineage 只有一个 active 当前文件；若发现同 `original_key` 多当前文件，不合并为一个当前状态；按重复件/待确认处理（细分见 §5）。
- 移动/重命名：仅更新 `current_path` 及相应 index 记录的 locator；不得新建 `lineage_id` 或变更 `original_key`；若审计需要记录路径变化，写事件/历史，不把旧路径当身份。
- 跨实例（开发机/Web/Win）：lineage 记录和路径都属于各自实例的 DB；`original_key` 是同内容身份，不表示两个实例共享 DB/文件；禁止用开发机路径去 Web 定位。

### 1.3 与现有归档索引的关系

- 现有 `standards.sha256`、`standards.size`、`file_index.file_hash` 在契约中对应**当前**文件的旧混合指纹/当前大小；A 替换成功后必须与当前文件同步更新。
- `original_sha256` / `original_size` / `original_legacy_file_hash` 存在统一血缘记录中；不要求复制到所有表，但查询层/对账层必须能通过 `lineage_id` 或 `original_key` 关联。
- 去重/对账：
  - 新下载/归档的原始文件：先用 `original_key`/`original_legacy_file_hash` 查是否已有血缘；命中原始身份时不能误判为新文件，也不能把当前双层文件覆盖回不可搜索原件；
  - 当前文件扫描/对账：用 `current_*` 必须等于磁盘当前文件；
  - 两套身份都要可查；不允许只按当前 hash 查重。
- 第一版范围外：`doc_index`、公告附件、法规库/合规存储不纳入本契约。

## 2. 处理作业、尝试、幂等与重试

### 2.1 实体划分

> ID 约定（v0.2）：`lineage_id`、`job_id`、`attempt_id` 均为 **ULID**（26 位 Crockford Base32，毫秒时间前缀+随机段；生成器见实现 `pilotstd/archive_pdf/ids.py`；同一毫秒内单调递增）。`batch_id` 可沿用调度方标识。

**`archive_pdf_job`（逻辑处理作业）**——一个 lineage 在一个处理配置/流水线版本下的逻辑作业；重试复用同一行，不重复建 job。

- `job_id`：不可变代理键（**ULID**）
- `lineage_id`：FK/关联血缘
- `job_key`：**幂等键**，唯一；**DB 层必须建立唯一索引/唯一约束（最终兜底）**，应用层重复插入捕获后复用已有 job；计算见 §2.2
- `pipeline_version`：处理实现/算法版本（非配置阈值）
- `config_snapshot_hash`：实际生效配置快照哈希
- `config_snapshot`：实际生效配置快照 JSON（见 §2.3）
- `status`：`PENDING / PROCESSING / COMPLETED / PARTIAL / SKIPPED / FAILED`（终态为后四者）
- `result_type`：终态时 `NOOP / A / B / NA`；未终态可为 NULL（见 §3.3）
- `index_state`：`NOT_INDEXED / PARTIALLY_INDEXED / INDEXED / FAILED / NOT_NEEDED`（非 NULL）
- `skip_reason`：仅 SKIPPED 必填；其余 NULL
- `failure_code`、`failure_kind`：仅 FAILED 必填；`failure_kind ∈ {RETRYABLE, PERMANENT}`；其余 NULL
- `attempt_count`：已尝试次数（初始 0；每次新增 attempt 取该 attempt 的 `attempt_no`；M4 起自动重试上限为 4，`attempt_count>=4` 的 `FAILED`（含 `RETRYABLE`）不再自动重试，`start_run/index_pdf` 也拒绝复活并幂等复用）
- `last_attempt_id`：最近一次 attempt
- `created_at` / `updated_at` / `finished_at`：终态时间可空；未终态时 NULL
- `expected_before_sha256` / `expected_before_size`：本次 A 操作前的当前身份快照（CAS 用；可放 attempt；见 §2.4）
- `target_sha256` / `target_size`：A 目标文件身份（成功后=current；失败/未应用时保留供恢复核对）

**`archive_pdf_attempt`（一次实际执行/批次）**——重试/批次每次新 attempt，不新建 job。

- `attempt_id`：不可变代理键（**ULID**）
- `job_id`：所属 job
- `attempt_no`：job 内从 1 递增；`UNIQUE(job_id, attempt_no)`
- `result_type` / `index_state`：该 attempt 终态时的结果快照（语义同 job；PROCESSING 时可为 NULL/NOT_INDEXED；终态合法组合同 §3.2）
- `skip_reason` / `failure_code` / `failure_kind`：该 attempt 的原因/失败分类（仅对应终态必填）
- `batch_id` / `run_id`：本次调度/扫描/队列批次的标识（分组/观测用，不是身份/幂等键）
- `status`：`PROCESSING / COMPLETED / PARTIAL / SKIPPED / FAILED`（结束值）
- `lease_owner`、`lease_expires_at`：执行租约；M4 起 worker 认领（创建 attempt）时写 `lease_owner`（`b-worker:<host>:<pid>:<tid>:<rand>` 或当前上下文 owner）与 `lease_expires_at=now+1800s`；执行期间每 600s 续期（仅当该 attempt 仍 `PROCESSING` 且 owner 一致，0 行即视为被接管/fenced）；正常收口在收口事务内终结 attempt；直接调用 `index_pdf` 也写默认 lease（缺省 owner、1800s）但无心跳。没有 lease 的历史 `PROCESSING` 不自动接管（见 §8.2）
- `started_at` / `finished_at`
- `error_code` / `error_detail`：失败/降级原因（脱敏；不写凭证）
- `before_sha256` / `before_size` / `target_sha256` / `target_size`：A 替换前后核对信息（仅 A 相关 attempt 填）
- `batch_id` 仅用于追溯“哪一批跑过它”，重试/新批次不会改变 job 的幂等身份。

**`archive_pdf_page_result`（页级判定/结果）**——逐页记录判定与豁免，满足“所有判定和被跳过页都记录”。

- `attempt_id`（或 `job_id` + `attempt_no`；建议按 attempt 保留判定快照）
- `page_no`：1-based
- `page_kind`：`TEXT / SCAN / MIXED / COVER / DRAWING / TABLE / FORM / OTHER`（可扩展；v0.3 增补 `BLANK`；DB CHECK 尚未含 `BLANK`，见契约 v0.3 注）
- `effective_chars`：去空白/页码/重复页眉页脚后的有效字符数
- `coverage_ratio`：有效文本覆盖比例（算法/分母在阈值契约细化后定）
- `decision`：`HAS_TEXT / OCR_REQUIRED / EXEMPT`
- `exempt_reason`：仅 EXEMPT 必填；其余 NULL（取值如 `blank_page` / `low_text_page_type_exempt`）
- `ocr_attempted` / `ocr_status`：`NOT_ATTEMPTED / OK / FAILED / NOT_NEEDED`
- `indexed`：该页文字是否进入索引；与 job 的 `index_state` 汇总一致
- `error_code`：该页失败/跳过原因（脱敏）
- `UNIQUE(attempt_id, page_no)`；逐页记录必须可核对。
- **`EXEMPT_BLANK` / 空白页规则（v0.3）**：无文字层、渲染成功、有效字符 <10、低 DPI 非白像素比例 ≤配置阈值（PoC v2 用 72 DPI、≤0.001）且 OCR 可返回 0 行 → 记 `EXEMPT`、`exempt_reason=blank_page`（报告标签 `EXEMPT_BLANK`）。空白页不计入可搜索目标页的分子/分母，单独统计。
- **非空白页 OCR 0 行**：不得自动豁免；记 `OCR_EMPTY_UNEXPECTED`（失败/待复核，必要时提高 DPI/换引擎），与空白页区分。
- **schema 说明**：`archive_pdf_page_result.page_kind` 的 v101 CHECK 尚未包含 `BLANK`；本批阈值 v2/A PoC 仅写证据 JSON，不写 DB。生产落库前用下一次迁移补 `BLANK`；过渡可映射 `page_kind=OTHER` + `decision=EXEMPT` + `exempt_reason=blank_page`（不改变语义）。

### 2.2 幂等键

**`job_key`** = 唯一幂等键；建议：

```
job_key = "APDF-JOB-V1:" + sha256_hex(
    "archive_pdf_job_v1\n"
    + lineage_id + "\n"
    + pipeline_version + "\n"
    + config_snapshot_hash
)
```

- `lineage_id` 稳定、非路径；`pipeline_version` 变更或实际配置阈值/验证参数变更（`config_snapshot_hash` 变）→ 新 job_key，新 job 记录保留旧 job（可区分旧/新阈值下的判定）。
- 同一 job_key 的重复投递/重试：`INSERT ... ON CONFLICT(job_key) DO NOTHING` / 查询已有 job；复用同一 job，仅新增 attempt、`attempt_no+1`，不产生重复 job/重复记录。
- `batch_id` 不是幂等键：同一 job 可出现在不同批次（重试批次），attempt 各自记录 batch_id。
- 目的：重试不重复生成记录；A 替换不重复执行；配置/算法版本变化可追溯、可重算（通过新 job 而非覆盖旧历史）。

### 2.3 配置快照（每次处理粒度）

- `config_snapshot` 是该 job **实际生效**的不可变值快照，不只是配置文件版本号；`config_snapshot_hash` 为规范化 JSON 的 SHA-256。
- 建议包含（实现时定 schema）：
  - `schema_version` / `pipeline_version`；
  - 文字层：`effective_chars_min`、`coverage_min`、`coverage_algorithm`、豁免规则及页型判定参数；
  - 视觉验证：`render_dpi`、`pixel_diff_threshold`、比较页面范围；
  - OCR：引擎/模型/版本、渲染 DPI、页数/资源限制、超时；
  - 其他判定/重试参数（如适用）。
- **配置来源**：当前实例配置/配置服务；唯一权威来源；代码内无兜底默认值；缺配置或无效 → job 失败并记录 `config_missing`/`config_invalid`（原因码可细化），不得使用代码常量。
- 每次处理实际使用值写入 `config_snapshot`；阈值调整后旧 job 保留旧快照，可查询哪些文件按旧阈值判定、是否需要新 job 重算。
- 快照不得包含密钥/凭证/敏感路径；路径不作为配置身份。

### 2.4 文件替换的幂等与恢复（A）

- 同一 lineage/文件加锁；进行中的 attempt 有 lease；防止重复 worker 并发。
- A attempt 开始时记录 `before_sha256`/`before_size`（当前文件身份）；临时副本校验通过后，替换前再次确认磁盘当前文件仍等于 `before_*`（CAS 语义）；不等 → 不替换，记录冲突/失败。
- 记录 `target_sha256`/`target_size`；原子替换完成后更新 lineage 当前身份与索引；若 DB 更新失败，保留可恢复状态：
  - 启动/重试恢复：读当前文件全量 SHA-256 + 大小：
    - 等于 `before_*` → 替换未发生，可重新走 A；
    - 等于 `target_*` → 替换已发生，补写当前身份/索引/状态，不重复替换；
    - 既非 before 也非 target → 冲突/异常，停止自动覆盖，记录并人工处理。
- 已处于目标状态（当前=target，job 已完成）→ 幂等跳过，不重复改写。
- 重试只新增 attempt；不重复 job；A 部分页失败不替换文件（见 §3）。

## 3. 三维度、合法组合与空值语义

### 3.1 枚举

- `status`：`PENDING / PROCESSING / COMPLETED / PARTIAL / SKIPPED / FAILED`
- `result_type`：`NOOP / A / B / NA`
  - `NOOP` = 无需改写（但仍索引）
  - `NA` = 不适用（仅终端 SKIPPED/FAILED；不是 SQL NULL）
- `index_state`：`NOT_INDEXED / PARTIALLY_INDEXED / INDEXED / FAILED / NOT_NEEDED`
  - **`PARTIALLY_INDEXED` 为本次契约新增**（用于 B 部分完成/索引部分成功；原 4 值不够表达部分成功）
  - `NOT_NEEDED` = 明确不建索引（如跳过）；`NOT_INDEXED` = 应索引但尚未建/未建完；不是同义
- `failure_kind`：`RETRYABLE / PERMANENT`（仅 FAILED 必填）

### 3.2 合法组合表（终态）

| status | result_type | index_state | 含义 |
|---|---|---|---|
| COMPLETED | NOOP / A / B | INDEXED | 全部成功；PDF 不改写/A/B 完成，文本索引完整 |
| PARTIAL | NOOP | PARTIALLY_INDEXED | 无需改写，索引部分成功 |
| PARTIAL | NOOP | FAILED | 无需改写，索引失败 |
| PARTIAL | A | NOT_INDEXED | A 部分目标页失败；原文件未替换；未建索引 |
| PARTIAL | A | PARTIALLY_INDEXED | A 已替换，索引部分成功 |
| PARTIAL | A | FAILED | A 已替换，索引失败 |
| PARTIAL | B | NOT_INDEXED | B 只读处理部分失败/未建索引 |
| PARTIAL | B | PARTIALLY_INDEXED | B 部分成功，索引部分成功 |
| PARTIAL | B | FAILED | B 部分成功/索引失败 |
| SKIPPED | NA | NOT_NEEDED | 权限/范围/不可读等跳过；不建索引（UI 可显示“未索引”） |
| FAILED | NA | NOT_INDEXED | PDF 处理失败，尚未到索引 |
| FAILED | NA | FAILED | 索引阶段失败且无部分结果 |

规则补充：

- `COMPLETED` 只能配 `INDEXED`（完整索引）；任何索引失败/部分 → PARTIAL。
- `PARTIAL` 不能配 `INDEXED`；只允许上表列出的组合（含 `NOT_INDEXED`/`PARTIALLY_INDEXED`/`FAILED`）。
- `SKIPPED` 的规范 index_state 是 `NOT_NEEDED`（不是 `NOT_INDEXED`）；若 UI 要显示“未索引”，由 `NOT_NEEDED` 派生显示。
- `FAILED`/`SKIPPED` 的 result_type 必须是 `NA`；`NA` 只在这些终态出现。
- 未终态（`PENDING`/`PROCESSING`）：`result_type` 可为 NULL；`index_state` 为非 NULL `NOT_INDEXED`；不得把未终态写成 `NA`。
- 若用户/产品坚持 `SKIPPED` 也用 `NOT_INDEXED`，可调枚举映射，但契约需二选一，不能代码里混用。

### 3.3 空值与缺省语义

- 受控维度字段（`status`、`index_state`）**NOT NULL**；`result_type` 仅在 PENDING/PROCESSING 允许 NULL，终态必须非 NULL；终态 `NA` 用枚举值，不用 NULL/空串。
- `skip_reason`：仅 `SKIPPED` 必填；其他终态必须 NULL；`SKIPPED` 时不得为空串。
- `failure_code`、`failure_kind`：仅 `FAILED` 必填；其他终态必须 NULL；`FAILED` 时不得为空串。
- `finished_at`：终态必填；未终态 NULL；`index_state=INDEXED/PARTIALLY_INDEXED` 时 `indexed_at` 可填，否则 NULL 或按实际。
- 可选历史/诊断字段用 **SQL NULL** 表示“无”，禁止空字符串、`0`、`-1` 等哨兵值冒充缺失；身份字段（`original_*`、`current_*`）建 job 后必须非空且合法格式。
- `current_path`：active 必须非空 locator；不含跨实例假设；空/缺不是合法定位。
- 字符串枚举统一大小写；SHA-256 64 位小写 hex；legacy mixed hash 64 位小写 hex（不是标准 SHA-256）；`original_size`/`current_size` >0。

### 3.4 页级记录与三维度关系

- 页级 `decision`/`exempt_reason`/`ocr_status`/`indexed` 逐页记录；job 的 `PARTIAL`/`index_state` 由页结果汇总（成功页/失败页、索引成功/失败）。
- 所有豁免/跳过页必须记录原因（`exempt_reason`/`error_code`），不允许静默跳过。
- A 部分页失败时：原文件不替换 → job=PARTIAL、result_type=A、index_state=NOT_INDEXED（除非另行索引原文件，按 §3.2 允许组合落）；成功页识别结果可缓存为 attempt 附件/后续重试参考，但不改变当前文件。
- 索引失败但 PDF 成功：job=PARTIAL；result_type 保持 NOOP/A/B；index_state=FAILED；重试只新增 attempt 重试索引，不重复替换 PDF。

### 3.5 状态迁移白名单（v0.2 新增）

终态组合表之外，未终态之间以及重试的迁移也要白名单化；非法迁移必须被应用层拒绝并记录告警/审计（不得静默改写状态）。

**Job 状态迁移**：

| from | to | 条件/动作 |
|---|---|---|
| PENDING | PROCESSING | 开始执行；可创建 attempt |
| PROCESSING | COMPLETED / PARTIAL / SKIPPED / FAILED | 一次 attempt 结束；写终态字段/结果 |
| FAILED | PROCESSING | **仅** `failure_kind=RETRYABLE`；新 attempt；清空当前 `result_type/index_state/skip_reason/failure_* /finished_at`（`index_state=NOT_INDEXED`），保留 attempt 历史 |
| PARTIAL | PROCESSING | 允许重试（如索引失败、A 部分页失败）；新 attempt；清空当前终态字段；保留 attempt 历史 |
| COMPLETED | — | 不允许重试；配置/算法变更走新 `job_key` 的新 job |
| SKIPPED | — | 默认不自动重试；如需人工重试，另立操作/审批，不在自动白名单 |

**Attempt 状态迁移**：创建时为 `PROCESSING` → `COMPLETED / PARTIAL / SKIPPED / FAILED`；终态不可再变更；重试创建新 attempt（`attempt_no+1`），不复活旧 attempt。

- 每次从 `PARTIAL/FAILED` 重试到 `PROCESSING`，必须同时创建新 attempt 并记录 `batch_id`；旧 attempt 保留其终态/结果/错误，不能覆盖。
- M4 起自动重试只对 `FAILED(RETRYABLE)` 生效，最多 3 次（总尝试 4 次，`attempt_no` 连续递增）；`PARTIAL`、`FAILED(PERMANENT)`、`SKIPPED` 不自动重试；次数耗尽的 `FAILED` 不再自动重试。上述白名单与上限在 `b_repository.start_run` 与 `b_retry` 双重约束。
- **lease 回收例外（M4）**：仅 `attempt` 与 `job` 均 `PROCESSING`、`job.last_attempt_id=attempt`、流水线版本匹配、`lease_expires_at` 非空且已过期的记录，由 worker 启动时按“旧 attempt→`FAILED/NA/FAILED`、`failure_code=lease_expired`、`failure_kind=RETRYABLE`；job→`PENDING` 并计入一次重试（若已用次数 <4）或最终 `FAILED`（>=4）”回收；无 lease/未到期/非当前 attempt/非法 lease 不回收、只留痕。
- **fencing（M4）**：`finalize_run` 在 `BEGIN IMMEDIATE` 后校验 `attempt_id` 仍为当前 `PROCESSING` 尝试（`assert_attempt_active`）；旧尝试收口抛 `AttemptFencedError`，整体回滚、不写页结果/索引、不覆盖新 attempt 状态。
- 非法迁移（如 `COMPLETED→PROCESSING`、`SKIPPED→PROCESSING`、`FAILED(RETRYABLE=否)→PROCESSING`、终态 attempt 再改）→ 拒绝 + warning/审计；不得靠应用层“顺手改”。
- 除 DB CHECK 的终态合法组合外，建议 repository 层统一 `can_transition(current, target, failure_kind=...)`；状态变更与 attempt 记录同事务。

## 4. 文本索引关联（最小契约）

- 索引以 `lineage_id` + `current_sha256`（或 job_id + current_sha256）关联；**不是第二份 PDF**；不存 PDF 字节，只存文字/片段元数据。
- 每条索引记录带 `index_version`、`config_snapshot_hash`、`indexed_at`、`page_no` 等；重算/升级可区分旧索引。
- 文本内容/片段由索引层提供；权限/历史未索引提示不属于数据模型核心；检索结果定位 `current_path`（locator）并打开当前 PDF。
- 旧 current_sha 的索引保留/清理策略、FTS 表结构、片段/highlight 算法待检索接入设计；不改变本契约的三维度与身份规则。

## 5. 待确认的小项（不阻塞契约骨架）

1. `PARTIALLY_INDEXED`（新增第 5 个索引状态）是否接受；若不接受，B 部分完成的索引状态需另定表达（建议接受）。
2. `SKIPPED` 规范 `index_state=NOT_NEEDED`（UI 可显示未索引）是否接受；或要求统一用 `NOT_INDEXED`。
3. 同 `original_key` 多当前文件的处理：第一版按重复/冲突记录，不共享一个当前状态；是否需要独立 locator 表后续再定。
4. 具体表名/列名/SQL 类型/索引/迁移顺序；`archive_pdf_*` 为契约名，最终以迁移设计为准。
5. 阈值配置 schema/初始值、页型判定/覆盖率算法在 PoC/阈值原型阶段校准后冻结。
6. 旧已登记记录（历史库）是否为它们初始化 lineage（`original=current`，仅元数据、不进队列）；历史回填另立项，不在第一版批量处理。**（v0.8 更新：只读回填 CLI `archive-pdf-backfill` 已实施并在临时 30 样本历史库验证，见 §11.2；第一版运行期仍不自动批量回填；生产/真实用户库回填未执行。）**

## 6. 下一步

- 先审阅本契约（重点 §1 身份、§2 幂等、§3 合法组合/空值、§5 待确认项）。
- 契约 v0.2 已确认；按本契约进入 schema 骨架/迁移/测试（`pilotstd/core/db/_migrate_archive_pdf.py` 等）；A PoC/阈值原型并行；不碰真实库/DB、不写真实配置。

## 7. B 通道第一实现切片落库口径（v0.4，2026-12-27）

> 实现：`pilotstd/archive_pdf/b_{config,guard,extract,classify,repository,channel}.py`；测试：`tests/unit/archive_pdf/test_archive_pdf_b_{extract,classify,channel}.py`。仍不新增迁移，使用 schema v101 五表；A 写入器、检索接入、历史回填、生产调度不在本切片。

### 7.1 配置快照与索引版本

- `BChannelConfig` 的 14 个阈值/资源参数全部必填，无代码默认值：`effective_chars_min`、`coverage_min`、`header_band_ratio`、`footer_band_ratio`、`repeated_line_min_pages`、`repeated_line_page_ratio`、`repeated_line_max_chars`、`blank_render_dpi`、`blank_nonwhite_max`、`blank_pixel_threshold`、`ocr_dpi`、`ocr_max_pages`、`ocr_max_side`、`min_ocr_score`。
- 快照 JSON 含 `algorithm`（`b-text-v1`）、`pipeline_version`（`archive-pdf-b-v1`）与上述字段，键排序、无多余空白；`config_snapshot_hash = sha256(snapshot_json)`，`job_key` 由 `lineage_id + pipeline_version + config_snapshot_hash` 生成。
- **`index_version = "b-text-v1:" + config_snapshot_hash[:16]` 自动派生**：`archive_pdf_text_index` 的唯一键不含 `config_snapshot_hash`，必须靠 `index_version` 隔离不同阈值/算法，避免旧配置的索引行被新配置覆盖。
- 配置变化 → 新 `job_key`（新 job、新索引版本行），旧 job/文本行保留可对照；同一配置重试 → 同 job、新 attempt。

### 7.2 guard 路由与跳过

- 签名检测：扫描原始字节的签名相关标记（`/ByteRange`、`/Type /Sig`、`/FT /Sig`）；签名文件**允许进入 B 只读索引**，原文件不动、不验证签名有效性；标记只用于路由与结果摘要。
- 加密 PDF：仅当**空用户口令可解密**、`/Perms` 校验通过（若适用）且 `EXTRACT_TEXT_AND_GRAPHICS` 权限位允许时进入 B；否则 `SKIPPED/NA/NOT_NEEDED`，不建 attempt，不尝试绕过，不调用 PDFium/OCR 读取页面。跳过原因：`encrypted_password_required`、`encryption_permissions_unknown`、`encryption_permissions_invalid`、`extract_permission_denied`。
- **渲染许可**：PDF 权限位无独立“屏幕渲染”位，取打印/高质量打印位（`PRINT`/`PRINT_TO_REPRESENTATION`）作为渲染许可的保守依据。允许提取但两个打印位都未置位 → `guard.allowed=True`、`render_allowed=False`：B 仍抽取已有文字层建索引，但**不做空白检测、不渲染、不 OCR**；低文字页记 `RENDER_PERMISSION_DENIED`。全部目标页仅因该原因无法索引 → `SKIPPED/NA/NOT_NEEDED`（`skip_reason=render_permission_denied`）；已有文字页成功、其余页被拒 → `PARTIAL/B/PARTIALLY_INDEXED`。
- 解析失败（guard 无法解析）→ `FAILED/NA/FAILED`，`failure_code=pdf_parse_error`、`failure_kind=PERMANENT`；仍登记血缘/job/attempt 供审计，不写页结果/索引。
- **guard 标记（签名/加密/权限值）当前不落 DB 列**：通过 channel 返回的 `guard` 摘要与 job 的 `skip_reason` 留痕；后续迁移如需长期查询签名/加密标记，再增列或独立表（本切片不改 schema）。

### 7.3 B 运行与文件身份

- 源文件只读：一次读取字节 → 计算真实全量 `sha256`、大小与旧混合指纹（镜像 `hash_file_content` 口径）→ guard/抽取/OCR/索引全部基于该字节；输入文件前后 SHA 不变。
- 血缘按 `current_path` 复用：若同路径已登记且 `current_sha256/current_size/current_legacy_file_hash` 与当前字节不一致 → 抛 `LineageConflictError`，不覆盖旧血缘/job/索引，待对账流程处理（B 不更新当前身份）。
- B attempt 的 `before_sha256/size` 与 `target_sha256/size` 均为当前输入身份（B 不改文件）；job 的 `expected_before_*` 同理，`target_*` 在收口时写入同一身份。guard 跳过的 job 无 attempt，`target_*` 为 NULL。
- 幂等：已有 `COMPLETED/SKIPPED/PROCESSING` 或 `FAILED(PERMANENT)` 的 job 直接复用，不新增 attempt；`PARTIAL`、`FAILED(RETRYABLE)`、遗留 `PENDING` 按状态白名单新建 attempt 重跑。重试只增加 attempt 与页结果，不覆盖旧 attempt。
- 并发：开始阶段用 `BEGIN IMMEDIATE` 串行化；M4 起进行中 attempt 写 lease（1800s）并由 worker 心跳续期（600s），worker 启动时回收过期 lease 并 fencing 旧尝试（§8.2、§10）；**没有 lease 的历史 `PROCESSING` 不自动接管**，仍不会被自动重跑，需人工/后续清理；无运行期周期回收、无多 worker 协调。

### 7.4 页级判定、空白与 OCR

- 已有文字层：用 PDFium 文本页的文本行矩形（pypdfium2 已是桌面/Docker OCR 运行库，不引入 PyMuPDF 生产依赖）做页码/重复行/页眉页脚清理与正文行并集覆盖率；pypdf 负责打开、加密、权限与 guard。若缺 PDFium → `pdfium_dependency_missing`（可重试，部署修复后可重跑）。
- 判定顺序：低文字页先做 72 DPI 空白像素检测（非白像素比例 ≤ 阈值 → `EXEMPT/blank_page`）；达到有效字符或正文覆盖率阈值 → `HAS_TEXT`；其余非空白低文字页按原始字符数分 `SCAN`/`MIXED` 并进入 OCR；首页低文字非空白页标记 `COVER` 并**同样进入 OCR**（B 的使命是搜索索引，封面常承载标准名称/编号，不沿用 A 目标页的封面豁免；封面 OCR 0 行同样记 `OCR_EMPTY_UNEXPECTED`，不自动豁免）。`allow_render=False` 时跳过空白检测，不把未渲染页当空白豁免；低文字页直接记 `RENDER_PERMISSION_DENIED`（`ocr_attempted=0`、`ocr_status=NOT_ATTEMPTED`）。
- **本切片不做 `DRAWING/TABLE/FORM/OTHER` 页型豁免**（PoC 的页型标签来自人工 manifest，无可泛化判定）；这些低文字非空白页会进入 OCR。这是相对阈值 v2 的已知差异，后续需页型判定/规则评审后再决定是否豁免。
- 空白页 DB 过渡映射：`page_kind=OTHER` + `decision=EXEMPT` + `exempt_reason=blank_page`；`BLANK` 页型的 DB CHECK 仍待下一次迁移。
- OCR：默认 RapidOCR/ONNX 本地 CPU，PDFium 按 `ocr_dpi` 渲染并按 `ocr_max_side` 限边长；OCR 行按 `min_ocr_score` 过滤后按行拼接；`ocr_max_pages` 之后的目标页记 `ocr_attempted=0`、`error_code=OCR_PAGE_LIMIT_EXCEEDED`；OCR 依赖缺失 → `OCR_DEPENDENCY_MISSING`。非空白页 OCR 0 行（或过滤后 0 行）→ `OCR_EMPTY_UNEXPECTED`，不得豁免。
- 索引文本：`HAS_TEXT` 页写**原始文本行**（不删页眉/重复行，保留检索所需的反复标题/标准名称），清理值只用于判定与 `effective_chars/coverage_ratio`；OCR 页写通过置信度过滤的 OCR 行；`EXEMPT`/失败页不写文本。空页/失败页不计入可搜索目标页。

### 7.5 终态与失败分类

| 逐页结果 | 终态（status/result_type/index_state） | 说明 |
|---|---|---|
| 全部页 EXEMPT | `SKIPPED/NA/NOT_NEEDED` | 全空白 → `skip_reason=blank_document`；否则 `no_indexable_pages`；有 attempt 与页结果 |
| 目标页全部 indexed | `COMPLETED/B/INDEXED` | 不计 EXEMPT 页 |
| 部分 indexed、部分失败 | `PARTIAL/B/PARTIALLY_INDEXED` | job/attempt 的 `failure_code/failure_kind` 必须为 NULL（schema CHECK）；失败页 `error_code` 与 attempt `error_detail` 汇总（只含错误码计数，如 `OCR_EMPTY_UNEXPECTED=1`） |
| 目标页全部失败 | `FAILED/NA/FAILED` | 按页错误归纳 job `failure_code/failure_kind`；无页结果时 attempt `error_detail` 为失败码/异常类型 |
| 目标页全部仅因渲染权限被拒 | `SKIPPED/NA/NOT_NEEDED` | `skip_reason=render_permission_denied`；页级 `error_code=RENDER_PERMISSION_DENIED`、`ocr_attempted=0`；已有 attempt/页结果（与 guard 无 attempt 的提取权限跳过区分） |
| guard 跳过（加密需口令/权限不足） | `SKIPPED/NA/NOT_NEEDED` | 无 attempt，`skip_reason` 为 §7.2 原因码 |

- 失败分类：`ocr_empty_unexpected`、`ocr_engine_error`、`ocr_dependency_missing`、`pdfium_dependency_missing`、`extraction_error`、`index_persist_error` → `RETRYABLE`；`ocr_page_limit_exceeded`、`pdf_parse_error`、`render_permission_denied` → `PERMANENT`。
- 本切片所有进入 B 的已索引文档统一 `result_type=B`（含原生文本/仅已有文字层文档）；`NOOP`（无需改写）细分尚未在本切片实现，待状态语义评审。
- 落库收口在单事务内写页结果/文本索引/attempt/job；收口异常先整体回滚，再尝试用空页结果记 `index_persist_error`（可重试），避免作业停在进行中；若失败收口也失败，保留 `PROCESSING` 并记错误日志，由后续恢复机制处理。
- **重试与旧文本行**：成功页 upsert（按 `lineage_id + current_sha256 + index_version + page_no`）；失败页若旧 attempt 已有文本行则保留（最后已知可用），不被本次失败删除；`EXEMPT` 页不写行。旧 attempt 页结果保留；当前 job 的计数只汇总 `last_attempt_id`。
- v0.4 第一切片**当时不接**：归档后异步队列/调度、检索入口合并/排序/高亮、FTS、历史回填、A 写入器、生产部署；检索/队列已在 v0.5 §8 落地第一版，FTS/历史回填/A 生产化/生产部署仍未做。**（v0.8 更新：历史回填 CLI 已实施，见 §11.2；生产未执行。FTS/A 生产化/生产部署仍未做；本地命中与外部合并在 v0.8 明确为不合并/不排序/不高亮，见 §11.4。）**

## 8. 本地正文检索与归档后异步队列口径（v0.5，2026-12-27）

### 8.1 检索入口与响应

- 第一版入口：现有 Web 全局聚合搜索 `/aggregate`（`GET /api/query/aggregate`）；不新建独立页面；Win 聚合搜索/本地归档检索框不在本切片。
- 响应新增 `local_pdf_hits[]`（可缺省以兼容旧前端），页级字段：`lineage_id/standard_number/standard_name/status/page_no/snippet/file_name`；不含绝对路径/PDF 字节/整页正文；`stats.local_pdf_hits` 为条数。外部 `items/sites/reason` 语义不变；本地命中不参与外部合并/去重/排序。
- 检索仅覆盖当前身份：`archive_pdf_text_index.current_sha256 == archive_pdf_lineage.current_sha256` 且 `file_status='ACTIVE'`，只返回本机存在文件；同页多个 `index_version` 取最新 `indexed_at`（**v0.8 取代：按 `indexed_at DESC, id DESC` 先取每页最新行再匹配/评分，并取消 160 行预取窗口、改为全量流式候选，见 §11.3**）；查询按空白拆词（最多 8 个）全分词 `LIKE` 命中并转义 `%/_`；第一版不做 FTS/中文分词。片段为纯文本，约 120 字符（可配置 40–300），默认最多 20 条。
- 元数据 `LEFT JOIN file_index`；标准号由四要素拼，名称/状态为空时由 UI 回退 `file_name`/不展示。
- 打开本地 PDF：`GET /api/query/local-pdf/{lineage_id}` 只按 lineage 取当前路径，复核实例允许库根且必须为存在 PDF，内联返回、`Cache-Control: no-store`；非 ACTIVE/缺失/越界统一 404，不向客户端暴露路径。认证沿用现有中间件；本端点只读、不写库/文件。
- Web UI：本地命中区独立展示并常驻覆盖范围提示（“本地正文检索覆盖已处理文件；历史文件未索引”——**v0.8 已被取代为“本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中”，见 §11.4**）；外部与本地都无命中才显示空状态；`reason` 仍只表示外部归因；`snippet` 仅文本插值；打开链接使用同源相对路径 + 编码 lineage_id + `#page=N`。
- 配置键（`FACTORY_DEFAULTS`，`b_settings.py` 统一读取）：`archive_pdf.search.enabled`（true）、`archive_pdf.search.limit`（20）、`archive_pdf.search.snippet_chars`（120）。

> **v0.8 说明（2026-12-29）**：本节 v0.5 口径中以下内容已被取代——(1) “历史文件未索引”提示 → 新提示见 §11.4；(2) “同页多个 `index_version` 取最新 `indexed_at`” → `indexed_at DESC, id DESC`（§11.3）；(3) “Win 聚合搜索不在本切片” → Win 已接入并收口（§11.4）；(4) 旧单区/三页签布局 → 两主标签 + 站点二级（§11.4）；(5) 历史回填工具已实施（§11.2；生产未执行）。`local_pdf_hits[]`/`stats.local_pdf_hits` 保留，新增 `stats.local_pdf_state`/`stats.local_pdf_coverage`（§11.1）。v0.5 原文保留为历史记录。

### 8.2 归档后异步队列

- **不新增表/迁移**：`archive_pdf_job` 的 `PENDING` 行（无 attempt）即待处理队列项；入队只做源字节哈希 + 血缘/PENDING 作业登记，不 OCR、不建 attempt、不阻塞归档。
- 入队钩子位于 `archive_standards` 的 moved>0 路径（`register_moved_standards`，含 notify=False 批量链）；只收 `outcome in {moved, word_mirrored}` 且 `to` 为 `.pdf` 的条目；钩子异常只告警，不回滚归档/通知/审计；`archive_pdf.queue.enabled=false` 时不入队。
- 入队幂等：同血缘+流水线+配置的 job 已存在（PENDING/终态/失败）时复用，不重复建 job；入队时源身份与已有血缘不符则报错跳过，不创建重复 job。
- worker：`start_queue_worker` 为进程内单例守护线程；Web 在 Docker lifespan 启动/关闭停止，Win 在 manager 就绪后启动；CLI 仅入队，待下次 Web/Win 启动消费。`drain_pending_jobs` 取 `PENDING`（初始/lease 回收）与到期的 `FAILED(RETRYABLE)`（按可执行时间排序，`PENDING` 仍最老优先），按 job 快照还原配置并校验哈希，调用既有 `index_pdf`（PENDING→PROCESSING 由 `BEGIN IMMEDIATE` 认领，重复扫描/多 worker 安全）；只读索引行仍遵守 §7。
- 失败/跳过（M4 更新）：入队后源缺失 → PENDING job 收口 `SKIPPED/NA/NOT_NEEDED`、`skip_reason=source_unavailable`；血缘冲突 → `skip_reason=lineage_conflict`；未预期异常保留 PENDING 下轮重试。`FAILED/RETRYABLE` 在 `attempt_count<4` 时按 30/60/120s 间隔自动重试（`attempt_count=1/2/3` 分别等待 30/60/120s），到期由 worker 领取；`PARTIAL`、`FAILED/PERMANENT`、次数耗尽的 `FAILED` 不再自动重试；`attempt_count>=4` 的 `FAILED` 调用 `index_pdf` 也幂等复用、不新建 attempt。
- lease/回收/fencing（M4）：worker 领取时写 `lease_owner`/`lease_expires_at=now+1800s`，执行期间每 600s 续期；启动时（`recover_expired_leases`）回收过期 lease（旧 attempt `FAILED/NA/FAILED` + `failure_code=lease_expired` + `failure_kind=RETRYABLE`；job 重置 `PENDING` 且 `attempt_count` 计为已用次数+1，已用>=4 则最终 `FAILED` 并通知）；无 lease/未到期/非当前 attempt 不回收；旧尝试收口经 `assert_attempt_active` fencing 抛 `AttemptFencedError`，不写结果、不回退记失败。无运行期周期回收；单进程 worker。
- 终态通知（M4，复用既有事件）：仅 `PARTIAL` 与最终 `FAILED`（含耗尽、永久失败）触发既有 `archive_failed`，不新增事件/表/接口/通知结构；载荷只含已登记键 `count`/`error`/`standard_number`，`error` 写 `job=<id>; state=<PARTIAL/FAILED>; reason=<partial_pages_failed|failure_code>; at=<finished_at|updated_at|now>`；中间可重试失败/成功/跳过/回收后仍 PENDING 不通知；发送异常只告警、不改终态；Web 复用 Docker 既有 `notify_system` 钩子，Win 注入 `notification_mgr.send_event`；通知默认受既有 `notification.enabled` 与渠道约束，**PARTIAL 在既有构建器中渲染标题“归档失败”**（已知折中）；无 outbox/去重/崩溃补发，直接 `index_pdf`/CLI 不通知。
- Win 关闭（M4）：`_quit_app`（标题栏关闭与托盘退出共同路径）先调用 `stop_queue_worker`（幂等、失败只告警）；备份恢复路径 `_mgr.shutdown()` 前同样停止 B worker；`stop_queue_worker` 最多等待 5s（超时只告警，守护线程随进程退出，遗留 attempt 待 lease 过期后由下次启动回收）；`_stop_workers`（取消）未停 B worker，属已知范围。
- 配置：`archive_pdf.queue.enabled`（true）、`archive_pdf.queue.worker_enabled`（true）、`archive_pdf.queue.poll_interval_seconds`（5.0）、`archive_pdf.queue.batch_size`（10）；B 阈值 14 键仍由 `config_from_settings` 组装，`BChannelConfig` 无代码默认值；`CONFIG_DEFAULTS` 与 `FACTORY_DEFAULTS` 同键同值。
- 本切片不做：检索入口合并/排序/高亮/FTS、队列管理页面、历史回填、A 生产写入器、真实库/配置/生产部署。**（v0.8 更新：历史回填 CLI 已实施，见 §11.2；本地命中与外部已定不合并/不排序/不高亮，见 §11.4；FTS/管理页面/A 生产化/生产部署仍未做。）**

## 9. B 全量 30 样本页型豁免评估验证记录（v0.6，2026-12-27）

- **验证性质**：评估轮，不改数据模型/schema/字段/状态/索引语义；候选页型豁免仅写入脱敏证据 JSON，不写 `archive_pdf_page_result`/`archive_pdf_text_index`，不删除索引；B 实际行为保持 §7 现行规则（仅空白页 `OTHER+EXEMPT+blank_page`；非空白低文字页 OCR/索引；封面不豁免）。
- **实际结果**：30/30 评估完成；B 28 `COMPLETED` + 2 `PARTIAL`（S25 p5、S28 p2/p4，SCAN 页 `OCR_EMPTY_UNEXPECTED`）；630 页中 `HAS_TEXT=385`、`OCR_REQUIRED=237`、OCR 尝试 237/成功 234/失败 3、空白豁免 8、索引页 619、索引字符 514,226；`result_type=B`、`INDEXED`/`PARTIALLY_INDEXED` 组合均符合 §7；PARTIAL 的 job/attempt failure 字段为 NULL，原因在页级。
- **候选分析**：参考页型来自阈值 v2 PoC（非 B 输出/非生产分类器）；候选 `reference_kind ∈ {DRAWING,TABLE,FORM,OTHER}` 且 B `OCR_REQUIRED` 共 179 页，全部 OCR 成功并索引；若假设豁免将移除 154,890 字符（30.12%）且不消除 3 个 SCAN 失败；FORM=0 页、未验证。
- **结论**：**不采纳页型豁免**；`page_kind`/`decision`/`exempt_reason`/`index_state` 组合与现有索引文本规则不变；无新增迁移/配置键。未来若实施页型豁免，须另立契约/实现评审（含生产分类器、样本与损失门槛），不能沿用本轮 PoC 参考标签直接上线。
- **证据**：`b-full-30-samples-result.json`、`b-full-30-samples-report.md`、`b-full-30-progress-checkpoint.json`、`b-full-30-run.log.txt`、`scripts/run_b_full30_exemption_eval.py.txt`；方案 v1.22 §5.7；执行边界 v1.1/v1.2；B 任务包 v0.2 §7。

## 10. 队列可靠性落库口径与 M4 验证记录（v0.7，2026-12-28）

### 10.1 落库口径（不改 schema）

- **自动重试**：策略常量 `MAX_AUTO_RETRIES=3`、`MAX_ATTEMPTS=4`、`RETRY_DELAYS_SECONDS=(30,60,120)`；候选选择 `FAILED` 且 `failure_kind=RETRYABLE` 且 `attempt_count<4`、`finished_at`/`updated_at` 对应的到期时间 `<= now`；`PENDING` 与到期重试合并排序（`PENDING` 优先按创建时间，重试按到期时间）；`PARTIAL`/`PERMANENT`/耗尽不自动重试。重试等待由 `retry_due_at` 纯函数计算，基准时间取 `finished_at`（缺失回退 `updated_at`），非法/缺失按不可判定处理（不提前领取）。
- **attempt_count 语义不变**：每次新增 attempt 时 job.attempt_count=attempt.attempt_no（`begin_attempt`）；lease 回收将 job 重置 `PENDING` 时 `attempt_count=max(job.attempt_count, attempt.attempt_no)`（即已用次数），下一次 `begin_attempt` 再 +1；`attempt_count>=4` 的 `FAILED` 不被 `start_run` 复活。
- **lease 写入**：`begin_attempt`（从 `b_repository` 拆为 `b_attempt.py`）写入 `lease_owner=current_lease_owner() or default_lease_owner()`、`lease_expires_at=now+current_lease_ttl() or 1800s`；`drain_pending_jobs` 为每个作业生成 owner（`b-worker:<host>:<pid>:<tid>:<rand>`）并在 `lease_owner_scope(owner, ttl_seconds=ttl)` 内调用 `index_pdf`；`LeaseHeartbeat` 每 `renew_interval` 续期一次（默认 600s），续期语句限定 `attempt_id`、`status='PROCESSING'`、`lease_owner` 一致；0 行→标记 fenced、停止续期并记日志；未认领（PENDING）不误判；`stop()` 幂等。
- **启动回收**：`start_queue_worker(..., recover_expired=True)` 在启动线程前（锁内）调用 `recover_expired_leases`；逐条 `BEGIN IMMEDIATE` 复核；只扫描 `attempt` 与 `job` 均 `PROCESSING`、`job.last_attempt_id=attempt`、`pipeline_version` 匹配；`lease_expires_at IS NULL` → `unleased_processing`（不接管、留痕）；非法 → `invalid_lease`；未到期跳过；过期→旧 attempt `FAILED/NA/FAILED`、`failure_code='lease_expired'`、`failure_kind='RETRYABLE'`、`error_detail='lease_expired'`，job 已用次数 `<4` → `PENDING`、`attempt_count=used+1`、清空终态字段、`finished_at=NULL`、无通知；`>=4` → job 最终 `FAILED/NA/FAILED`、`failure_code='lease_expired'`、`failure_kind='RETRYABLE'`、`attempt_count=used`、触发通知。回收异常只告警、不阻断 worker 启动。
- **fencing**：`b_repository.finalize_run` 在 `BEGIN IMMEDIATE` 后调用 `assert_attempt_active(conn, job_id, attempt_id)`；`b_channel._finalize_safely` 对 `AttemptFencedError` 直接透传（不记 `index_persist_error`）；`b_queue` 捕获后计入 `fenced_job_ids`，不错误、不通知。
- **通知**：`b_notify.build_archive_failed_payload` 只用现有 `archive_failed` 已登记键（`count`/`error`/`standard_number`）；触发条件 `should_notify_terminal`（`PARTIAL` 或最终 `FAILED`）；`notify_terminal_job` 在 `_notify_after_result` 中仅对本次真实执行结果（`not result.reused`）调用；发送器默认 `notify_system`，Win 显式注入；标准号尽力从 `file_index` join 拼接，无则空串；异常只 warning。无 schema/配置/事件/接口变更。
- **Win 关闭**：`_quit_app` 先 `_stop_archive_pdf_worker()` 再走既有管理器关闭/退出；备份恢复路径 `_mgr.shutdown()` 前停止 B worker；`stop_queue_worker` 幂等 join 5s。

### 10.2 M4 验证记录

- **单元/契约**：新增 4 个单测文件 21 例（重试/耗尽/候选/通知 3 例、lease/心跳/回收/fencing 7 例、通知载荷/构建器 3 例、宿主接线 4 例 + 真实 worker 线程停止）；`tests/unit/archive_pdf + tests/test_query_aggregate_local.py` **125 passed**；GUI `test_archive_pdf_m4_shutdown.py` + 既有 `test_coverage_mainwindow.py`/`TestInitFinal` **10 passed**；ruff 全部相关文件通过。
- **真实临时实例**（`%TEMP%\\pilotstd-m4-20261228\\`；真实 `Database` + 真实 `start_queue_worker` 线程 + 真实 `index_pdf`；仅注入 OCR 失败/慢返回）：17/17 断言通过——真实 worker 自动重试（attempt1 结束 10:00:00 → 29s 无新尝试/无通知 → attempt2 10:00:30 → attempt3 10:01:30 → attempt4 10:03:30 最终 `FAILED/NA/FAILED`；仅 1 条 `archive_failed`，`count=1`、`error="job=...; state=FAILED; reason=ocr_engine_error; at=..."`、`standard_number=""`；耗尽后无第 5 次/无重复通知；直接 `index_pdf` reused=True）；启动回收过期 attempt（旧 attempt `FAILED/lease_expired/RETRYABLE`、job `PENDING` count=2、无通知 → worker attempt2 完成 `COMPLETED/B/INDEXED`、count=2）；无 lease 历史 `PROCESSING` 保持且 attempt 仍 `PROCESSING`/lease NULL；旧 attempt 伪 `finalize_run` 抛 `AttemptFencedError`，job/attempt/文本行/页结果均未被覆盖；真实 worker 心跳（TTL=3s、续期间隔 0.15s、慢 OCR）lease 到期时间前移，停止后不再变化；成功/回收/心跳无多余通知；源 SHA 不变。
- **门禁**：`bash scripts/check_all.sh --fast --guards --ci` 见提交前结果（M4 提交记录/报告 §3；仅 2 条既有 LANG）；生产代码改动仅 `pilotstd/archive_pdf/{b_attempt,b_channel,b_lease,b_notify,b_queue,b_repository,b_retry,b_worker}.py` 与 `pilotstd/ui/main_window/{_window_lifecycle,parts/_network_ops,parts/_actions_ops}.py`；**无 schema/迁移/docker/web/scripts/事件/接口/配置键变更**。
- **证据**：`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m4/{m4-queue-reliability-report.md,m4-queue-reliability-result.json,m4-run.log.txt,scripts/m4-real-validate.py.txt}`；方案 v1.26 §5.11；M4 规格 v1.1；任务包 v1.3。
- **残余/限制**：`stop_queue_worker` 仅等 5s，超时后 mid-OCR attempt 保持 `PROCESSING`，需等 lease 1800s 过期由下次启动回收；无运行期周期回收、无多 worker 协调、无强制中断 OCR；通知复用 `archive_failed`（PARTIAL 标题“归档失败”）、Web 铃铛可见性受现有通知/渠道约束、无 outbox/去重/崩溃补发、直接 `index_pdf`/CLI 不通知、未真实配置外部渠道投递、Win 未另用 CUA 桌面复跑关闭；重试间隔用逻辑时钟、心跳真实墙钟但缩短 TTL；未做管理页面/人工重试 API/观测面板/schema 新列/生产部署；既有同页多 `index_version` 旧版本返回（M3 哨兵）未修。详见 `m4/m4-queue-reliability-report.md` §8。

## 11. v0.8 增量（2026-12-29）：Win 残余收口

> 依据：方案 v1.29 §5.12、Win 残余清单 v1.2、closure report、决策记录 D-01..D-05；实现 `bc9d8a42`、修复 `04308ba1`、测试 `a256acd4`。本节为 v0.8 新增/取代口径；§7–§10 的 v0.4–v0.7 历史记录保留不改。

### 11.1 API 字段与状态（`GET /api/query/aggregate`）

- `stats.local_pdf_state`（新增，响应派生字段，不落库）：`{status: "ok"|"disabled"|"unavailable"|"timeout"|"error", error: "..."}`；`error` 取值 `""`、`local_search_timeout`、`local_search_failed`、`local_search_settings_invalid`。语义：
  - `ok`：检索正常（含 0 命中）；`local_pdf_hits=[]` + `ok` 表示“本地正文未命中”；
  - `disabled`：`archive_pdf.search.enabled=false`（`local_pdf_hits=[]`）；
  - `unavailable`：本机 DB 未就绪（`local_pdf_hits=[]`）；
  - `timeout`：本地检索超过 10s（`LOCAL_PDF_SEARCH_TIMEOUT_SECONDS=10.0`）；`error=local_search_timeout`；
  - `error`：本地配置非法（`local_search_settings_invalid`）或检索异常（`local_search_failed`）。
- `stats.local_pdf_coverage`（新增，响应派生字段，不落库）：`{total_active_pdfs, indexed_active_pdfs, unindexed_active_pdfs, indexed_pages, indexed_chars, jobs:{pending,processing,completed,partial,skipped,failed}}`；DB 缺失/查询异常为 `null`。口径：分母=`file_index` 中 active 的 PDF 行（不检查物理文件存在）；分子=当前身份（`current_sha256`）ACTIVE lineage 且存在文本索引的去重血缘；页/字符与已索引集合同口径；`jobs` 为 `archive_pdf_job` 全量按状态计数（缺失状态补 0）；`unindexed_active_pdfs=total-indexed`。覆盖率是只读辅助信息，查询失败不阻断命中/外部聚合。
- 兼容/降级：旧 `local_pdf_hits[]` 与 `stats.local_pdf_hits` **保留**；非 ok 状态 `local_pdf_hits` 仍为 `[]`，外部 `items/sites/reason` 照常；本地 10s 超时/异常不阻断外部。旧后端无 `local_pdf_state`/`local_pdf_coverage` 时由前端按旧口径兼容（Web：无 `local_pdf_hits` 仅显示外部标签；有 `local_pdf_hits` 无 state 按旧命中/空态；`local_pdf_coverage` 缺失/`null` 隐藏覆盖率行、保留静态提示）；Win 本地模块独立生成状态。

### 11.2 `archive-pdf-backfill` CLI 与回填语义

- 入口：`archive-pdf-backfill`（`pilotstd/cli/commands/archive_pdf.py`，`register_archive_pdf_subparsers` 注册；`b_backfill.run_backfill`）。参数：`--db`、`--library-root`、`--dry-run`、`--batch-size`（默认 10）、`--limit`、`--min-interval-seconds`（默认 0.5）、`--state-file`（默认 `<db>.backfill-state.json`）、`--fresh`、`--report`（脱敏 JSON）、`--format text|json`。退出码：0=dry-run/完成；1=存在失败项；2=中断（优先，便于续跑脚本识别）。
- 候选：`file_index` 中 `file_status=active`（大小写不敏感）、扩展名 `.pdf`、解析后路径在库根内且为已存在普通文件，且当前身份（全量 SHA-256）尚无可用文本索引（ACTIVE lineage、`current_sha256` 相同、文本非空，任意 `index_version`）。排除计数：inactive/not_pdf/outside_root/missing_file/identity_conflict/lineage_inactive/already_indexed/terminal_skipped/terminal_failed/in_progress（候选数+排除数=file_index 总行数）。
- 写入语义：**只读 PDF**；只经既有 `b_channel.index_pdf` 写 `archive_pdf_lineage/job/attempt/page_result/text_index` 五表及 B 状态（B 语义不变：PARTIAL/失败页/EXEMPT 等按 §7）；不新增表/列/迁移/配置键/事件/接口；state 文件与 `--report` 是运行期外部文件，不属于数据模型；报告不含 OCR 正文/片段/PDF 字节/凭据/账号。
- dry-run：只读连接，不迁移、不建库、不调用 `index_pdf`、不写 state、不写业务表；显式 `--report` 仍写报告。
- 幂等/断点：已索引候选计入 `already_indexed` 并跳过；复跑 0 候选；state 文件原子写、按文件粒度记录，中断后同一命令自动续跑（`--fresh` 忽略旧 state）；批次/限速按参数；单进程串行。
- 不重试失败页：既有 `terminal_skipped`/`terminal_failed`/`in_progress` 计入排除、不重复 OCR；PARTIAL 且有文本行的文档视为已覆盖；失败页保留 B 语义（不重试/不改判）。`identity_conflict`/`lineage_inactive` 只计数、不自动改血缘/文件状态。无自动删除回滚（按运行前备份恢复）；单文件事务中强杀可能留 `PROCESSING`，依赖既有 B 恢复；未新增跨进程锁，与 B worker 并发依赖 job_key/状态幂等。
- 验证：全新临时历史库 30 样本（630 页）真实 CLI+RapidOCR 全量：candidates/selected/processed=30/30/30；28 COMPLETED + 2 PARTIAL（失败页 S25 p5、S28 p2/p4）；619 文本行/514,226 字符；复跑 candidates=0、already_indexed=30；源/库 SHA 30/30 不变；`integrity_check=ok`；与 M3 基线一致；**临时实例，不是生产/真实用户库**；生产回填未执行。真实 `pilotstd.db` 未打开；harness 曾仅更新真实 `data/config.json` mtime 并生成 `.bak`（内容一致、已恢复 mtime/删 `.bak`）。详见 `docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-06-backfill/`。

### 11.3 本地检索语义（v1.29 最终）

- 范围不变：当前身份 ACTIVE lineage、本机存在文件、全部分词 LIKE（≤8 词、转义 `%/_`）、片段纯文本（默认 120 字符/40–300 可配）、默认最多 20 条；不做 FTS/中文分词；不返回路径/PDF 字节/整页正文。
- 全量候选：**取消 160 行预取窗口**，按流式批次（内部 512 行）读取/评分全部候选，不再截断；P1-03：30x/10x/50x 候选集合与真值 37/37 一致；旧窗口丢失 18.83%/73.65%/91.02%。
- 最新版本：同 `lineage/current_sha/page` 按 `indexed_at DESC, id DESC` 先取最新行，再对该行做 LIKE/评分；旧版本行即使命中也不返回；同页词分属不同版本时不命中（P2-10；M3 哨兵 48/48，s07/s44 按预期变化；`index_version` 本身不参与取行）。
- 超时/取消：`search_local_pdf_text` 接受 `cancel_event` 与 `timeout_seconds`；`cancel_event` 预置/流式逐行/评分阶段检查，置位抛 `SearchCancelledError`；`timeout_seconds` 用 SQLite progress handler（`_SQLITE_PROGRESS_STEPS=1000`）在 SQL 阶段中止并抛 `SearchTimeoutError`（无 timeout/cancel 参数时不安装 handler）。**边界**：timeout 仅在 SQLite 阶段强制，Python 评分阶段只检查 cancel；未做多线程并发/锁库/取消与 timeout 同时触发竞态专项。API 本地超时 10s、Win 本地 10s；超时/异常降级为本地状态，不阻断外部。
- 性能/基准（最终代码，50x=30,950 行/25.7M 字符/85.9MB）：37 查询×30x/10x/50x 候选与 Top-20 均 37/37；p50/p95 30x 15.572/25.021ms、10x 99.164/161.209ms、50x 492.014/769.380ms（目标 p95≤1s、上限 1.5s）；50x 短词组 p95 1,083.737ms（略超 1s、<1.5s，q13/q14 单字高命中主导）；timeout=10s 对 50x 平均开销 +5.10ms（+1.0%）；极小 timeout 45/45 触发、p50 11.894ms/p95 52.960ms；cancel 置位后最大中止 2.212ms。详见 `p1-03-p2-10/p1-03-p2-10-report.md`。

### 11.4 UI 信息架构与提示口径（P3-02/P2-05/P2-06）

- 两主标签：**外部查询结果 / 本地查询结果**；外部查询结果内的站点信息为二级信息（Win：二级页签“结果列表 / 站点信息”；Web：外部结果内的小标签/摘要/可展开信息），不再与两类结果同级；Win v1.27 的“合并结果 / 站点明细 / 本地正文命中”三页签与 Web 旧单区布局被取代（v1.27 口径由 v0.8 取代）。
- 外部与本地**不合并、不统一排序/去重、不做关键词高亮**；同一标准可在两个主标签各出现一次（有意口径）；外部 `reason` 语义不变；本地命中仍不参与外部 `items` 合并/排序。空态：Web 仍仅外部与本地都无命中时显示全局空状态；Win 本地 0 命中显示“本地正文未命中”；本地非 ok 状态不显示“未命中”，外部仍按外部结果。
- 本地状态/重试：Win 本地面板（`aggregate_local_pdf.py` + `aggregate_local_pdf_support.py`）显示 `ok/disabled/unavailable/timeout/error`，超时/错误显示可见失败与“重试本地检索”；禁用/不可用无重试；刷新/独立取消/重试只重跑本地检索线程，不发起外部网络。Web `AggregateLocalPdfHits.vue` 消费 `stats.local_pdf_state`：`disabled`/`unavailable` 明确提示且无专用重试；`timeout`/`error` 显示错误 + 重试；未知非 ok 按错误兜底；重试/刷新共用 `runSearch('refresh')`（局部 loading、防并发、失败保留旧结果），**当前会重跑整轮聚合（外部+本地+状态+覆盖率）**——无独立本地端点，这是已知限制。
- 覆盖率/作业摘要：`stats.local_pdf_coverage` → 两端同一 `coverage_summary` key；缺失/`null` 隐藏该行、保留静态提示；不谎报 0 覆盖率；只显示在本地结果区。
- 提示口径（**取代 v1.20/v1.27“本地正文检索覆盖已处理文件；历史文件未索引”**）：`本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中`（zh-TW/en 同步三语）；本地面板在命中/0 命中/非 ok/无 coverage 均常驻；覆盖率摘要为动态补充。
- 打开：Win 校验 ACTIVE/允许根/`.pdf`/存在后交系统默认查看器；按钮 tooltip 三语“由系统默认查看器打开；不保证自动跳到命中页码”；Web 链接保留 `#page=N` best-effort；打开失败只在本地分区提示（缺失/越界统一失败提示、不启动查看器）；不显示路径。**不新增快捷键**；不做应用内查看器（D-01/D-03/D-04）。

### 11.5 无 schema 迁移与兼容

- **无 schema/迁移**：schema 仍 v101，`archive_pdf_*` 五表与 `file_index` 不变；`local_pdf_state`/`local_pdf_coverage` 为响应派生；回填写既有五表 + 外部 state；无新表/列/索引/事件/配置键。
- 兼容：旧后端（无 state/coverage）按旧口径；旧 `local_pdf_hits`/`stats.local_pdf_hits` 保留；Win 旧三页签/旧提示为历史口径；v1.20–v1.27 的旧提示、旧第三页签、旧“合并结果/站点明细”同级描述均保留于历史文档/证据，**当前以本节为准**。
- 真实性：本契约 v0.8 描述的是已实现并验证的接口/CLI/UI 口径；生产/真实用户库回填、真实生产部署未执行；外部站点仅应用展示口径（D-05）；决策与边界详见 `...-decisions.md`、closure report §5 与 `docs/onboarding/08-known-boundaries.md`。

### 11.6 验证与边界（详见 closure report）

- 验证：Win CUA（`env-backfill30`/`env-synthetic`/`env-empty`/`env-disabled`/`env-outside`，en+暗夜黑、zh_TW+护眼绿）；Win pytest-qt 状态矩阵 9/9、三语×四主题×DPI 36/36、a11y 3/3、P2-04 60/60、覆盖率 SQL 对照、P3-08 tooltip、P2-09 刷新；Web 真实浏览器 653/653 断言（临时回填 30 样本库副本）、Vitest 184 文件/1580 例；打包 exe `04308ba1` + DB checksum 矩阵；回填/bench 见 §11.2/§11.3。证据 `docs/audits/evidence/2026-12-29-win-local-hits-closure/`，逐项 closure report §3。
- 边界：50x 短词组 p95 略超 1s；timeout 仅 SQL 阶段；Web 刷新/重试重跑外部；回填仅临时 30 样本库、生产未执行；旧跨 Python 版本冻结 DB 需同版本 exe 打开一次自愈或重建；CUA 对 SumatraPDF/Edge 授权超时（进程命令行 + PDFium 渲染 + Web Chromium 查看器替代；不保证跳页/不做应用内查看器）；屏幕阅读器未测试；UIA `0x8001010d` 为环境噪声；外部站点仅应用口径；未做真实生产部署。


### 11.7 附注：本地检索运行期指标（2026-12-30 第二轮；不属于 schema/API 契约）

- 用户同意补充的运行期埋点落在独立 JSONL：默认 `data_dir/metrics/local_pdf_search_metrics.jsonl`（env/CLI 可覆盖），**不是 SQLite 表、不写 `win_query_history`/`archive_pdf_*`、不改变 `/api/query/aggregate` 响应或 `stats.local_pdf_state`/`local_pdf_coverage` 契约**；无 schema 迁移、无配置键、无新 API。
- 13 字段仅查询词长/单字短词标记、时间戳、检索耗时、命中页/返回规模、limit、outcome、来源（win/web），**不接收/不落盘查询原文、词面、片段、路径或用户标识**；与 `win_query_history`（有效性/名称查询历史表）和 `b_search`（运行日志）分离。写入 best-effort，失败不影响检索；`duration_ms` 不含写盘耗时。
- 只读 CLI `archive-pdf-search-metrics`（`pilotstd/cli/commands/archive_pdf.py`）汇总当前/上一 7 天窗口并判定 FTS 启动阈值；阈值只触发评估、不自动切换 FTS；判定口径见 `docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md` §3 与 `2026-12-30-archive-pdf-followup-research.md` §B.5。原 §11.1–§11.6 的 API/回填/检索/UI 语义不变。
- 两项遗留项（UIA `0x8001010d`、Web 极端 timeout 超 10s）定性/处置见分析文档 §1/§2 与 `docs/audits/evidence/2026-12-30-legacy-items/`；本轮未以代码消除，不改变本契约承诺（例如 timeout 仍为 10s 协作式预算语义，不承诺硬墙钟）。
- 代码 `c193b9ad`；证据 `docs/audits/evidence/2026-12-30-fts-telemetry/`；未 push/合并/部署/写生产；打包 exe 尚未含新埋点/CLI。
