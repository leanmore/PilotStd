# 模块：项目/核心/配置/脚本
# 出厂默认值常量—从配置脚本拆分

import copy
import os

from pilotstd.core.notification.event_spec import EVENT_SPECS

# A-27 第一期：企微默认菜单模板（3 个一级 + 5 个二级；子项全部是站内路由 `view`）。
# 默认**关闭**（见下面的 `enabled=False`）；启用后同步前必须配好 `notification.web_base_url`，
# 否则相对路由无法拼成企微要求的绝对地址，同步会**显式失败**而不是下发坏菜单。
WECHAT_MENU_ITEMS = [
    {
        "id": "work",
        "label_key": "notification.menu.group_work",
        "type": "group",
        "order": 1,
        "children": [
            {
                "id": "pending",
                "label_key": "notification.menu.pending",
                "type": "view",
                "order": 1,
                "url": "/pending",
            },
            {
                "id": "favorites",
                "label_key": "notification.menu.favorites",
                "type": "view",
                "order": 2,
                "url": "/favorites",
            },
            {
                "id": "organize",
                "label_key": "notification.menu.organize",
                "type": "view",
                "order": 3,
                "url": "/organize",
            },
        ],
    },
    {
        "id": "info",
        "label_key": "notification.menu.group_info",
        "type": "group",
        "order": 2,
        "children": [
            {
                "id": "standards_status",
                "label_key": "notification.menu.standards_status",
                "type": "view",
                "order": 1,
                "url": "/standards-status",
            },
            {
                "id": "notification_logs",
                "label_key": "notification.menu.notification_logs",
                "type": "view",
                "order": 2,
                "url": "/notification-logs",
            },
        ],
    },
    {"id": "settings", "label_key": "notification.menu.settings", "type": "view", "order": 3, "url": "/settings"},
]

# A-27 第一期：Telegram 命令列表（`setMyCommands`）；`command` → `url` 是“命令 → 站内路由”映射，
# 与企微菜单共用同一份 `notification.menus.*` 配置源（不另写一套导航表）。
TELEGRAM_MENU_ITEMS = [
    {
        "id": "pending",
        "label_key": "notification.menu.cmd_pending",
        "type": "command",
        "order": 1,
        "command": "/pending",
        "url": "/pending",
    },
    {
        "id": "logs",
        "label_key": "notification.menu.cmd_logs",
        "type": "command",
        "order": 2,
        "command": "/logs",
        "url": "/notification-logs",
    },
    {
        "id": "settings",
        "label_key": "notification.menu.cmd_settings",
        "type": "command",
        "order": 3,
        "command": "/settings",
        "url": "/settings",
    },
]

FACTORY_DEFAULTS = {
    "appearance.theme": "经典白",
    "appearance.language": "zh_CN",
    "appearance.column_visibility": [True] * 9,
    "appearance.icon_theme": "default",
    "appearance.skip_welcome": False,
    "appearance.hyphen_style": True,
    "storage.root_dir": os.path.expanduser("~/标准"),
    "storage.expire_folder": "过期作废",
    "storage.downloads_dir": None,
    "storage.inbox_dir": "/inbox",
    "storage.mirror_skipped_dirs": True,
    "storage.mirror_fallback": True,
    # 归档管道 v2：重复内容隔离区根（空=默认 <data_dir>/_quarantine/<日期>）
    "storage.quarantine_dir": "",
    # Win 归档守卫超时（分钟）：超过后 UI 报超时并停止等待（不杀后台线程）
    "archive.timeout_minutes": 120,
    # ── 归档 PDF B 通道（只读文本索引）：配置显式进入快照，缺省值仅为出厂默认，不含路径 ──
    # 与 `pilotstd/archive_pdf/b_settings.py::CONFIG_DEFAULTS` 保持单源；阈值 v2/A_POC 口径。
    "archive_pdf.b.effective_chars_min": 50,
    "archive_pdf.b.coverage_min": 0.01,
    "archive_pdf.b.header_band_ratio": 0.05,
    "archive_pdf.b.footer_band_ratio": 0.05,
    "archive_pdf.b.repeated_line_min_pages": 3,
    "archive_pdf.b.repeated_line_page_ratio": 0.5,
    "archive_pdf.b.repeated_line_max_chars": 120,
    "archive_pdf.b.blank_render_dpi": 72,
    "archive_pdf.b.blank_nonwhite_max": 0.001,
    "archive_pdf.b.blank_pixel_threshold": 245,
    "archive_pdf.b.ocr_dpi": 200,
    "archive_pdf.b.ocr_max_pages": 200,
    "archive_pdf.b.ocr_max_side": 2400,
    "archive_pdf.b.min_ocr_score": 0.5,
    # 归档完成后入队 + 后台 worker；Web/Win 启动时拉起 worker，CLI 只入队待下次启动消费。
    "archive_pdf.queue.enabled": True,
    "archive_pdf.queue.worker_enabled": True,
    "archive_pdf.queue.poll_interval_seconds": 5.0,
    "archive_pdf.queue.batch_size": 10,
    # 本地正文命中（聚合搜索入口）；历史文件未索引提示由 UI 负责。
    "archive_pdf.search.enabled": True,
    "archive_pdf.search.limit": 20,
    "archive_pdf.search.snippet_chars": 120,
    "organize.auto_clean_source": False,
    "network.proxy": "",
    "network.ua_rotation": True,
    "network.timeout": 30,
    # ── 网络探测参数（Win 便携 B 战役收口，2026-12-04，v0.264.0）──
    # 便携版无 Web 后端，网络三态靠 TCP 探测默认外网目标；企业网封闭这些端口时会误判离线，
    # 用户可改成内网可达目标（"host:port" 字符串或 {"host","port"} 对象）。
    # 解析/非法回退统一在 `pilotstd/platform/network_probe_config.py`（非法/空 → 默认 + WARNING）。
    "network.probe_targets": ["223.5.5.5:443", "1.1.1.1:443"],
    "network.probe_timeout_seconds": 1.5,
    "network.probe_interval_seconds": 5.0,
    "query.site_order": [],
    "query.use_cache": True,
    "query.use_announcement_match": False,
    "query.announcement_url": "http://localhost:9028",
    "query.announcement_api_key": "",
    # 全局聚合搜索（P0）：默认开启（2026-11-29 投产；显式 false 才关闭，关闭时 409 + 零网络请求）
    "query.aggregate.enabled": True,
    "query.aggregate.max_concurrency": 4,
    "query.aggregate.per_site_timeout": 8.0,
    "query.aggregate.max_sites": 6,
    "query.aggregate.per_site_min_interval": 0.5,
    "query.aggregate.total_budget": 12.0,
    "query.aggregate.local_timeout": 2.0,
    "query.aggregate.per_site_limit": 10,
    "query.aggregate.keyword_sites": ["std_gov", "csres", "cssn", "dbba", "gongbiaoku", "ahbz"],
    # 站点权重（R7 排序模型）：gov/官方权威源高于 1.0、样例/商业聚合源低于 1.0；未登记站点 1.0。
    # 与 `pilotstd/query/aggregation_ranking.DEFAULT_SITE_WEIGHTS` 保持一致（测试锁定两者相等）。
    "query.aggregate.site_weights": {
        "std_gov": 1.3,
        "dbba": 1.2,
        "hbba": 1.2,
        "ahbz": 1.2,
        "cqis": 1.2,
        "mee": 1.2,
        "miit": 1.2,
        "ncha": 1.2,
        "nrsis": 1.2,
        "jtst": 1.2,
        "jjg": 1.2,
        "energy": 1.1,
        "sppt": 1.1,
        "sppt_local": 1.1,
        "ttbz": 1.1,
        "cssn": 1.1,
        "iso_gov": 1.1,
        "asme": 1.1,
        "api_webstore": 1.1,
        "gongbiaoku": 0.8,
        "njbz365": 0.7,
        "csres": 0.9,
        "tdpress": 0.9,
    },
    "scan.skip_folders": [
        "过期作废",
        "征求意见稿",
        "培训课件",
        "建设项目过程资料及交工资料标准",
        "吊车性能",
        "标准图集",
    ],
    "scan.exclude_patterns": [
        "征求意见稿",
        "培训课件",
        "建设项目过程资料及交工资料标准",
        "吊车性能",
        "标准图集",
    ],
    "scan.extensions": [".pdf", ".doc", ".docx", ".txt"],
    "announcement.enabled": False,
    # Win 公告起始日期（含当日）；空=不限/从头，不自动写用户设置。
    "announcement.since_date": "",
    # 定时抓取回看天数：覆盖晚发布/停机期间漏掉的公告。
    "announcement.lookback_days": 7,
    # 超过该小时数未成功抓取 → 判定为漏跑并在完成通知中告警。
    "announcement.missed_after_hours": 36,
    # 抓取任务读侧超时（分钟）：运行中超过该时长无更新 → failed + reason_code=timeout。
    "announcement.fetch_timeout_minutes": 60,
    # 公告原文与附件落盘（2026-11-20 补）：默认开启，存到数据目录下的公告子目录（按标准类型分）
    # 目录可用 announcement.raw_dir 覆盖（空 = 默认路径）；关闭后只保留 DB 里的正文。
    "announcement.save_raw_files": True,
    "announcement.raw_dir": "",
    "ocr.provider": "",
    "ocr.baidu_api_key": "",
    "ocr.baidu_secret_key": "",
    "ocr.tencent_secret_id": "",
    "ocr.tencent_secret_key": "",
    "ocr.aliyun_access_key_id": "",
    "ocr.aliyun_access_key_secret": "",
    "file.clear_readonly": True,
    "watchdog.enabled": False,
    # #9（2026-12-07）：Win 文件监听发现新文件后是否自动归档（走既有 archive_standards）。
    # false = 保留旧行为「只更新 file_index」，便于排障/只想索引的场景。
    "watchdog.auto_archive": True,
    "notification.enabled": False,
    # 站内页面**对外基址**（公网域名或内网可达域名），供通知里的"查看详情/打开日志"入口使用。
    # 留空 ⇒ 通知里**不生成任何链接**，改为纯文本提示（"请前往 Web 端查看"）；
    # 回环地址（localhost/127.x/0.0.0.0/::1）会被**主动拒绝**——聊天接收方在别的机器上，点不开。
    "notification.web_base_url": "",
    # W2 分流开关：桌面端是否把业务事件弹成托盘气泡（关闭即回退到"本端无可见信号"）
    "notification.windows_tray_events": True,
    # W3 分档节流开关：托盘事件是否遵守"长阶段 60 秒/主题"（关闭即回退为不节流）
    "notification.windows_tray_throttle": True,
    "notification.channels.wechat.enabled": True,
    "notification.channels.wechat.webhook_url": "",
    # 阶段 S：钉钉企业级形态（方案 A1/A2——新增而非替换，旧 webhook_url/secret 保留）
    "notification.channels.dingtalk.app_key": "",
    "notification.channels.dingtalk.app_secret": "",
    "notification.channels.dingtalk.robot_code": "",
    "notification.channels.dingtalk.card_template_id": "",
    "notification.channels.dingtalk.open_conversation_id": "",
    "notification.channels.telegram.enabled": False,
    # B2b-3：TG 接收模式（long_poll=应用主动拉取，默认；`webhook`=走回调端点）
    "notification.channels.telegram.receive_mode": "long_poll",
    "notification.channels.telegram.bot_token": "",
    "notification.channels.telegram.chat_id": "",
    # A-27 第一期渠道菜单：企微（3 一级 + 5 二级）与 Telegram 命令列表带默认模板，但**默认关闭**；
    # 飞书/钉钉/Windows 托盘按用户裁定**冻结**（不验收；代码保留、默认关闭、不扩展）。
    "notification.menus.wechat.enabled": False,
    "notification.menus.wechat.items": copy.deepcopy(WECHAT_MENU_ITEMS),
    "notification.menus.feishu.enabled": False,
    "notification.menus.feishu.chat_id": "",
    "notification.menus.feishu.items": [],
    "notification.menus.telegram.enabled": False,
    "notification.menus.telegram.items": copy.deepcopy(TELEGRAM_MENU_ITEMS),
    "notification.menus.dingtalk.enabled": False,
    "notification.menus.dingtalk.items": [],
    "notification.channels.feishu.enabled": False,
    "notification.channels.feishu.webhook_url": "",
    # 通知订阅规则由**事件规格派生**（2026-10-03 步 B 第三步）：键集等于带默认渠道的事件；
    # 其中「收藏告终汇总」与「通知投递失败告警」两项为最高优先级
    # （终态告终提示 / 通知系统自身故障的唯一出口）。
    **{f"notification.rules.{s.key}": list(s.default_channels) for s in EVENT_SPECS if s.default_channels},
    # 通知日志清理
    "notification.log_retention_days": 30,
    "notification.log_cleanup_interval_hours": 24,
    # 服务端聚合（同类消息合并，防通知刷屏）
    # B3：Docker 侧分档节流（长阶段同主题 60 秒一条；关闭即回退为不节流）
    "notification.tiered_throttle": True,
    # 零渠道用户的事件写一行“未配置渠道”的跳过记录（站内可见），见 27 #105；关闭后恢复“只打日志”的旧行为
    # A-46：待确认行缺失标记（带挂载保护）——默认每天凌晨三点半跑一次；可用开关整体关闭
    "pending.mark_missing_enabled": True,
    "pending.mark_missing_cron": "30 3 * * *",
    "notification.record_unconfigured_events": True,
    "notification.aggregate_enabled": True,
    # 无变化任务（`scan_empty` / 0 新增公告的检查）默认**抑制**——每日空扫描是纯噪声
    # （2026-11-29 通知颗粒度 P1，用户裁定；覆盖 D-38 早期"默认仍通知"口径）。
    # "任务真的跑了"仍有留痕：抑制时写 info 日志（`_dispatcher._suppress_nochange`），
    # 有结果时的完成通知不受影响。关闭本开关即恢复"跑完没变化也通知"。
    "notification.suppress_nochange": True,
    # 注：窗口按"交互型通知要快"取小值；批量链路（收藏下载链）的刷屏改在源头
    # 解决——链路按批汇总为 1 条，不再逐条发"开始/失败/完成"通知
    # （2026-09-21 实测：逐条发导致 1119 条通知中 622 条被电报接口以 429 拒绝）
    "notification.aggregate_window_seconds": 5,
    "notification.aggregate_max_events": 50,
    # 投递健康度告警（P0）：通知系统自己坏掉时，必须有人被告知。
    # 生产实测：32 天内 629 条发送失败（54.8%），其中连续 7 天每天失败 25~151 条，
    # 全程无人知晓——而这正是"收藏集中失败"的窗口。
    "notification.delivery_health_enabled": True,
    # 连败阈值：渠道彻底不通（如 `token` 失效、网络断）时最先触发
    "notification.delivery_health_consecutive_threshold": 5,
    # 失败率阈值：渠道"在丢消息"（如限流）时触发；须先攒够样本数以免冷启动误报
    "notification.delivery_health_rate_threshold": 0.5,
    "notification.delivery_health_min_samples": 10,
    "notification.delivery_health_window_seconds": 3600,
    # 同一渠道同原因的告警最小间隔，避免风暴
    "notification.delivery_health_alert_cooldown_seconds": 3600,
    # __默认值由.通过_类型脚本派生，
    # 此处留空由管理器层在读取时做回退，用户可通过配置脚本覆盖
    # 静音时段
    "notification.quiet_hours_enabled": False,
    # 日志列表只暴露这些 task_context 键（A-30；新增键只改配置不改代码）
    "notification.logs.task_context_whitelist": ["duration_seconds", "stage_tier"],
    "notification.quiet_hours_start": "22:00",
    "notification.quiet_hours_end": "07:00",
    "adapter.circuit_breaker.failure_threshold": 3,
    "adapter.circuit_breaker.freeze_durations": [30, 120, 360, 720],
    "adapter.circuit_breaker.reset_window_hours": 24,
    "validity.first_execution": None,
    "validity.total_weeks": 4,
    "validity.frequency_weeks": 1,  # ✅ #43: 执行频率（周），≥1
    "validity.first_weekday": 1,  # ✅ #43: 首次执行周几（1=周一, 7=周日）
    "validity.execute_time": "03:00",  # ✅ #43: 首次执行时间（HH:MM），调度器使用
    "validity.next_run": None,
    "validity.checked_count": 0,
    "validity.round_completed": False,
    "validity.batch_size": 50,
    "validity.batch_interval": 5,
    "validity.check_ratio": 25,
    # L2 实时查询的受控并发（仅并发网络查询，DB 写入串行）
    "validity.l2_concurrency": 3,
    # ── 有效性名称静默回填（2026-12-03，v0.257.0，用户已批准自动 L2 轮询）──
    # 只补 `standard_validity.std_name`：不改状态、不发通知；抓不到保留「（名称未获取）」。
    "validity.name_backfill_enabled": True,
    # 每轮最多处理的空名行数（写成功即非空出队，下一轮继续）。
    "validity.name_backfill_limit": 50,
    # 调度间隔（小时）；Docker 调度器启动后错峰 5 分钟再排首轮。
    "validity.name_backfill_interval_hours": 6,
    # 审计日志 / 管道运行记录保留天数（定时任务 retention_cleanup 使用）
    "audit.retention_days": 180,
    "pipeline.retention_days": 90,
    # 0.274.21 P2-25：隔离区/指标/批次保留天数；公告附件不设天数，按体积阈值
    "retention.quarantine_days": 90,
    "retention.query_metrics_days": 90,
    "retention.batch_state_days": 180,
    "retention.announcement_max_gb": 5.0,
    "retention.announcement_min_free_ratio": 0.2,
    # 数据完整性周巡检的 `monitor.data_reconcile.*` 与库体积阈值 `monitor.db_size.*`
    # 由 `ConfigManager` 点分键读取，故与 `monitor.defense_probe.*` / `monitor.backup_drill.*`
    # 同口径在此登记为 JSON 配置默认值（否则 G-052 文档漂移门禁无法识别这批键，文档写出来即被判"配置键不存在"）。
    # 调用点仍以模块内 `CONFIG_DEFAULTS`（`pilotstd/monitor/data_reconcile.py` / `db_health.py`）兜底，
    # 两处默认值必须一致。
    "monitor.data_reconcile.enabled": True,
    "monitor.data_reconcile.cron": "0 3 * * 0",
    # 归档管道 v2：每日五数报告（独立于周巡检；默认开，04:30 错峰）
    "monitor.data_reconcile.daily_enabled": True,
    "monitor.data_reconcile.daily_cron": "30 4 * * *",
    "monitor.data_reconcile.fix_safe": False,
    "monitor.data_reconcile.lookback_days": 30,
    "monitor.data_reconcile.stale_days": 30,
    "monitor.data_reconcile.sample_limit": 10,
    "monitor.data_reconcile.announce_scan_limit": 5000,
    "monitor.db_size.warn_mb": 500,
    "monitor.db_size.critical_mb": 1024,
    "monitor.db_size.top_n": 10,
    # 有副作用的动作（搬「过期作废」/替代标准入下载队列）默认开启：
    # 只有 L2（适配器实时查询）结论 + 本开关为真才执行，L1/L3 一律只记录；
    # 被代替标准在新标准实施日前处于并行期，先标记/通知，不搬文件。
    "validity.auto_move_expired": True,
    # ── 已废弃字段（兼容旧前端）──
    "validity.frequency": "weekly",  # @deprecated 已废弃，用 frequency_weeks 替代
    # validity.update_interval 已删除（P2-02，2026-11-11）：先读 total_weeks；
    # 旧配置键即使残留在 config.json 也不会被读取。
    # ── 抗造防线（2026-11-29）：查询站点反爬 / 接口结构变化每日巡检 ──
    # 默认开启、每天 08:00 一次；关闭后不注册调度任务（改 cron 需重启调度器生效）。
    "monitor.defense_probe.enabled": True,
    "monitor.defense_probe.cron": "0 8 * * *",
    # 单站探测超时（秒）：实测 std_gov 超长关键词曾 21s 无响应，超时即判 timeout 告警。
    "monitor.defense_probe.timeout_seconds": 15,
    # 抽样深度探测站点（3~6 个代表站；cssn 为 2026-11-29 实测连续检索返回 403 的站点）。
    "monitor.defense_probe.sample_sites": ["std_gov", "cssn", "csres", "hbba", "jjg", "ttbz"],
    # 解析条数骤降阈值：本次条数 < 上次基线 × 该比例即判 count_drop（schema 变化信号）。
    "monitor.defense_probe.count_drop_ratio": 0.5,
    # 深度探测用的标准号（取各站真实收录过的号，作为"理论上应能查到"的探针）。
    "monitor.defense_probe.query": "GB/T 1.1-2020",
    # 正常时是否也发 1 条汇总（默认静默，只在异常时告警）。
    "monitor.defense_probe.notify_on_ok": False,
    # ──阶段4:日期提醒──
    "tasks.date_reminder_enabled": False,
    "tasks.date_reminder_cron": "0 2 * * *",
    "tasks.auto_archive_retry_enabled": True,
    "tasks.auto_archive_retry_cron": "0 4 * * *",
    # ── 下载节奏（手动批量下载与收藏下载链共用；暂不暴露到网页/桌面界面）──
    "download.batch_size": 10,  # 每批条数，批间长休息
    "download.long_rest": 15.0,  # 批间冷却秒数
    "download.max_workers": 2,  # 批内并发上限
    "download.max_retries": 2,  # 网络失败重试轮数（引擎层）
    "download.min_delay": 1.0,  # 请求间随机延迟下限（秒）
    "download.max_delay": 3.0,  # 请求间随机延迟上限（秒）
    # ── 备份可恢复性演练（默认每月 1 日 05:00 执行；默认开启、可关）──
    # 演练只读备份文件并在临时目录恢复校验，不打开生产库、不改生产库
    "monitor.backup_drill.enabled": True,
    "monitor.backup_drill.cron": "0 5 1 * *",
    # ── 法规合规扩展（P1-B；不设置 full_sync_on_init，全量只能显式 CLI 触发）──
    "legal.collector.enabled": True,
    "legal.flk.qps": 1,
    "legal.flk.daily_cap": 5000,
    "legal.flk.page_size": 50,
    "legal.flk.circuit_break_threshold": 5,
    "legal.incremental.enabled": False,
    "legal.incremental.cron": "0 2 * * *",
    "legal.incremental.lookback_days": 30,
    "legal.incremental.overlap_days": 30,
    "legal.reconcile.enabled": False,
    "legal.reconcile.cron": "0 3 * * 0",
    "legal.reconcile_period_days": 7,
    "legal.detail_rotation_days": 30,
    "legal.reconcile.detail_confirm_ratio": 0.1,
    # ── 法规合规 P2 部委来源（默认关闭，不自动开启；首期 SAMR 四个官方栏目）──
    "legal.ministry.enabled": False,
    "legal.ministry.incremental.enabled": False,
    "legal.ministry.incremental.cron": "0 3 * * *",
    "legal.ministry.reconcile.enabled": False,
    "legal.ministry.reconcile.cron": "0 4 * * 0",
    "legal.ministry.validity_refresh.enabled": False,
    "legal.ministry.validity_refresh.cron": "0 5 * * 1",
    "legal.ministry.qps": 1,
    "legal.ministry.daily_cap": 5000,
    "legal.ministry.page_size": 50,
    "legal.ministry.max_retries": 3,
    "legal.ministry.enabled_sources": [
        "samr_gz_zjh",
        "samr_gz_zjq",
        "samr_gz_lhzd",
        "samr_normative",
    ],
    # ── 法规 P3 LLM 接口层（默认关闭：任何路径不出站；显式 enabled=true 才可用）──
    "llm.enabled": False,
    "llm.provider": "mock",
    "llm.base_url": "",
    "llm.model": "",
    "llm.api_key": "",
    "llm.temperature": 0,
    "llm.max_tokens": 4096,
    "llm.max_calls_per_day": 200,
    "llm.max_tokens_per_day": 2000000,
}
