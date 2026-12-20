"""Docker 公告附件后台解析兼容包装；共享内核在 pilotstd.announce.attachment_parse（Win 共用）。"""

import logging

from pilotstd.announce.attachment_parse import (
    REASON_DOWNLOAD_FAILED,
    REASON_EXPORT_FAILED,
    REASON_PARSE_EMPTY,
    REASON_PARSE_FAILED,
    TASK_TYPE_ATTACHMENT_PARSE,
    _export_before_replace,
    _mark_parse_completed,
    _mark_parse_failed,
    _now_iso,
    _record_parse_failure,
    _write_parsed_records,
    parse_attachment_bg,
    resolve_parse_status,
)

from ..manager import get_manager as _get_mgr

logger = logging.getLogger(__name__)

# 兼容旧调用方按模块导入这些名称；实际实现全部在共享内核，避免容器与桌面两份逻辑漂移。
__all__ = [
    "REASON_DOWNLOAD_FAILED",
    "REASON_EXPORT_FAILED",
    "REASON_PARSE_EMPTY",
    "REASON_PARSE_FAILED",
    "TASK_TYPE_ATTACHMENT_PARSE",
    "_export_before_replace",
    "_mark_parse_completed",
    "_mark_parse_failed",
    "_now_iso",
    "_record_parse_failure",
    "_write_parsed_records",
    "parse_attachment_bg",
    "resolve_parse_status",
    "_parse_attachment_bg",
]


def _parse_attachment_bg(
    announcement_id: int,
    announce_no: str,
    attachment_url: str,
    source_site: str = "",
    pid: str = "",
    ann_title: str = "",
    publish_date: str = "",
    source_url: str = "",
):
    """Docker BackgroundTasks 入口：保持旧签名/日志名/导出回调注入；行为全走共享内核。"""
    # 只在此处解析容器管理器与当前日志对象；保留旧测试对模块属性猴补丁的作用域。
    return parse_attachment_bg(
        _get_mgr(),
        announcement_id,
        announce_no,
        attachment_url,
        source_site,
        pid,
        ann_title,
        publish_date,
        source_url,
        export_before_replace=_export_before_replace,
        log=logger,
    )
