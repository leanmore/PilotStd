# 生产验收记录：v0.232 → v0.235（2026-11-30）

> 只读验收证据汇总。执行人：lead；环境：生产 Docker `http://192.168.1.18:9028`；
> 凭证读取自 `config/docker_creds.json`（按行正则，不外泄）。所有写操作仅限：备份创建、
> 菜单强制同步、一次公告检查（sync）与一次扫描触发；业务数据未被修改。

## 1. 版本与 Schema

| 项 | 值 |
|---|---|
| v0.232.0 部署后 `/api/health` | `version=35af8850`、`schema_version=78`、status=ok |
| v0.235.0 部署后 `/api/health` | `version=15dd554c`、`schema_version=78`、status=ok |
| 调度器心跳 | `age_seconds≈10`、ok |

`schema_version=78` = 下载能力表 v77 + 任务可观测性 v78 均已迁移成功。

## 2. A-27 企微菜单真机闭环（2026-11-30）

- 现象：升级后直接点菜单无变化，`POST /api/notification/menu/sync?channel=wechat` 返回
  `changed=false`。**根因**：`sync_channel()` 的幂等判据是「`cfg.last_synced == desired` 且
  渠道 `get_menu()` 可读」，命中即跳过写接口——`changed=false` **不能**证明线上菜单已更新。
- 处置：`GET /api/notification/menu/config?channel=wechat`（确认 desired 为 history 形式）→
  `PUT /api/notification/menu/config`（清 `last_synced` 快照）→
  `POST /api/notification/menu/sync?channel=wechat` → **`changed=true`**（真实写入企微服务端）。
- 真机证据：手机点击菜单后地址栏为
  `http://192.168.1.18:9028/pending?from=wecom&menu=pending`，页面正确打开「待确认」，
  参数 `from=wecom`、`menu=pending` 可读（history 路由，非 hash 回落首页）。
- **运维规则**：升级或修改菜单配置后必须执行「PUT 清快照 + POST sync」，且以
  `changed=true` 作为下发成功判据；`changed=false` 仅表示「与本地快照一致」，不可作为线上生效证据。

## 3. 通知正文颗粒度（用户认定主问题）

### 3.1 修复前基线（v0.227 部署期，近 7 日 `notification_log`）
按事件统计 `body` 空：
`announce_fetch_summary` 16/16、`announcement_fetch_complete` 16/16、`scan_empty` 14/14、
`notification_delivery_failed` 3/3、`auto_backup` 2/2、`scan_complete` 2/2、
`batch_download_complete` 2/4 空；`expire_standard_moved` 100/100、`standard_status_changed` 44/44。

### 3.2 修复后（v0.232 部署后新产生的通知）
- **4/4 正文非空（100%）**：
  - `scan_empty`：`扫描完成，无新增文件 / 未发现新文件 / 路径：/inbox`
  - `announcement_check_complete`：`日常汇总：2 条通知 / 成功 2 · 警告 0 · 失败 0 / • 来源：手动 / • 总计: 0`
- 真机（企微）消息与库内 `body` 一致；`NotificationOps.log()` 对空 body 有渲染回退。
- 概念界定（已写入 `notification-user-guide` §五 / `core.md` / `08`）：
  **颗粒度 = 每条正文信息量**；**防打扰 = 同质重复条数抑制**；批级汇总后的那一条必须仍含明细。

### 3.3 0.233 文案分行（待自然验证）
新模板：`公告检查完成（来源：X）` / `通知投递：成功 N · 警告 M · 失败 K` / `公告抓取：新增 J 条`。
部署后触发公告检查因「无新增公告 → 抑制」未产生新行，**等待下一次真实公告自然验证**（用户确认）。

## 4. 聚合搜索与下载能力表（v0.227 起可用）

- `GET /api/query/aggregate?query=GB/T 35081&max_sites=8`：`enabled=true`、10 项、
  `stats={"sites_total":3,"sites_ok":3,"rank_moved":8,"rank_top_changed":0}`；
  首项 `GB/T 35081-2018`、`rank_score=0.87`、`rank_reason=active/2sites/downloadable`。
- `GET /api/download/capabilities?numbers=GB/T 35081,AQ/T 9007-2019`：
  GB→`downloadable=true/full_text/openstd_download/requires_hcno=true`；
  AQ→`unsupported/no_adapter_for_std_type`。
- 遗留：聚合 API item 级 `downloadable` 仍为 null（页面徽标走独立能力接口），记入后续小优化。

## 5. Web 功能上线证据（v0.235 线上 JS 包扫描）

| 功能 | 证据（线上 asset 内容） |
|---|---|
| 通知日志「内容摘要」列（0.233） | `NotificationLogsView-*.js` 含日志摘要列的 i18n 标签键；`main-*.js` 含 `内容摘要` |
| 调度器/任务监控中文任务名（0.235） | `taskLabels-*.js` 含 `task_name.auto_scan`；`main-*.js` 含 `自动扫描`、`站点巡检` |
| 版本 | `index.html` 引用 `/assets/index-q22GF84a.js`；health version=15dd554c |

## 6. 数据一致性 461 处（0.234 分析与干跑）

- checker 修正后：450 类 → **1 条真漂移**（`GB/T 713.7-2023`，观察，需人工确认文件位置）；
  其余为分部号/新版未下载/被代替号口径误报。
- 生产快照（2026-11-30 21:47 手动备份，277MB）本地 dry-run：
  **93 项可修**（92 `favorite_done_path` 路径改指 + 1 `favorite_orphan_record` 双表改指）、
  **1 项未决**（`favorite_downloads id=15` GB/T 45779-2025 无唯一候选）、观察 1 项。
- apply 前置：0.236 维护操作框架（受控端点 + plan_token + 单飞锁 + 自动备份 + 审计）交付并部署后，
  由运维远程 dry-run → 用户批准 → apply → 重跑巡检确认归零。

## 7. 遗留与观察项

1. v0.234.0 tag 缺口（当时 version job 被 CI 状态跳过）：v0.235 镜像已包含 0.234 全部改动，不影响部署；
2. `auto_backup`/`backup_drill` 在 `/monitor/tasks` 首次记录前显示 last=None（0.228 起才开始记录），下一周期自动补齐；
3. 通知新文案分行待真实公告自然验证；
4. `expire_standard_moved`/`standard_status_changed` 等历史空正文行不回填（新消息已由统一 body 契约覆盖）。
