# 模块：项目/公告—公告记录替换前的导出与审计脚本
"""公告记录替换前的导出与审计（0.274.17 PR5）。

两处 `DELETE FROM announcement_record`（附件后台解析替换、按源站重解析清理旧行）
在删除前必须留下可追溯的旧行快照，本模块提供统一入口：

1. 先把「将被删除的行」完整落盘为数据目录下 `backfills` 子目录里的 `JSON` 文件；
2. 再写一条审计（`ANNOUNCEMENT_REPLACE_EXPORT` / `ANNOUNCEMENT_REPARSE_EXPORT`），
   带条数、`id` 区间、原因、导出文件路径；
3. 任一环节失败 → 抛 `AuditExportError`，调用方**不得执行删除**（旧行保留、错误可见）。

不变量：删除前必须已存在导出文件 + 审计行；本模块只读 `announcement_record`，不建新表。

`write_audit` 本身按设计吞掉异常，所以写后必须回读审计行确认落库——否则「审计失败
但删除照做」这条缺口在线上不可见。
"""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

from pilotstd.core import audit as _audit
from pilotstd.core.config import paths as _config_paths

logger = logging.getLogger(__name__)

# 被替换的记录表：动态表名只允许本文件常量，禁止外部传入（R-009）
ANNOUNCEMENT_RECORD_TABLE = "announcement_record"
# 两类删除场景的审计动作名（与调用点一一对应）
EXPORT_ACTION_REPLACE = "ANNOUNCEMENT_REPLACE_EXPORT"
EXPORT_ACTION_REPARSE = "ANNOUNCEMENT_REPARSE_EXPORT"
# 导出目录：数据目录下的历史回填目录
BACKFILL_EXPORT_SUBDIR = "backfills"

# 文件名安全化：中文公告号会退化为下划线，保留数字/字母/点/横线
_SAFE_TOKEN_RE = re.compile(r"[^0-9A-Za-z_.-]+")
# 文件名里保留的最大标记长度，防止超长公告号撑爆路径
_MAX_TOKEN_LEN = 48


class AuditExportError(RuntimeError):
    """导出或审计落盘失败：调用方必须中止后续删除，保证旧行不丢。"""


def _now_iso() -> str:
    """当前 UTC 时间（ISO 8601，带偏移量）。"""
    return datetime.now(timezone.utc).isoformat()


def _safe_token(value: str) -> str:
    """把公告号等文本压成文件名安全的短标记。"""
    token = _SAFE_TOKEN_RE.sub("_", value or "").strip("._-")
    return token[:_MAX_TOKEN_LEN] or "unknown"


def _write_export_file(payload: dict[str, Any], filename: str) -> str:
    """把快照写入导出目录并返回绝对路径；写入失败抛 `AuditExportError`。

    失败必须上抛而不是降级：调用方据此跳过删除，旧行才是安全的。
    """
    folder = os.path.join(_config_paths.get_data_dir(), BACKFILL_EXPORT_SUBDIR)
    path = os.path.join(folder, filename)
    try:
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
    except (OSError, TypeError, ValueError) as exc:
        raise AuditExportError(f"export write failed: {path}: {exc}") from exc
    return path


def _audit_row_exists(action: str, export_id: str) -> bool:
    """回读审计库确认带 `export_id` 的审计行已落库（`write_audit` 会吞异常）。"""
    from pilotstd.core.db import Database

    try:
        audit_db = Database(_audit.get_db_path())
        try:
            row = audit_db.fetchone(
                "SELECT id FROM audit_logs WHERE action = ? AND detail LIKE ?"
                " ORDER BY id DESC LIMIT 1",
                (action, f"%{export_id}%"),
            )
        finally:
            audit_db.close()
    except Exception as exc:
        raise AuditExportError(f"audit verify failed: action={action}: {exc}") from exc
    return row is not None


def export_records_before_delete(
    db: Any,
    *,
    where_sql: str,
    params: Sequence[Any] = (),
    action: str,
    announce_no: str,
    source_site: str = "",
    reason: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """导出即将被删除的 `announcement_record` 行并写审计，返回导出摘要。

    调用方必须在 `DELETE` 之前同步调用本函数：本函数抛异常即表示「删除不得执行」。
    返回 `{export_id, export_path, count, id_range}`，便于调用方日志/测试断言。
    """
    rows = db.fetchall(
        f"SELECT * FROM {ANNOUNCEMENT_RECORD_TABLE} WHERE {where_sql}", tuple(params)
    )
    ids = [int(row["id"]) for row in rows if row.get("id") is not None]
    id_range: dict[str, Any] = {
        "min": min(ids) if ids else None,
        "max": max(ids) if ids else None,
    }
    export_id = uuid.uuid4().hex
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"{action.lower()}_{_safe_token(announce_no)}_{stamp}_{export_id[:8]}.json"

    payload: dict[str, Any] = {
        "export_id": export_id,
        "action": action,
        "table": ANNOUNCEMENT_RECORD_TABLE,
        "announce_no": announce_no,
        "source_site": source_site,
        "reason": reason,
        "exported_at": _now_iso(),
        "count": len(rows),
        "id_range": id_range,
        "rows": rows,
    }
    if extra:
        payload.update(extra)
    export_path = _write_export_file(payload, filename)

    detail: dict[str, Any] = {
        "export_id": export_id,
        "announce_no": announce_no,
        "source_site": source_site,
        "count": len(rows),
        "range": id_range,
        "reason": reason,
        "export_path": export_path,
    }
    if extra:
        detail.update(extra)
    try:
        _audit.write_audit(action=action, resource=ANNOUNCEMENT_RECORD_TABLE, detail=detail)
    except Exception as exc:
        raise AuditExportError(f"audit write failed: action={action}: {exc}") from exc
    # write_audit 按设计吞异常，返回成功不代表审计行已落库；这里回读不到带 export_id 的审计行就抛 AuditExportError。
    # 调用方据此放弃 DELETE，旧公告行才不会在没有审计凭证时被删。
    if not _audit_row_exists(action, export_id):
        raise AuditExportError(
            f"audit row missing after write: action={action} export_id={export_id}"
        )

    logger.info(
        "announcement record export before delete: action=%s count=%d path=%s",
        action,
        len(rows),
        export_path,
    )
    return {
        "export_id": export_id,
        "export_path": export_path,
        "count": len(rows),
        "id_range": id_range,
    }
