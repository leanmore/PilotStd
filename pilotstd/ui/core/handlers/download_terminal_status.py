"""下载/重试终态状态栏选择（OBS-02）：纯逻辑，不改下载结果与计数。"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)
# 分类结果是纯数据 key/params，具体翻译与状态栏回调由界面注入，方便三语/单测。


def download_terminal_status(
    *,
    success: int,
    failed: int,
    skipped: int,
    total: int,
    error: str | None = None,
    cancelled: bool = False,
) -> tuple[str, dict[str, Any]]:
    """返回终态 i18n key 与格式化参数；任一结束分支都不得再留下载中。"""
    if cancelled:
        return "status_action_cancelled", {}
    if error:
        return "status.download_failed", {"error": error}
    if failed > 0 and success > 0:
        return "status.download_partial_failed", {"success": success, "failed": failed, "skipped": skipped}
    if failed > 0:
        return "status.download_all_failed", {"failed": failed, "total": total}
    if success > 0:
        return "status.download_complete", {"success": success, "total": total}
    if skipped > 0:
        return "status.download_all_skipped", {"skipped": skipped, "total": total}
    return "status.download_complete", {"success": 0, "total": total}


def emit_terminal_status(
    status_cb: Any,
    *,
    success: int,
    failed: int,
    skipped: int,
    total: int,
    error: str | None = None,
    cancelled: bool = False,
) -> None:
    """统一把终态 key 翻译后交给注入的 status_callback，避免每个结束分支各写一遍。"""
    from ....i18n import _

    key, params = download_terminal_status(
        success=success, failed=failed, skipped=skipped, total=total, error=error, cancelled=cancelled
    )
    text = _(key)
    status_cb(text.format(**params) if params else text)


def emit_download_stats(status_cb: Any, stats: Any) -> None:
    """导入下载 stats 转终态；failed 合并 errors，两种 skipped 合并，不改 stats。"""
    # stats.errors 与 failed 都是失败；跳过分别来自已存在/采标，不改原统计字段。
    emit_terminal_status(
        status_cb,
        success=getattr(stats, "success", 0),
        failed=getattr(stats, "failed", 0) + getattr(stats, "errors", 0),
        skipped=getattr(stats, "skipped_adopted", 0) + getattr(stats, "skipped_exists", 0),
        total=getattr(stats, "total", 0),
    )


def finish_worker_status(handler: Any, success_count: int, failed_count: int, total: int) -> None:
    """worker finished 收口：先接住 error 标记防覆盖，再按三类计数写真实终态。"""
    if getattr(handler, "_download_worker_failed", False):
        # worker error 后 finally 仍发 finished；这里只消费标记不写完成文案。
        handler._download_worker_failed = False
        return
    emit_terminal_status(
        handler._status_cb,
        success=success_count,
        failed=failed_count,
        skipped=max(0, total - success_count - failed_count),
        total=total,
    )


def handle_download_worker_error(handler: Any, msg: str) -> None:
    """错误回调：标失败防 finished 覆盖、写失败状态、留日志并通知；不改变 worker 流程。"""
    from ....i18n import _
    from ....platform.notify import NotifyService

    handler._download_worker_failed = True
    # 错误终态与普通统计终态共用格式；finished 随后到达也会被标记挡住。
    emit_terminal_status(handler._status_cb, success=0, failed=1, skipped=0, total=1, error=msg)
    logger.error(msg)
    NotifyService.get().show(_("notify.download_error"), f"download: {msg}", duration=5000)
