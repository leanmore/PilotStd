# 模块：项目/监控/归档管道 v2 重复组查询
"""同内容多登记检测（标准索引 + doc_index + 跨索引），供对账组复用。"""

from __future__ import annotations

from typing import Any

from pilotstd.core.config import ConfigManager, get_library_root
from pilotstd.core.path_rules import is_quarantine_path


def _root(library_root: str | None) -> str:
    """返回用于隔离区判定的库根；显式传入优先，否则读配置。"""
    return str(library_root) if library_root else str(get_library_root(ConfigManager()))


def _active_counts(
    db: Any,
    sql: str,
    path_key: str,
    sha_key: str,
    library_root: str,
) -> dict[str, int]:
    """按 sha 统计库内 active 行；隔离区路径由共享 `is_quarantine_path` 排除。

    只统计有内容指纹的行；空 sha 不参与重复组。路径判定与启动清理完全同源，
    这样 `duplicate_sha256` 与 `archive_reconcile` 不会各写一套隔离规则。
    """
    counts: dict[str, int] = {}
    # 逐行过滤而不是 SQL GROUP BY：路径判定必须复用 Python 共享函数，
    # 才能和启动清理保持“库根第一段严格等于 _quarantine”的同一口径。
    for row in db.fetchall(sql):
        sha = str(row[sha_key] or "")
        path = str(row[path_key] or "")
        if not sha or is_quarantine_path(path, library_root):
            continue
        counts[sha] = counts.get(sha, 0) + 1
    return counts


def _counts(db: Any, library_root: str) -> tuple[dict[str, int], dict[str, int]]:
    """返回两索引各自的 active sha 计数（已排除库根直属 `_quarantine`）。

    分两条 SELECT 取 path+sha，再由共享 `is_quarantine_path` 过滤；不把
    `_quarantine` 写进 SQL LIKE，避免把 `foo_quarantine` 误排除。
    """
    file_counts = _active_counts(
        db,
        "SELECT file_hash AS sha256, file_path AS path FROM file_index "
        "WHERE file_hash<>'' AND file_status<>'missing'",
        "path",
        "sha256",
        library_root,
    )
    doc_counts = _active_counts(
        db,
        "SELECT sha256, path FROM doc_index WHERE sha256<>'' AND status<>'missing'",
        "path",
        "sha256",
        library_root,
    )
    return file_counts, doc_counts


def collect_duplicate_groups(db: Any, library_root: str | None = None) -> list[dict[str, Any]]:
    """返回同 sha256 多行的重复组；标准侧/资料侧分别统计，并单列跨索引重复。

    库存量基准要求“同一内容只留一份”，因此同一 sha 同时出现在标准索引与
    doc_index 也必须算重复；`file_hash`/`sha256` 均使用项目统一内容指纹。
    `_quarantine` 是移出库的旧版隔离区，只排除**库根第一段严格等于**它的路径
    （共享 `path_rules.is_quarantine_path`）；用户目录名含 `_quarantine` 不受影响。
    """
    root = _root(library_root)
    file_counts, doc_counts = _counts(db, root)
    groups: list[dict[str, Any]] = []
    # 单索引内 >1 行；跨索引按 join 对数计，保持原 SQL 的 samples/drift 口径。
    for source, counts in (("file_index", file_counts), ("doc_index", doc_counts)):
        for sha, count in counts.items():
            if count > 1:
                groups.append({"source": source, "sha256": sha, "count": int(count)})
    for sha in file_counts.keys() & doc_counts.keys():
        groups.append(
            {
                "source": "cross_index",
                "sha256": sha,
                "count": int(file_counts[sha]) * int(doc_counts[sha]),
            }
        )
    return groups


def count_duplicate_candidates(db: Any, library_root: str | None = None) -> int:
    """重复检查的 checked：两索引 active 且非隔离区的行数（与分组同一判定）。"""
    file_counts, doc_counts = _counts(db, _root(library_root))
    return sum(file_counts.values()) + sum(doc_counts.values())


__all__ = ["collect_duplicate_groups", "count_duplicate_candidates"]
