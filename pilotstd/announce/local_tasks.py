"""Win 公告附件解析/重解析后台任务体（WG-02）；由UI worker调用，不在UI线程同步跑。"""

from __future__ import annotations

from typing import Any

from pilotstd.announce.local_management import AnnouncementNotFoundError, get_local_announcement


def _require_target(mgr: Any, announce_no: str, source_site: str) -> dict[str, Any]:
    """解析动作必须带确定来源的本地公告头；找不到/多来源时报错，让UI刷新选择。"""
    detail = get_local_announcement(mgr.db, announce_no, source_site)
    if detail is None:
        raise AnnouncementNotFoundError(announce_no)
    return detail


def run_local_attachment_parse(mgr: Any, announce_no: str, source_site: str) -> dict[str, Any]:
    """Win 附件解析：共享内核写记录/状态/失败原因码；已有明细按 Web 口径已解析不重跑。"""
    from pilotstd.announce.attachment_parse import parse_attachment_bg

    detail = _require_target(mgr, announce_no, source_site)
    if int(detail["record_count"]) > 0:
        return {"status": "already_parsed", "record_count": detail["record_count"]}
    attachment_url = str(detail.get("attachment_url") or "")
    # 没有附件地址无法解析附件，明确失败而不是启动空任务。
    if not attachment_url:
        raise ValueError("announcement has no attachment")
    parse_attachment_bg(
        mgr,
        int(detail["id"]),
        str(detail["announce_no"]),
        attachment_url,
        str(detail.get("source_site") or ""),
        str(detail.get("pid") or ""),
        str(detail.get("title") or ""),
        str(detail.get("publish_date") or ""),
        str(detail.get("source_url") or ""),
    )
    after = get_local_announcement(mgr.db, announce_no, source_site) or {}
    return {
        "status": "parsed" if after.get("effective_status") == "completed" else "failed",
        "parse_status": after.get("effective_status", ""),
        "record_count": after.get("record_count", 0),
    }


def run_local_reparse(mgr: Any, announce_no: str, source_site: str) -> dict[str, Any]:
    """Win 来源重解析：复用已有导出+审计+保留引用行内核；同步网络段只允许在后台worker。"""
    _require_target(mgr, announce_no, source_site)
    result = mgr._announce_svc.crawler.reparse_from_source(announce_no, source_site)
    if isinstance(result, dict) and result.get("error"):
        return {"status": "failed", "error": str(result.get("error") or "")}
    return dict(result) if isinstance(result, dict) else {"status": "failed", "error": "invalid reparse result"}
