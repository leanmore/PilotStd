"""自动重试的可选生命周期回调包装；不改变重试策略、持久化与下载结果。"""

from __future__ import annotations

import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)
# 该模块只包生命周期观察回调；真正重试、持久化和统计仍由 DownloadEngine 原方法执行。


def retry_pending_with_lifecycle(
    engine: Any,
    limit: int,
    on_start: Callable[[int], None] | None,
    on_finish: Callable[[Any], None] | None,
) -> int:
    """恢复可重试任务并原样执行 download_batch；只在确有任务时回调开始/统计或失败 None。"""
    if engine._task_store is None:
        return 0
    recovered = engine._task_store.load_retryable(limit, engine._max_retries)
    # 空队列直接返回且不触发任何回调，避免状态栏短暂闪“下载中...”。
    if not recovered:
        return 0
    logger.info("检测到 %d 个未完成下载任务，开始自动重试", len(recovered))  # i18n-allow: 既有内部运维日志
    if on_start is not None:
        # 只有确有 recovered 任务才通知进行中；空队列不能闪“下载中...”。
        on_start(len(recovered))
    try:
        _completed, stats = engine.download_batch(recovered)
    except Exception:
        if on_finish is not None:
            on_finish(None)
        raise
    if on_finish is not None:
        on_finish(stats)
    return len(recovered)
