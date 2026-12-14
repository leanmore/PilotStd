# 系统配置说明

> 最后更新：2026-12-04（Win 便携收口：网络探测目标/超时/间隔可配 + `.env` 来源）

## config.json 完整 Schema [src: `pilotstd/core/config/defaults.py:6-108`]

配置文件路径：`{DATA_DIR}/config.json`（点分隔 JSON，由 [pilotstd/core/config/manager.py](pilotstd/core/config/manager.py) 管理）

### 存储配置

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `storage.root_dir` | string | `~/标准` | 标准库根目录 |
| `storage.expire_folder` | string | `过期作废` | 过期标准文件夹名 |
| `storage.inbox_dir` | string | `/inbox` | 下载暂存目录 |
| `storage.mirror_skipped_dirs` | bool | true | 镜像跳过的目录结构 |

### 扫描配置

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `scan.extensions` | list | `[.pdf,.doc,.docx,.txt]` | 支持的文件扩展名 |
| `scan.skip_folders` | list | 6项 | 跳过的文件夹名 |
| `scan.exclude_patterns` | list | 6项 | 文件名排除关键词 |

### 查询配置

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `query.site_order` | list | `[]` | 用户自定义适配器优先级 |
| `query.use_cache` | bool | true | 启用查询结果缓存 |
| `network.proxy` | string | `""` | HTTP 代理地址 |
| `network.timeout` | int | 30 | 网络请求超时(秒) |
| `network.probe_targets` | list | `["223.5.5.5:443","1.1.1.1:443"]` | 桌面端网络三态 TCP 探测目标；每项 `"host:port"` 或 `{"host","port"}`，任一连通即在线（2026-12-04） |
| `network.probe_timeout_seconds` | float | 1.5 | 单目标连接超时(秒)；非法/<=0 回退默认（2026-12-04） |
| `network.probe_interval_seconds` | float | 5.0 | 后台探测间隔(秒)；非法/<=0 回退默认、低于 1s 夹紧（2026-12-04） |

> **企业网封闭探测端口**：默认目标 `223.5.5.5:443` / `1.1.1.1:443` 若被防火墙拦截，桌面端
> 会误判离线（横幅「离线模式（只读）」）。把 `network.probe_targets` 改成内网可达的
> `"host:port"`（如 `"10.1.2.3:8080"`）即可恢复准确探测，无需改代码；解析/回退见
> `pilotstd/platform/network_probe_config.py`，排障见
> `docs/ops/2026-12-04-win-portable-config-runbook.md`。服务端（Docker）不读取这三个键。

### 公告配置

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `announcement.enabled` | bool | false | 启用公告自动抓取 |
| `query.use_announcement_match` | bool | false | 是否优先查对端公告缓存；false 时直接走实时适配器 |
| `query.announcement_url` | string | `http://localhost:9028` | 对端公告缓存 API 地址 |
| `query.announcement_api_key` | string | `""` | 对端公告缓存 API 密钥 |

> **`query.announcement_api_key` 为空 = 该通道未启用（设计如此，不是配置缺失）**：
> `pilotstd/manager/facade/_query_subsystem.py:67-68` 在密钥为空时直接返回 `None`，
> 不发起请求；调用链继续走「未命中缓存 → 实时引擎」，结果标注 `source="live_fallback"`
> （`:159`）。也就是说：
> - 默认（`use_announcement_match=false`）→ 查询来源 = 实时适配器引擎；
> - 若开启 `use_announcement_match=true` 且填了密钥 → 先查对端 `GET /api/announce/lookup`，
>   未命中项仍回退实时引擎；
> - 若开启但密钥为空 → 全部视为未命中，等价于只用实时引擎（多一次无谓的分支，不报错）。
>
> 该通道用于「Windows 端复用群晖端已抓取的公告缓存」，两端不在同一部署时无需配置。

### 时效性检查配置 [src: `defaults.py:92-102`]

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `validity.first_weekday` | int | 1 | 首次执行周几(1=周一, 7=周日) |
| `validity.execute_time` | string | `"03:00"` | 执行时间(HH:MM) |
| `validity.total_weeks` | int | 4 | 总周期(周), ≥4 |
| `validity.frequency_weeks` | int | 1 | 执行频率(周), ≥1 |
| `validity.batch_size` | int | 50 | 单批大小(条/批) |
| `validity.batch_interval` | int | 5 | 批间隔(秒) |
| `validity.check_ratio` | int | 25 | 检查比例(%) |
| `validity.auto_move_expired` | bool | false | 允许自动搬「过期作废」/替代标准入下载队列；仅 L2 结论 + 开启时才执行 |

### 执行联动公式

```
execution_count = total_weeks / frequency_weeks  # 必须 >= 4
coverage_per_execution = 100 / execution_count    # 每次覆盖 %
interval_days = (total_weeks * 7) / execution_count

# 示例：total_weeks=4, frequency_weeks=1
# → 4 次执行，每次覆盖 25%，间隔 7 天
```

**前后端双重校验**：execution_count < 4 时前端保存按钮禁用 + API 返回 400。

### 适配器熔断配置

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `adapter.circuit_breaker.failure_threshold` | int | 3 | 连续错误触发熔断 |
| `adapter.circuit_breaker.freeze_durations` | list | `[30,120,360,720]` | 四次渐进式冻结(min) |
| `adapter.circuit_breaker.reset_window_hours` | int | 24 | 统计窗口(小时) |

### 通知配置

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `notification.enabled` | bool | false | 全局通知开关 |
| `notification.log_retention_days` | int | 30 | 日志保留天数 |
| `notification.aggregate_enabled` | bool | true | 同类消息合并 |
| `notification.aggregate_window_seconds` | int | 5 | 合并窗口(秒) |
| `notification.quiet_hours_enabled` | bool | false | 静音时段开关 |
| `notification.quiet_hours_start` | string | `"22:00"` | 静音开始 |
| `notification.quiet_hours_end` | string | `"07:00"` | 静音结束 |
| `notification.menus.{channel}` | object | `{}` | 渠道菜单配置；`channel` 取 `wechat`/`feishu`/`telegram`/`dingtalk`。字段与上限见下 |

### 通知渠道菜单配置（A-27）

- `items`：菜单项数组；每项 `id`/`label_key`/`type`（`view`/`click`/`command`/`group`）/`order`/`url`/`command`/`key`/`children`。
- 上限：企微、飞书 3 个一级 + 每级 5 个二级；Telegram 3 个命令；钉钉机器人不支持（`enabled` 保持 false）。
- 飞书额外需要 `notification.menus.feishu.chat_id`（群菜单挂在群上）。
- 配置写入：`PUT /api/notification/menu/config`（2026-11-21 新增，admin）；钉钉启用会被拒绝、飞书启用必须带 `chat_id`。
- 同步后写入 `last_synced` 快照用于幂等；管理入口 `POST /api/notification/menu/sync?channel=...`（admin）。
- 详细 API 字段/错误码：`docs/reference/notification-menu-apis.md`。

### 保留期配置（0.274.21，P2-25）

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `retention.quarantine_days` | int | 90 | `_quarantine` 内文件保留天数；到期审计先行移除 |
| `retention.query_metrics_days` | int | 90 | `query_metrics.recorded_at` 保留天数；删除前导出行到隔离 JSON |
| `retention.batch_state_days` | int | 180 | `batch_state.updated_at` 保留天数；仍被指标引用时跳过 |
| `retention.announcement_max_gb` | float | 5.0 | 公告附件总量阈值（GB）；超过即触发体积清理 |
| `retention.announcement_min_free_ratio` | float | 0.2 | 公告附件所在盘余量比例阈值；低于即触发体积清理 |

> 公告附件不设天数；只清无引用、无失败证据的附件，最旧优先，逐条审计先行后经
> `retire_path` 移入隔离区。`docker/scheduler.py::_cleanup_retention` 每 24 小时统一执行。

## 环境变量

| 变量名 | 作用 | 必填 | 默认值 | 覆盖优先级 |
|--------|------|------|--------|-----------|
| `DATA_DIR` | 数据目录 | 否 | `/app/data` | > config.json 路径前缀 |
| `ARCHIVE_COOLDOWN_DAYS` | 归档冷却期 | 否 | 28 | 直接使用，不经过 config.json |
| `PILOTSTD_OCR_BAIDU_API_KEY` 等 6 项 | OCR 云端密钥 | 否 | 空 | **> 加密 config.json > 旧明文** |
| `PILOTSTD_QUERY_ANNOUNCEMENT_API_KEY` | 对端公告缓存 API 密钥 | 否 | 空 | 同上 |
| `PILOTSTD_WECHAT_IP_ENCRYPT_SECRET` / `PILOTSTD_WECHAT_IP_COOKIECLOUD_KEY` / `PILOTSTD_WECHAT_IP_COOKIECLOUD_PASSWORD` | 可信 IP 相关密钥 | 否 | 空 | 同上 |
| `PILOTSTD_<CHANNEL>_<FIELD>` | 通知渠道凭据（如 `PILOTSTD_TELEGRAM_BOT_TOKEN`、`PILOTSTD_WECHAT_WEBHOOK_URL`） | 否 | 空 | 同上 |

> **Windows 便携版 `.env` 来源（2026-12-04，v0.264.0）**：桌面端启动时先解析便携目录
> （`exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd`），再从**解析出的 config 目录**加载
> `.env`（便携态即 `exe 同级/config/.env`，回退态即回退根目录 `.env`）。优先级
> **系统环境变量 > `.env`**（`load_dotenv(override=False)`）；文件不存在静默、读取失败
> WARNING 不阻断启动。onefile 的 `_MEIPASS`/exe 同级旧位置**不再读取**（旧实现
> `load_dotenv(os.path.dirname(__file__)/.env)` 在 onefile 下恒读 `_MEIPASS`，见
> `08-known-boundaries`）。开发环境保留仓库根 `.env` 回退。

> **密钥治理（2026-11-29）**：密钥类配置的**唯一优先级**是
> `环境变量 > config.json（Fernet 密文） > 旧明文 config.json（兼容读取）`。
> 单一数据源见 `pilotstd/core/config/secrets.py`（`ENV_NAMES` / `CHANNEL_ENV_FIELDS` /
> `is_secret_key` / `mask_secret`）。环境变量只作为**读取侧覆盖层**，不会被 `save()` 固化进
> `config.json`；`GET /api/settings` 与 `GET /api/notification/config` 只回 `***`（URL 类保留
> `scheme://host`），写接口对密钥字段采用「掩码/留空 = 不修改、`null` = 清除、明文 = 加密落盘」。
> 旧明文密钥在首启时自动迁移为密文并留 `config.json.pre-secrets.<ts>.bak` 备份
> （备份本身也加密）；详见 `docs/onboarding/08-known-boundaries.md` 的「密钥治理边界」。
> 历史环境变量名（`OCR_*`、`WECHAT_IP_ENCRYPT_SECRET`）仍被兼容，新部署建议用 `PILOTSTD_*`。

> **注意**：归档重试上限已改为模块常量 `MAX_RETRIES = 7`（[src: `pilotstd/services/favorite_chain_processor.py:28`]），**不支持环境变量**。旧变量 `ARCHIVE_MAX_RETRIES` 随死代码 `pilotstd/manager/archive_retry_service.py`（2026-09-13 删除）一并失效，设置后不生效。

> **注意**：适配器配额不支持环境变量覆盖。配额通过 Web API `PUT /api/settings/sites/{name}` [src: `docker/api/settings.py:188-234`] 热更新。

## 适配器配额配置

默认值定义在 [src: `pilotstd/query/site_config.py:8-87`]，每个站点三项可配参数：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `max_requests` | 200 | 每轮冷却前最大请求数 |
| `daily_limit` | 800 | 每日最大请求数（次日 00:00 重置） |
| `cooldown_seconds` | 600 | 冷却时长(秒) |

**调整方法**：
1. 通过 API：`PUT /api/settings/sites/{name}` JSON body: `{"daily_limit": 1000, "cooldown_seconds": 300}`
2. 编辑 `config.json`：`"query.sites.{name}.daily_limit"` 路径

**生效时机**：API 调用后立即热生效（`SiteRotator._sites` 内存更新 + 持久化）。无需重启。

**特殊站点配额**：

| 站点 | daily_limit | max_requests | cooldown | 备注 |
|------|-------------|-------------|----------|------|
| csres | 200 | 50 | 600s + 24h硬冷 | 最低日配额 |
| energy | 100 | 30 | 2s | 纯IP站点，配额最低 |
| cssn | 1000 | 100 | 1s | 日配额最高 |
| jjg | 1000 | 100 | 1s | 配额最高 |
