# 模块：项目/监控/归档管道 v2 重复组查询
"""同内容多登记检测（标准索引 + doc_index + 跨索引），供对账组复用。"""

from __future__ import annotations

from typing import Any


def collect_duplicate_groups(db: Any) -> list[dict[str, Any]]:
    """返回同 sha256 多行的重复组；标准侧/资料侧分别统计，并单列跨索引重复。

    库存量基准要求“同一内容只留一份”，因此同一 sha 同时出现在标准索引与
    doc_index 也必须算重复；`file_hash`/`sha256` 均使用项目统一内容指纹。
    `_quarantine` 是移出库的旧版隔离区，不属于“库内”，两侧都排除；否则 target 与
    隔离旧版会形成假重复（2026-12-13 实测 3 组）。
    """
    groups: list[dict[str, Any]] = []
    sqls = (
        (
            "file_index",
            "SELECT file_hash AS sha256, COUNT(*) AS c FROM file_index "
            "WHERE file_hash<>'' AND file_status<>'missing' "
            "AND file_path NOT LIKE '%/_quarantine/%' GROUP BY file_hash HAVING c>1",
        ),
        (
            "doc_index",
            "SELECT sha256, COUNT(*) AS c FROM doc_index "
            "WHERE sha256<>'' AND status<>'missing' "
            "AND path NOT LIKE '%/_quarantine/%' GROUP BY sha256 HAVING c>1",
        ),
    )
    for source, sql in sqls:
        for row in db.fetchall(sql):
            groups.append({"source": source, "sha256": str(row["sha256"]), "count": int(row["c"])})
    cross_sql = (
        "SELECT fi.file_hash AS sha256, COUNT(*) AS c FROM file_index fi "
        "JOIN doc_index di ON di.sha256 = fi.file_hash "
        "WHERE fi.file_hash<>'' AND fi.file_status<>'missing' AND di.status<>'missing' "
        "AND fi.file_path NOT LIKE '%/_quarantine/%' AND di.path NOT LIKE '%/_quarantine/%' "
        "GROUP BY fi.file_hash HAVING c>0"
    )
    for row in db.fetchall(cross_sql):
        groups.append({"source": "cross_index", "sha256": str(row["sha256"]), "count": int(row["c"])})
    return groups


__all__ = ["collect_duplicate_groups"]
