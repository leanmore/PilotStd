"""Win 公告重解析后台任务体（WG-02）；由界面后台线程调用，不在界面线程同步跑。"""

from __future__ import annotations

from typing import Any

from pilotstd.announce.local_management import AnnouncementNotFoundError, get_local_announcement


def _require_target(mgr: Any, announce_no: str, source_site: str) -> dict[str, Any]:
    """重解析必须带确定来源的本地公告头；找不到/多来源时报错，让界面刷新选择。"""
    detail = get_local_announcement(mgr.db, announce_no, source_site)
    if detail is None:
        raise AnnouncementNotFoundError(announce_no)
    return detail


def run_local_reparse(mgr: Any, announce_no: str, source_site: str) -> dict[str, Any]:
    """Win 来源重解析：复用已有导出+审计+保留引用行内核；同步网络段只允许在后台线程。"""
    _require_target(mgr, announce_no, source_site)
    result = mgr._announce_svc.crawler.reparse_from_source(announce_no, source_site)
    if isinstance(result, dict) and result.get("error"):
        return {"status": "failed", "error": str(result.get("error") or "")}
    return dict(result) if isinstance(result, dict) else {"status": "failed", "error": "invalid reparse result"}
