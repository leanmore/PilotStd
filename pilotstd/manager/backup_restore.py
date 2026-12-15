# 模块：管理器/备份运维—生产备份恢复执行（P2-24）
"""生产库恢复入口：预检 → 备份当前库 → 恢复 → 完整性校验 → 审计；失败回滚旧库。

安全边界：只接受 `backups/` 内单层 `.bak`/`.db`；恢复前强制安全备份
`backups/pilotstd_prerestore_<时间>.bak`；先把候选恢复到临时文件并校验，通过后才写入
当前库；写入/校验/审计失败用安全备份回滚。审计写在恢复后的库（写在旧库会被覆盖）。
热恢复用 SQLite 在线备份 API 写入当前库连接，避免直接替换文件导致连接指向旧 inode。
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import tempfile
import threading
import time
from datetime import datetime
from typing import Any

from pilotstd.core.audit import write_audit
from pilotstd.core.db import Database

from .backup_drill import CRITICAL_TABLES, _connect_readonly, _integrity_check, _restore_backup, probe_metadata
from .backup_paths import get_backup_dir
from .backup_restore_common import (
    AUDIT_FAILED,
    AUDIT_OK,
    AUDIT_RESOURCE,
    AUDIT_ROLLBACK,
    PLAN_TOKEN_TTL_SECONDS,
    SAFETY_PREFIX,
    RestoreError,
)
from .backup_restore_preflight import list_restore_points, preflight

logger = logging.getLogger(__name__)

# 进程内单飞锁：同一时刻只允许一个恢复入口执行
_restore_lock = threading.Lock()
# 一次性恢复令牌：dry-run 签发，apply 消费，绑定备份名与计划哈希
_tokens: dict[str, dict[str, Any]] = {}
_token_lock = threading.Lock()


def issue_restore_token(report: dict[str, Any]) -> str:
    """为通过的预检签发一次性令牌（绑定备份名与计划哈希）。"""
    # 预检未通过不签发；令牌内容不含密钥，只存内存
    if not report.get("ok"):
        raise RestoreError("preflight_failed", str(report.get("reason") or "preflight not ok"))
    token = f"restore_{int(time.time())}_{os.urandom(12).hex()}"
    record = {
        "plan_hash": str(report.get("plan_hash") or ""),
        "backup_name": str(report.get("backup_name") or ""),
        "expires_at": time.monotonic() + PLAN_TOKEN_TTL_SECONDS,
    }
    with _token_lock:
        _tokens[token] = record
    return token


def consume_restore_token(token: str, backup_name: str) -> dict[str, Any]:
    """校验并消费一次性令牌；不匹配/过期/重复使用抛 RestoreError。"""
    # 取出即删除：一次性语义，失败也要重新 dry-run
    with _token_lock:
        record = _tokens.pop(token or "", None)
    if record is None:
        raise RestoreError("plan_token_invalid", "unknown, expired or already used plan_token")
    if record["expires_at"] <= time.monotonic():
        raise RestoreError("plan_token_expired", "plan_token expired, run dry-run again")
    if record["backup_name"] != backup_name:
        raise RestoreError("plan_token_mismatch", "plan_token belongs to another backup")
    return record


def _safety_backup_path(db_path: str) -> str:
    """安全备份路径：`backups/pilotstd_prerestore_<时间>[_n].bak`（不覆盖已有）。"""
    # 同一秒内重复调用时追加序号，绝不覆盖既有安全备份
    backup_dir = get_backup_dir(db_path)
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(backup_dir, f"{SAFETY_PREFIX}{stamp}.bak")
    index = 1
    while os.path.exists(path):
        path = os.path.join(backup_dir, f"{SAFETY_PREFIX}{stamp}_{index}.bak")
        index += 1
    return path


def _verify_file(path: str, expected_version: int | None = None) -> tuple[bool, str, dict[str, Any]]:
    """校验一个 SQLite 文件：完整性、关键表、可选应用 schema 版本。"""
    # 完整性优先：坏文件直接返回，不再探测元数据
    integrity = _integrity_check(path)
    if integrity.strip() != "ok":
        return False, "integrity_check_failed", {"integrity": integrity[:300]}
    try:
        meta = probe_metadata(path)
    except (sqlite3.DatabaseError, OSError) as exc:
        return False, "unreadable", {"error": str(exc)}
    missing = [table for table in CRITICAL_TABLES if table not in meta["tables"]]
    if missing:
        return False, "missing_tables", {"missing": missing}
    actual_schema = int(meta.get("schema_version", meta["user_version"]))
    if expected_version is not None and actual_schema != expected_version:
        return (
            False,
            "schema_version_mismatch",
            {"version": actual_schema, "expected": expected_version},
        )
    return True, "", meta


def _restore_into_live(source_path: str, db_path: str) -> None:
    """用 SQLite 在线备份 API 把 source（已校验）写入当前库连接；锁冲突重试少量次数。"""
    # 写入的是当前库连接而不是替换文件，避免运行中连接指向旧 inode
    last_error = ""
    for attempt in range(3):
        src = _connect_readonly(source_path)
        dst = sqlite3.connect(db_path, timeout=30)
        try:
            dst.execute("PRAGMA busy_timeout=30000")
            src.backup(dst)
            dst.commit()
            return
        except sqlite3.OperationalError as exc:
            last_error = str(exc)
            if "locked" in last_error.lower() and attempt < 2:
                time.sleep(0.2)
                continue
            raise RestoreError("restore_failed", last_error) from exc
        except (sqlite3.DatabaseError, OSError) as exc:
            raise RestoreError("restore_failed", str(exc)) from exc
        finally:
            dst.close()
            src.close()
    raise RestoreError("restore_failed", last_error or "locked")


def _rollback(safety_backup: str, db_path: str, expected_version: int) -> None:
    """用恢复前安全备份写回当前库并校验；失败抛 RestoreError。"""
    # 回滚也必须校验，回滚失败由上层写审计并上报
    _restore_into_live(safety_backup, db_path)
    ok, reason, detail = _verify_file(db_path, expected_version)
    if not ok:
        raise RestoreError("rollback_failed", f"{reason}: {detail}")


def _write_restore_audit(
    db_path: str, audit_db: Any, action: str, detail: dict[str, Any], user_id: int | None
) -> int:
    """写入恢复审计；默认新开连接，失败向上抛由调用方决定回滚。"""
    # 生产由 API 传入 manager 的 db；测试/离线可省略由本函数自建连接
    own = audit_db is None
    db = audit_db if audit_db is not None else Database(db_path)
    try:
        return int(
            write_audit(
                action=action,
                resource=AUDIT_RESOURCE,
                detail=detail,
                user_id=user_id,
                db=db,
                strict=True,
            )
            or 0
        )
    finally:
        if own:
            db.close_all()


def _safe_audit(
    db_path: str, audit_db: Any, action: str, detail: dict[str, Any], user_id: int | None
) -> int:
    """失败路径的审计：写不进去只留 ERROR，不覆盖原始错误。"""
    # 失败路径的审计失败不能覆盖主错误，只记录 ERROR
    try:
        return _write_restore_audit(db_path, audit_db, action, detail, user_id)
    except Exception as exc:  # noqa: BLE001 - 失败路径审计不得掩盖原始异常
        # i18n-allow: 内部运维日志
        logger.error("备份恢复审计写入失败: action=%s (%s)", action, exc)
        return 0


def _failure(
    db_path: str,
    audit_db: Any,
    base_detail: dict[str, Any],
    user_id: int | None,
    safety_backup: str,
    expected_version: int,
    error: str,
    *,
    rollback: bool,
    reason: str,
) -> None:
    """失败收口：必要时回滚，并写 FAILED/ROLLBACK 审计。"""
    # 回滚结果写进审计；回滚失败时保留安全备份路径供人工处理
    rollback_error = ""
    if rollback:
        try:
            _rollback(safety_backup, db_path, expected_version)
        except Exception as exc:  # noqa: BLE001 - 回滚失败要记录而不是掩盖主错误
            rollback_error = str(exc)
    _safe_audit(
        db_path,
        audit_db,
        AUDIT_FAILED,
        {**base_detail, "error": error, "rollback_error": rollback_error},
        user_id,
    )
    if rollback and not rollback_error:
        _safe_audit(
            db_path, audit_db, AUDIT_ROLLBACK, {**base_detail, "reason": reason}, user_id
        )


def _prepare_safety_backup(db_path: str, expected_version: int) -> str:
    """恢复前强制备份当前库并校验；失败抛 RestoreError。"""
    # 先备份再动当前库；安全备份本身不可用时恢复立即中止
    path = _safety_backup_path(db_path)
    _restore_backup(db_path, path)
    ok, reason, detail = _verify_file(path, expected_version)
    if not ok:
        raise RestoreError("safety_backup_invalid", f"{reason}: {detail}")
    return path


def _prepare_restored(backup_path: str, restored_path: str, expected_version: int) -> None:
    """把候选备份恢复到临时文件并校验；失败抛 RestoreError。"""
    # 临时文件校验成功前绝不写入当前库
    _restore_backup(backup_path, restored_path)
    ok, reason, detail = _verify_file(restored_path, expected_version)
    if not ok:
        raise RestoreError("restored_invalid", f"{reason}: {detail}")


def _finish_restore(
    db_path: str,
    audit_db: Any,
    base_detail: dict[str, Any],
    user_id: int | None,
    safety_backup: str,
    expected_version: int,
    detail: dict[str, Any],
    started: float,
) -> dict[str, Any]:
    """写成功审计并返回结果；审计失败触发回滚。"""
    # 成功审计必须落在恢复后的库里，因此放在所有校验之后
    try:
        audit_id = _write_restore_audit(
            db_path,
            audit_db,
            AUDIT_OK,
            {**base_detail, "restored_tables": detail.get("table_count", 0)},
            user_id,
        )
    except Exception as exc:  # noqa: BLE001 - 审计失败视为恢复失败并回滚
        _failure(
            db_path, audit_db, base_detail, user_id, safety_backup, expected_version,
            f"audit_failed: {exc}", rollback=True, reason="audit_failed",
        )
        raise RestoreError("audit_failed", str(exc)) from exc
    return {
        "ok": True,
        "backup_name": base_detail["backup_file"],
        "safety_backup": safety_backup,
        "schema_version": expected_version,
        "audit_id": audit_id,
        "duration_ms": int((time.monotonic() - started) * 1000),
    }


def restore_backup(
    db_path: str,
    backup_name: str,
    *,
    audit_db: Any = None,
    user_id: int | None = None,
    preflight_report: dict[str, Any] | None = None,
    extra_detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """执行一次恢复。预检失败/并发恢复/恢复或校验失败均抛 RestoreError。"""
    # 单飞锁非阻塞：已有恢复在跑直接拒绝，避免两个恢复互相覆盖
    if not _restore_lock.acquire(blocking=False):
        raise RestoreError("restore_in_progress", "another restore is running")
    try:
        report = preflight_report or preflight(db_path, backup_name)
        if not report.get("ok"):
            raise RestoreError("preflight_failed", str(report.get("reason") or "preflight not ok"))
        backup_path = str(report["backup"]["path"])
        expected_version = int(report["backup"].get("schema_version", report["backup"]["user_version"]))
        base_detail = {
            "backup_file": backup_name,
            "backup_sha256": report["backup"].get("sha256", ""),
            "schema_version": expected_version,
            "from_ip": (extra_detail or {}).get("from_ip", ""),
        }
        started = time.monotonic()
        # 第一段：强制备份当前库；失败立即收口（尚未改动当前库）
        try:
            safety_backup = _prepare_safety_backup(db_path, expected_version)
        except Exception as exc:  # noqa: BLE001 - 恢复入口边界
            _failure(
                db_path, audit_db, base_detail, user_id, "", expected_version, str(exc),
                rollback=False, reason="safety_backup_failed",
            )
            if isinstance(exc, RestoreError):
                raise
            raise RestoreError("backup_failed", str(exc)) from exc
        base_detail["safety_backup"] = safety_backup
        temp_dir = tempfile.mkdtemp(prefix="pilotstd_restore_")
        try:
            # 第二段：候选备份先恢复并校验临时文件
            restored_path = os.path.join(temp_dir, "restored.db")
            try:
                _prepare_restored(backup_path, restored_path, expected_version)
            except Exception as exc:  # noqa: BLE001
                _failure(
                    db_path, audit_db, base_detail, user_id, safety_backup, expected_version,
                    str(exc), rollback=False, reason="restored_invalid",
                )
                if isinstance(exc, RestoreError):
                    raise
                raise RestoreError("restore_temp_failed", str(exc)) from exc
            # 第三段：写入当前库；失败用安全备份回滚
            try:
                _restore_into_live(restored_path, db_path)
            except Exception as exc:  # noqa: BLE001
                _failure(
                    db_path, audit_db, base_detail, user_id, safety_backup, expected_version,
                    str(exc), rollback=True, reason="restore_live_failed",
                )
                raise RestoreError("restore_failed", str(exc)) from exc
            # 第四段：恢复后校验当前库；失败回滚
            ok, reason, detail = _verify_file(db_path, expected_version)
            if not ok:
                _failure(
                    db_path, audit_db, base_detail, user_id, safety_backup, expected_version,
                    f"verify_live_failed: {reason}: {detail}", rollback=True, reason="verify_live_failed",
                )
                raise RestoreError("verify_failed", f"{reason}: {detail}")
            # 第五段：写成功审计（写不进则回滚）
            return _finish_restore(
                db_path, audit_db, base_detail, user_id, safety_backup, expected_version,
                detail, started,
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
    finally:
        _restore_lock.release()


__all__ = [
    "AUDIT_FAILED",
    "AUDIT_OK",
    "AUDIT_ROLLBACK",
    "PLAN_TOKEN_TTL_SECONDS",
    "RestoreError",
    "consume_restore_token",
    "issue_restore_token",
    "list_restore_points",
    "preflight",
    "restore_backup",
]
