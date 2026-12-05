# 模块：项目/核心—任务执行历史写库失败兜底（重试 + 直连补写 + 补偿 spool，v0.267.0）
"""`task_execution_history` 写入失败的**兜底链**（单点实现，不散落在各任务里）。

## 背景（2026-12-05 生产实证，v0.266.0）
`POST /api/validity/name-backfill/run` 触发的手动回填实际跑成功（空名 29→16→13→12），
但 `task_execution_history` 没有 manual 行，cron 行正常。现场证据（证据等级：中高，
NAS 06:55 后不可达，06:42 后日志缺失）：
- 4 次触发都返回 `started=true`，期间无重启；
- 唯一可疑路径是 `task_status._record()` 里 `write_execution_record()` 的异常被
  `logger.exception` **静默吞掉**（无重试/无补偿/无失败可见），且 `task_history._get_db()`
  **每次写库都新建 `Database`**（pragma + 迁移 checksum + 新连接），在后台线程/网络卷
  （WAL/锁抖动）上比调度器复用的长连接脆弱。

## 兜底顺序（`task_history.write_execution_record` 调用）
1. 正常连接写入（`Database.execute`，内部已有 SQLite 忙等重试）；
2. 失败 → **全新独立 sqlite3 连接直写**（`insert_execution_record_direct`，绕开
   `Database.__init__` 的 pragma/迁移校验）；
3. 仍失败 → 追加到**补偿 spool**（`<data_dir>/task_history_spool.jsonl`，JSONL + fsync），
   并记 `ERROR`（非静默）；下一次成功写入或手动运维入口会调用
   `flush_execution_record_spool()` 把 spool 补写回库。

## 边界
- 不改变记录字段口径（与 `task_history.write_execution_record` 的 13 列逐字一致）；
- spool 只追加不覆盖，补写成功才删除；补写失败保留原文件（不丢、不重复）；
- 所有 SQL 只写 `task_execution_history`，不碰业务表；
- 写失败**不向上抛**（观测缺陷不得反噬业务任务），但必须 ERROR 留痕 + 可查询 spool 文件。
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)

# spool 文件名：与 `pilotstd.db` 同目录（容器内 /app/data），随 data 卷持久化
SPOOL_FILENAME = "task_history_spool.jsonl"
# 子串标记：补写行在 error_message 里留痕来源（spool 内已含原始记录，无需重复标志）
# 单次补写上限：防止异常库上长时间占用（剩余记录下次继续）
FLUSH_BATCH_LIMIT = 100
# 记录列顺序（与 task_history 的 INSERT 列逐字一致；唯一事实来源是本元组）
RECORD_COLUMNS: tuple[str, ...] = (
    "task_name",
    "status",
    "error_message",
    "started_at",
    "finished_at",
    "duration_ms",
    "trigger",
    "reason_code",
    "summary",
    "processed_count",
    "succeeded_count",
    "failed_count",
    "skipped_count",
)
_INSERT_SQL = (
    "INSERT INTO task_execution_history"
    " (task_name, status, error_message, started_at, finished_at, duration_ms, trigger,"
    "  reason_code, summary, processed_count, succeeded_count, failed_count, skipped_count)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)


def spool_path(db_path: str) -> str:
    """补偿 spool 的绝对路径（与数据库同目录）。"""
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), SPOOL_FILENAME)


def _row_values(record: dict[str, Any]) -> tuple[Any, ...]:
    """按 `RECORD_COLUMNS` 顺序取记录值（缺失按 None）。"""
    return tuple(record.get(column) for column in RECORD_COLUMNS)


def _now_iso() -> str:
    """当前 UTC 时间（spool 行的时间戳，便于人工排查）。"""
    return datetime.now(timezone.utc).isoformat()


def insert_execution_record_db(db: Any, record: dict[str, Any]) -> None:
    """用调用方给的 `Database` 连接写入一条执行历史（列顺序由 `RECORD_COLUMNS` 唯一决定）。"""
    columns = ", ".join(RECORD_COLUMNS)
    placeholders = ", ".join("?" for _ in RECORD_COLUMNS)
    db.execute(
        f"INSERT INTO task_execution_history ({columns}) VALUES ({placeholders})",
        _row_values(record),
    )


def insert_execution_record_direct(db_path: str, record: dict[str, Any]) -> bool:
    """用**全新独立连接**直写一条执行历史；失败只记 WARNING 并返回 False。

    为什么绕开 `Database`：`Database.__init__` 会执行 `PRAGMA journal_mode=WAL` 与迁移
    checksum 校验；后台线程 + 网络卷抖动时这条初始化路径可能失败，而一条裸连接
    （busy_timeout 5s）成功率更高，且不依赖任何进程内缓存状态。
    """
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = sqlite3.connect(db_path, timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute(_INSERT_SQL, _row_values(record))
        conn.commit()
        return True
    except Exception as exc:  # noqa: BLE001 — 兜底失败由调用方升级为 spool + ERROR
        logger.warning("direct execution history insert failed: %s", exc)
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception as exc:  # noqa: BLE001 — 关闭失败不影响已提交结果
                logger.warning("close direct connection failed: %s", exc)


def spool_execution_record(db_path: str, record: dict[str, Any]) -> str:
    """把写库失败的记录追加到补偿 spool（JSONL，fsync 后再返回）。

    返回 spool 路径；spool 自身失败返回空串（调用方据此记 ERROR，绝不静默）。
    """
    path = spool_path(db_path)
    line = json.dumps({"spooled_at": _now_iso(), "record": record}, ensure_ascii=False)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return path
    except Exception as exc:  # noqa: BLE001 — spool 失败向上暴露为 ERROR 日志/返回值
        logger.error("execution history spool append failed (%s): %s", path, exc)
        return ""


def _read_all_records(path: str, max_records: int) -> tuple[list[dict[str, Any]], bool]:
    """读取 spool 全部记录，返回 (records, truncated)；坏行跳过并 WARNING。

    `truncated=True` 表示文件记录数超过 `max_records`（只读了前 max_records 条），
    此时调用方**不得重写 spool**（否则会丢未读取的行）。
    """
    records: list[dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                text = line.strip()
                if not text:
                    continue
                if len(records) >= max_records:
                    return records, True
                try:
                    payload = json.loads(text)
                except (TypeError, ValueError) as exc:
                    logger.warning("skip malformed spooled record: %s", exc)
                    continue
                record = payload.get("record") if isinstance(payload, dict) else None
                if isinstance(record, dict):
                    records.append(record)
    except OSError as exc:
        logger.warning("read execution history spool failed (%s): %s", path, exc)
        return [], False
    return records, False


def _rewrite_spool(path: str, records: list[dict[str, Any]]) -> None:
    """重写 spool（保留未补写成功的记录）；写临时文件后原子替换。"""
    if not records:
        try:
            os.remove(path)
        except FileNotFoundError:
            logger.info("execution history spool already removed: %s", path)
            return
        except OSError as exc:
            logger.warning("remove empty execution history spool failed (%s): %s", path, exc)
        return
    tmp_path = path + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            for record in records:
                handle.write(
                    json.dumps({"spooled_at": _now_iso(), "record": record}, ensure_ascii=False) + "\n"
                )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except OSError as exc:
        logger.warning("rewrite execution history spool failed (%s): %s", path, exc)


def flush_execution_record_spool(db_path: str, limit: int = FLUSH_BATCH_LIMIT) -> int:
    """把 spool 里的记录补写回库，返回补写成功数（补写失败的记录保留在 spool）。

    调用点：`write_execution_record` 成功之后（存在 spool 时）与手动回填入口。
    记录数超过 `MAX_FLUSH_RECORDS` 时本次不补写（WARNING），避免异常库上长时间占用。
    """
    path = spool_path(db_path)
    if not os.path.exists(path):
        return 0
    max_records = max(1, int(limit))
    records, truncated = _read_all_records(path, max_records)
    if truncated:
        logger.warning(
            "execution history spool has more than %d record(s), keep file for a later flush", max_records
        )
        return 0
    if not records:
        return 0
    failed: list[dict[str, Any]] = []
    flushed = 0
    for record in records:
        if insert_execution_record_direct(db_path, record):
            flushed += 1
        else:
            failed.append(record)
    _rewrite_spool(path, failed)
    if failed:
        logger.warning(
            "execution history spool flush incomplete: flushed=%d remaining=%d", flushed, len(failed)
        )
    else:
        logger.info("execution history spool flushed: %d record(s)", flushed)
    return flushed


def persist_execution_record(
    record: dict[str, Any], *, db: Any = None, db_path: str = ""
) -> bool:
    """执行历史**唯一写入链**：正常连接 → 独立连接直写 → 补偿 spool（+ ERROR），返回是否落库。

    - `db` 可用时先走调用方连接（`Database.execute` 自带忙等重试）；
    - 失败后若提供 `db_path`：全新独立连接直写（绕开 `Database.__init__`）；
    - 仍失败：追加 spool 并记 ERROR（非静默；spool 可被后续 `flush_execution_record_spool` 补写）；
    - 本次落库成功且存在历史 spool 时，顺手有界补写（自愈）。

    调用方负责内存缓存更新与节流清理（本函数只碰 `task_execution_history`）。
    """
    inserted = False
    if db is not None:
        try:
            insert_execution_record_db(db, record)
            inserted = True
        except Exception as exc:  # noqa: BLE001 — 写库失败后继续兜底链，不向上抛
            logger.warning("write execution record via Database failed: %s", exc)
    if not inserted and db_path:
        if insert_execution_record_direct(db_path, record):
            logger.warning(
                "execution record recovered via direct sqlite connection: %s",
                record.get("task_name"),
            )
            inserted = True
        elif spool_execution_record(db_path, record):
            logger.error(  # 非静默：写库彻底失败时必须 ERROR 留痕 + spool 可追溯
                "task_execution_history write FAILED, record spooled for retry: task=%s status=%s",
                record.get("task_name"),
                record.get("status"),
            )
        else:
            logger.error(
                "task_execution_history write FAILED and spool failed (record lost): task=%s status=%s",
                record.get("task_name"),
                record.get("status"),
            )
    if inserted and db_path and os.path.exists(spool_path(db_path)):
        # 上一次失败留下的补偿记录：本次写库已恢复，顺手有界补写
        try:
            flush_execution_record_spool(db_path)
        except Exception as exc:  # noqa: BLE001 — 补写失败不影响本次记录
            logger.warning("flush execution history spool failed: %s", exc)
    return inserted


__all__ = [
    "FLUSH_BATCH_LIMIT",
    "RECORD_COLUMNS",
    "SPOOL_FILENAME",
    "flush_execution_record_spool",
    "insert_execution_record_db",
    "insert_execution_record_direct",
    "persist_execution_record",
    "spool_execution_record",
    "spool_path",
]
