# 模块：项目/核心—库内跳过目录/元数据判定（Q5/C）
"""库内遍历的统一排除规则（元数据/回收站/外部区）。

为什么统一：`reconcile_checks`、`archive_baseline_backfill`、`/api/files` 各自写过一套
`@eaDir`/`.recycle` 判断，导致对账把 Synology `@eaDir` 缩略元数据算成 159 条孤儿。
本模块是唯一来源；新增目录只改这里。
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger("pilotstd.core.path_rules")

# 大小写不敏感（Synology 实际大小写混用）
SKIP_DIR_NAMES = frozenset(
    {
        "@eadir",
        ".@__thumb",
        "#recycle",
        "@recycle",
        ".recycle",
        "_external",
        "_quarantine",
        ".temporaryitems",
    }
)


def is_skipped_dir(name: str) -> bool:
    """目录名是否属于元数据/回收站/外部区（大小写不敏感）。"""
    return str(name or "").lower() in SKIP_DIR_NAMES


def is_skipped_path(path: str) -> bool:
    """路径任一段命中跳过目录（用于单文件判断）。"""
    parts = str(path or "").replace("\\", "/").split("/")
    return any(is_skipped_dir(part) for part in parts if part)


def is_quarantine_path(path: str, library_root: str) -> bool:
    """路径去掉库根后，第一段是否严格等于 ``_quarantine``。

    只认库根直属隔离区；`foo_quarantine`、`a/_quarantine` 都不算，避免把
    用户目录名含 `_quarantine` 的文件误排除/误删。库根外路径一律 False。
    """
    if not library_root or not path:
        return False
    root = os.path.abspath(str(library_root))
    target = os.path.abspath(str(path))
    try:
        rel = os.path.relpath(target, root)
    except ValueError as exc:
        # 跨盘符（Windows）没有相对路径：既不是隔离区，也不能误删
        logger.warning("隔离区判定跨盘失败: %s", exc)  # i18n-allow: 内部运维日志
        return False
    if rel == os.pardir or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel):
        return False
    parts = rel.replace("\\", "/").split("/")
    return bool(parts) and parts[0] == "_quarantine"


def is_hidden_or_temp(name: str) -> bool:
    """隐藏文件/临时文件：对账不计入孤儿。"""
    text = str(name or "")
    return text.startswith(".") or text.endswith((".tmp", ".partial")) or os.path.basename(text) == ""
