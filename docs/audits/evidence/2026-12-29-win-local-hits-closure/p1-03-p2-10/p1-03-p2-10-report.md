# P1-03 / P2-10 复测与闭环报告 · Win 本地正文检索大库召回 / 同页多 index_version

- 日期：2026-12-29；工作树 `D:\PilotStd-wt\archive-pdf-model`；分支 `feat/archive-pdf-model`；当前 HEAD `bc9d8a42`（lead 收口提交；本任务原始基线 `bfc97e18`；本任务未 commit/push）。
- 本轮最终代码：`pilotstd/archive_pdf/b_search.py` SHA-256 `dbf1ed03cdb4cd1eea014ad3093f359fdd055699c198992714bc3fd147365a1c`（333 行；与当前 HEAD 中该文件字节一致；含 lead/root 在 P1-03/P2-10 修复之上新增的协作式取消/超时与 SQLite progress handler）。
- 范围：本任务仅改证据目录；生产代码与测试由 lead/root 收口提交维护。未改 UI/i18n/CLI/backfill/schema/配置键/依赖；未引入 FTS；未写真实库/生产；未由本任务 commit/push。
- 性质：开发机 + M3 临时语料/临时库**副本**复测；M3 原始库只读并核对 SHA 前后不变（benchmark/sentinel/timeout 的 `m3_source*unchanged` 均为 true）；证据不含 OCR 正文、片段、PDF 字节或凭据。
- 结论：**P1-03 修复保持有效**（三规模候选集合 37/37 真值、Top-20 37/37 有序一致；50x 最终代码 p50=492.0ms、p95=769.4ms，**p95≤1s 目标达成**）；**P2-10 修复保持有效**（哨兵 48/48 真值；s07/s44 按预期变化）；**超时/取消路径** 50x 实测：正常 `timeout_seconds=10` 与无 timeout 命中数一致、平均开销 +1.0%；极小 timeout 45/45 `SearchTimeoutError`、中止 p50=11.9ms/最大 53.6ms、线程全部回收；运行中取消最大中止延迟 2.2ms。

## 0. 任务包分析（7 项）

| 项 | 内容 |
|---|---|
| 归属 | 共享检索 `pilotstd/archive_pdf/b_search.py::search_local_pdf_text`；调用方 Web `docker/api/query_aggregate.py` 与 Win `pilotstd/ui/pages/aggregate_local_pdf.py`（均为同一函数）。本轮仅复测取证，不改生产代码。 |
| 类别聚合 | 同一函数同一 SQL 上的两个 M3 既有缺陷：① 去重前 `LIMIT 160` 窗口（P1-03）；② 先 `LIKE` 后按页去重导致旧版本行返回（P2-10）。最终代码另含 root 的协作式取消/超时（P2-08，`cancel_event`/`timeout_seconds`/`set_progress_handler`），本轮一并复测。 |
| 改动面与冲突 | 本轮仅写 `docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-03-p2-10/`；生产/测试文件未改。HEAD 在首轮证据后被 lead 推进到 `bc9d8a42`（最终 `b_search.py` SHA 未变，见 §3.4）。 |
| 并行串行与关键路径 | 检索修复 → 单测 → M3 benchmark → 哨兵 → 超时/取消基准 → 门禁 → 报告；关键路径依赖 M3 临时库（只读/副本）、`D:\PilotStd\.venv`；与其它任务共享机器负载（首轮 benchmark 受并行 P2-06 回填 OCR 影响，本轮复测负载 6%–19%）。 |
| 验收方式（真实路径） | 共享函数经 FastAPI `/api/query/aggregate` 路由回归（`tests/test_query_aggregate_local.py` 6 例通过）；Win 侧经同一函数调用（GUI/打包验收由 P1-01/P2-07 负责）；另加三规模 benchmark、48 例哨兵、超时/取消基准与单测/control 测试。 |
| 门禁预检 | G-010：b_search 有效行 **283**（<400 警告线）、最大函数 `_iter_search_rows` 63 有效行（<80）；G-012 全量 exit 0（0 阻断、1316 非阻断语言警告）、G-047 exit 0、G-050 exit 0；`ruff check` 通过；`ruff format --check` 仅 `b_search.py:265` 需重排（root 超时循环换行，属生产文件；本任务不改，已记录），3 个测试文件格式通过。 |
| 发版口径 | 本任务不发布、不 commit/push；只更新证据；清单回写由 lead/清单负责人完成。 |

## 1. 变更与修复设计（包含最终代码增量）

### 1.1 P1-03 / P2-10 修复（本任务原始实现，最终代码保留）

- 移除 `MAX_FETCH_ROWS` 与 `fetch_limit`（旧口径：`limit=20` 时先去重前 `LIMIT 160` 行；`limit=50` 时 `LIMIT 200` 行）。
- 新 SQL：保留既有 `archive_pdf_text_index` ↔ `archive_pdf_lineage`（`lineage_id` + `current_sha256` 匹配）与 `file_status='ACTIVE'`、`file_index` 左连接；**不设 LIMIT**；追加 `NOT EXISTS` 条件，仅保留同一 `(lineage_id, current_sha256, page_no)` 下 `indexed_at DESC, id DESC` 的最新行，再对该行应用全分词 `LIKE`。
- 流式读取：`_iter_search_rows` 用 `db.connect()` 打开独立只读查询连接，`fetchmany(512)` 分批读取；独立连接不可用或内存库（`:memory:`）回退 `db.fetchall`；查询异常 `logger.exception` 后转 `DatabaseError`（不静默吞错）。
- 评分/排序/输出保持：各分词 Python `lower().count()` 之和 + 查询串命中标准号 `+5`/名称 `+2`；排序 `(-score, standard_number, page_no, lineage_id)`；`limit` 1..50、`snippet_chars` 40..300；仅对 Top-N 生成片段；输出 `LocalPdfHit` 字段不变（无路径/无正文）。标准号/文件存在性按 lineage 在本次检索内缓存。
- **P2-10 规则**：同 `(lineage_id, current_sha256, page_no)` 先按 `indexed_at DESC, id DESC` 取唯一最新行，再对该行做全分词 LIKE/评分；旧 `current_sha256` 行由 JOIN 排除；每页独立取最新。最新版不含旧版独有词 → 不返回旧行；跨版本分属的词不拼接命中。
- 未新增 FTS/依赖/schema/配置键；Web/Win 共用同一函数。

### 1.2 最终代码增量（root/lead 收口新增，非本任务原始改动）

- `search_local_pdf_text(..., cancel_event=None, timeout_seconds=None)` 与 `_iter_search_rows`/`_collect_top` 透传；新增 `SearchCancelledError`、`SearchTimeoutError`。
- 默认参数（`cancel_event=None`、`timeout_seconds=None`）不安装 SQLite 进度回调，检索语义/时延口径与上一轮一致（benchmark 的 after 臂即此口径）。
- 传入任一控制参数时：`_iter_search_rows` 安装 `conn.set_progress_handler(_progress, _SQLITE_PROGRESS_STEPS=1000)`；`_progress` 在取消事件置位或 `time.monotonic() - started >= timeout_seconds` 时返回 1 让 SQLite 中止。捕获后：取消事件置位 → `SearchCancelledError`；超时已到 → `SearchTimeoutError`；否则保持 `DatabaseError`。`finally` 清理回调/游标/连接。`_collect_top` 每行另检查 `cancel_event`。
- 观察（未改生产）：超时由 SQLite 进度回调中止 SQL + 异常时判定；若 SQL 在时限内完成、Python 评分阶段才超时，当前 `_collect_top` 只逐行检查 `cancel_event`、未逐行检查 `timeout_seconds`。本轮 50x 重查询中 SQL 扫描占主导，实测极小 timeout 均触发；若要求严格 wall-clock 覆盖评分阶段，需后续另行评估（不在本任务允许改动范围）。

## 2. 复测口径（与 M3 对齐）

- 语料：M3 临时库 `C:\Temp\pilotstd-m3-fts-20261228\eval\baseline-{30,10x,50x}.db` 复制到 `%TEMP%\pilotstd-p103-20261229\bench\` 后使用；M3 原始库只读/未改（SHA 前后一致）。规模：30x=30 文档/619 文本行/514,226 字符/2,949,120 B；10x=300/6,190/5,142,260/18,178,048 B；50x=1,500/30,950/25,711,300/85,880,832 B。
- 查询：M3 冻结 37 条 `eval/queries.json`（`query_set_sha256=52c88d1813ee0020f89d2b6001b4337efc3b1f15d58586d9f2495b33dbea28b5`，与 M3 `eval-30.json` 记录一致）；短词分组口径同 M3：任一词 <3 字符，共 12 条（q13–q18、q22–q26、q28）。
- 参数：`limit=20`、`snippet_chars=120`；三规模重复 10/5/3 次；每查询每臂 warmup 1 次，按轮换臂顺序测 e2e（含 SQL/读取/评分/排序/Top-N 片段）；p50/p95 为最近秩。
- 三臂：
  - **旧实现（head）**：`git show HEAD:pilotstd/archive_pdf/b_search.py` 在首轮运行时的字节级快照 = 原基线 `bfc97e18`（`scripts/b_search_head_bfc97e18.py.txt`，SHA `c840146e…`）；lead 提交 `bc9d8a42` 后，旧臂仍固定使用该归档快照（脚本已更新为 `head_snapshot_matches_head=false` 时记录 `old_arm_source=archived bfc97e18 snapshot`；首轮 bench/timeout 运行时 HEAD 尚为 `bfc97e18`，元数据记 `head_commit=bfc97e18` 且快照与 HEAD 一致；哨兵在提交后复跑，元数据记 `head_commit=bc9d8a42`、旧臂为归档快照）。
  - **修复后（after）**：工作树最终 `b_search.py`（SHA `dbf1ed03…`；首轮与最终 HEAD `bc9d8a42` 一致）。
  - **真值（truth）**：独立 Python 快照（一次性读取全部当前身份 ACTIVE 行 → Python 内按 `(lineage,page)` 取 `indexed_at,id` 最新行 → ASCII 大小写不敏感字面量全分词 LIKE → 同生产词频/标准号/名称加权 → 同排序取 Top-N）；不依赖生产 SQL 的候选/最新版过滤。真值耗时仅作参考（快照预缓存了小写，非生产口径）。
- 机器负载：首轮（19:51–19:58，记录见 `.prev-no-timeout.*` 备份文件）受并行 P2-06 回填 OCR 影响，CPU 负载 77%–97%；最终代码复测（20:50–20:57）开始时负载 6%–19%，为更接近空闲的复测；同轮旧/新臂同条件对比。

## 3. P1-03 结果（最终代码 · 30x / 10x / 50x）

### 3.1 候选页召回（无截断验证，最终代码）

| 规模 | 文本行 | 真值候选页 | 旧窗口可见页 | 旧窗口丢失页 | 丢失比例 | 受影响查询 | 修复后候选页 | 修复后集合差异 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 30x（真实 30 样本） | 619 | 1,131 | 918 | 213 | **18.83%** | 2/37（q13、q14） | 1,131 | 0 |
| 10x（合成） | 6,190 | 11,310 | 2,980 | 8,330 | **73.65%** | 10/37 | 11,310 | 0 |
| 50x（合成） | 30,950 | 56,550 | 5,080 | 51,470 | **91.02%** | 28/37 | 56,550 | 0 |

- “修复后候选页”由生产 `_search_sql` 外层仅取 `(lineage_id,page_no,current_path)` 统计；与真值候选集合逐查询对比：三规模均 **37/37 完全一致（missing=0、extra=0）**，即无候选页截断。精确复现 M3 报告 §3（30x q13 `钢` 196→160、q14 `管` 337→160）。

### 3.2 排序 / Top-20 正确性（最终代码）

| 规模 | 旧 Top-20 有序一致 | 旧 Top-5/10/20 一致 | 旧 Top-20 集合一致 | 旧 Top-20 平均重叠 | 修复后 Top-5/10/20 一致 | 修复后 Top-20 集合一致 | 修复后平均重叠 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 30x | 35/37 | 36/36/35 | 35/37 | 0.990541 | **37/37/37** | **37/37** | **1.0** |
| 10x | 29/37 | 30/30/29 | 29/37 | 0.825676 | **37/37/37** | **37/37** | **1.0** |
| 50x | 10/37 | 10/10/10 | 10/37 | 0.308108 | **37/37/37** | **37/37** | **1.0** |

- 旧数值与 M3 报告 §3 一致；修复后所有 37 条查询 Top-5/Top-10/Top-20 有序列表与真值完全相同。

### 3.3 时延（ms，e2e；最终代码，最终负载 6%–19%）

| 规模 | 分组 | 旧实现 head p50/p95 | 修复后 after p50/p95 | 真值快照（非生产，仅参考）p50/p95 |
|---|---|---|---:|---:|
| 30x | 全部 37 条（n=370） | 3.673 / 23.892 | **15.572 / 25.021** | 0.701 / 1.364 |
| 30x | 短词 12 条（n=120） | 5.099 / 28.272 | **16.801 / 26.542** | 0.800 / 1.414 |
| 30x | 非短词 25 条（n=250） | 3.416 / 7.075 | **15.249 / 19.458** | 0.655 / 1.176 |
| 10x | 全部 37 条（n=185） | 99.969 / 141.604 | **99.164 / 161.209** | 7.146 / 13.677 |
| 10x | 短词 12 条（n=60） | 114.587 / 148.022 | **116.295 / 200.108** | 8.705 / 15.708 |
| 10x | 非短词 25 条（n=125） | 96.615 / 123.529 | **98.002 / 131.655** | 6.729 / 10.382 |
| 50x | 全部 37 条（n=111） | 478.884 / 579.245 | **492.014 / 769.380** | 36.970 / 69.216 |
| 50x | 短词 12 条（n=36） | 483.621 / 584.421 | **560.547 / 1,083.737** | 40.337 / 103.281 |
| 50x | 非短词 25 条（n=75） | 477.582 / 579.245 | **483.974 / 604.494** | 33.574 / 49.841 |

读法：
- **30x**：修复后 p95 25.0ms 与旧实现 23.9ms 基本持平；p50 15.6ms（旧 3.7ms）主要来自每次检索独立连接 + 全量候选读取/评分（旧只评 160 行），绝对耗时仍 <33ms；q13/q14 约 25–26ms。
- **10x**：p50 基本持平（99.97→99.16ms），p95 141.6→161.2ms（高命中查询全量评分成本，如 q14 200ms）；旧实现此时已丢 73.65% 候选、8 条查询 Top-20 不同。
- **50x**：p50 492ms / p95 769ms（旧 479/579ms）；旧实现 28/37 查询 Top-20 错误。旧实现更快但结果错误；修复后单查询最大 1.10s（q14）。
- **短词口径**：未引入 FTS，不存在 M3 的“短词回退 LIKE”分支；全部 37 条（含 12 条短词）统一走同一 LIKE 全量候选路径，无额外回退分支。50x 短词组 p50 560.5ms、p95 1,083.7ms；p95 偏高由 q13/q14 单字查询主导（详见 §3.4）。

### 3.4 含超时进度回调的最终代码复测（与上一轮差异）

- **取证对象**：工作树最终 `b_search.py` SHA `dbf1ed03…`（含 `cancel_event`/`timeout_seconds`/`set_progress_handler`）；`bench` 的 after 臂**不传控制参数**，因此**不安装** progress handler（与上一轮「无 timeout 回调」同一默认路径）。`timeout` 子命令另外测 `timeout_seconds=10` 时启用 handler 的路径（§3.5）。
- **最终结果**（`p1-03-benchmark-result.json`，20:50:03–20:55:13）：
  - 候选集合：三规模修复后候选仍与真值 **37/37 完全一致（missing=0、extra=0）**；旧窗口损失仍为 18.83% / 73.65% / 91.02%。
  - Top-20：修复后三规模 **Top-5/10/20 全部 37/37 有序一致**、集合 37/37、平均重叠 1.0；旧实现仍为 35/37、29/37、10/37。
  - 时延（ms，e2e）：

| 规模 | 旧实现 p50/p95 | 修复后 p50/p95 | 修复后最大单样本 | 短词组 12 条：旧 → 修复后 p50/p95 |
|---|---|---|---|---|
| 30x | 3.673 / 23.892 | **15.572 / 25.021** | 32.322 | 5.099/28.272 → **16.801/26.542** |
| 10x | 99.969 / 141.604 | **99.164 / 161.209** | 214.673 | 114.587/148.022 → **116.295/200.108** |
| 50x | 478.884 / 579.245 | **492.014 / 769.380** | 1099.660 | 483.621/584.421 → **560.547/1083.737** |

  - 50x 修复后重点查询（p50/max）：q14 `管` 1083.737/1099.660ms（真值 16,850 页）；q13 `钢` 802.660/808.189ms（9,800 页）；q31 `GB/T` 664.802/683.541ms（5,200 页）；q01 `企业安全文化` 447.988/488.935ms（250 页）。`limit=20` 输出、真值一致。
  - **阈值判定**：全量 37 条 50x **p95=769.4ms ≤ 1s 目标、p50=492.0ms ≤ 0.75s 目标**；30x/10x 均满足目标。50x 最大值 1.10s（单查询 q14）< 1.5s 上限。**短词组（12 条）p95=1083.7ms > 1s**：因 12 条中 q13/q14 为单字高命中查询，q14 的 3 个样本占短词组 36 样本的 8.3%，p95 落在 q14 区间；短词组仍 <1.5s 上限。**该子集超过 1s 与超时回调无关**：bench 未安装 handler；`timeout` 基准中无 handler 的 heavy no_timeout p95=1058.8ms、启用 handler 的 heavy timeout10 p95=1079.5ms（差异 ~2%）。
- **与上一轮（无 timeout 回调）差异**（上一轮保存于 `p1-03-benchmark-result.prev-no-timeout.json` / `benchmark-prev-no-timeout.log.txt`）：

| 规模 | 上一轮（无 timeout 回调，负载 77%–97%）修复后 p50/p95 | 最终代码复测（bench 不装 handler，负载 6%–19%）修复后 p50/p95 | 结论 |
|---|---|---|---|
| 30x | 16.962 / 25.174 | **15.572 / 25.021** | 基本一致；p95 满足 ≤1s |
| 10x | 101.850 / 166.154 | **99.164 / 161.209** | 基本一致；p95 满足 ≤1s |
| 50x | 715.188 / 1,019.055 | **492.014 / 769.380** | 绝对时延下降，主因为机器负载降低；p95 由略超 1s 变为 ≤1s 目标达成 |

  - 正确性指标（候选/集合/Top-20）两轮完全一致；旧实现数字亦一致（30x/10x/50x 旧窗口损失 18.83%/73.65%/91.02%，旧 Top-20 一致 35/29/10）。50x 短词组 p95 上一轮 978.6ms、本轮 1,083.7ms，主要受 q14 单查询 ~1.0–1.1s 与样本权重/机器波动影响，而非回调（bench 未装 handler）。
  - 上一轮捕获的旧日志/JSON 保留为 `.prev-no-timeout.*`，便于对照；最终 `p1-03-benchmark-result.json` 为最终代码结果。

### 3.5 超时 / 取消路径基准（50x，最终代码，`p1-03-timeout-path-result.json`）

- 口径：50x 副本、`limit=20`、`snippet_chars=120`；`_SQLITE_PROGRESS_STEPS=1000`；查询全部 37 条用于正常路径，重查询 q14/q13/q31 用于极小 timeout 与取消；结果只落耗时/命中数/异常类型/线程回收，不落正文/片段。运行 20:55:23–20:57:06；after SHA `dbf1ed03…`；M3 源库 SHA 不变；超时/取消后 q01 仍正常命中 20 条（576.6ms）。
- **(a) 正常 `timeout_seconds=10` 与无 timeout 对照（启用 handler vs 不启用，交替臂 ×2 reps，n=74）**：

| 分组 | 无 timeout p50/p95/mean/max | timeout_seconds=10 p50/p95/mean/max | 命中数差异 | 异常 |
|---|---|---|---|---|
| 全部 37 条（n=74） | 482.963 / 894.526 / 529.258 / 1058.820 | **491.904 / 916.913 / 534.358 / 1079.513** | 0 条查询 | 0 |
| 重查询 q14/q13/q31（n=6） | 894.526 / 1058.820 / 863.707 | **916.913 / 1079.513 / 876.605** | 0 | 0 |

  - 平均配对开销 **+5.10ms（+1.0%）**；命中数全部一致（`hit_count_mismatch_queries=[]`、`error_queries=[]`）。progress handler 开销约 1%（重查询 mean +12.9ms/+1.5%、p50 +22.4ms/+2.5%），未使 50x p95 超过 1s（timeout10 全体 p95=916.9ms）。
  - 说明：timeout 基准的 p95 高于 bench 的 769ms，部分因为样本量 74（q14 重查询 4 个样本占 5.4%，p95 落入 q14 区间）与运行时段不同；bench 无 handler 与 timeout10 有 handler 在同时段直接对照显示开销很小。**结论：50x p95 不存在 progress handler 导致的阈值超限；bench 根本未安装 handler；handler 仅在传入 timeout/cancel 时启用。**
- **(b) 极小 timeout 触发 `SearchTimeoutError` 的实际中止耗时**（每组合 5 reps，共 45 次，均在独立工作线程执行并 join 5s 校验）：

| 查询 | timeout | 结果（45/45） | elapsed p50 / p95 / max（ms） | 线程全部回收 |
|---|---:|---|---|---|
| q14 `管` | 0.001s | SearchTimeoutError | 4.988 / 5.415 / 5.415 | 是 |
| q14 `管` | 0.01s | SearchTimeoutError | 12.272 / 12.678 / 12.678 | 是 |
| q14 `管` | 0.05s | SearchTimeoutError | 52.555 / 52.709 / 52.709 | 是 |
| q13 `钢` | 0.001s | SearchTimeoutError | 4.050 / 6.010 / 6.010 | 是 |
| q13 `钢` | 0.01s | SearchTimeoutError | 10.892 / 11.137 / 11.137 | 是 |
| q13 `钢` | 0.05s | SearchTimeoutError | 52.306 / 52.960 / 52.960 | 是 |
| q31 `GB/T` | 0.001s | SearchTimeoutError | 4.760 / 6.504 / 6.504 | 是 |
| q31 `GB/T` | 0.01s | SearchTimeoutError | 11.904 / 12.732 / 12.732 | 是 |
| q31 `GB/T` | 0.05s | SearchTimeoutError | 52.128 / 53.631 / 53.631 | 是 |

  - 汇总：45/45 全部 `SearchTimeoutError`，无其它异常；elapsed p50=11.894ms、p95=52.960ms、mean=23.033ms、min=3.910ms、**max=53.631ms**；`any_thread_alive=false`；join 耗时与 elapsed 基本一致（线程可回收）。极小 timeout 实际中止耗时 **<<1s**（约 timeout + 4–6ms 进度步进/线程调度开销）。日志中 `timed out after 0.0s/0.1s` 为 `%.1f` 四舍五入显示，非功能问题。
- **(c) `cancel_event` 置位**（每查询 3 reps）：
  - 预置位（`event.set()` 后调用）：q14/q13/q31 全部 `SearchCancelledError`；线程内 elapsed 4.48–6.96ms（主要为线程启动/调度；查询未真正执行），线程全部回收。
  - 运行中置位（先启动查询，主线程 50ms 后 `event.set()`）：q14/q13/q31 全部 `SearchCancelledError`；cancel 置位时刻约 50.4–51.3ms，线程内 elapsed 51.97–53.32ms，**置位后到中止的最大延迟 2.212ms**（最小 1.49ms）；线程全部回收（join ≤5s 且 `thread_alive=false`）。
  - 汇总：`pre_all_cancelled=true`、`mid_all_cancelled=true`、`all_threads_reclaimed=true`、`mid_max_elapsed_ms=53.315`、`mid_max_abort_after_set_ms=2.212`。

## 4. P2-10 结果（M3 哨兵 48 例，最终代码）

- 哨兵库 `C:\Temp\pilotstd-m3-fts-20261228\sentinel\sentinel.db` 复制后只读/副本使用；源库 SHA 前后不变。运行于 lead 提交后（HEAD `bc9d8a42`；旧臂 = 归档 `bfc97e18` 快照；after SHA `dbf1ed03…`）。
- 真值 = 独立 Python 快照（每页最新行 + 同评分/排序）；旧实现 = 归档 HEAD 快照；修复后 = 最终生产函数。结果文件：`p1-03-p2-10-sentinel-result.json`（上一轮备份：`p1-03-p2-10-sentinel-result.prev-no-timeout.json`）。

| 用例 | 查询（合成哨兵） | M3 旧期望 | 旧实现 head | 修复后 after | 真值 truth | 最新版本（修复后命中） |
|---|---|---|---|---|---|---|
| s07 | 旧版关键词 | oldver | oldver（旧版本行） | **[]** | [] | — |
| s08 | 新版内容 | oldver | oldver | **oldver** | oldver | `b-text-v2:test` |
| s09 | 普通词 旧版关键词 | [] | [] | **[]** | [] | — |
| s44 | 关键词 | nometa, oldver, ops, quote | 同 M3 | **nometa, ops, quote** | nometa, ops, quote | 其余命中 `b-text-v1:test` |

- 48 例汇总：修复后 vs 真值 **48/48 一致**；修复后 vs M3 旧期望 **46/48**，仅 s07、s44 按 P2-10 预期变化（旧版本行不再返回）；旧实现 vs 真值 46/48。与上一轮哨兵结果完全相同。M3 哨兵原文件未改，旧口径保留可追溯。
- 单元/control 测试：`tests/unit/archive_pdf/test_archive_pdf_b_search.py` 覆盖超 160 行窗口、同页多版本、同 `indexed_at` 取 `id` 大者、每页独立最新行、标准号/名称加权、fetchall 回退、DB 错误不吞；`test_archive_pdf_b_search_control.py` 覆盖预置取消与负 timeout（`SearchCancelledError`/`SearchTimeoutError`）。

## 5. 大数据量可接受性结论与阈值

- **结论（最终代码）**：M3 50x 合成规模（30,950 文本行、25.7M 字符、85.9MB DB）37 条查询 e2e **p50=492.0ms / p95=769.4ms**（最大单查询 1.10s），**p95≤1s 目标达成**且 <1.5s 上限；正确性 37/37。30x 真实语料 p95=25.0ms；10x p95=161.2ms。**可接受**。
- **阈值**：
  - 目标：全量查询 e2e **p95 ≤ 1.0s**、p50 ≤ 0.75s；上限 **p95 ≤ 1.5s**（50x 及以下）。最终 50x 全量满足目标；短词组 12 条 p95=1,083.7ms（>1s、<1.5s），由 q13/q14 单字高命中查询样本权重导致，非回调开销；若产品要求短词子集也 ≤1s，则 q14 单字查询 1.08s 略超，需另立优化（如更快的匹配索引/FTS 立项）。
  - 实测已验证规模上限：**30,950 文本行 / 25.7M 字符 / 85.9MB DB（50x）**；超过约 3 万文本行/2,500 万字符，或真实日志中 p95 持续 >1.5s，则复评并另立 FTS/索引专项（M3 已结论：当前 30 样本不采用 FTS；FTS 不解决窗口截断，必须与候选/短词/生命周期一起评估）。
  - 进度回调开销：正常 `timeout_seconds=10` 对比无 handler，平均 +1.0%（+5.1ms），命中数一致；timeout10 全体 p95=916.9ms ≤1s；**不是** 50x p95 风险来源。极小 timeout 中止 max 53.6ms；运行中取消最大中止延迟 2.2ms，线程可回收。
  - 本次不采用“当前规模不触发、仅登记阈值”的决策：旧实现在 30x 真实语料已丢 18.83% 候选（q13/q14），50x 丢 91.02%；故按“修复优先”实际移除窗口。当前 Win 真实实例仅 2 文档/11 行（清单 P1-03），远低于 30x。
- 限制：10x/50x 为同文档复制（文本完全重复、命中数按倍放大），不代表真实库分布；37 条查询人工构造，未使用真实用户查询日志；时延为单机 warm cache、单进程，本轮负载 6%–19%（首轮 77%–97% 已保留对照）；50x 仅 3 次重复（M3 同口径），单查询 q14 波动约 ±10%；未做内存峰值 profiling。

## 6. 测试与门禁（最终代码）

- 环境：项目 venv `D:\PilotStd\.venv\Scripts\python.exe`；系统 Python 缺 `pypdfium2`（既有 `index_pdf` 单测会 `pdfium_dependency_missing`，非代码回归）。
- **20 passed**：`tests/unit/archive_pdf/test_archive_pdf_b_search.py`（12）+ `test_archive_pdf_b_search_control.py`（2）+ `tests/test_query_aggregate_local.py`（6）。control 覆盖 `SearchCancelledError`/`SearchTimeoutError`；无失败。
- 新增测试归属：本任务原始新增 6 例（超窗口召回、3 个版本/加权/回退/错误处理）；root 新增 control 2 例；aggregate local 由 5 增至 6 例（root 改动）。
- 门禁：
  - G-010：`python scripts/check_g_010_code_size.py` exit 0；b_search 有效行 **283**（<400）、最大函数 `_iter_search_rows` **63** 有效行（<80）。
  - G-012：全量 `python scripts/check_g_012_comment_density.py` exit 0（0 阻断、1316 条既有非阻断语言警告）。本任务证据脚本均 `.py.txt`。
  - G-047：`python scripts/check_i18n_hardcoded_python.py` exit 0。
  - G-050：`python scripts/check_g_050_silent_errors.py` exit 0（无新增静默吞错；超时/取消/普通失败分类清晰）。
  - Ruff：`ruff check`（b_search + b_search 测试 + control + aggregate local）**All checks passed**；`ruff format --check` 三个测试文件 formatted，**`pilotstd/archive_pdf/b_search.py` 需重排（第 265 行 `_iter_search_rows(...)` 超时/取消调用换行）**。该行属 root 收口代码；本任务只允许改证据目录，未修改生产文件；建议 lead 合并前执行 `ruff format pilotstd/archive_pdf/b_search.py` 并复核。
- 未改动：UI/i18n/CLI/backfill/schema/配置键/依赖；未 commit/push。

## 7. 差异表（假设 vs 实测）

| 假设 | 实测 |
|---|---|
| 旧 160 行窗口是 30x/10x/50x 召回损失主因 | 复现：213/1,131（18.83%）、8,330/11,310（73.65%）、51,470/56,550（91.02%）；与 M3 §3 完全一致 |
| 去掉窗口后需控制时延 | 最终 50x 全量 p95=769.4ms（≤1s）、p50=492.0ms、max=1.10s；30x p95=25.0ms；10x p95=161.2ms |
| 旧实现多版本按 `indexed_at DESC, id DESC` 能取最新 | 仅当最新行也命中时才成立；旧版独有词会返回旧行（s07/s44） |
| 最新版本规则可只改 Python 去重 | 需在 SQL 中先锁定每页最新行再 LIKE；否则非命中最新行不会出现、旧行仍命中 |
| 用 FTS 可同时解决召回 | 不采用；M3 已证明 FTS 套同窗口损失不变，且当前不引入 FTS/新依赖/schema/配置键 |
| 新增超时/取消进度回调会显著增加检索时延 | 实测 50x 正常 `timeout_seconds=10` vs 无 timeout：平均 +5.1ms（+1.0%），命中数全一致（n=74）；p95=916.9ms vs 894.5ms；不是 50x 超阈值原因 |
| 极小 timeout 能快速中止且线程可回收 | 45/45 `SearchTimeoutError`；elapsed p50=11.9ms、max=53.6ms（<<1s）；线程全部回收；运行中取消最大中止延迟 2.2ms |

## 8. 限制与未完成

- M3 语料为 30 份冻结样本；10x/50x 为复制合成；37 条查询人工构造；未获取真实用户查询日志/目标库真实规模分布（当前 Win 实例 2 文档/11 行来自清单）。
- 时延为单机、warm cache、单进程；首轮受并行 P2-06 回填 OCR 负载 77%–97% 影响，最终轮负载 6%–19%（两轮均保留）；50x 仅 3 次重复（M3 同口径），p95 粒度 3 样本/查询；单查询 q14 约 1.0–1.1s 波动。
- 超时/取消基准：50x、单进程；重查询仅 q14/q13/q31；极小 timeout 5 reps、取消 3 reps；线程为工作线程 + join 5s 校验；未做多线程并发/锁库/取消与 timeout 同时触发竞态专项（P2-08 范围）；超时仅在 SQLite 进度回调/异常路径强制，Python 评分阶段只逐行检查 `cancel_event`（见 §1.2 观察）；1000 步进为固定内部常量；日志 `%.1f` 对极小 timeout 显示 0.0s/0.1s。
- `ruff format --check` 对 root 最终 `b_search.py:265` 报需重排；本任务未改生产代码，需 lead 收口处理。
- 未做真实 Win 打包 exe/UI 端到端（P1-01/P2-07）；未做内存峰值 profiling；未做 FTS/BM25；未回写清单/计划（不在允许范围）；不 commit/push。
- 脚本归档 `.py.txt`；可执行副本在 `%TEMP%\pilotstd-p103-20261229\eval_p103.py`。首轮证据（无 timeout 回调）保留为 `*.prev-no-timeout.*`；首轮 bench/timeout 运行时 HEAD 为 `bfc97e18`，期间 lead 提交 `bc9d8a42`，最终 after SHA `dbf1ed03…` 与新 HEAD 文件一致；归档脚本已适配当前 HEAD（旧臂固定为 `bfc97e18` 快照并记录 `head_snapshot_matches_head=false`）。

## 9. 证据与复现

- 证据目录 `docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-03-p2-10/`：
  - `p1-03-benchmark-result.json`：**最终代码**三规模汇总、逐查询候选/集合/Top-20/耗时（含 3 臂 per-query 样本、after SHA `dbf1ed03…`、真值定义、M3 源库 SHA 未变）；`p1-03-benchmark-result.prev-no-timeout.json`：上一轮（无 timeout 回调）对照。
  - `p1-03-timeout-path-result.json`：50x 正常 timeout=10 / 极小 timeout / cancel_event 基准（含逐查询样本、线程回收、异常类型、后续查询验证）。
  - `p1-03-p2-10-sentinel-result.json`（最终代码复跑，48 例；上一轮 `.prev-no-timeout.json`）。
  - `benchmark.log.txt` / `benchmark-prev-no-timeout.log.txt`、`timeout-path.log.txt`、`sentinel.log.txt` / `sentinel-prev-no-timeout.log.txt`：脱敏运行日志（仅计数/耗时/用例摘要，无正文/片段）。
  - `verification.log.txt`（最终测试/门禁；上一轮 `verification-prev-no-timeout.log.txt`）。
  - `scripts/p1-03-p2-10-eval.py.txt`（bench/sentinel/timeout 复测脚本，已适配 HEAD/归档旧快照）、`scripts/b_search_head_bfc97e18.py.txt`（旧实现快照 SHA `c840146e…`）。
- 复现（临时副本，不改 M3 原始库）：
  ```powershell
  $py = 'D:\PilotStd\.venv\Scripts\python.exe'
  $ev = 'D:\PilotStd-wt\archive-pdf-model\docs\audits\evidence\2026-12-29-win-local-hits-closure\p1-03-p2-10'
  # 先复制 scripts/p1-03-p2-10-eval.py.txt 到 C:\Temp\pilotstd-p103-20261229\eval_p103.py
  & $py C:\Temp\pilotstd-p103-20261229\eval_p103.py sentinel --out $ev
  & $py C:\Temp\pilotstd-p103-20261229\eval_p103.py bench --out $ev --reps '30:10,10x:5,50x:3'
  & $py C:\Temp\pilotstd-p103-20261229\eval_p103.py timeout --out $ev
  ```
- 单测：
  ```powershell
  & 'D:\PilotStd\.venv\Scripts\python.exe' -m pytest tests/unit/archive_pdf/test_archive_pdf_b_search.py tests/unit/archive_pdf/test_archive_pdf_b_search_control.py tests/test_query_aggregate_local.py -q
  ```

## 10. 已查阅（路径 + 章节）

- `AGENTS.md`（L0/L1/L2/L3、G-010 行数档位、回写/汇报约束）
- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`（§三 P1-03、P2-10；§五合并门禁规则）
- `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/m3-fts-report.md`（§3 集合/排序、§4 时延、§7 哨兵、§8 结论、§9 限制）
- `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/m3-sentinel-result.json`（s07/s08/s09/s44、summary）
- `pilotstd/archive_pdf/b_search.py`（最终 333 行实现：P1-03/P2-10 修复 + cancel_event/timeout_seconds/set_progress_handler）
- `tests/unit/archive_pdf/test_archive_pdf_b_search.py`、`tests/unit/archive_pdf/test_archive_pdf_b_search_control.py`、`tests/test_query_aggregate_local.py`、`tests/unit/archive_pdf/conftest.py`
- `pilotstd/archive_pdf/b_repository.py::_upsert_text_index`、`finalize_run`（index_version 唯一键/upsert/提交）
- `pilotstd/core/db/_migrate_archive_pdf.py`（`archive_pdf_text_index` schema/索引；`UNIQUE(lineage_id,current_sha256,index_version,page_no)`）
- `pilotstd/core/db/database.py`（`connect`/`fetchall`/错误处理）、`pilotstd/core/std_utils.py::build_standard_number`
- `docker/api/query_aggregate.py::_local_pdf_hits`、`pilotstd/ui/pages/aggregate_local_pdf.py::_build_search_fn`
- `docs/governance/gates.md`（G-010/G-012/G-047/G-050 口径）、`scripts/check_g_010_code_size.py`、`scripts/check_g_012_comment_density.py`、`scripts/check_i18n_hardcoded_python.py`、`scripts/check_g_050_silent_errors.py`
- `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/scripts/m3-fts-eval.py.txt`（M3 三臂/窗口/评分/时延口径）
