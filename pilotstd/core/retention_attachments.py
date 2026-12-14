# 模块：核心/保留期—公告附件按体积清理（0.274.21，P2-25）
"""公告附件保留策略：不设天数，按体积阈值触发；只清无引用、无失败证据的附件。

触发条件：附件总量 > `retention.announcement_max_gb`（默认 5GB）或所在盘余量比例
< `retention.announcement_min_free_ratio`（默认 20%）。清理时最旧优先，直到总量与余量
同时回到阈值内；每条附件先写审计再经 `retire_path` 移入 `<data>/_quarantine/retention/`。
"""

from __future__ import annotations

import logging
import os
import shutil
from datetime import datetime
from typing import Any, Callable

from .audit import write_audit
from .retention import build_result, mtime_range
from .retention_groups import _iso, _write_audit
from .retire import retire_path

logger = logging.getLogger(__name__)

AUDIT_ANNOUNCEMENT = "RETENTION_ANNOUNCEMENT_ATTACHMENT"


def _attachment_files(raw_dir: str) -> list[dict[str, Any]]:
    """列出公告附件文件（排除 HTML 正文、隐藏文件与符号链接）。"""
    # 只把附件文件纳入统计：HTML 是正文，隐藏文件/链接不参与
    files: list[dict[str, Any]] = []
    if not os.path.isdir(raw_dir):
        return files
    for dirpath, dirnames, filenames in os.walk(raw_dir, followlinks=False):
        # 不进入目录符号链接，避免扫描出数据目录
        dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))]
        for name in filenames:
            if name.startswith(".") or name.lower().endswith(".html"):
                continue
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                continue
            try:
                stat = os.stat(path)
            except OSError as exc:
                # 单文件 stat 失败（并发清理等）跳过，但保留痕迹
                logger.warning("公告附件 stat 失败，跳过: %s (%s)", path, exc)  # i18n-allow: 内部运维日志
                continue
            rel = os.path.relpath(path, raw_dir).replace("\\", "/")
            # rel 用正斜杠，与 announcements.attachment_url 的存储口径一致
            files.append(
                {
                    "path": path,
                    "rel": rel,
                    "announce_no": os.path.splitext(name)[0],
                    "size": int(stat.st_size),
                    "mtime": float(stat.st_mtime),
                }
            )
    return files


def _reference_sets(db: Any) -> tuple[set[str], set[str], list[str]]:
    """读取引用与失败证据：attachment_url 引用、failed 公告号、未解决失败消息。"""
    # 三类证据任一命中都保留附件：附件有引用、公告解析失败、存在未解决抓取失败
    refs = {
        str(row["attachment_url"]).replace("\\", "/").lstrip("./")
        for row in db.fetchall(
            "SELECT attachment_url FROM announcements WHERE attachment_url IS NOT NULL AND attachment_url<>''"
        )
    }
    failed = {
        str(row["announce_no"])
        for row in db.fetchall("SELECT announce_no FROM announcements WHERE parse_status='failed'")
    }
    messages = [
        str(row["error_message"] or "")
        for row in db.fetchall("SELECT error_message FROM fetch_failures WHERE COALESCE(resolved, 0)=0")
    ]
    return refs, failed, messages


def _excluded(item: dict[str, Any], refs: set[str], failed: set[str], messages: list[str]) -> bool:
    """附件是否被引用或存在失败证据（两者任一命中都保留）。"""
    # 先按公告号匹配失败，再按公告号/相对路径匹配错误消息里的证据
    if item["rel"] in refs or item["announce_no"] in failed:
        return True
    needles = (f"announce_no={item['announce_no']}", f"path={item['rel']}")
    return any(needle in message for message in messages for needle in needles)


def _select_attachments(
    files: list[dict[str, Any]], total_disk: int, free_bytes: int, max_bytes: int, min_ratio: float
) -> list[dict[str, Any]]:
    """按最旧优先选择附件，直到总量与余量同时达标；返回被选中的文件。"""
    # 模拟回收后的空间：每选中一个文件，总量减、余量增，达标即停
    selected: list[dict[str, Any]] = []
    current_size = sum(item["size"] for item in files)
    current_free = free_bytes
    for item in sorted(files, key=lambda value: value["mtime"]):
        free_ratio = current_free / total_disk if total_disk else 1.0
        if current_size <= max_bytes and free_ratio >= min_ratio:
            break
        selected.append(item)
        current_size -= item["size"]
        current_free += item["size"]
    return selected


def _move_attachments(
    selected: list[dict[str, Any]],
    *,
    raw_dir: str,
    quarantine_root: str,
    audit_writer: Callable[..., Any],
    audit_db: Any,
) -> tuple[int, list[int], list[str], bool]:
    """逐条审计先行后把附件移入隔离区；返回 (moved, audit_ids, failed, audit_failed)。"""
    # 每条都先写审计再调用统一移动原语；审计失败整组停止
    moved = 0
    audit_ids: list[int] = []
    failed: list[str] = []
    for item in selected:
        audit_id = _write_audit(
            audit_writer,
            AUDIT_ANNOUNCEMENT,
            "announcements",
            {
                "path": item["path"],
                "relative_path": item["rel"],
                "size": item["size"],
                "mtime": item["mtime"],
                "mtime_iso": _iso(item["mtime"]),
                "reason": "announcement_retention",
            },
            audit_db,
        )
        if audit_id is None:
            return moved, audit_ids, failed, True
        try:
            retire_path(
                item["path"],
                root=raw_dir,
                quarantine_root=quarantine_root,
                reason="announcement_retention",
            )
        except (OSError, ValueError) as exc:
            # 移动失败只记该条，不把其他条目标成成功
            failed.append(item["path"])
            logger.warning("公告附件移入隔离区失败: %s (%s)", item["path"], exc)  # i18n-allow: 内部运维日志
            continue
        moved += 1
        audit_ids.append(audit_id)
    return moved, audit_ids, failed, False


def cleanup_announcement_attachments(
    db: Any,
    raw_dir: str,
    data_dir: str,
    *,
    max_bytes: int,
    min_free_ratio: float,
    dry_run: bool = False,
    audit_db: Any = None,
    audit_writer: Callable[..., Any] | None = None,
    quarantine_root: str | None = None,
    disk_usage_fn: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """公告附件按体积阈值清理：只清无引用、无失败证据的；最旧优先，直到达标。"""
    # 不按时间判断是否清理：总量/余量未触发阈值时一条都不动
    writer = audit_writer or write_audit
    files = _attachment_files(raw_dir)
    if not files:
        return build_result(dry_run=dry_run, would_delete=0, skipped_reason="no_attachments")
    total_size = sum(item["size"] for item in files)
    usage = (disk_usage_fn or shutil.disk_usage)(raw_dir)
    total_disk = int(getattr(usage, "total", 0) or 0)
    free_bytes = int(getattr(usage, "free", 0) or 0)
    free_ratio = free_bytes / total_disk if total_disk else 1.0
    result = build_result(
        dry_run=dry_run,
        would_delete=0,
        total_size_before=total_size,
        free_ratio_before=free_ratio,
        max_bytes=max_bytes,
        min_free_ratio=min_free_ratio,
    )
    if total_size <= max_bytes and free_ratio >= min_free_ratio:
        # 未触发阈值，保留全部附件
        result["skipped_reason"] = "below_threshold"
        return result
    refs, failed, messages = _reference_sets(db)
    # 先剔除引用与失败证据，再在剩余候选里按最旧优先挑选
    candidates = [item for item in files if not _excluded(item, refs, failed, messages)]
    selected = _select_attachments(candidates, total_disk, free_bytes, max_bytes, min_free_ratio)
    result.update(would_delete=len(selected), time_range=mtime_range(selected))
    if dry_run or not selected:
        # dry-run 或没有可清理候选：不写审计、不移文件
        return result
    stamp = datetime.now().strftime("%Y%m%d")
    quarantine = quarantine_root or os.path.join(
        data_dir, "_quarantine", "retention", stamp, "announcements"
    )
    result["quarantine_root"] = quarantine
    moved, audit_ids, failed_paths, audit_failed = _move_attachments(
        selected, raw_dir=raw_dir, quarantine_root=quarantine, audit_writer=writer, audit_db=audit_db
    )
    result.update(
        deleted=moved,
        audit_id=audit_ids[-1] if audit_ids else 0,
        audit_ids=audit_ids,
        failed=failed_paths,
    )
    if audit_failed:
        result["skipped_reason"] = "audit_failed"
    return result


__all__ = ["cleanup_announcement_attachments"]
