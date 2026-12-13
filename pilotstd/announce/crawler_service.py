# 模块：项目//爬取_服务脚本
"""公告爬取服务 — 编排 AnnounceEngine + checkpoint + 持久化。

check_all: 遍历 gb/hb/db 适配器增量抓取，写 checkpoint。
check_filtered: 按 types 过滤的变体，供 CLI 调用。
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from typing import Any

from pilotstd.announce._replace_export import (
    EXPORT_ACTION_REPARSE,
    export_records_before_delete,
)
from pilotstd.announcement.adapters import SamrDbCrawler, SamrGbCrawler, SamrHbCrawler
from pilotstd.announcement.engine import AnnounceEngine
from pilotstd.announcement.matcher import AnnouncementMatcher
from pilotstd.core.audit import write_audit
from pilotstd.core.config import get_data_dir
from pilotstd.core.time_utils import iso_now

logger = logging.getLogger(__name__)


def _audit_reparse(announce_no: str, source_site: str, records: int, stale_ids: list[int]) -> None:
    """重解析/ stale 清理审计（V2-03/V2-04）；审计失败不阻断主流程。"""
    try:
        if stale_ids:
            write_audit(
                action="ANNOUNCEMENT_STALE_CLEANUP",
                resource="announcement_record",
                detail={"announce_no": announce_no, "source_site": source_site,
                        "removed": len(stale_ids), "ids": stale_ids[:100]},
            )
        write_audit(
            action="ANNOUNCEMENT_REPARSE",
            resource="announcement_record",
            detail={"announce_no": announce_no, "source_site": source_site, "records": records},
        )
    except Exception:
        logger.warning("公告重解析审计失败", exc_info=True)  # i18n-allow: 内部日志

_STD_TYPE_DISPLAY: dict[str, str] = {
    "gb": "national",
    "hb": "industry",
    "db": "local",
}


def build_fetch_summary(adapter_results: list[dict[str, Any]]) -> dict[str, Any]:
    """构建各适配器抓取摘要数据（提取自旧 Mixin 类）。"""
    from datetime import timezone

    return {
        "fetch_time": datetime.now(timezone.utc).isoformat(),
        "adapters": adapter_results,
        "total_count": sum(a["count"] for a in adapter_results),
        "has_error": any(a["status"] == "error" for a in adapter_results),
    }


def query_announcement_stats(db: Any, since: str) -> dict[str, int]:
    """查询自 since 起新增公告的分类统计（公告数/标准数，按国标/行标/地标分组）。

    口径：公告数 = COUNT(DISTINCT announce_no)，标准数 = COUNT(*)，
    严禁使用 SUM(standard_count)——同一公告的多条记录共享该值，SUM 会产生 N² 膨胀。
    查询失败（如表不存在）时返回全 0 统计，不阻断抓取流程。
    """
    stats: dict[str, int] = {
        "total_announcements": 0,
        "total_standards": 0,
        "gb_count": 0,
        "hb_count": 0,
        "db_count": 0,
        "gb_standards": 0,
        "hb_standards": 0,
        "db_standards": 0,
    }
    sql = (
        "SELECT source_site,"
        " COUNT(DISTINCT announce_no) AS ann_cnt, COUNT(*) AS std_cnt "
        "FROM announcement_record WHERE fetched_at >= ? GROUP BY source_site"
    )

    def _val(row: Any, key: str, idx: int) -> int:
        """兼容 dict 行与 sqlite3 tuple 行取值。"""
        try:
            return row[key] or 0
        except (KeyError, IndexError, TypeError):
            return row[idx] if len(row) > idx else 0

    try:
        if hasattr(db, "fetchall"):
            rows = db.fetchall(sql, (since,))
        else:
            rows = db.execute(sql, (since,)).fetchall()
        for r in rows or []:
            ann_cnt = _val(r, "ann_cnt", 1)
            std_cnt = _val(r, "std_cnt", 2)
            source = _val(r, "source_site", 0)
            if source == "announcement_gb":
                stats["gb_count"] = ann_cnt
                stats["gb_standards"] = std_cnt
            elif source == "announcement_hb":
                stats["hb_count"] = ann_cnt
                stats["hb_standards"] = std_cnt
            elif source == "announcement_db":
                stats["db_count"] = ann_cnt
                stats["db_standards"] = std_cnt
            stats["total_announcements"] += ann_cnt
            stats["total_standards"] += std_cnt
    except Exception:
        return stats
    return stats


class AnnounceCrawler:
    """公告抓取服务：增量检查 + 类型过滤。"""

    def __init__(self, file_index: Any, persistence: Any, ocr_config: dict | None = None):
        self._file_index = file_index
        self._persistence = persistence
        self._ocr_config = ocr_config
        self._engine: AnnounceEngine | None = None
        self._ocr_provider: Any = None

    @property
    def engine(self) -> AnnounceEngine:
        if self._engine is None:
            adapters = [SamrGbCrawler(), SamrHbCrawler(), SamrDbCrawler()]
            matcher = AnnouncementMatcher(self._file_index._db)
            self._engine = AnnounceEngine(adapters=adapters, matcher=matcher)
        return self._engine

    def _get_ocr_provider(self) -> Any:
        """懒加载 OCR provider，首次调用时从 _ocr_config 创建。"""
        if self._ocr_provider is None and self._ocr_config:
            from pilotstd.announcement.ocr import create_ocr_provider

            self._ocr_provider = create_ocr_provider(self._ocr_config)
        return self._ocr_provider

    # ── 主入口 ──────────────────────────────────────────────

    def reparse_from_source(self, announce_no: str, source_site: str = "") -> dict[str, Any]:
        """按公告号 + 来源重新抓取详情并替换记录。

        同一 announce_no/PID 可能同时出现在 HB/DB/GB 端点，不能只按公告号定位；
        `source_site` 为空时保留旧调用兼容，但多来源冲突会拒绝执行。
        """
        db = self._file_index._db
        ann = db.fetchone(
            "SELECT id, pid, announce_no, title, publish_date, source_site"
            " FROM announcements WHERE TRIM(announce_no) = ? AND (? = '' OR source_site = ?)",
            (announce_no, source_site, source_site),
        )
        if not ann:
            raise ValueError("announcement not found")
        source_site = str(ann["source_site"] or "")
        adapter = next((a for a in self.engine.adapters if a.source_site == source_site), None)
        if adapter is None:
            raise ValueError(f"unknown announcement source: {source_site}")
        payload = {
            "pid": ann["pid"],
            "code": ann["announce_no"],
            "title": ann["title"] or "",
            "notice_date": ann["publish_date"] or "",
        }
        items = adapter._process_one_detail(payload, self._get_ocr_provider(), lambda pid: None)
        if not items:
            raise ValueError("reparse produced no records")

        # 先**原地 `upsert`** 再清理旧行：直接 DELETE 会撞 `user_favorites.record_id` 等外键
        # （2026-11-03 线上 `reparse` 30 号实测 `FOREIGN KEY constraint failed`）。
        # `upsert` 命中唯一键时保留 `rowid`，收藏引用不会断。
        cutoff = iso_now()
        self.engine.matcher.match_and_update(
            items,
            source_site=source_site,
            standard_category=adapter.standard_category,
            update_existing=True,
        )

        # 清理两类旧行：①本次未解析出来的（源站删条目 / PID 变更残留）；
        # ②**本次未写入**的旧版本行（fetched_at < `cutoff`）——历史解析缺 `language` 等字段时
        # 会产生“同号不同键”的残留，重复行会让 `reconcile` 永久对不上（2026-11-04 线上 8 号实测）。
        # 被收藏、下载记录或提醒引用的行**保留**并告警——删掉会让用户收藏变成悬空外键。
        from pilotstd.announcement.parser import normalize_std_code

        keep_codes = sorted({normalize_std_code(str(i.get("std_code", ""))) for i in items})
        placeholders = ",".join("?" for _ in keep_codes)
        referenced = (
            "SELECT record_id FROM user_favorites WHERE record_id IS NOT NULL"
            " UNION SELECT record_id FROM favorite_downloads WHERE record_id IS NOT NULL"
            " UNION SELECT record_id FROM date_reminder_log WHERE record_id IS NOT NULL"
        )
        stale_where = (
            " WHERE source_site=? AND (pid=? OR TRIM(announce_no)=?)"
            f"   AND (standard_number NOT IN ({placeholders}) OR COALESCE(fetched_at,'') < ?)"
        )
        params: list[Any] = [source_site, ann["pid"], announce_no, *keep_codes, cutoff]
        stale = db.fetchall(
            "SELECT id FROM announcement_record" + stale_where + f" AND id NOT IN ({referenced})",
            tuple(params),
        )
        stale_ids: list[int] = []
        if stale:
            ids = [r["id"] for r in stale]
            stale_ids = ids
            # 删除前先导出旧行并写审计；失败即抛错，下面的删除不会执行（PR5 删除留痕）
            export_records_before_delete(
                db,
                where_sql=f"id IN ({','.join('?' for _ in ids)})",
                params=tuple(ids),
                action=EXPORT_ACTION_REPARSE,
                announce_no=announce_no,
                source_site=source_site,
                reason="reparse_stale_cleanup",
            )
            db.executemany("DELETE FROM announcement_record WHERE id=?", [(i,) for i in ids])
            logger.info("reparse 清理旧记录: announce=%s removed=%d", announce_no, len(ids))  # i18n-allow: 内部日志
        blocked = db.fetchone(
            "SELECT COUNT(*) AS c FROM announcement_record" + stale_where + f" AND id IN ({referenced})",
            tuple(params),
        )
        if blocked and blocked["c"]:
            logger.warning(
                # i18n-allow: 内部日志
                "reparse 有 %d 条旧记录被收藏/提醒引用，已保留: announce=%s", blocked["c"], announce_no
            )

        db.execute(
            "UPDATE announcements SET parse_status='completed', updated_at=? WHERE TRIM(announce_no)=?",
            (iso_now(), announce_no),
        )
        _audit_reparse(announce_no, source_site, len(items), stale_ids)
        return {"status": "reparsed", "announce_no": announce_no, "records": len(items)}

    def check_all(self, adapter_name: str = "", lookback_days: int = 0) -> dict[str, Any]:
        """对 gb/hb/db 适配器执行全量公告检查，返回摘要数据。"""

        # 记录抓取开始时刻，用于查询本次窗口新增公告的分类统计
        check_start = iso_now()
        # 确保各类型输出目录存在
        data_dir = get_data_dir()
        for std_type in ("gb", "hb", "db"):
            os.makedirs(os.path.join(data_dir, "announcements", std_type), exist_ok=True)

        engine = self.engine
        ocr = self._get_ocr_provider()
        total_matched = 0
        total_updated = 0
        adapter_results: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []

        for adapter in engine.adapters:
            if adapter_name and adapter.standard_type != adapter_name:
                continue
            # 读取实现增量抓取
            since = self._persistence.get_checkpoint(adapter.source_site) or ""
            # 定时抓取多回看几天：覆盖晚发布/停机期间漏掉的公告；重复记录由入库去重。
            if since and lookback_days > 0:
                try:
                    since = (
                        datetime.fromisoformat(since[:10]) - timedelta(days=lookback_days)
                    ).date().isoformat()
                except (ValueError, TypeError) as exc:
                    logger.warning("公告 checkpoint 回看日期解析失败: %s", exc)  # i18n-allow: 内部运维日志

            result = engine.check_one(adapter.standard_type, since_date=since, ocr_provider=ocr)
            if "error" in result:
                self._persistence.record_failure(adapter.source_site, result.get("error", ""))
                adapter_results.append({
                    "name": adapter.site_name,
                    "type": _STD_TYPE_DISPLAY.get(adapter.standard_type, adapter.standard_type),
                    "count": 0,
                    "status": "error",
                    "error_msg": result.get("error", ""),
                })
                errors.append({"source": adapter.source_site, "error": result.get("error", "")})
                continue

            count = result.get("matched", 0) + result.get("updated", 0)
            total_matched += result.get("matched", 0)
            total_updated += result.get("updated", 0)
            # 各适配器成功记录
            adapter_results.append({
                "name": adapter.site_name,
                "type": _STD_TYPE_DISPLAY.get(adapter.standard_type, adapter.standard_type),
                "count": count,
                "status": "success",
                "error_msg": "",
            })
            self._persistence.write_checkpoint(
                adapter.source_site,
                result.get("last_notice_date", ""),
                force=bool(result.get("checkpoint_force")),
            )
            # P1-03：该站点本轮成功 → 把历史未解决失败标记为已解决，
            # 让“是否恢复”在读取侧可见，而不是永远处于 `unresolved` 状态。
            self._persistence.resolve_site_failures(adapter.source_site)

        # 本次抓取窗口内新增公告的分类统计（供通知载荷使用）
        stats = query_announcement_stats(self._persistence._db, check_start)
        return {
            "matched": total_matched,
            "updated": total_updated,
            "total_announcements": sum(a["count"] for a in adapter_results),
            "adapters": adapter_results,
            "errors": errors,
            "gb_count": stats["gb_count"],
            "hb_count": stats["hb_count"],
            "db_count": stats["db_count"],
            "gb_standards": stats["gb_standards"],
            "hb_standards": stats["hb_standards"],
            "db_standards": stats["db_standards"],
            "total_standards": stats["total_standards"],
        }

    def check_filtered(self, types: list[str] | None = None, since_date: str = "") -> dict[str, Any]:
        """带类型过滤的公告检查。types 如 ['gb', 'hb']，None 表示全部。

        `since_date` = **抓取起点（含当日）**：适配器从最新公告往前分页，遇到早于该
        日期的第一条记录就停止分页（`AnnounceEngine.check_one` →
        `BaseAnnounceCrawler.fetch_announcements` → `_fetch_list`），不是结果后置过滤。
        - 空串：不限起点，抓全量历史；
        - 等于今天：只覆盖当天（当天无新公告时结果为 0，且不覆盖历史）；
        - 早于 checkpoint：允许，用于历史漏抓补抓（本路径**不读也不写** checkpoint）。
        """
        engine = self.engine
        ocr = self._get_ocr_provider()

        adapters = engine.adapters
        if types:
            adapters = [a for a in adapters if a.standard_type in types]

        results: dict[str, Any] = {}
        for adapter in adapters:
            result = engine.check_one(adapter.standard_type, since_date=since_date, ocr_provider=ocr)
            if isinstance(result, dict) and "error" in result:
                # B1：手动抓取失败与定时同口径入库（此前只写 data/announce_failures.json，
                # 页面读 fetch_failures 永远看不到手动失败）。
                self._persistence.record_failure(adapter.source_site, str(result.get("error", "")))
            elif isinstance(result, dict):
                # 成功即核销该站点历史未解决失败，避免永久 unresolved
                self._persistence.resolve_site_failures(adapter.source_site)
            results[adapter.standard_type] = result

        return results
