# 任务包分析：设置项归属 + 聚合搜索公告缓存 + 公告废止日期 + JWT 会话（2026-12-15）

> 工作树：`C:\Temp\wt-027500`；分支：`feat/settings-aggregate-announcement`；基线：`origin/main`（0.274.22，`d3db3e8f`）。先建图，再实施；生产写入只在部署后走受控 op。

## 1. 归属

| 项 | 模块/文件 | 真实入口 |
|---|---|---|
| A 设置归属 | `pilotstd/core/config/settings_schema.py`、`docker/api/settings.py`、Web 设置页 schema | `GET/PUT /api/settings`、`GET /api/settings/schema`、`web/src/views/SettingsView.vue` |
| A 公告缓存优先 | `pilotstd/manager/facade/_query_subsystem.py`、`pilotstd/manager/announce_service.py` | `POST /api/query` 的 `use_announcement_match` 分支 |
| B 聚合公告源 | `pilotstd/query/aggregation*.py`、`pilotstd/manager/announce_service.py`、`docker/api/query_aggregate.py` | `GET /api/query/aggregate` |
| B 结果动作 | `web/src/views/AggregateSearchView.vue`、`web/src/components/AggregateItemActions.vue`、`web/src/composables/useAggregateActions.ts`、`web/src/types/api.ts` | 聚合页收藏/下载按钮 |
| C 解析器 | `pilotstd/announcement/_wps_fields.py`、`pilotstd/announcement/parser.py`、`pilotstd/announcement/_attachment_parser.py`、`docker/api/_announce_detail_parse.py` | `parse_text_table` / `_parse_entry_fields` / 后台附件解析写库 |
| D1 数据动作 | 新增 `pilotstd/monitor/announcement_reparse_op.py` + 注册 | `POST /api/maintenance/ops/announcement_reparse/{dry-run,apply}`（admin） |
| D2 JWT 会话 | `docker/auth_state.py`、`docker/entrypoint.sh`、`docker/api/query.py` | 登录/查询接口与容器启动 |
| 证据/台账 | `docs/audits/2026-12-15-web-settings-ownership-audit.md`、`docs/records/`、`docs/DECISIONS.md`（D-61）、模块文档 | 发布后回填 |

## 2. 类别聚合（同类一并处理）

- **设置 Schema 31 键**：Web 当时 schema 31 项；逐项查服务端运行期读取点 + Win 读取点（详见审计表）。
  - 客户端项：`query.announcement_api_key`、`file.clear_readonly` → 从 Web 隐藏，移入 `CLIENT_SCHEMA`，Win 保留。
  - 死项：`storage.downloads_dir`、`network.proxy`、`network.ua_rotation` → 从 Web schema/API 移除；Web「网络」Tab 无字段，一并下线；Win UI 字段保留但无运行期消费，已如实记入审计表。
  - `query.use_announcement_match` 加入 Web（`scope=both`）。
  - 归属门禁覆盖：scope/consumer 必填、Web 不得出现 client、各端 consumer grep；反例测试在 `tests/test_settings_scope_gate.py`。
- **Win 侧保留**：`query.announcement_api_key` 的冻结 exe HTTP 路径保留；服务端非冻结进程直接读本地库。必须有回归测试，不靠口头保证。
- **聚合结果**：`AggregateItem` 新字段 `announcement_no / publish_date / abolition_date / announcement_title / announcement_record_id / record_id`（公告字段与 `announcements` 表一致，废止日期取 `announcement_record.expiry_date`）；本地来源标签固定为 `公告缓存`；本地结果与外部结果合并去重排序，外部全失败仍返回本地结果。
- **前端行动作**：合并列表与按站点分组中的行都接入 `AggregateItemActions`；收藏走 `useFavorite`（按 `record_id`），下载走 `postDownload`；Win 设置的公告密钥不出现在 Web。
- **解析**：`_parse_entry_fields` 现为 5 元组，新增 expiry 后所有调用点一起改；WPS 独占路径补日期修饰词与名称清理，HTML 表格路径不回退。
- **D1 重解析**：生产备份副本（2026-12-14 21:35 维护备份）dry-run 为 **183 条公告行 / 2410 行记录**（同一公告号可能因来源站点不同对应多行；其中 `2026年第49号` 8 行；副本计划耗时 0.86s）；本轮 op 把日期尾巴也纳入影响面，部署后以实际 dry-run 数字为准。`announcement_record.expiry_date` 已存在，无需 schema 变更；重解析沿用 `reparse_from_source` 的导出/审计。
- **D2 JWT**：删除 `DATA_DIR/.jwt_secret` 落盘复用；未设置 `JWT_SECRET` 时每进程随机，会话不跨重启是设计；`JWT_SECRET` 环境变量是唯一可选跨重启路径；入口脚本不再读 `/app/data/.jwt_secret`；`docker/api/query.py` 的 data 路径改 `get_data_dir()`；决策记录 D-61。
- **同一模式**：设置归属与聚合/查询共享同一公告服务口径；Web API 和设置归属读写成对；JWT 环境变量是唯一跨重启入口；不做“只删一边留另一边”的半套。

## 3. 改动面与冲突点

- `_query_subsystem.py` / `announce_service.py` 同时被 A2、B1 依赖：先扩展服务查询接口（保持 `lookup_announcement` 兼容），再改调用方。
- `pilotstd/query/aggregation.py` 已接 G-010 警告档：本地源逻辑放在模型/API/服务辅助方法，不使主文件超限；已通过 G-010。
- `AggregateSearchView.vue` / 新动作组件 / `SettingsView.vue` 同属 web 四件套；动作逻辑下沉到 `useAggregateActions` 守 G-010。
- `parser.py` 被附件后台解析、reparse、HTML 附件合并调用；`_parse_entry_fields` 5 元组变更需全量搜索调用点。
- D1 依赖 C；A/B 与 C 可在同一 worktree 分组提交，但最终 web/backend 验证与发版合并为同一版本。
- 设置 schema 与 `/api/settings` 读写同步：只改 schema 不改 API 会出现“页面不显示但 API 仍可写”的半套。

## 4. 并行/串行与关键路径

1. C 解析器 + 写库 + C4 红→绿测试（基础）。
2. D1 op 实现/注册（依赖 C）+ 副本库 dry-run/apply 预演；生产 apply 等部署。
3. A 服务扩展 → A2 本地查询 → B1/B2/B3（聚合源 + 字段 + 动作）。
4. A 设置 schema scope/审计/门禁（可与第 3 并行）。
5. D2 JWT 清理/测试/决策记录。
6. 发版：提交分组 → PR → CI → merge → Release；部署后 D1 dry-run/apply + 对账、A/B 真实 HTTP 验收、Web UI 四件套。
- 关键路径：C → D1 生产数据动作；A/B 不阻塞 D1 代码开发，但 A/B 的真实 HTTP/前端验收与 D1 都需要同一部署窗口后的验证。所有改动同版，不在中途拆版。
- 六维盘点另行按已批准的 `docs/plans/2026-12-15-next-audit-plan.md` 执行：安全与并发同批先做，每维一页、审完再开下一维；Win 真机最后在用户 Windows 上用临时配置/数据/日志。

## 5. 验收方式（真实路径）

- A：`GET /api/settings/schema` 无 `query.announcement_api_key`、无 `scope=client`；Web 设置页不显示该键；`query.use_announcement_match` 在 Web 可读写；开启后查询走本地 `AnnounceService.lookup_announcement`（副本库 + 真实 HTTP `/api/query`）；scope 门禁反例测试；Win 冻结分支 HTTP 回归不丢。
- B：副本库启动真实 HTTP 请求 `/api/query/aggregate`：构造本地公告命中、外部站点全部失败；断言标准号出现、`sources` 含 `公告缓存`、公告字段与 `announcements`/`announcement_record` 一致；`POST /api/favorites` → 收藏表/响应有记录，`DELETE` → 记录消失；Web 组件测试覆盖收藏/下载按钮与取消收藏。
- C：新增 WPS 附件（2026年第49号附件文本或等价文本）C4 的 expiry/std_name/publish_date/第8条尾巴四条断言先红后绿；`_write_parsed_records` 写入层单测；reparse 路径单测。
- D1：部署后先 `announcement_reparse` dry-run，记录公告数/行数/计划哈希；apply 前自动备份；apply 后逐公告抽查 `expiry_date` 与 `std_name`；对账 `drift_total=0`；dry-run 的计划计数与 apply 前后计数差异说明。
- D2：未设 `JWT_SECRET` 重导入 `docker.auth` 生成随机且不落盘；两进程/两 import 不同；显式环境变量复现；`entrypoint.sh` 无 `.jwt_secret` 读取；`D:\data\.jwt_secret` 已删。
- 发版三道：main run success、Release 含资产、镜像已接（按既有版本脚本 CI）。

## 6. 门禁预检

- G-010：`_query_subsystem.py`（接近上限）、`parser.py`、`settings_schema.py` 先量有效行；新增逻辑拆小文件；`docker/api/settings.py` 先量。
- G-012/G-047/G-050：新用户可见文案三语或 `# i18n-allow`；异常不静默；注释密度。
- G-013：每个 fix/feat 提交带测试；commit 用 `git commit -F`。
- G-031/文档同步：改 `pilotstd/core|manager`、`docker/api`、web、tests 按映射更新模块文档/testing-baseline/README；新增维护 op 更新 maintenance.md、gates/README。
- G-052/docs drift：新配置键/端点/文档数字同步；不伪造计数。
- web 四件套：`type-check` / `lint` / `test` / `build`。
- G-051 API 矩阵：新增/修改端点权限矩阵检查；维护 op 端点 admin + CSRF。
- 版本：`scripts/bump_version.py` 在 PR 内按提交类型自动 bump；不预先写死版本。
- 生产边界：不写生产、不重启、不改容器；部署由用户完成；D1 apply 需用户部署后窗口。

## 7. 发版口径

- 本批 A/B/C/D1/D2 是一个完整设置归属/公告数据批次，不拆版；D1 的代码和 op 随版本发布，数据 apply 只在部署后按用户窗口执行，不另发版。
- 单独拆版仅当生产正在产生损失（本批按用户明确“一版装完”，无拆分理由）。
- 发版不改 `monitor.data_reconcile` 等生产配置；生产数据动作仅限 `announcement_reparse` 这一受控 op 及其备份/审计。

## 8. 待实施后核实的口径

- 5 个非服务端键的最终归类（客户端项/死项）与 Web API 处理范围：以实际 grep/测试结果为准；逐条写入 `docs/audits/2026-12-15-web-settings-ownership-audit.md`。
- 聚合字段与 `announcements` 表的 join 口径（`announcement_id` 可能为空，需 `source_site + TRIM(announce_no)` 兜底）。
- 聚合本地项状态字段是否沿用映射（先保持空状态/未知键，避免伪造有效性）。
- D1 候选集合与 dry-run 计数以实际生产快照复核；部署后以 dry-run/apply 数字与现场证据为准。
