# NAS 恢复后验证：名称回填序列 / 观察项 / 脏数据 dry-run（2026-12-06）

> 环境：生产 `v0.270.1`（health version `031d49e0`，`schema_version=84`，status ok）。
> 任务 3/6 为只读；任务 4 已获主控签字后执行 apply（备份 + 审计 + 单事务）；代码修复未 push。

## 一、名称回填逐轮时间序列（自 v0.262 部署起）

口径：`task_execution_history.task_name='validity_name_backfill'`；本地时间（+08）；`filled`=`succeeded_count`；
`remaining` 取该轮 summary；错误轮沿用上一轮 remaining=12（本批 error 轮 summary 为“执行异常：-”）。
基线：v0.262 部署前 8 轮（12-03 08:47 ~ 12-04 18:32）均 `found=0`、剩余 364；首轮 positive 为 **12-04 20:04 manual f=49**，即 0.262 生效标记。

| 开始(本地) | trigger | status | processed | filled | failed | skipped | remaining |
|---|---|---|---|---|---|---|---|
| 12-04 20:04 | manual | success | 50 | 49 | 0 | 1 | 315 |
| 12-04 20:07 | cron | success | 50 | 48 | 0 | 2 | 291 |
| 12-04 20:09 | manual | success | 50 | 47 | 0 | 3 | 265 |
| 12-04 20:15 | manual | partial | 50 | 49 | 1 | 0 | 216 |
| 12-04 20:19 | manual | success | 50 | 46 | 0 | 4 | 170 |
| 12-04 20:24 | manual | success | 11 | 7 | 0 | 4 | 163 |
| 12-04 20:25 | manual | success | 50 | 17 | 0 | 33 | 146 |
| 12-04 20:29 | manual | success | 50 | 30 | 0 | 20 | 116 |
| 12-04 20:33 | manual | success | 50 | 41 | 0 | 9 | 75 |
| 12-04 20:38 | manual | error | 50 | 0 | 1 | 49 | 75 |
| 12-04 20:42 | manual | success | 50 | 0 | 0 | 50 | 75 |
| 12-04 20:47 | manual | error | 50 | 0 | 1 | 49 | 75 |
| 12-04 20:51 | manual | success | 50 | 0 | 0 | 50 | 75 |
| 12-04 22:56 | cron | partial | 50 | 33 | 1 | 16 | 42 |
| 12-05 04:56 | cron | partial | 42 | 13 | 1 | 28 | 29 |
| 12-05 06:40 | manual | partial | 29 | 17 | 1 | 11 | 12 |
| 12-05 06:44 | cron | partial | 13 | 1 | 1 | 11 | 12 |
| 12-05 06:46 | manual | error | 12 | 0 | 1 | 11 | 12 |
| 12-05 06:49 | manual | error | 12 | 0 | 1 | 11 | 12 |
| 12-05 12:44 | cron | error | 12 | 0 | 1 | 11 | 12 |
| 12-05 18:44 | cron | error | 12 | 0 | 1 | 11 | 12 |
| 12-06 00:44 | cron | error | 12 | 0 | 1 | 11 | 12 |
| 12-06 06:44 | cron | error | 12 | 0 | 1 | 11 | 12 |

- 结论：364 → **12** 已完成；12 条为长期 `failed=1`（每轮 1 条失败、11 skipped），**未再下降**；
- **勘误**：此前“manual 触发未落 task_execution_history”的结论不成立——最终历史中 manual 行存在
  （如 151827/151841/151852），当时是读取时机过早/未看到后续行；v0.267 的防御性修复仍保留，但根因证据降级。
- 当前空名：**6/1193**（apply 前 12/1196）；pending 421；近 24h notification_log 无记录（`[]`）。

## 二、观察项

### 1）GB/T 713.7-2023 文件去向
- `standard_validity` id=1757 存在，名称“承压设备用钢板和钢带 第7部分：不锈钢和耐热钢”；
- `announcement_record`：3 行——id=1887951 `matched=1`（publish 2023-08-06，`data_state=stale`）；
  id=2232731/2232778 `matched=0`（2026-07-31，重复/解析异常，`stale`）；
- `file_index`：**无 GB/T 713.7-2023 行**；仅 id=3599 `GB 713-2014`（`/standards/GB 国家标准/过期作废/GB 713-2014 锅炉和压力容器用钢板.pdf`）；
- `download_queue` 中该号 0 行；
- **结论**：索引行缺失，文件路径无法从 DB 定位；文件是否在盘/被改名**未验证**（需文件系统扫描，属受控操作）。

### 2）D-03 下载失败原因生产覆盖
- `pipeline_items` 失败 55 条（stage=`other`，下载适配器阶段），**reason_code 非空 55/55**：
  `no_adapter` 30、`auth` 24、`parse_error` 1；skipped 15 条也均有 reason；
- 结论：现有失败样本 reason 覆盖 **100%**；样本来自旧 run（最新失败样本 2026-12-02），后续新失败需继续观察。

### 3）T-01 partial 检测
- 近 30 天 `task_execution_history`：success 7843 / error 9 / **partial 5** / skipped 3；
- 5 条 partial 均为 `validity_name_backfill`（另有 failed_count=1），说明 partial 状态已被真实写入；
- 结论：partial 检测**已观察到**；但 backfill 的 1 条持续失败需定位（见上）。

### 4）T-02 自动管道 stage_metrics
- `pipeline_runs` 共 105 行：**102 行 stage_metrics 非空**、**101 行 outcome 非空**；
- 最新 web run（12-02，failed）含 scan/query/download/normalize 四阶段耗时与 counts；
- 最新 auto run（12-01）stage_metrics 完整（全 0 计数）；
- 结论：stage_metrics 生产覆盖**已观察**；auto 入口最近一次为空输入，未观察到非空 auto 阶段数据。

## 三、脏数据清洗 apply（2026-12-06 09:37，已签字执行）

- 重新 dry-run：`plan_hash=0019cc20364394396ffac3cf4432c4a01f1e625d783d9d5c34e4309920e57662`（与批准值一致）；
  `planned_deletes=3`、`scanned=1196`、`clean=1193`；token 有效 600s；
- apply：`applied_rows=3`、`already_clean=false`、`duration_ms=1343`；
  - **backup_file**：`/app/data/backups/pilotstd_maintenance_standard_validity_dirty_cleanup_20261206_093735.bak`
  - **audit_log_id**：`12668`
- apply 后复验：
  - 再次 dry-run：`planned_deletes=0`、`scanned=1193`、`clean=1193`（幂等收敛）；
  - `standard_validity` 总数 1196→**1193**；id 536/1626/1627 查询 **0 行**；
  - 空名行 12→**6**（3 条脏数据被删；另 3 条此前已由回填补到名称）。

## 四、名称回填 1 条失败：根因与修复

- 失败行是 **id=536 `" 19001-2020"`**（前导空格、代号缺失）：`parse_std_number` 返回 `None`
  ⇒ outcome `unparsable` ⇒ `failed=1`；**不是异常，没有异常栈**；
- 旧任务状态为 `error` 是因为 `derive_status(failed>0, succeeded=0)` 判 error，且
  `task_status._record` 在 error 时用标准错误模板覆盖业务摘要 ⇒ 历史只剩“执行异常：-”；
  这就是观测缺口，不是另一个异常；
- 修复（本地分支 `fix/backfill-failure-reason`，未 push）：
  - stats 新增 `failed_reasons`；任务摘要追加失败原因（如 `unparsable=1`）；
  - error 且**有 error_msg** 时仍用标准错误模板；error 且**无 error_msg**（纯计数失败）保留业务摘要；
  - 不可解析行 logger.warning 带标准号；新增测试；
- apply 后 id=536 已删除，该 `failed=1` 应消失。

## 五、时间序列 `remaining` 口径与不自洽解释

- `remaining` = **当前 `standard_validity` 全表空名行数**
  （`SELECT COUNT(*) ... WHERE COALESCE(std_name,'')=''`），不是“本批剩余”，也**不含 skipped**；
- `filled` = 本轮 `found`（含分部族名写入）。二者本应满足
  `remaining_new = remaining_old - filled`，仅当**没有并发写名/无重复处理**；
- 20:04/20:07/20:09 三轮**重叠执行**：149776 运行 12:04:37–12:09:41，
  149783 起 12:07:23、止 12:12:14，149794 起 12:09:57、止 12:15:09；
  后两轮会重复找到前一轮已写入的名称，`filled` 仍计数，但空名不再下降 ⇒
  20:07 `filled=48` 而 remain 只降 24，20:09 `filled=47` 降 26；
- 结论：口径可复核，但**并发回填时 filled 与 remaining 不可直接相减**；
  建议后续给名称回填补全局单飞（cron/manual 共用一把锁）。

## 六、未验证项
- GB/T 713.7-2023 文件是否在盘（索引缺失，未做文件系统扫描）；
- 12 条持续 `failed=1` 的具体失败行与异常文本（历史 summary 无 error_message，需专门抓取/复现）；
- T-02 非空 auto run 阶段数据；
- D-03 新产生的下载失败样本。
