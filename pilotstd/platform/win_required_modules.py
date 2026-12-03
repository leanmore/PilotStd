# 模块：项目/平台//_Win 必需模块清单脚本
"""Win 打包发布物的「关键动态模块」显式清单（v0.260.0）。

## 为什么需要它

v0.259.0 CI exe job 未 `pip install -e .`，PyInstaller 的
`collect_submodules("pilotstd")` 在隔离子进程中 import 失败 → 静默返回 `[]`，
Release 产物 PYZ 缺 **45 个仅动态/字符串引用**的模块（14 个 `_builders_*`、设置页
`settings_manager`、任务历史/状态、数据巡检、渠道实现等）。启动即
`ModuleNotFoundError: pilotstd.core.notification._builders_monitor`。

## 契约（三处同源，不得只改一处）

1. `desktop/PilotStd.spec` 导入本清单并入 hiddenimports（清单为空/模块源码缺失 → 构建期失败）；
2. `scripts/verify_win_bundle.py` 断言本清单全部存在于**产物 PYZ**（onefile/onedir 均可）；
3. `main.py --selfcheck` 覆盖构建器解析与关键 import（`settings_manager`/`wintypes`）。

> 为什么是 Python 模块而不是 `desktop/*.txt`：repo-compliance 的 `FILENAME_BLACKLIST`
> 含 `*.txt` 且 `desktop/` 不在白名单前缀（PR #148 实测被拦）；`pilotstd/` 前缀受支持，
> 且清单可被 spec/校验脚本/测试直接 import（无解析歧义、无路径猜测）。

## 维护

新增构建器/动态导入模块时必须在此登记；`tests/test_desktop_packaging_contract.py`
锁定 14 构建器 + 关键模块名单，`tests/test_verify_win_bundle.py` 锁定 PYZ 断言工具。
"""

from __future__ import annotations

# 一行一个模块全名；`pilotstd/` 前缀受 repo-compliance 白名单支持。
REQUIRED_MODULES: tuple[str, ...] = (
    # ── 14 个通知构建器（event_spec_data.builder_ref 的字符串目标）──
    "pilotstd.core.notification._builders_announce",
    "pilotstd.core.notification._builders_archive",
    "pilotstd.core.notification._builders_auto_backup",
    "pilotstd.core.notification._builders_backup_drill",
    "pilotstd.core.notification._builders_batch",
    "pilotstd.core.notification._builders_batch_download",
    "pilotstd.core.notification._builders_common",
    "pilotstd.core.notification._builders_defense",
    "pilotstd.core.notification._builders_monitor",
    "pilotstd.core.notification._builders_system",
    "pilotstd.core.notification._builders_system_health",
    "pilotstd.core.notification._builders_system_security",
    "pilotstd.core.notification._builders_task_results",
    "pilotstd.core.notification._builders_validity",
    # ── 通知渠道实现（channel_spec_data 运行期 importlib 加载）──
    "pilotstd.core.notification.channels.base",
    "pilotstd.core.notification.channels.dingtalk",
    "pilotstd.core.notification.channels.feishu",
    "pilotstd.core.notification.channels.telegram",
    "pilotstd.core.notification.channels.wechat",
    # ── 设置页 / 管理器（用户反馈「设置页打不开」的同类裸奔模块）──
    "pilotstd.manager.settings_manager",
    # ── 任务历史/状态/原因（UI 任务中心与 task_status 链）──
    "pilotstd.core.task_history",
    "pilotstd.core.task_reason",
    "pilotstd.core.task_status",
    # ── 安全与有效性回填 ──
    "pilotstd.core.security",
    "pilotstd.core.validity_name_backfill",
    # ── 数据巡检（monitor）：通知 data_reconcile_alert 触发链 ──
    "pilotstd.monitor.data_reconcile",
    "pilotstd.monitor.data_repair",
    "pilotstd.monitor.data_repair_match",
    # ── 公告监控/对账（UI 公告流程）──
    "pilotstd.announcement.monitor",
    "pilotstd.announcement.reconcile",
    # ── 通知旁路模块 ──
    "pilotstd.core.notification.security_notifier",
    "pilotstd.core.notification.progress_reporter",
    "pilotstd.core.notification.user_moments",
)
