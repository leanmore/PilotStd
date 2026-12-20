"""WG-11 公告统计/对账：只读本机公告表，复用现有声明条数对账口径，不抓取/不修复。"""

from __future__ import annotations

from datetime import date
from typing import Any

from pilotstd.announce.local_management import resolve_parse_status
from pilotstd.announcement.reconcile import find_announcement_count_mismatches


# 只读本机公告头与记录聚合，四项展示值与来源分布同一查询快照。
def announcement_overview(db_or_service: Any, *, today: str | date | None = None) -> dict[str, Any]:
    """本机公告概览：头数/标准记录/已匹配/今日新增、来源分布、有效解析状态与最近更新时间。"""
    db = getattr(db_or_service, "db", db_or_service)
    day = today.isoformat() if isinstance(today, date) else (str(today) if today else date.today().isoformat())
    summary = db.fetchone(
        "SELECT COUNT(*) AS total_records, COALESCE(SUM(CASE WHEN matched=1 THEN 1 ELSE 0 END),0) AS matched_records "
        "FROM announcement_record"
    )
    today_row = db.fetchone("SELECT COUNT(*) AS c FROM announcement_record WHERE date(fetched_at)=?", (day,))
    latest = db.fetchone("SELECT COALESCE(MAX(updated_at),'') AS ts FROM announcements")
    headers = db.fetchall(
        "SELECT a.id,a.source_site,a.parse_status,"
        "(SELECT COUNT(*) FROM announcement_record r WHERE r.announcement_id=a.id OR "
        "((r.announcement_id IS NULL OR r.announcement_id=0) AND TRIM(r.announce_no)=TRIM(a.announce_no) "
        "AND r.source_site=a.source_site)) AS record_count FROM announcements a"
    )
    record_sources = db.fetchall("SELECT source_site,COUNT(*) AS c FROM announcement_record GROUP BY source_site")
    by_parse = {"completed": 0, "pending": 0, "failed": 0}
    by_source: dict[str, dict[str, int]] = {
        "announcement_gb": {"announcements": 0, "standards": 0},
        "announcement_hb": {"announcements": 0, "standards": 0},
        "announcement_db": {"announcements": 0, "standards": 0},
    }
    # 逐公告头统计来源公告数与有效解析状态，零明细仍计入待解析或失败。
    for row in headers:
        source = str(row["source_site"] or "")
        bucket = by_source.setdefault(source, {"announcements": 0, "standards": 0})
        bucket["announcements"] += 1
        effective = resolve_parse_status(row["parse_status"], int(row["record_count"] or 0))
        by_parse[effective] = by_parse.get(effective, 0) + 1
    for row in record_sources:
        source = str(row["source_site"] or "")
        by_source.setdefault(source, {"announcements": 0, "standards": 0})["standards"] = int(row["c"] or 0)
    return {
        "total_announcements": len(headers),
        "total_records": int(summary["total_records"] or 0) if summary else 0,
        "matched_records": int(summary["matched_records"] or 0) if summary else 0,
        "today_new_records": int(today_row["c"] or 0) if today_row else 0,
        "by_source": by_source,
        "by_parse_status": by_parse,
        "latest_updated_at": str(latest["ts"] or "") if latest else "",
        "today": day,
    }


# 对账只复用现有声明实际差异；覆盖数单独查，绝不能把无声明组当已对平。
def announcement_reconcile(db_or_service: Any) -> dict[str, Any]:
    """声明/实际不一致 + checked/unchecked 覆盖；没有声明的组绝不算已对平或差异。"""
    db = getattr(db_or_service, "db", db_or_service)
    mismatches = find_announcement_count_mismatches(db)
    coverage = db.fetchone(
        "SELECT COUNT(*) AS total_groups, COALESCE(SUM(CASE WHEN declared IS NOT NULL THEN 1 ELSE 0 END),0) AS checked "
        "FROM (SELECT MAX(standard_count) AS declared FROM announcement_record WHERE announce_no IS NOT NULL "
        "AND TRIM(announce_no)!='' GROUP BY source_site,TRIM(announce_no))"
    )
    total_groups = int(coverage["total_groups"] or 0) if coverage else 0
    checked = int(coverage["checked"] or 0) if coverage else 0
    return {
        "items": mismatches,
        "total": len(mismatches),
        "checked_groups": checked,
        "unchecked_groups": max(total_groups - checked, 0),
    }
