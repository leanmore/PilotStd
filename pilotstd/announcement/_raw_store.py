# 模块：项目//__脚本
# 公告正文存储—从脚本拆分

import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


def _store_raw_content(
    announce_no: str,
    pid: str,
    title: str,
    notice_date: str,
    source_site: str,
    raw_html: str,
    attachment_url: str = "",
) -> None:
    """提取公告正文并写入 announcements 表（线程安全，失败静默）。"""
    from .matcher import clean_announcement_content
    from .parser import extract_content

    content = extract_content(raw_html)
    content = clean_announcement_content(content)
    if not announce_no:
        return
    try:
        from pilotstd.core.config import get_db_path
        from pilotstd.core.db import Database

        now = datetime.now(timezone.utc).isoformat()
        db = Database(get_db_path())
        db.execute(
            "INSERT OR REPLACE INTO announcements"
            " (source_site, pid, announce_no, title, publish_date,"
            "  source_url, attachment_url, raw_data, updated_at)"
            " VALUES (?, ?, ?, ?, ?, '', ?, ?, ?)",
            (source_site, pid, announce_no, title, notice_date, attachment_url, content, now),
        )
        db.close()
    except Exception:
        # 正文没落盘 ⇒ 事后无法复核原文，排障证据链断裂（U-3/U-4 批 `2b` 升为警告级）
        logger.warning("公告正文落盘失败: announce_no=%s", announce_no, exc_info=True)


def set_attachment_url(
    announce_no: str, source_site: str, attachment_url: str, db: Any = None
) -> None:
    """P2-29：附件归档后回写 announcements.attachment_url（相对路径）。"""
    if not announce_no or not attachment_url:
        return
    try:
        from pilotstd.core.config import get_db_path
        from pilotstd.core.db import Database

        own = db is None
        target = db or Database(get_db_path())
        try:
            if source_site:
                target.execute(
                    "UPDATE announcements SET attachment_url=? WHERE announce_no=? AND source_site=?",
                    (attachment_url, announce_no, source_site),
                )
            else:
                target.execute(
                    "UPDATE announcements SET attachment_url=? WHERE announce_no=?",
                    (attachment_url, announce_no),
                )
        finally:
            if own:
                target.close()
    # 附件此时已经落盘成功，回写 announcements.attachment_url 失败只告警不再抛，归档仍按成功返回。
    # 代价是关联字段留空或旧值，公告与附件的证据链要等后续回写或巡检补齐。
    except Exception:
        logger.warning(  # i18n-allow: 内部归档日志
            "公告附件关联回写失败: announce_no=%s", announce_no, exc_info=True
        )
