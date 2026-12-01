# 颗粒度审计闭环报告（2026-12-01）

> 出发点（用户判断）：**"系统的各个功能都有了，但各个功能的颗粒度/细致程度不够"**——不是缺功能，而是输入形态、状态阶段、结果/失败分类、通知文案、测试矩阵覆盖不足。
> 本报告汇总审计、5 个批次修复、生产验收与数据修复的最终结论。
> 口径：**优先级只表示排期顺序，不是做/不做的标准；31 条缺陷全部纳入修复并清零。**
> 主审计文档：`docs/plans/2026-12-01-granularity-acceptance-matrix.md`（矩阵 + 31 条逐条状态 + 批次依赖图）。
> 生产证据：`docs/ops/2026-12-01-production-notification-30d-evidence.md`、`docs/ops/2026-12-01-v245-acceptance-and-repair.md`。

## 一、审计结论（31 条缺陷，5 批次）

| 功能域 | 缺口数 | 代表问题 | 修复批次 |
|---|---:|---|---|
| 查询输入/结果分类 | 11 | 名称+编号混输被当标准号查；未收录/未识别/站点失败混成"查询失败" | 批次1 |
| 通知级别/文案/正文 | 5 | 成功发 warning；body 重复标题（生产 79.8%）；错误文本含 bot token 明文 | 批次2 |
| 下载/归档/规范化逐条状态 | 6 | 归档失败恒 unknown；逐条状态/原因不可见；批级 partial 缺失 | 批次3 |
| 任务/调度链路指标 | 5 | `task_execution_history` 30 天 0 error 的"全绿假象"；pipeline_runs 仅 3 行 | 批次4 |
| 数据口径/文档/契约 | 4 | 历史通知口径不可回溯；聚合文档漂移；item 级可下载字段缺失 | 批次5 |

## 二、逐批交付（版本链）

| 版本 | 批次 | 关键交付 |
|---|---|---|
| 0.237 | 2 | 查询汇总级别按失败语义 + 企微文本去重（标题/级别行各一次） |
| 0.239 | 1/5 | 聚合搜索输入形态识别 + 逐站明细（耗时/命中/失败原因）+ 空结果归因 |
| 0.240 | 2 | 正文契约：body 禁重复标题/级别前缀（表驱动 71 例，47 构建器全绿） |
| 0.241 | 1 | 查询输入容错（名称+编号→规范编号）+ 结果四分类 + 四类通知区分 |
| 0.242 | 2 | **错误脱敏**（bot token/webhook key/access_token 不落库明文）+ level 落库（v79）+ 完成事件级别矩阵 |
| 0.243 | 3 | 下载/归档**逐条状态机**（12 态/reason_code/批级 partial）+ 明细 API/UI（迁移 v80） |
| 0.244 | 4 | 任务链路指标：执行历史计数/原因/partial（迁移 v81）、pipeline_runs 阶段指标与只读 API、链路视图 |
| 0.245 | 5 | C-01 历史口径边界 + `level=` 筛选；C-02 文档漂移全修；C-03 聚合 item 可下载内联；C-04 矩阵清零 |
| 0.246/0.246.1 | — | 三项微修：`input_kind/raw_input` 全行、auto_backup 三态级别、Q-07 名称查询引导 |
| 0.247 | — | 手动维护操作通知链路加固（防御性 + 回归锁定） |

## 三、生产验收（v0.245 → v0.246.1）

### 查询（批次1）
- `TSG 气瓶安全技术规程 23-2021` → 规范化为 `TSG 23-2021`，`result_kind=matched`、`input_kind=mixed_with_name`、`raw_input` 保留原文；
- 纯名称 `气瓶安全技术规程` → `unrecognized + name_only` + `guidance_url=/aggregate?q=…`（不报"查询失败"）；
- `GB/T 35081-2018` → `not_found`（未收录，不是 error）；stats 四分类 `found/not_found/unrecognized/failed` 全有值。

### 通知（批次2）
- 近 50 条抽样：body 空 **0**、body 首行=标题 **0**；
- 级别抽样：info 12 / warning 2 / error 6；`announcement_check_complete` 已为新分行文案（`通知投递 / 公告抓取`）；
- **N-05 脱敏**：12-01 起新行 `error_msg LIKE '%bot%:%'` = **0**；
- **auto_backup 三态**：手动演练失败行实测 `level=error`（#5134/#5135，0.246.1；此前 05:00 旧行为 warning 属 0.245 前数据）。

### 下载/归档（批次3）
- `/api/pipeline/{run_id}/items`、`/api/tasks` 结果结构化、`/api/archive` items 结构化已上线；
- `pipeline_items` 迁移 v80 生产生效（web 扫描 run 已产生 284 条逐条状态）。

### 任务/链路（批次4）
- 执行历史新列（reason_code/counts/partial）迁移 v81 生效；
- Web 扫描入口实测创建 `pipeline_runs` 行并写入 `stage_metrics`（scan counts=284、started/finished/duration）。

### 数据口径/契约（批次5）
- 聚合 items 内联 `downloadable/download_type/requires_hcno` 实测生效；
- 通知日志 `level=` 筛选、历史/新数据边界文档已入库；矩阵 31 条状态已更新。

## 四、数据修复（用户批准，受控执行）

| 项 | 值 |
|---|---|
| dry-run | 11 项 / 12 行（收藏路径 10、公告外键 1） |
| apply | applied_rows=12；before 11 → after 0；耗时 1975ms |
| 备份 | `/app/data/backups/pilotstd_maintenance_data_repair_20261201_183131.bak` |
| 审计 | audit_log_id=11903（包络 + 事务内域审计） |
| 任务留痕 | `maintenance_op_apply` success |
| 结论 | 461 处不一致：450 为 checker 口径误报（已修 checker）、10+1 已修复、1 条 observe-only（GB/T 713.7-2023） |

## 五、31 条清单最终状态

- **代码闭环 31/31**（每一条都有对应实现 + 自动化测试）；
- 生产复核：除下表 4 个"观察/自然运行"项外，其余均已在生产实证；
- 无"降级/不做"项；`Q-07` 信息架构经用户拍板采用"统一走聚合搜索"，已实现引导链接。

| 待自然运行/观察项 | 现状 | 下一步 |
|---|---|---|
| D-03 下载失败原因生产覆盖 | 代码已实现（顺序保证 reason_code 非空） | 等新失败样本出现后抽样 |
| T-01 partial 检测 | 代码已实现（有成功有失败→partial） | 等自然 partial 事件后抽样 |
| T-02 自动管道 stage_metrics | Web 入口已实证；auto 入口代码已接线 | 下一次"一键处理"后复核 |
| C-01 历史通知口径 | 文档已写明分界与不可回溯边界 | 无需动作（历史不回填） |

## 六、机制沉淀（防止同类问题复发）

1. **验收矩阵常态化**：功能 × 输入形态 × 状态阶段 × 结果分类 × 文案 × 测试，作为新功能验收模板；
2. **CI 失败取证**：junit artifact（full/retry）+ 断言级 annotation，红因可直接定位（0.246 批次同期落地）；
3. **测试去脆**：mock 必须打在真实调用入口（`session.request` 而非 `session.post`）；日期敏感断言冻结时钟；日志断言挂真实 logger；
4. **发布保护**：版本前跳合法/回退非法；镜像构建避免被并发 push 取消（0.246.1 教训：发布 push 期间冻结其它合并）；
5. **受控维护框架**：数据修复类操作走 maintenance ops（dry-run token/单飞锁/自动备份/审计/task history），不再依赖人工进容器。

## 七、遗留决定项（用户侧）

1. **Telegram token 轮换**：操作卡 `docs/ops/2026-12-01-telegram-token-rotation.md`，执行后复核 `error_msg` 无明文；
2. **观察项**：`GB/T 713.7-2023` 文件去向（人工确认盘上是否改名/丢失）；
3. **后续小项**：`docker/auth.py` 同款 `getattr(mgr,...)` 取法（非本批范围，已登记）。

## 八、结论

颗粒度审计的 5 个批次全部交付并生产验收通过；31 条缺陷代码侧 100% 闭环，数据修复 11 项执行归零，通知/查询/聚合/下载归档/任务链路的关键细节均在生产可观察、可分类、可追溯。
剩余仅为 4 个"等待自然样本"的观察项与 1 个用户侧安全轮换动作，不阻塞系统进入最终结算。
