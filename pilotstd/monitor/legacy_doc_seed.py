# 模块：项目/监控/存量资料补登记（891 不可解析文件，source=legacy）
"""把清理后留在库内、解析不出的存量文件登记到 doc_index（不移动文件）。

只用于一次性/可重复的存量补齐：新文件仍走新规则（解析失败留 inbox，不自动登记）。
输入 CSV 列：path,sha256,size；source 固定 legacy，reason 固定 parse_failed_existing。
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from pilotstd.core.time_utils import iso_now
from pilotstd.monitor.doc_index import upsert_doc


def seed_legacy_from_csv(
    db: Any,
    csv_path: str | Path,
    *,
    apply: bool = False,
    now: str | None = None,
) -> dict[str, Any]:
    """读取 CSV 并登记 legacy 资料；`apply=False` 只统计不写。"""
    rows = list(csv.DictReader(io.open(csv_path, encoding="utf-8-sig")))
    stamp = now or iso_now()
    stats = {"rows": len(rows), "would_insert": 0, "inserted": 0, "skipped_existing": 0, "invalid": 0}
    for row in rows:
        path = str(row.get("path") or "").strip()
        sha = str(row.get("sha256") or "").strip()
        size_raw = str(row.get("size") or "0").strip()
        if not path or not sha:
            stats["invalid"] += 1
            continue
        if db.fetchone("SELECT 1 AS x FROM doc_index WHERE path=?", (path,)):
            stats["skipped_existing"] += 1
            continue
        # 标准索引已登记同一 path 时拒绝，保持跨索引互斥
        if db.fetchone("SELECT 1 AS x FROM file_index WHERE file_path=?", (path,)):
            stats["skipped_existing"] += 1
            continue
        stats["would_insert"] += 1
        if apply:
            upsert_doc(
                db,
                path=path,
                sha256=sha,
                size=int(size_raw or 0),
                source="legacy",
                reason="parse_failed_existing",
                now=stamp,
            )
            stats["inserted"] += 1
    return stats


__all__ = ["seed_legacy_from_csv"]
