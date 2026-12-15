# 0.275.x 发布与验收证据（2026-12-16）

> 版本：0.275.0 因 main 的 `test-backend` 两个用例失败**未发布**；0.275.1 修复后发布（未部署）；
> 0.275.2 修复真实 HTTP 验收发现的问题后发布。生产仍为 0.274.22，D1 生产 apply 待用户部署窗口。

## 1. 发版三门槛

| 版本 | main run | 结果 | tag / Release | 镜像 digest |
|---|---|---|---|---|
| 0.275.0 | `49577736098` | **失败**（test-backend retry 2 例） | 未 tag / 未发布 | 未构建 |
| 0.275.1 | `49586289555` | success（version/docker/exe） | `v0.275.1` / `PilotStd-v0.275.1-win64.zip`（217,235,256） | `sha256:e4df1f7a8a8f53508638787789ca72758843b749f04cc666edabb9ba79cf6894` |
| 0.275.2 | `49599546041`（attempt 1 test-backend 被 GitHub 取消；attempt 2 仅重跑失败 job） | success（test-backend/version/docker/exe） | `v0.275.2` / `PilotStd-v0.275.2-win64.zip`（217,238,250） | `sha256:65a14942c5d604857b54690d82aa749b202d7183334d1dbbcddae6135e0fe90b` |

- 0.275.0 的失败用例：`test_gap_modules_backend.py::test_success_writes_rows_then_header`（缺失 expiry 写空串契约）与
  `test_status_convergence.py::test_no_bare_status_literals_in_production`（WPS 日期修饰词裸状态字面量）。
  修复后 VERSION 升到 0.275.1（PR #220）。
- 0.275.2 修复真实 HTTP 验收发现的两处问题（PR #221）：`POST /api/query` 走的
  `ScheduledService.query_by_numbers` 原未接本地公告缓存；聚合结果被外部 `QueryResult` 的
  `publish_date/abolition_date` 覆盖。VERSION 升到 0.275.2。

## 2. docs-only 合并的真正闸门结果

- PR #218（docs-only）main run `49566244082` success。
- 该 run 中 `docker` 与 `exe` job 均为 **skipped**；`version` job success。
- 独立读取 GHCR manifest：`v0.274.22` digest 仍为
  `sha256:5355a9fa8d6921701c26a6a40a72bffe21d0ebbce365e1a6523071fb62a63580`，未产生同版本镜像覆盖。
- 说明：此 run 是 0.274.22 发布后 **首次实测** docs-only 合并不会重建镜像/exe；结果与预期一致。
- 0.275.2 发布后 docs-only 证据 PR #222 main run `49610140591` success，`docker`/`exe` 同样 skipped；
  `v0.275.2` digest 保持 `sha256:65a14942…` 未变，再次验证同一闸门。

## 3. A/B 副本库真实 HTTP 验收

环境：生产 2026-12-14 21:35 备份副本，独立 `config/data/logs/backups/models`，本地 uvicorn
`127.0.0.1:19028`，本地测试超管账号；未连接生产库、未修改生产。

- Web 设置 schema：27 项，`query.announcement_api_key` 不存在，无 `scope=client`，
  `query.use_announcement_match` 存在；`/api/settings` 无 `announcement_api_key`、无 `file`/`network` 段。
- `PUT /api/settings` 开启 `query.use_announcement_match` 后：
  - `POST /api/query`（`GB/T 17096-1997`）返回 `source_site=web_announcement_match`（本地公告缓存），
    不再走实时引擎；名称仍是备份中未回填的“废止 2026-11-30 2”脏尾巴（D1 后应清理）。
  - `GET /api/query/aggregate` 返回本地公告行与外部站点的合并结果（实测 sources 含 `std_gov` 与
    `公告缓存`）；本地公告字段为 `announcement_no=2026年第49号`、`publish_date=2026-11-30`、
    `announcement_record_id=2326630`，`abolition_date` 为空（备份尚未 D1 reparse）。
- 将外部代理指向不可达地址后重跑：外部站点无结果，聚合仍返回本地公告行，`sources=["公告缓存"]`，
  证明外部不可达时本地结果不丢。
- 收藏动作：`POST /api/favorites` → 200（`favorite_id=169/170`），`DELETE /api/favorites/{record_id}` → 200，
  证明公告行收藏/取消接口在真实路由上可点可撤销。
- Web 前端已有 `AggregateSearchView*.test.ts`（收藏图标切换、取消收藏、下载走 `postDownload`）。

## 4. D1 副本库 dry-run

在生产备份副本上执行 `announcement_reparse` 的只读计划（未发网络请求、未写库）：

- 候选：**183 条公告行 / 2410 行记录**（同一公告号可因来源站点不同对应多行）。
- 计划哈希：`41e4a66210bfe028…`；计划耗时：**0.86s**（优化为先扫 `announcement_record` 小结果集再 join，
  避免按公告反扫大表；原 SQL 在 264MB 备份上实测 242s）。
- 生产 apply 尚未执行；须在用户部署后用真实 dry-run token/备份/apply 并抽查
  `expiry_date`/`std_name`、对账 `drift_total=0`。

### 4.1 单公告 apply + rollback 预演（副本库）

- 目标公告：`2026年第49号`（announcement id 2820，8 行）；独立 `d1copy` 目录、静态 host_paths，
  不使用生产库。
- apply 前：8 行，`expiry_date=''`，名称含“废止 2026-11-30 2”。
- `announcement_reparse` apply：返回 `applied_rows=8`、`applied_announcements=1`；apply 后同一批行
  `expiry_date='2026-11-30'`、名称清理为“室内空气中氮氧化物卫生标准”。
- 审计/导出：导出文件 1 个；`audit_logs` 命中 `ANNOUNCEMENT_REPARSE_EXPORT` 1 条、
  `ANNOUNCEMENT_REPARSE` 1 条。
- rollback：用原始 2026-12-14 21:35 备份覆盖副本库，复核 8 行 `expiry_date` 回到空串、名称回到
  脏尾巴；副本回滚成功。此预演只验证执行路径，生产全量 apply 仍需部署后 dry-run/apply。

## 5. 部署状态与下一步

- 用户于 2026-12-16 早晨部署 0.275.2；生产 `/api/health`（06:27 +08）：
  `version=201345ba6c246e96cd33827805dad71a984120c6`（0.275.2），schema 91。
- 生产 `/api/settings/schema`（只读）：27 项，无 `query.announcement_api_key`，无 `scope=client`，
  `query.use_announcement_match` 存在；`/api/settings` 无 `announcement_api_key`、无 `file`/`network` 段。
  生产该开关当前为 `false`（未代用户开启）；副本开启后已验证本地查询路径。
- 生产聚合只读抽查（`GB/T 17096-1997`）：`sources=["std_gov","公告缓存"]`，本地公告字段
  `announcement_no=2026年第49号`、`publish_date=2026-11-30`、`abolition_date=2026-11-30`、
  `standard_name=室内空气中氮氧化物卫生标准`。
- 六维盘点计划保持批准状态；安全+并发维度尚未开始。

## 6. 生产 D1 执行结果

- 生产 dry-run：183 条公告行 / 2410 行，计划哈希
  `41e4a66210bfe02866287f4824ef96e1ba6bab98cf2d61519546208242d944cd`。
- 生产 apply：`applied_rows=47199`、`applied_announcements=183`，耗时 560,772ms；
  apply 后计划视图为 144 条公告行 / 1147 行；生成备份
  `/app/data/backups/pilotstd_maintenance_announcement_reparse_20261216_062756.bak`
  （277,291,008 字节）；`audit_logs` 中 `ANNOUNCEMENT_REPARSE` 183 条、
  `ANNOUNCEMENT_REPARSE_EXPORT` 186 条（其中 3 条为历史存量）。
- 抽查 `2026年第49号`：8 行全部 `expiry_date=2026-11-30`、名称全部清理
  （如 `室内空气中氮氧化物卫生标准`），`publish_date=2026-11-30`。
- 残余 144 条公告行 / 1147 行的核查：用当前 `clean_wps_name`/`parse_entry_dates`
  逐行检查，**0 行会被当前解析器改动**；剩余为带日期/表头/页脚的旧噪声（如日期在名称中部、
  跨表拼接），不属于本轮 C2 规定的“废止/作废 + 日期 + 末尾行号”清理范围。说明：当前 op
  的候选 SQL 仍会把这些历史噪声纳入下一轮 dry-run，代码层收窄候选条件未在本版追加；
  若需彻底清退这些行，应另立解析规则并再评估，不应在本轮用重复 reparse 硬刷。
- 对账：`GET /api/monitor/data-reconcile/preview` 返回 `drift_total=0`、`severity=ok`；
  六项 guard_checks 中隔离区/目录环比/备份年龄/外部终态通过，缓存 warning 1057（既有），
  附件 warning（1503 文件，孤立 140，较前次 211 下降）保持观察。
