# 模块：项目/监控/外部写入送回（归档管道 v2）
"""库外写入→inbox/_external 的终态路径与持久化审计记录。

D8：内存 ignore 集合只加速；正确性靠审计里的 `SENT_TO_INBOX` 记录（重启不丢）。
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ACTION_SENT_TO_INBOX = "SENT_TO_INBOX"
EXTERNAL_DIRNAME = "_external"
QUARANTINE_DIRNAME = "_quarantine"
_TERMINAL_DIRNAMES = {EXTERNAL_DIRNAME, QUARANTINE_DIRNAME}
_SELF_WRITE_LOCK = threading.Lock()
_SELF_WRITE_PATHS: set[str] = set()


# 送回目标目录按日期分桶，便于审计与人工处理。
def external_inbox_for(inbox_root: str | Path, date: str | None = None) -> Path:
    """返回 `inbox/_external/<YYYY-MM-DD>`（不创建）。"""
    day = date or datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    return Path(inbox_root) / EXTERNAL_DIRNAME / day


# _external 是终态：fallback/monitor 见到它必须跳过，切断循环。
def is_external_inbox(path: str | Path) -> bool:
    """路径是否位于 `_external` 子树（fallback/monitor 必须跳过）。"""
    return any(part == EXTERNAL_DIRNAME for part in Path(path).parts)


def is_quarantine_path(path: str | Path) -> bool:
    """路径是否位于 `_quarantine` 子树（隔离区不参与监听/镜像）。"""
    return any(part == QUARANTINE_DIRNAME for part in Path(path).parts)


def is_terminal_path(path: str | Path) -> bool:
    """`_external` / `_quarantine` 均为终态路径：监听/扫描/镜像一律跳过。"""
    return any(part in _TERMINAL_DIRNAMES for part in Path(path).parts)


def mark_self_write(path: str | Path) -> None:
    """加速标记：本进程即将写该路径（事件可忽略；不作为唯一正确性依据）。"""
    with _SELF_WRITE_LOCK:
        _SELF_WRITE_PATHS.add(str(Path(path).resolve()))


def is_self_write(path: str | Path) -> bool:
    """是否为本进程自写路径（内存加速；重启后由审计 sent 记录复核）。"""
    with _SELF_WRITE_LOCK:
        return str(Path(path).resolve()) in _SELF_WRITE_PATHS


def clear_self_write(path: str | Path) -> None:
    """移除自写标记。"""
    with _SELF_WRITE_LOCK:
        _SELF_WRITE_PATHS.discard(str(Path(path).resolve()))


# 只写审计，不写 doc_index（文件已不在库内）。
def record_sent_to_inbox(
    db: Any,
    *,
    original_path: str,
    inbox_path: str,
    sent_at: str | None = None,
) -> None:
    """把一次库外写入送回动作写入审计（不进 doc_index）。"""
    stamp = sent_at or datetime.now(timezone(timedelta(hours=8))).isoformat()
    detail = {
        "original_path": original_path,
        "inbox_path": inbox_path,
        "sent_at": stamp,
        "action": "sent_to_inbox",
    }
    db.execute(
        "INSERT INTO audit_logs(action, resource, detail, timestamp) VALUES (?, ?, ?, ?)",
        (ACTION_SENT_TO_INBOX, original_path, json.dumps(detail, ensure_ascii=False), stamp),
    )


# 重启后仍可查：以审计 resource=原路径 为持久事实。
def was_sent_to_inbox(db: Any, original_path: str) -> bool:
    """是否已有该原路径的送回审计（跨重启可读）。"""
    row = db.fetchone(
        "SELECT 1 AS x FROM audit_logs WHERE action=? AND resource=? LIMIT 1",
        (ACTION_SENT_TO_INBOX, original_path),
    )
    return row is not None


__all__ = [
    "ACTION_SENT_TO_INBOX",
    "EXTERNAL_DIRNAME",
    "clear_self_write",
    "external_inbox_for",
    "is_external_inbox",
    "is_quarantine_path",
    "is_terminal_path",
    "is_self_write",
    "mark_self_write",
    "record_sent_to_inbox",
    "was_sent_to_inbox",
]
