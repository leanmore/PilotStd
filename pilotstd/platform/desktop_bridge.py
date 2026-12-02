# 模块：项目/桌面平台/通知 Qt 桥
"""Qt 通知桥：把 QTimer 主线程调度从 Core 搬到 Desktop 宿主层（架构矩阵 §六 V1/V5）。

边界约定：

- **Core**（`core/notification_aggregator.py`）只保留聚合计数/暂停状态，暴露
  `set_post_to_main_thread(handler)` 注入点，自身**不 import PyQt6**；
- **Desktop**（本模块）实现 `handler(callback)`：有 QApplication 时用
  `QTimer.singleShot(0, callback)` 回到主线程（gRPC/Toast 不能在 Worker 线程直接操作
  GUI 对象），否则退化为同步调用（无事件循环的测试/无头场景可运行）；
- 托盘展示本身在 `platform/notify.py`，本模块只负责"定时/线程调度"这一小段桥。

入口接线：`pilotstd/ui/main_window/parts/_run_main.py` 在创建 QApplication 后调用
`install_desktop_bridge()`；未安装时 Core 走同步直调，功能不缺失（仅线程语义差异）。
"""

from __future__ import annotations

import logging
from collections.abc import Callable

logger = logging.getLogger(__name__)

# 调度回调签名：接收一个无参回调，负责在 GUI 主线程执行
PostToMainThread = Callable[[Callable[[], None]], None]


def qt_post_to_main_thread(callback: Callable[[], None]) -> None:
    """Qt 实现：有 QApplication 时排到主线程事件循环，否则同步执行。

    注意 `QCoreApplication.instance()` 而非 `QApplication`：服务端无 GUI 时可能只有
    QCoreApplication；两者都说明"有事件循环可用"，`QTimer.singleShot` 语义成立。
    """
    try:
        from PyQt6.QtCore import QCoreApplication, QTimer
    except ImportError as e:
        # 无 Qt 打包/后端环境：同步执行，不丢通知（架构要求 Core 无 Qt 也能运行）
        logger.info("PyQt6 unavailable, run notification callback synchronously: %s", e)  # i18n-allow: 内部诊断日志
        callback()
        return

    if QCoreApplication.instance() is None:
        # 事件循环尚未建立（如桥在 QApplication 之前被调用）：同步执行兜底
        callback()
        return
    QTimer.singleShot(0, callback)


def install_desktop_bridge(aggregator: object | None = None) -> bool:
    """把 Qt 调度器装到聚合器单例上；返回是否安装成功（无 Qt 时仍返回 True）。

    `aggregator` 参数仅供测试注入替身；默认取 `NotificationAggregator()` 单例。
    重复调用是幂等的（每次重设同一回调，无副作用）。
    """
    try:
        if aggregator is None:
            from pilotstd.core.notification_aggregator import NotificationAggregator

            aggregator = NotificationAggregator()
        setter = getattr(aggregator, "set_post_to_main_thread", None)
        if setter is None:
            logger.warning("aggregator has no set_post_to_main_thread hook, bridge skipped")
            return False
        setter(qt_post_to_main_thread)
        return True
    except Exception as e:
        # 桥接失败不应阻断启动：通知退化为同步直调（功能可用，线程语义弱化）
        logger.warning("desktop notification bridge install failed: %s", e)
        return False
