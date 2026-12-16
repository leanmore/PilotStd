"""启动期库根归位恢复入口：复用 root_relocation._recover 的意图回退。"""

from __future__ import annotations

from . import data_repair


def recover_pending_from_db(
    db_path: str,
    timeout_seconds: int = data_repair.DEFAULT_TIMEOUT_SECONDS,
) -> int:
    """打开可写连接，恢复 pending/moved/ledger_updated 意图；返回处理条数。"""
    from .root_relocation import _recover

    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return _recover(conn)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()
