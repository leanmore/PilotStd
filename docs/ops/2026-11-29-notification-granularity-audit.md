# 通知内容颗粒度审计（近 7 日实测，2026-11-29）

> 数据源：生产 `notification_log`（`sent_at >= now-7d`），共 **136 条**；按渠道 wechat 73 / telegram 63；状态 success 106 / failed 30。
> 审计目标：通知**内容颗粒度是否足够**（信息量、重复度、可行动性、告警噪声）。

## 1. 现状结构（近 7 日）

| 事件 | wechat 条数 | 观察 |
|---|---:|---|
| `archive_complete` | 10 | **单标准一条**：同一批归档 10 次 → 10 条通知（且 telegram 各 1 条 → 翻倍） |
| `standard_first_registered` | 10 | 同上，单标准一条 |
| `announce_fetch_summary` | 8 | 与 `announcement_fetch_complete` **语义重复**（同日成对出现） |
| `announcement_fetch_complete` | 8 | 同上 |
| `scan_empty` | 7 | 每日空扫描也发通知 → 噪声 |
| `daily` | 5 | 每日汇总（合理，但正文信息少） |
| `security_alert` / `trust_ip_update` | 4 / 4 | 可接受 |
| `notification_delivery_failed` | 3 | **链式噪声**：telegram 失败 → 本条告警（wechat 成功）再发 1 条 |

## 2. 发现的问题

### P0-1 Telegram 出口整体不可用（30 条失败）
`error_msg` 统一为 `Telegram 发送异常: HTTPSConnectionPool(host='api.telegram.org', port=443): Max retries exceeded` ——
容器网络到 `api.telegram.org` 不通（无代理/被墙）。同期 telegram 也有 33 条 success（间歇性）。
**结论**：不是通知内容问题，是**出口网络/代理配置**问题；且它又触发 `notification_delivery_failed` 告警（链式噪声）。

### P0-2 单条颗粒度过细（刷屏）
`archive_complete` / `standard_first_registered` 在 12:07–12:17 的 10 分钟内各发 10 条（每标准 1 条）。
一次批量归档/登记应**按批 1 条汇总**（标准号列表 + 数量 + 失败明细），而不是逐条。当前每标准还双渠道各 1 条 ⇒ 7 日内约 40 条可压缩为约 4 条。

### P1-1 语义重复事件
`announcement_fetch_complete`（公告拉取完成）与 `announce_fetch_summary`（公告抓取完成）成对出现，用户收到"拉取完成 + 抓取完成"两条同义通知。建议二选一（或 summary 只带计数，complete 只带新增项）。

### P1-2 空结果噪声
`scan_empty` 7 日内 7 条（每日一次空扫描）。已有配置 `notification.suppress_nochange`（默认 false），建议默认开启或给 `scan_empty` 单独降级（仅当连续 N 次为空才提示）。

### P1-3 告警链式重复
Telegram 失败 ⇒ 每条失败都发 `notification_delivery_failed`（wechat）⇒ 30 条失败产生 3 条告警（有聚合窗口已吸收部分）。
建议：同渠道同错误类型在 1 小时内**只告警 1 条**（附失败计数），恢复时再发 1 条恢复通知。

### P2-1 正文信息量不足
多数通知只有标题 + 「点击查看」，缺少**可行动细节**：
- `archive_complete`：缺"本批 N 个标准 / 成功 M / 失败 K（失败号列表 top3）"；
- `daily`：缺"新增/变更/待确认/失败"分项计数；
- `scan_empty`：缺"扫描路径/近 N 次空扫描"。
建议统一在 builder 里补 **counts + 失败明细 top N（≤3）**，保持正文 ≤6 行。

## 3. 改进建议（按优先级）

| 优先级 | 动作 | 预期效果 |
|---|---|---|
| P0 | Telegram 出站代理配置（`notification.channels.telegram.proxy_url` 或全局 `network.proxy`） | 消除 30 条失败与 3 条链式告警 |
| P0 | `archive_complete`/`standard_first_registered` 改批级汇总（1 批 1 条，失败明细 top3） | 7 日通知量约 −75% |
| P1 | 合并 `announcement_fetch_complete` / `announce_fetch_summary` 语义 | 消除同义双发 |
| P1 | `scan_empty` 默认降噪（`suppress_nochange` 或连续空提示） | 每日噪声 → 0 |
| P1 | 投递失败告警按「渠道+错误类型」1 小时窗口聚合 | 链式告警 3 → 1 |
| P2 | 关键事件正文补 counts/失败明细（≤6 行） | 可行动性提升 |

> 实施：P0 两条优先（网络代理 + 批级汇总），随后 P1 三条；全部纳入通知模块修复批（见 DSH 排期）。
