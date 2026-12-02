# 模块：项目/平台/离线下载排队
"""离线下载排队（B0.6 网络底座，Desktop 层）。

离线（系统断网）时下载**不发起**，任务落到本地排队文件；网络恢复后由 UI 消费排队并继续。
持久化位置遵循便携版数据目录规则：`get_data_dir()`（exe 同级 → %APPDATA%/PilotStd → %TEMP%），
B0.5 的 `StoragePathsPort` 落地后此处仅需替换获取函数，接口保持不变。

设计约束（`docs/plans/2026-12-01-win-network-foundation-design.md` §八）：
- 排队上限 500 条、TTL 24 小时，防无限堆积；
- 原子写（临时文件 + `os.replace`），损坏文件只告警不崩溃；
- 零 Qt 依赖：UI 与单测都可直接使用。
"""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import asdict, fields
from datetime import datetime, timedelta
from typing import Any, Optional

from ..core.config.paths import get_data_dir
from ..core.time_utils import iso_now, parse_iso
from ..core.time_utils import now as now_dt
from ..models import ParsedStdInfo

logger = logging.getLogger(__name__)

# 排队上限与 TTL（design §八 拍板值）
DEFAULT_QUEUE_LIMIT = 500
DEFAULT_QUEUE_TTL_HOURS = 24
QUEUE_FILENAME = "offline_download_queue.json"
_QUEUE_VERSION = 1

# ParsedStdInfo 的合法字段（反序列化时过滤，避免旧文件里多余键导致 TypeError）
_PARSED_FIELDS: frozenset[str] = frozenset(f.name for f in fields(ParsedStdInfo))


# ── 路径解析 ────────────────────────────────────────────────


def _default_queue_path() -> str:
    """默认排队文件路径：数据目录（便携版解析结果，可被 B0.5 端口替换）。"""
    return os.path.join(get_data_dir(), QUEUE_FILENAME)


# ── 序列化 / 反序列化（只保留数据类字段，坏条目跳过）────────────


def _serialize_item(parsed: Any, queued_at: str) -> dict[str, Any]:
    """ParsedStdInfo → 可 JSON 化的排队条目（只保留数据类字段）。"""
    data = asdict(parsed) if hasattr(parsed, "__dataclass_fields__") else dict(vars(parsed))
    return {"queued_at": queued_at, "data": {key: value for key, value in data.items() if key in _PARSED_FIELDS}}


def _deserialize_item(entry: dict[str, Any]) -> Optional[ParsedStdInfo]:
    """排队条目 → ParsedStdInfo；缺必填字段/类型错误时返回 None（跳过坏条目）。"""
    data = entry.get("data")
    if not isinstance(data, dict):
        return None
    filtered = {key: value for key, value in data.items() if key in _PARSED_FIELDS}
    if not filtered.get("raw_filename") and not filtered.get("logical_code"):
        return None
    try:
        return ParsedStdInfo(**filtered)
    except (TypeError, ValueError) as exc:
        logger.warning("offline queue: drop malformed item: %s", exc)
        return None


# ── 排队表 ──────────────────────────────────────────────────


class OfflineDownloadQueue:
    """离线下载任务本地排队（JSON 持久化，进程重启后仍可恢复）。

    条目字段包含原 `ParsedStdInfo` 快照与入队时间；`drain()` 一次性取出并清空，
    由网络恢复后的 UI 负责发起下载。排队表本身**不发起网络请求**。
    """

    def __init__(
        self,
        path: str | None = None,
        limit: int = DEFAULT_QUEUE_LIMIT,
        ttl_hours: float = DEFAULT_QUEUE_TTL_HOURS,
        clock: Any = None,
    ) -> None:
        self._path = path or _default_queue_path()
        self._limit = max(1, int(limit))
        self._ttl = timedelta(hours=float(ttl_hours))
        self._clock = clock or now_dt
        self._lock = threading.RLock()

    @property
    def path(self) -> str:
        """排队文件绝对路径（UI 诊断/测试断言用）。"""
        return self._path

    def size(self) -> int:
        """当前排队条数（读取时顺带清理过期/坏条目，但不写回磁盘）。"""
        with self._lock:
            return len(self._load_entries_locked())

    def enqueue(self, items: list[Any]) -> int:
        """把待下载任务加入排队；返回本次新增条数（重复编号与空条目跳过）。"""
        with self._lock:
            entries = self._load_entries_locked()
            existing = {self._entry_key(entry) for entry in entries}
            added = 0
            queued_at = iso_now()
            for parsed in items or []:
                entry = _serialize_item(parsed, queued_at)
                key = self._entry_key(entry)
                if not key or key in existing:
                    continue
                entries.append(entry)
                existing.add(key)
                added += 1
            if not added:
                return 0
            # 超上限丢最旧（保持"最近点击的优先"），并落盘
            if len(entries) > self._limit:
                dropped = len(entries) - self._limit
                entries = entries[dropped:]
                logger.warning("offline queue overflow: dropped %d oldest item(s)", dropped)
            self._save_locked(entries)
            return added

    def pending(self) -> list[ParsedStdInfo]:
        """当前排队任务（不含过期项；不修改磁盘）。"""
        with self._lock:
            return [item for item in (self._deserialize_entry(entry) for entry in self._load_entries_locked()) if item]

    def drain(self) -> list[ParsedStdInfo]:
        """取出全部排队任务并清空排队文件（网络恢复后调用一次）。"""
        with self._lock:
            items = [item for item in (self._deserialize_entry(entry) for entry in self._load_entries_locked()) if item]
            self._save_locked([])
            return items

    def remove(self, standard_number: str) -> bool:
        """按标准号移除一条排队任务（用户取消排队）；返回是否命中。"""
        key = str(standard_number or "").strip()
        if not key:
            return False
        with self._lock:
            entries = self._load_entries_locked()
            kept = [entry for entry in entries if self._entry_key(entry) != key]
            if len(kept) == len(entries):
                return False
            self._save_locked(kept)
            return True

    def clear(self) -> None:
        """清空排队（用户显式取消/数据重置）。"""
        with self._lock:
            self._save_locked([])

    # ── 内部：读写/解析 ─────────────────────────────────────

    def _load_entries_locked(self) -> list[dict[str, Any]]:
        """读排队文件并清理过期/坏条目；文件不存在/损坏返回空表。"""
        payload = self._read_json_locked()
        raw_items = payload.get("items")
        if not isinstance(raw_items, list):
            return []
        entries: list[dict[str, Any]] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            queued_at = parse_iso(entry.get("queued_at"))
            if queued_at is not None and self._is_expired(queued_at):
                continue
            entries.append(entry)
        return entries

    def _read_json_locked(self) -> dict[str, Any]:
        """读 JSON 对象；缺失/损坏时告警并返回空字典。"""
        if not os.path.isfile(self._path):
            return {}
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, ValueError) as exc:
            logger.warning("offline queue: read %s failed (%s), treat as empty", self._path, exc)
            return {}
        return payload if isinstance(payload, dict) else {}

    def _save_locked(self, entries: list[dict[str, Any]]) -> None:
        """原子写排队文件（目录不可写时只告警：离线排队失败不应阻断主流程）。"""
        payload = {"version": _QUEUE_VERSION, "updated_at": iso_now(), "items": entries}
        temp = self._path + ".tmp"
        try:
            parent = os.path.dirname(self._path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(temp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(temp, self._path)
        except OSError as exc:
            logger.warning("offline queue: write %s failed (%s)", self._path, exc)

    def _is_expired(self, queued_at: datetime) -> bool:
        """入队时间超过 TTL 视为过期（时钟可注入便于测试）。"""
        return self._clock() - queued_at >= self._ttl

    @staticmethod
    def _entry_key(entry: dict[str, Any]) -> str:
        """从排队条目里取去重键（与 `_item_key` 同口径）。"""
        data = entry.get("data")
        if not isinstance(data, dict):
            return ""
        logical = str(data.get("logical_code", "") or "")
        number = data.get("number")
        year = data.get("year")
        if logical and isinstance(number, int) and isinstance(year, int) and year > 0:
            return f"{logical}|{number}|{year}"
        return str(data.get("source_name", "") or data.get("raw_filename", "") or "")

    @staticmethod
    def _deserialize_entry(entry: dict[str, Any]) -> Optional[ParsedStdInfo]:
        """排队条目 → ParsedStdInfo（坏条目返回 None）。"""
        return _deserialize_item(entry)
