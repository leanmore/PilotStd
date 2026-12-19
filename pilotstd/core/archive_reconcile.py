"""启动期归档对账：修复“文件已移动、file_index 未更新”的悬空路径，清理过期目录孤儿。

背景：搬运 = os.replace（文件系统） + UPDATE file_index（数据库）两步，强杀可能停在中间
（2026-11-05 kill -9 演练：1 条悬空路径 + 1 个孤儿文件）。启动时对账是最终一致性的兜底。
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Any

from .file_utils import hash_file_content
from .path_rules import is_quarantine_path
from .time_utils import iso_now

logger = logging.getLogger("pilotstd.core.archive_reconcile")

# V4-01/03：启动对账发现“盘上有、索引无”时的可查记录
ORPHAN_AUDIT_ACTION = "ARCHIVE_ORPHAN"
# 归档半截恢复：把仍指向缺失源的索引改到同目录树的唯一同名文件
REPAIR_AUDIT_ACTION = "ARCHIVE_PATH_REPAIRED"
# 隔离区文件不登记：历史 file_index 行在启动对账时清除并留审计
QUARANTINE_AUDIT_ACTION = "QUARANTINE_INDEX_REMOVED"
_ORPHAN_SKIP_DIRS = {
    "_quarantine",
    ".recycle",
    "@recycle",
    "#recycle",
    "_external",
    "_incoming",
    "inbox",
    "output",
}
# 这是单轮审计写入量的上限：写满只告警并提前返回，已写路径下次按审计去重跳过，剩余文件留到后续对账。
# 为什么是 100 未在代码或测试说明，取值依据待作者确认。
_MAX_ORPHAN_RECORDS = 100


def _norm(path: str) -> str:
    """统一路径比较口径（Windows 大小写不敏感）。"""
    return os.path.normcase(os.path.abspath(path))


def _indexed_paths(db: Any) -> set[str]:
    """file_index + doc_index 的现存登记路径（比较口径与 `_norm` 一致）。"""
    paths: set[str] = set()
    for table, column in (("file_index", "file_path"), ("doc_index", "path")):
        try:
            rows = db.fetchall(f"SELECT {column} AS p FROM {table}")
        except Exception as exc:  # noqa: BLE001 — 旧库/测试最小库缺表时跳过
            logger.warning("归档对账读取 %s 失败（按空处理）: %s", table, exc)  # i18n-allow: 内部运维日志
            continue
        for row in rows:
            value = str(row["p"] or "")
            if value:
                paths.add(_norm(value))
    return paths


def _purge_quarantine_registrations(db: Any, root: Path) -> int:
    """删除 `_quarantine` 下的 `file_index` 历史行（隔离文件不属于库内）。

    上游 `root_consistency._replace` 已不再留下隔离行；本函数清历史残留，保证
    “登记数 = 盘上库内文件数”。逐行先写 `QUARANTINE_INDEX_REMOVED` 审计再删，
    审计写失败则不删（不制造新的无痕删除）。
    """
    rows = db.fetchall("SELECT id, file_path FROM file_index")
    removed = 0
    for row in rows:
        path = str(row.get("file_path") or "")
        if not is_quarantine_path(path, str(root)):
            continue
        detail = {
            "path": path,
            "reason": "quarantine_registered",
            "source": "startup_reconcile",
            "detected_at": iso_now(),
        }
        try:
            db.execute(
                "INSERT INTO audit_logs (action, resource, detail) VALUES (?, ?, ?)",
                (
                    QUARANTINE_AUDIT_ACTION,
                    "core://archive-reconcile",
                    json.dumps(detail, ensure_ascii=False),
                ),
            )
            db.execute("DELETE FROM file_index WHERE id=?", (int(row["id"]),))
        except Exception as exc:  # noqa: BLE001 — 单行失败不阻断启动，也不静默
            logger.warning(  # i18n-allow: 内部运维日志
                "隔离登记清理失败: path=%s err=%s", path, exc
            )
            continue
        removed += 1
    return removed


def _iter_archive_files(root: Path, expire_dir: Path):
    """Yield non-hidden files outside quarantine/recycle/expire folders."""
    skip_dirs = set(_ORPHAN_SKIP_DIRS)
    if expire_dir.name:
        skip_dirs.add(expire_dir.name)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.startswith(".")]
        for name in filenames:
            if name.startswith(".") or name in {"Thumbs.db", "desktop.ini"}:
                continue
            yield Path(dirpath) / name


def _repair_moved_index_rows(
    db: Any,
    root: Path,
    expire_dir: Path,
    missing_rows: list[dict[str, Any]],
) -> int:
    """Repair missing file_index paths from a unique same-name unindexed file."""
    if not missing_rows:
        return 0
    indexed = _indexed_paths(db)
    by_name: dict[str, list[Path]] = {}
    by_hash: dict[str, list[Path]] = {}
    wanted_hashes = {str(row.get("file_hash") or "") for row in missing_rows} - {""}
    for path in _iter_archive_files(root, expire_dir):
        if _norm(str(path)) in indexed:
            continue
        by_name.setdefault(path.name, []).append(path)
        if wanted_hashes:
            digest = hash_file_content(str(path))
            if digest and digest in wanted_hashes:
                by_hash.setdefault(digest, []).append(path)
    counts: dict[str, int] = {}
    for row in missing_rows:
        name = os.path.basename(str(row["file_path"] or ""))
        counts[name] = counts.get(name, 0) + 1
    repaired = 0
    for row in missing_rows:
        old = str(row["file_path"] or "")
        name = os.path.basename(old)
        file_hash = str(row.get("file_hash") or "")
        candidates = by_hash.get(file_hash, [])
        if not candidates:
            candidates = by_name.get(name, []) if counts.get(name) == 1 else []
        if len(candidates) != 1:
            continue
        new_path = str(candidates[0])
        try:
            db.execute(
                "UPDATE standards SET local_path=?, updated_at=CURRENT_TIMESTAMP WHERE local_path=?",
                (new_path, old),
            )
            db.execute(
                "UPDATE file_index SET file_path=?, file_status='active', missing_at=NULL WHERE id=?",
                (new_path, row["id"]),
            )
        except Exception as exc:  # noqa: BLE001 - 单条失败不阻断启动
            logger.warning("archive path repair failed: old=%s new=%s err=%s", old, new_path, exc)
            continue
        detail = {"old_path": old, "new_path": new_path, "reason": "moved_file_same_name"}
        try:
            db.execute(
                "INSERT INTO audit_logs (action, resource, detail) VALUES (?, ?, ?)",
                (
                    REPAIR_AUDIT_ACTION,
                    "core://archive-reconcile",
                    json.dumps(detail, ensure_ascii=False),
                ),
            )
        except Exception as exc:  # noqa: BLE001 - 审计失败留日志，修复本身已可查
            logger.warning("archive path repair audit failed: old=%s err=%s", old, exc)
        repaired += 1
        logger.warning("archive path repaired: %s -> %s", old, new_path)
    return repaired


def _cleanup_expired_orphans(
    expire_files: list[Path],
    expire_dir: Path,
    referenced: set[str],
    recycle_root: Path,
) -> int:
    """Move unreferenced files from the expire folder into the recycle area."""
    moved = 0
    for item in expire_files:
        if _norm(str(item)) in referenced:
            continue
        rel = item.relative_to(expire_dir)
        dest = recycle_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(item), str(dest))
        moved += 1
        # i18n-allow: 内部运维日志
        logger.warning("归档对账清理孤儿文件: %s -> %s", item, dest)
    return moved


def _record_unindexed_archive_files(db: Any, root: Path, expire_dir: Path) -> int:
    """为“盘上有、两索引无”的文件写一条 `audit_logs`；只记录，不移动/登记/删除。

    V4-01/03 的绿口径：不做自动续跑或补偿事务，只让半截状态可查。
    返回本次新写入的记录数（按路径去重，避免每次重启重复刷）。
    """
    indexed = _indexed_paths(db)
    # 一次读出已记录过的路径，避免对每个磁盘文件做一次 audit_logs 全表 instr 查询。
    recorded_paths: set[str] = set()
    try:
        rows = db.fetchall(
            "SELECT detail FROM audit_logs WHERE action=?",
            (ORPHAN_AUDIT_ACTION,),
        )
        for row in rows:
            detail: Any = {}
            try:
                detail = json.loads(row["detail"] or "{}")
            except (TypeError, ValueError) as exc:
                logger.warning("归档对账历史记录解析失败（跳过）: %s", exc)  # i18n-allow: 内部运维日志
            if isinstance(detail, dict) and detail.get("path"):
                recorded_paths.add(_norm(str(detail["path"])))
    except Exception as exc:  # noqa: BLE001 — 审计不可读时按未记录处理
        logger.warning("归档对账读取历史记录失败（按空处理）: %s", exc)  # i18n-allow: 内部运维日志
    skip_dirs = set(_ORPHAN_SKIP_DIRS)
    if expire_dir.name:
        skip_dirs.add(expire_dir.name)
    recorded = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.startswith(".")]
        for name in filenames:
            if name.startswith(".") or name in {"Thumbs.db", "desktop.ini"}:
                continue
            path = Path(dirpath) / name
            if _norm(str(path)) in indexed or _norm(str(path)) in recorded_paths:
                continue
            if recorded >= _MAX_ORPHAN_RECORDS:
                logger.warning(  # i18n-allow: 内部运维日志
                    "归档对账未登记文件超过 %d 条，本轮只记录前 %d 条",
                    _MAX_ORPHAN_RECORDS,
                    _MAX_ORPHAN_RECORDS,
                )
                return recorded
            detail = {
                "path": str(path),
                "reason": "unindexed_file",
                "source": "startup_reconcile",
                "detected_at": iso_now(),
            }
            try:
                db.execute(
                    "INSERT INTO audit_logs (action, resource, detail) VALUES (?, ?, ?)",
                    (
                        ORPHAN_AUDIT_ACTION,
                        "core://archive-reconcile",
                        json.dumps(detail, ensure_ascii=False),
                    ),
                )
            # 审计写入失败时直接结束本轮、返回已写入条数，避免逐个文件重复撞同一错误（这个取舍待作者确认）。
            # 失败条目没有写入 audit_logs，不在去重集合里，下次对账仍会重新扫描到。
            except Exception as exc:  # noqa: BLE001 — 审计失败不阻断启动
                logger.warning("归档不一致记录写入失败: path=%s err=%s", path, exc)  # i18n-allow: 内部运维日志
                return recorded
            recorded_paths.add(_norm(str(path)))
            recorded += 1
    return recorded


def reconcile_archive(
    db: Any,
    root_dir: str,
    # i18n-allow: 内部日志/参数
    expire_folder: str = "过期作废",
    recycle_subdir: str = ".recycle/expired_orphans",
    now: float | None = None,
) -> dict[str, int]:
    """对账 file_index 与磁盘归档目录，返回统计。

    1. 路径不存在 → 在“过期作废”目录按同名文件回填；
    2. 仍找不到 → WARNING（文件彻底丢失）；
    3. 过期目录中不在 file_index 的文件 → 移入回收站并记录。
    """
    now = time.time() if now is None else now
    root = Path(root_dir)
    expire_dir = root / expire_folder
    recycle_root = root / recycle_subdir / time.strftime("%Y%m%d_%H%M%S", time.localtime(now))
    stats = {"checked": 0, "repaired": 0, "missing": 0, "orphans": 0}

    if not root.exists():
        # i18n-allow: 内部日志/参数
        logger.info("归档对账跳过：根目录不存在 %s", root)
        return stats

    # 隔离区文件不登记：先清历史 file_index 行，再做常规路径对账。
    try:
        purged = _purge_quarantine_registrations(db, root)
        if purged:
            logger.warning(  # i18n-allow: 内部运维日志
                "归档对账清理隔离区登记 %d 条（已写 %s 审计）",
                purged,
                QUARANTINE_AUDIT_ACTION,
            )
    except Exception:  # noqa: BLE001 — 清理失败不阻断启动
        logger.exception("归档对账清理隔离区登记失败（不阻断启动）")  # i18n-allow: 内部运维日志

    rows = db.fetchall("SELECT id, file_path, file_hash FROM file_index")
    referenced: set[str] = set()
    missing_rows: list[dict[str, Any]] = []
    # 性能：原实现在「每条丢失记录」里 `expire_dir.rglob(name)` —— 丢失 N 条就要扫 N 遍目录树。
    # 改为**一次**遍历建索引（文件名 → 路径列表），丢失项查找变成字典命中；同一份列表
    # 随后复用于孤儿清理，全函数只走一遍目录树（2026-11-25，方向 C 深度扫描）。
    expire_files: list[Path] = []
    expire_by_name: dict[str, list[Path]] = {}
    if expire_dir.exists():
        expire_files = [p for p in expire_dir.rglob("*") if p.is_file()]
        for p in expire_files:
            expire_by_name.setdefault(p.name, []).append(p)

    for row in rows:
        stats["checked"] += 1
        path = str(row["file_path"] or "")
        if not path:
            continue
        referenced.add(_norm(path))
        if os.path.exists(path):
            continue
        name = os.path.basename(path)
        candidates = sorted(expire_by_name.get(name, []))
        if candidates:
            new_path = str(candidates[0])
            db.execute("UPDATE file_index SET file_path=? WHERE id=?", (new_path, row["id"]))
            referenced.discard(_norm(path))
            referenced.add(_norm(new_path))
            stats["repaired"] += 1
            # i18n-allow: 内部日志/参数
            logger.warning("归档对账修复悬空路径: %s -> %s", path, new_path)
        else:
            stats["missing"] += 1
            missing_rows.append(row)
            # i18n-allow: 内部日志/参数
            logger.warning("归档对账发现文件丢失（无法回填）: %s", path)

    repaired_moved = _repair_moved_index_rows(db, root, expire_dir, missing_rows)
    if repaired_moved:
        stats["repaired"] += repaired_moved
        stats["missing"] = max(0, stats["missing"] - repaired_moved)

    if expire_files:
        stats["orphans"] += _cleanup_expired_orphans(expire_files, expire_dir, referenced, recycle_root)

    # V4-01/03：正常归档目录里“盘上有、两索引无”的半截也留一条可查记录；
    # 只记录，不自动登记/移动/删除，不承诺 item 状态收敛。
    try:
        recorded = _record_unindexed_archive_files(db, root, expire_dir)
        if recorded:
            logger.warning(  # i18n-allow: 内部运维日志
                "归档对账发现未登记文件 %d 条（已写 %s 审计）",
                recorded,
                ORPHAN_AUDIT_ACTION,
            )
    except Exception:  # noqa: BLE001 — 对账记录失败不阻断启动
        logger.exception("归档不一致记录失败（不阻断启动）")  # i18n-allow: 内部运维日志

    return stats
