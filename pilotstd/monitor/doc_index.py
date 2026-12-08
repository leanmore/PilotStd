# 模块：项目/监控/doc_index 资料登记（归档管道 v2）
"""非标准资料的独立索引：与标准索引（`file_index`+`standards`）分离。

只登记被 scan 设置跳过/扩展名不支持/legacy 的资料文件；不参与“本地已有”判断。
`source`：archive/fallback/legacy；`reason`：命中规则或 parse_failed；`status`：active/missing。
"""

from __future__ import annotations

from typing import Any, cast

from pilotstd.core.time_utils import iso_now


class DocIndexError(Exception):
    """doc_index 写入/查询的受控错误。"""


# 写入路径唯一：所有 doc_index 变更都必须经此函数（source/reason 由调用方传入）。
def upsert_doc(
    db: Any,
    *,
    path: str,
    sha256: str,
    size: int,
    source: str,
    reason: str,
    status: str = "active",
    now: str | None = None,
) -> dict[str, Any]:
    """按 path upsert 一条资料登记；返回最新行。"""
    if not path:
        raise DocIndexError("doc_index path is empty")
    stamp = now or iso_now()
    # 使用 UPSERT 保持 path 唯一；missing → active 时清除 missing_at。
    db.execute(
        """INSERT INTO doc_index(path, sha256, size, source, reason, status, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(path) DO UPDATE SET
             sha256=excluded.sha256,
             size=excluded.size,
             source=excluded.source,
             reason=excluded.reason,
             status=excluded.status,
             updated_at=excluded.updated_at,
             missing_at=CASE WHEN excluded.status='active' THEN NULL ELSE doc_index.missing_at END""",
        (path, sha256, int(size), source, reason, status, stamp, stamp),
    )
    row = db.fetchone("SELECT * FROM doc_index WHERE path=?", (path,))
    if row is None:
        raise DocIndexError(f"doc_index upsert failed: {path}")
    return cast(dict[str, Any], row)


# 读侧只读；不参与标准命中判断。
def get_doc(db: Any, path: str) -> dict[str, Any] | None:
    """按 path 读取资料登记。"""
    return cast(dict[str, Any] | None, db.fetchone("SELECT * FROM doc_index WHERE path=?", (path,)))


# 软删：保留记录与 created_at，仅切换 status/missing_at。
def mark_missing(db: Any, path: str, now: str | None = None) -> None:
    """把资料登记标记为 missing（软删，不删行）。"""
    stamp = now or iso_now()
    db.execute(
        "UPDATE doc_index SET status='missing', missing_at=?, updated_at=? WHERE path=?",
        (stamp, stamp, path),
    )


def list_missing(db: Any) -> list[dict[str, Any]]:
    """列出 status=missing 的资料登记。"""
    return cast(list[dict[str, Any]], db.fetchall("SELECT * FROM doc_index WHERE status='missing' ORDER BY path"))


__all__ = ["DocIndexError", "get_doc", "list_missing", "mark_missing", "upsert_doc"]
