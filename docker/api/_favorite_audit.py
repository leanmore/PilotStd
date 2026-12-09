# 容器/API/收藏—取消收藏审计（从 favorites.py 拆出，守 G-010）
"""收藏删除/取消的审计写入（B3）。

只依赖 `core.audit`，不感知 HTTP；由 `favorites.remove_favorite` 在 DB 操作后调用。
拆出的原因：B3 给取消收藏补审计后 `favorites.py` 有效行超过 400 警告档。
"""

from __future__ import annotations


def audit_favorite_remove(user_id: int, record_id: int, fav_status: str, mode: str) -> None:
    """写一条 `FAVORITE_REMOVE` 审计（失败不阻断删收藏）。"""
    from pilotstd.core.audit import write_audit

    write_audit(
        action="FAVORITE_REMOVE",
        resource=f"DELETE /api/favorites/{record_id}",
        detail={"record_id": record_id, "status": fav_status, "mode": mode},
        user_id=user_id,
    )
