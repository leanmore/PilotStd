"""WG-09 本机仪表盘纯聚合：只调用WG-11/10/07/06只读口径，不访问网络、不写库。"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace
from typing import Any

from pilotstd.announce.local_stats import announcement_overview, announcement_reconcile
from pilotstd.core.time_utils import iso_now
from pilotstd.download.local_queue_view import download_queue_summary
from pilotstd.manager.standard_service import StandardService
from pilotstd.manager.standard_stats import four_status_counts
from pilotstd.query.local_history import list_local_query_history


# 纯只读聚合各既有服务口径；读取异常原样抛出，供界面报错而不是显示假零。
def get_dashboard_snapshot(
    db_or_service: Any, *, today: str | date | None = None, now: str | datetime | None = None
) -> dict[str, Any]:
    """生成本机快照；读取失败向上抛不伪装为0，各计数直接复用各自服务唯一口径。"""
    db = getattr(db_or_service, "db", db_or_service)
    standards = getattr(db_or_service, "standard_service", None) or StandardService(SimpleNamespace(db=db))
    four = four_status_counts(standards.get_stats())
    overview = announcement_overview(db, today=today)
    reconciliation = announcement_reconcile(db)
    downloads = download_queue_summary(db)
    history = list_local_query_history(db, page=1, page_size=1)
    fav = db.fetchone("SELECT COUNT(*) AS c FROM win_announcement_favorites")
    generated = now.isoformat() if isinstance(now, datetime) else (str(now) if now else iso_now())
    return {
        "generated_at": generated,
        "standards": {**four, "total": sum(four.values())},
        "announcements": {
            **overview,
            "mismatch_total": reconciliation["total"],
            "checked_groups": reconciliation["checked_groups"],
            "unchecked_groups": reconciliation["unchecked_groups"],
        },
        "downloads": downloads,
        "activity": {
            "query_history_total": history["total"],
            "last_query_at": history["items"][0]["queried_at"] if history["items"] else "",
            "favorites_count": int(fav["c"] or 0) if fav else 0,
        },
    }
