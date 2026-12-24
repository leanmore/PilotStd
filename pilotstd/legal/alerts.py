"""法规来源告警台账：熔断、降级、恢复与 reconcile 异常的统一留痕入口。"""

# 约定：
# 一、告警持久化到 legal_source_alert，不依赖 UI 是否打开；同时输出 warning 日志。
# 二、熔断告警优先，可用于抑制“超 1.5×周期无成功 reconcile”告警。
# 三、告警不改变抓取层可用性；可用性仍由 freshness 的 usable_until/generation 决定。

from __future__ import annotations

import json
import logging
from typing import Any

from .repository import now_iso

_logger = logging.getLogger(__name__)


def record_alert(
    db: Any,
    source_site: str,
    kind: str,
    message: str,
    *,
    now: str | None = None,
    payload: dict[str, Any] | None = None,
) -> int:
    """写一条开放告警；返回 id。告警不自动关闭，恢复/人工处理才 resolve。"""
    stamp = now or now_iso()
    cur = db.execute(
        "INSERT INTO legal_source_alert (source_site, kind, message, payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
        (source_site, kind, str(message)[:2000], json.dumps(payload or {}, ensure_ascii=False), stamp),
    )
    # 内部运维告警日志：保留足够上下文，便于人工快速定位来源与类型。
    _logger.warning("legal source alert source=%s kind=%s message=%s", source_site, kind, message)
    return int(cur.lastrowid)


def list_alerts(
    db: Any, source_site: str | None = None, *, unresolved_only: bool = False, limit: int = 50
) -> list[dict[str, Any]]:
    """按 id 倒序读告警；可选只看开放告警。"""
    sql = "SELECT * FROM legal_source_alert WHERE 1=1"
    params: list[Any] = []
    if source_site:
        sql += " AND source_site=?"
        params.append(source_site)
    if unresolved_only:
        sql += " AND resolved_at=''"
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, int(limit)))
    return [dict(r) for r in db.fetchall(sql, tuple(params))]


def has_open_alert(db: Any, source_site: str, kind: str) -> bool:
    """是否存在未关闭的指定类型告警（用于熔断优先后抑制过期提醒）。"""
    row = db.fetchone(
        "SELECT 1 AS x FROM legal_source_alert WHERE source_site=? AND kind=? AND resolved_at='' LIMIT 1",
        (source_site, kind),
    )
    return row is not None


def resolve_alerts(db: Any, source_site: str, *, kind: str | None = None, now: str | None = None) -> int:
    """关闭某来源告警（可限定类型）；返回关闭条数。"""
    stamp = now or now_iso()
    if kind:
        cur = db.execute(
            "UPDATE legal_source_alert SET resolved_at=? WHERE source_site=? AND kind=? AND resolved_at=''",
            (stamp, source_site, kind),
        )
    else:
        cur = db.execute(
            "UPDATE legal_source_alert SET resolved_at=? WHERE source_site=? AND resolved_at=''",
            (stamp, source_site),
        )
    return int(cur.rowcount or 0)
