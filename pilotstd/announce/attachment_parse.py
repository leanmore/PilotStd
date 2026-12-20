"""公告附件后台解析共享内核：下载附件→解析→写 announcement_record；Docker BackgroundTasks 与 Win worker 共用。"""

import logging
from datetime import datetime, timezone
from typing import Any

from pilotstd.announce._replace_export import (
    EXPORT_ACTION_REPLACE,
    export_records_before_delete,
)
from pilotstd.announcement._content_cleaner import clean_announcement_content
from pilotstd.core.task_reason import redact_error

logger = logging.getLogger(__name__)

__all__ = [
    "TASK_TYPE_ATTACHMENT_PARSE",
    "REASON_DOWNLOAD_FAILED",
    "REASON_PARSE_EMPTY",
    "REASON_PARSE_FAILED",
    "REASON_EXPORT_FAILED",
    "resolve_parse_status",
    "parse_attachment_bg",
]

# 后台解析失败原因码（稳定机器键，写 `fetch_failures.reason_code`，前端/统计不解析自然语言）
REASON_DOWNLOAD_FAILED = "attachment_download_failed"
REASON_PARSE_EMPTY = "attachment_parse_empty"
REASON_PARSE_FAILED = "attachment_parse_failed"
REASON_EXPORT_FAILED = "attachment_export_failed"
# `fetch_failures.task_type`：与“公告抓取失败”区分（站点抓取成功不代表后台附件解析成功）
TASK_TYPE_ATTACHMENT_PARSE = "attachment_parse"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_parse_status(parse_status: str | None, record_count: int) -> str:
    """把公告状态列与记录数归一成轮询端状态（pending/completed/failed）。

    有记录即 completed；无记录但后台已置 failed 时返回 failed，避免轮询端把失败
    永久报成 pending；其余仍是 pending（从未执行）。
    """
    if record_count > 0:
        return "completed"
    return "failed" if (parse_status or "").lower() == "failed" else "pending"


def _export_before_replace(db, announce_no: str, source_site: str) -> bool:
    """删除前留痕：导出旧行并写审计；失败返回 False，调用方必须跳过本次替换。"""
    try:
        export_records_before_delete(
            db,
            where_sql="announce_no = ?",
            params=(announce_no,),
            action=EXPORT_ACTION_REPLACE,
            announce_no=announce_no,
            source_site=source_site,
            reason="attachment_reparse_replace_all",
        )
    # 导出旧行并写审计是替换前删除旧记录的唯一留痕：留痕失败就无法证明删前已备份，因此返回 False 让调用方放弃替换、
    # 保留旧记录。
    # 这里的异常不向上抛，而是转为“跳过本次替换”的返回值。
    except Exception as exc:
        # i18n-allow: 内部日志
        logger.error(
            "[解析] 导出/审计失败，已跳过本次替换（旧记录保留）: %s, %s",  # i18n-allow: 内部日志
            announce_no,
            exc,
            exc_info=True,
        )
        return False
    return True


def _mark_parse_completed(
    db,
    announce_no: str,
    source_site: str,
    pid: str,
    ann_title: str,
    publish_date: str,
    source_url: str,
    attachment_url: str,
    meta: dict,
    now: str,
) -> None:
    """解析完成后回写 announcements 表头信息与完成状态。

    用 `ON CONFLICT(source_site, pid) DO UPDATE` 而不是 `INSERT OR REPLACE`：
    后者的 REPLACE 会先删旧行再插新行，导致 `announcements.id` 变化，而刚写入的
    `announcement_record.announcement_id` 仍指向旧 id —— `/parse-status` 与
    `/parse` 的 `COUNT(*) WHERE announcement_id = ?` 会因此恒为 0，成功解析也显示 pending。
    """
    resolved_title = ann_title or meta.get("title", "")
    resolved_pub_date = publish_date or meta.get("publish_date", "")
    db.execute(
        "INSERT INTO announcements"
        " (source_site, pid, announce_no, title, publish_date,"
        "  source_url, attachment_url, raw_data, parse_status, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'completed', ?)"
        " ON CONFLICT(source_site, pid) DO UPDATE SET"
        "  announce_no=excluded.announce_no, title=excluded.title,"
        "  publish_date=excluded.publish_date, source_url=excluded.source_url,"
        "  attachment_url=excluded.attachment_url, raw_data=excluded.raw_data,"
        "  parse_status='completed', updated_at=excluded.updated_at",
        (
            source_site,
            pid,
            announce_no,
            resolved_title,
            resolved_pub_date,
            source_url,
            attachment_url,
            clean_announcement_content(""),  # 解析流程无正文，空值经清洗管线保持幂等
            now,
        ),
    )


def _mark_parse_failed(db, announce_no: str, source_site: str, now: str) -> None:
    """把 announcements.parse_status 置为 failed（表无原因列，原因码落在 fetch_failures）。

    带 `source_site` 时按来源收窄：同一公告号可能同时存在于 HB/DB 两个端点，
    不能把另一来源的公告也标成失败。
    """
    db.execute(
        "UPDATE announcements SET parse_status='failed', updated_at=?"
        " WHERE TRIM(announce_no) = ? AND (? = '' OR source_site = ?)",
        (now, announce_no, source_site, source_site),
    )


def _record_parse_failure(
    db,
    logger: Any = logger,
    *,
    announce_no: str,
    source_site: str,
    pid: str,
    attachment_url: str,
    reason_code: str,
    error: object = "",
) -> None:
    """后台解析失败可见性：ERROR 日志 + `fetch_failures` + `parse_status='failed'`。

    后台任务没有请求上下文，异常不能向 `BackgroundTasks` 抛；因此必须落库而不是只打日志。
    两处落库各自兜底：任何一处失败只降级为 ERROR 日志，另一处仍写，绝不静默。
    """
    now = _now_iso()
    detail = redact_error(str(error or ""))
    message = f"{reason_code}: announce_no={announce_no}; pid={pid}; url={redact_error(attachment_url)}"
    if detail:
        message = f"{message}; err={detail}"
    logger.error(
        "[解析] 失败: %s reason=%s err=%s",  # i18n-allow: 内部日志
        announce_no,
        reason_code,
        detail or "-",
    )
    try:
        db.execute(
            "INSERT INTO fetch_failures"
            " (task_type, source_site, since_date, error_message, reason_code)"
            " VALUES (?, ?, '', ?, ?)",
            (TASK_TYPE_ATTACHMENT_PARSE, source_site or "", message, reason_code),
        )
    # 写失败记录本身出错只记日志，不能让另一处状态回写也被阻断。
    except Exception as exc:
        logger.error(
            "[解析] 写 fetch_failures 失败: %s, %s",  # i18n-allow: 内部日志
            announce_no,
            exc,
            exc_info=True,
        )
    try:
        _mark_parse_failed(db, announce_no, source_site, now)
    # 状态回写失败也只记日志，失败记录已经尝试落库，原始错误仍保留。
    except Exception as exc:
        logger.error(
            "[解析] 更新 parse_status=failed 失败: %s, %s",  # i18n-allow: 内部日志
            announce_no,
            exc,
            exc_info=True,
        )


def _write_parsed_records(
    db,
    *,
    announcement_id: int,
    announce_no: str,
    source_site: str,
    pid: str,
    items: list[dict],
    meta: dict,
    now: str,
) -> None:
    """把解析结果批量写入 announcement_record（含 schema NOT NULL 的 source_site/pid/fetched_at）。"""
    records_data = [
        (
            announcement_id,
            announce_no,
            idx + 1,  # row_index 从 1 开始
            item.get("std_code", ""),
            item.get("std_name", ""),
            item.get("publish_date", ""),
            item.get("implementation_date", ""),
            item.get("expiry_date", ""),
            item.get("replaces_code", ""),
            float(item.get("confidence", 0.0)),
            item.get("raw_text", ""),
            meta.get("source", "attachment"),
            "附件解析",  # i18n-allow: 内部解析引擎标签
            now,
            source_site,
            pid,
            now,  # fetched_at 与 updated_at 同值：本行由本次后台解析产生
        )
        for idx, item in enumerate(items)
    ]
    db.executemany(
        "INSERT INTO announcement_record"
        " (announcement_id, announce_no, row_index,"
        "  standard_number, std_name, publish_date, implement_date, expiry_date, superseded_by,"
        "  status, confidence, raw_text, parser_engine, source_type, updated_at,"
        "  source_site, pid, fetched_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?)",
        records_data,
    )


def parse_attachment_bg(
    mgr: Any,
    announcement_id: int,
    announce_no: str,
    attachment_url: str,
    source_site: str = "",
    pid: str = "",
    ann_title: str = "",
    publish_date: str = "",
    source_url: str = "",
    export_before_replace: Any = None,
    log: Any = None,
):
    """后台任务：下载附件 → 调用 parser → 写入 announcement_record。
    解析完成后同步更新 announcements 表头信息。"""
    from pilotstd.announcement.parser import download_attachment, parse_announcement_detail

    db = mgr.db
    log = log or logger
    export_before_replace = export_before_replace or _export_before_replace

    def _fail(reason_code: str, error: object = "") -> None:
        """记录本次失败（ERROR 日志 + fetch_failures + parse_status=failed）。"""
        _record_parse_failure(
            db,
            logger=log,
            announce_no=announce_no,
            source_site=source_site,
            pid=pid,
            attachment_url=attachment_url,
            reason_code=reason_code,
            error=error,
        )

    # 异常归因：下载阶段失败记 attachment_download_failed，进入解析后一律记
    # attachment_parse_failed（含写库/回写状态异常），便于按阶段统计。
    phase_reason = REASON_DOWNLOAD_FAILED
    try:
        log.info("[解析] 下载附件: %s", announce_no)  # i18n-allow: 内部解析日志
        data = download_attachment(attachment_url)
        # 下载为空等同下载失败，直接落原因码并保留旧记录。
        if not data:
            _fail(REASON_DOWNLOAD_FAILED, "download_attachment returned empty")
            return

        phase_reason = REASON_PARSE_FAILED
        log.info("[解析] 开始解析: %s, size=%d", announce_no, len(data))  # i18n-allow: 内部解析日志
        filename = attachment_url.rsplit("/", 1)[-1] or "attachment.wps"
        items, meta = parse_announcement_detail(
            html="", attachment_bytes=data, attachment_filename=filename, ocr_provider=None
        )
        # 解析结果为空不能删除旧记录，按空结果失败返回。
        if not items:
            _fail(REASON_PARSE_EMPTY, "parser returned 0 standards")
            return

        now = _now_iso()

        # 删除前先导出旧行并写审计；失败则中止本次替换，旧记录保留（PR5 删除留痕）
        if not export_before_replace(db, announce_no, source_site):
            _fail(REASON_EXPORT_FAILED, "export/audit before delete failed, replacement skipped")
            return

        # 清理旧记录+批量写入新记录，确保_索引从1开始
        db.execute("DELETE FROM announcement_record WHERE announce_no = ?", (announce_no,))

        _write_parsed_records(
            db,
            announcement_id=announcement_id,
            announce_no=announce_no,
            source_site=source_site,
            pid=pid,
            items=items,
            meta=meta,
            now=now,
        )

        # 解析完成后更新表头信息+解析状态
        _mark_parse_completed(
            db,
            announce_no,
            source_site,
            pid,
            ann_title,
            publish_date,
            source_url,
            attachment_url,
            meta,
            now,
        )

        log.info("[解析] 完成: %s, %d 条", announce_no, len(items))  # i18n-allow: 内部解析日志
    # 整条解析链异常按当前阶段记原因码，后台任务不向调用线程抛未处理异常。
    except Exception as e:
        _fail(phase_reason, e)
