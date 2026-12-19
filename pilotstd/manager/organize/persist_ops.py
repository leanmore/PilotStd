# 模块：项目/管理器/归类/归档落盘脚本
"""归档落盘后的持久化副作用（从 `organizer.py` 抽出，守 G-010 文件行数上限）。

包含四件事，全部以 `org`（OrganizerCore 实例）为第一参数，保持与原方法同一控制流：

- `dedup_standard`：同标准号旧路径残留清理（分类变化导致的重复件）；
- `register_standard`：归档成功后写 `standards` 表（INSERT OR IGNORE，失败不回滚归档）；
- `record_archive_conflict`：同名不同内容 → `pending_lookup`（待确认列表唯一入口）；
- `log_organize_summary`：汇总日志 + 归档失败通知（`archive_failed`）。

**为什么抽出来**：`organizer.py` 在 0.242 颗粒度改造后有效行数进入 G-010 警告档，
按门禁要求必须压缩回 ≤400；这些方法与"逐条结果采集"无关，独立成叶子模块不影响可读性。
"""

from __future__ import annotations

import logging
import os
import shutil
from datetime import datetime
from typing import Any

from pilotstd.core.audit import write_audit
from pilotstd.core.config import get_library_root

logger = logging.getLogger(__name__)


def dedup_standard(org: Any, parsed: Any, new_path: str) -> None:
    """去重：同标准号旧路径残留（分类变化导致双份文件）。

    V2-11：不直接删旧文件，先移入 `_quarantine/dedup/<日期>/<原相对路径>` 并写
    `DEDUP_QUARANTINE` 审计（带 dup_of），再删 file_index 行；可人工移回。
    """
    file_index = getattr(org, "_file_index", None)
    if not file_index:
        return
    dups = file_index.find_by_standard(
        parsed.logical_code, parsed.number, parsed.year, getattr(parsed, "part", None)
    )
    for dup in dups:
        old_path = dup.get("file_path", "")
        if not old_path or old_path == new_path:
            continue
        if os.path.isfile(old_path):
            try:
                root = get_library_root(org._cfg)
                rel = os.path.relpath(old_path, root)
                if rel.startswith(".."):
                    rel = os.path.basename(old_path)
                quarantine = os.path.join(root, "_quarantine", "dedup", datetime.now().strftime("%Y%m%d"), rel)
                os.makedirs(os.path.dirname(quarantine), exist_ok=True)
                candidate, n = quarantine, 2
                while os.path.exists(candidate):
                    candidate = f"{quarantine}.{n}"
                    n += 1
                shutil.move(old_path, candidate)
                write_audit(
                    action="DEDUP_QUARANTINE",
                    resource="core://archive",
                    detail={"old_path": old_path, "quarantine": candidate, "dup_of": new_path},
                )
                logger.info("去重隔离旧路径: %s -> %s", old_path, candidate)  # i18n-allow: 内部运维日志
            except Exception as e:
                # 隔离/审计失败不删索引，保留现场，避免“删了文件却查不到”
                logger.warning("归档重复件隔离失败，保留索引: %s: %s", old_path, e)  # i18n-allow: 内部运维日志
                continue
        file_index.remove(old_path)


def register_standard(org: Any, parsed: Any, file_hash: str, file_size: int) -> None:
    """Q6-0: 将成功归档的标准注册到 standards 表。

    使用 INSERT OR IGNORE，四要素冲突时静默跳过；失败不回滚归档结果，仅记录错误日志。
    """
    sql = """
        INSERT OR IGNORE INTO standards (sha256, code, name, size, scan_status, updated_at)
        VALUES (?, ?, ?, ?, 'pending', CURRENT_TIMESTAMP)
    """
    try:
        getattr(org, "_file_index").db.execute(
            sql, (file_hash, parsed.logical_code, parsed.std_name or "", file_size)
        )
    except Exception as e:
        logger.error(
            # i18n-allow: 内部运维日志（归档已成功，仅 standards 表写入失败）
            "standards 表写入失败（文件已归档成功）: code=%s, hash=%s..., error=%s",
            getattr(parsed, "logical_code", "?"),
            file_hash[:16] if file_hash else "",
            e,
        )


def record_archive_conflict(org: Any, p: Any, src: str, dst: str) -> None:
    """同名不同内容 → pending_lookup，供待确认页/SQL 统一查看；不移动源文件。"""
    db = getattr(org, "_db", None)
    if db is None:
        return
    try:
        number = p.get_full_number()
        existing = db.fetchone(
            "SELECT id FROM pending_lookup WHERE standard_number=? AND status='pending' "
            "AND reason='archive_conflict' LIMIT 1",
            (number,),
        )
        if existing:
            return
        from ...core.time_utils import iso_now

        db.execute(
            "INSERT INTO pending_lookup (standard_number, std_name, found_name, found_number, "
            "match_status, effect_status, score, source_site, file_path, source_name, final_name, "
            "reason, status, created_at) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, "
            "'archive_conflict', 'pending', ?)",
            (
                number,
                getattr(p, "std_name", "") or "",
                getattr(p, "found_name", "") or "",
                dst,
                "conflict",
                getattr(p, "effect_status", "") or "",
                getattr(p, "found_source_site", "") or "",
                src,
                getattr(p, "source_name", "") or os.path.basename(src),
                dst,
                iso_now(),
            ),
        )
    # 归档冲突已确认且源文件保留时，写 pending_lookup 台账失败只告警不回滚归档流程。
    # 代价是这条冲突缺待确认记录，待确认页/SQL 看不到它，需从 warning 日志人工补查。
    except Exception as exc:
        logger.warning("记录归档冲突失败: %s (%s)", src, exc)  # i18n-allow: 内部运维日志


def log_organize_summary(org: Any, result: dict) -> None:
    """输出归类汇总日志；有失败时发 `archive_failed`（失败明细随载荷，D-01 分类已就绪）。"""
    logger.info(
        # i18n-allow: 内部运维日志（归档批次汇总）
        "归类完成: %d 已移动 (Word: %d), %d 目标已存在(%d源保留), %d 内容去重跳过, %d 失败",
        result["moved"],
        result["word_mirrored"],
        result["skipped_exists"],
        result["skipped_source"],
        result["dedup_skipped"],
        result["failed"],
    )
    core = getattr(org, "_core", None)
    notification_mgr = getattr(core, "notification_mgr", None) if core is not None else None
    try:
        if result.get("failed", 0) > 0 and notification_mgr:
            failed_items = list(result.get("failed_items") or [])
            notification_mgr.send_event(
                "archive_failed",
                {
                    "count": result["failed"],
                    # i18n-allow: 通知载荷兜底文案（通知构建器负责最终本地化）
                    "error": "部分文件归档失败，请检查日志",
                    # P1 批 B-4：补「对象」——单条失败直接给标准号；多条走失败明细
                    "standard_number": (
                        str(failed_items[0].get("standard_number") or "") if len(failed_items) == 1 else ""
                    ),
                    "failed_items": failed_items,
                },
            )
    # 归档已执行完并生成 result，失败数大于 0 时发 archive_failed 明细提醒；发送异常只告警，不影响归档统计返回。
    # 代价是用户漏收逐条失败明细，需从日志/返回值核对。
    except Exception as e:
        logger.warning("归档失败通知发送失败: %s", e)  # i18n-allow: 内部运维日志
