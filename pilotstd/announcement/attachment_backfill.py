"""P2-29：历史公告附件与 announcements.attachment_url 的回填。

只做“文件名 → announce_no”匹配；不移动、不删除、不改 raw_data。
生产默认 dry-run；apply 只 UPDATE announcements.attachment_url。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

AUDIT_ACTION = "ATTACHMENT_URL_BACKFILL"
# 只把可双击/可下载的证据附件算进来；HTML 是正文，不参与 attachment_url。
_ATTACHMENT_SUFFIXES = (
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".wps", ".et", ".ppt", ".pptx",
    ".zip", ".rar", ".7z", ".txt", ".csv", ".jpg", ".png",
)


def build_plan(db: Any, root: str) -> dict[str, Any]:
    """扫描附件文件并按 announce_no 匹配公告；返回明细和计数。"""
    # 匹配键是文件名去扩展名；同一 announce_no 多行时不猜，放 ambiguous 清单。
    base = Path(root)
    items: list[dict[str, Any]] = []
    unmatched: list[str] = []
    ambiguous: list[str] = []
    if not base.is_dir():
        return {"root": str(base), "items": [], "unmatched": [], "ambiguous": [], "counts": {
            "total": 0, "matched": 0, "unmatched": 0, "ambiguous": 0, "planned_updates": 0
        }}
    for dirpath, _dirnames, filenames in os.walk(base):
        for name in filenames:
            path = Path(dirpath) / name
            if path.suffix.lower() not in _ATTACHMENT_SUFFIXES:
                continue
            rel = os.path.relpath(str(path), str(base)).replace("\\", "/")
            announce_no = path.stem
            rows = db.fetchall(
                "SELECT id FROM announcements WHERE TRIM(announce_no)=? "
                "AND (attachment_url IS NULL OR attachment_url='')",
                (announce_no,),
            )
            if len(rows) == 1:
                items.append({"id": int(rows[0]["id"]), "announce_no": announce_no, "attachment_url": rel})
            elif len(rows) == 0:
                unmatched.append(rel)
            else:
                ambiguous.append(rel)
    counts = {
        "total": len(items) + len(unmatched) + len(ambiguous),
        "matched": len(items),
        "unmatched": len(unmatched),
        "ambiguous": len(ambiguous),
        "planned_updates": len(items),
    }
    return {"root": str(base), "items": items, "unmatched": unmatched, "ambiguous": ambiguous, "counts": counts}


def apply_plan(db: Any, plan: dict[str, Any], *, user_id: int | None = None) -> dict[str, Any]:
    """只 UPDATE attachment_url；审计 detail 含匹配/未匹配计数，不建新表。"""
    # 并发下可能已被别的任务回填：WHERE 仍要求 attachment_url 为空，rowcount 只算本次真更新。
    items = plan.get("items") or []
    updated = 0
    for item in items:
        updated += db.execute(
            "UPDATE announcements SET attachment_url=? WHERE id=? AND (attachment_url IS NULL OR attachment_url='')",
            (item["attachment_url"], int(item["id"])),
        ).rowcount
    detail = {"counts": plan.get("counts", {}), "updated": updated, "unmatched": plan.get("unmatched", [])[:50]}
    cur = db.execute(
        "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
        (user_id, AUDIT_ACTION, "core://announcement/attachment-url-backfill", json.dumps(detail, ensure_ascii=False)),
    )
    return {"updated": updated, "audit_log_id": int(cur.lastrowid or 0), "counts": plan.get("counts", {})}


__all__ = ["AUDIT_ACTION", "apply_plan", "build_plan"]
