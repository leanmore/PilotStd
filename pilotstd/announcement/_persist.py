# 模块：项目/公告/公告批量落库事务（V2-01）
"""公告三写同事务：announcement_record → announcements.parse_status → announcement_match。

从 matcher.py 拆出，守 G-010；失败全回滚。调用方提供 matcher（需 `_db` 与两个 bulk 方法）。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def persist_batch(
    matcher: Any,
    log_rows: list[tuple[Any, ...]],
    cache_rows: list[tuple[Any, ...]],
    now: str,
    update_existing: bool,
) -> tuple[int, int]:
    """三写同事务；任一失败回滚全部，返回 (inserted, ignored)。"""
    if not log_rows and not cache_rows:
        return 0, 0
    connect = getattr(matcher._db, "connect", None)
    if connect is None:
        # 测试替身没有 connect：退回逐条写；生产路径始终走事务
        logger.warning("announcement persist: db has no connect(), fallback to non-transactional writes")
        inserted = ignored = 0
        if log_rows:
            inserted, ignored = matcher._bulk_insert_records(log_rows, update_existing=update_existing)
            announce_nos = {row[2] for row in log_rows}
            if announce_nos:
                matcher._db.executemany(
                    "UPDATE announcements SET parse_status='completed', updated_at=? WHERE announce_no=?",
                    [(now, anno) for anno in announce_nos],
                )
        if cache_rows:
            matcher._bulk_upsert_cache(cache_rows)
        return inserted, ignored
    conn = connect()
    inserted = ignored = 0
    try:
        conn.execute("BEGIN IMMEDIATE")
        if log_rows:
            inserted, ignored = matcher._bulk_insert_records(log_rows, update_existing=update_existing, conn=conn)
            logger.info(
                "announcement_record 入库: inserted=%d duplicates=%d (items=%d)",  # i18n-allow: 内部入库日志
                inserted,
                ignored,
                len(log_rows),
            )
            announce_nos = {row[2] for row in log_rows}
            if announce_nos:
                conn.executemany(
                    "UPDATE announcements SET parse_status='completed', updated_at=? WHERE announce_no=?",
                    [(now, anno) for anno in announce_nos],
                )
        if cache_rows:
            matcher._bulk_upsert_cache(cache_rows, conn=conn)
        # 标准公告刷新入口：同一公告事务内 bump 标准依据 generation，旧结论立即 stale；
        # 公告写回滚时 generation 也一并回滚，不能出现“公告没刷新但旧结论全失效/反之”。
        from pilotstd.legal.standard_basis import bump_standard_basis_generation_on_conn

        bump_standard_basis_generation_on_conn(conn, now=now)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return inserted, ignored
