# 模块：项目//通知器脚本
"""公告抓取完成后的通知与缓存失效。

## 事件分工（2026-11-29 通知颗粒度 P0-2：消除同义双发）

一次公告抓取过去会成对发出"公告抓取完成 + 公告逐站汇总"，用户收到两条同义消息。
现在按**计数 vs 新增/异常**明确分工，同一事实只出现一次：

- `announce_fetch_summary`：**逐站抓取计数/失败**（有适配器明细时总是发）——回答"每个站点抓到几条"；
- `announcement_fetch_complete`：**只发新增/异常**——仅当本次确有新增公告或存在失败站点时发，
  正文列新增公告标题（≤10 条）与异常站点；无新增、无异常时**不发**（不是"新增 0 条"噪声）；
- `announcement_check_complete`：检查结果确认（matched/updated/failures/漏跑窗口），保持既有语义；
- `announcement_fetch_failed`：全站失败时的独立紧急告警。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# 新增公告标题明细上限（与手动路径一致；正文过长由渠道侧分段）
_TITLE_LIMIT = 10


def _new_announcement_count(result: dict[str, Any]) -> int:
    """本次**新增/更新**公告数（决定 `announcement_fetch_complete` 是否值得发）。

    口径优先级：DB 窗口分类计数（gb+hb+db，= 本次抓取窗口内入库的新公告）→ `updated`
    （引擎报告的更新数）→ `total_announcements`（旧载荷兜底）。任一为 0 则无新增。
    """
    by_type = sum(int(result.get(k, 0) or 0) for k in ("gb_count", "hb_count", "db_count"))
    if by_type > 0:
        return by_type
    for key in ("updated", "total_announcements"):
        value = int(result.get(key, 0) or 0)
        if value > 0:
            return value
    return 0


def _failed_sites(adapters: list[dict[str, Any]]) -> list[str]:
    """失败适配器的站点名（去空去重，保持原顺序）——异常信息进 `announcement_fetch_complete`。"""
    sites: list[str] = []
    for adapter in adapters:
        if adapter.get("status") != "error":
            continue
        name = str(adapter.get("name") or adapter.get("source") or "").strip()
        if name and name not in sites:
            sites.append(name)
    return sites


def _fetch_announcement_titles(db: Any, since: str, limit: int = _TITLE_LIMIT) -> list[dict]:
    """查询本次抓取窗口内新增的公告标题（`announcement_fetch_complete` 明细列表）。

    必须按 since 限定窗口：此前查的是全表最近 fetched 的 10 条公告，
    导致"新增公告：0"却仍列出历史公告，且这些行 fetched_at 不变，
    每次运行原样复现（与手动路径的 fetched_at >= check_start 口径也不一致）。
    """
    if not db or not since:
        return []
    try:
        rows = db.fetchall(
            "SELECT announce_no, announcement_title FROM announcement_record "
            "WHERE fetched_at >= ? AND announcement_title IS NOT NULL AND announcement_title != '' "
            "GROUP BY announce_no ORDER BY announce_no LIMIT ?",
            (since, limit),
        )
        return [
            {"announce_no": r["announce_no"], "title": r["announcement_title"]} for r in rows
        ]
    except Exception as e:
        # 标题拉不到会让通知只显示公告号；必须留痕（U-3/U-4 批 3 升为警告级别）
        # i18n-allow: 内部运维日志
        logger.warning("公告标题拉取失败（通知将缺少标题）: %s", e)
        return []


def notify_manual_fetch(
    notification_mgr: Any, db: Any, check_start: str, stats: dict[str, Any]
) -> None:
    """手动抓取路径的通知（与定时路径同一分工；由 `docker/api/announce.py` 调用）。

    - `announcement_check_complete`：检查结果（含 matched/updated/failures，总是发）；
    - `announcement_fetch_complete`：仅当有新增公告或抓取失败时发（消除同义双发）。
    """
    if not notification_mgr:
        return
    try:
        notification_mgr.send_event("announcement_check_complete", stats)
    except Exception as exc:  # noqa: BLE001 — 通知失败不得影响抓取结果返回
        logger.warning("公告通知发送失败 (announcement_check_complete): %s", exc)
        return
    new_count = _new_announcement_count(stats)
    failures = int(stats.get("failures", 0) or 0)
    if new_count <= 0 and failures <= 0:
        return
    try:
        notification_mgr.send_event(
            "announcement_fetch_complete",
            {
                "count": new_count,
                "source": stats.get("source", ""),
                "gb_count": stats.get("gb_count", 0),
                "hb_count": stats.get("hb_count", 0),
                "db_count": stats.get("db_count", 0),
                "announcements": _fetch_announcement_titles(db, check_start),
                "failed_sites": [],
                "failed_count": failures,
            },
        )
    except Exception as exc:  # noqa: BLE001 — 通知失败不得影响抓取结果返回
        logger.warning("公告通知发送失败 (announcement_fetch_complete): %s", exc)  # i18n-allow: 内部日志


class AnnounceNotifier:
    """纯通知与缓存失效：抓取完成后的副作用处理。"""

    def __init__(self, notification_mgr: Any = None, mgr_db: Any = None):
        self.notification_mgr = notification_mgr
        self.mgr_db = mgr_db

    def after_fetch(self, result: dict[str, Any], source: str = "", since: str = "") -> None:
        """抓取后处理：通知 + 缓存失效。仅在有实际新数据（updated > 0）时失效缓存。

        since：本次抓取起始时间（ISO）。通知明细只展示该窗口内新增的公告，
        为空则不展示明细（宁缺勿错，避免把历史公告当成本次新增）。
        """
        updated = result.get("updated", 0)
        if self.notification_mgr:
            self._send_notifications(result, source, since)
        if self.mgr_db and updated > 0:
            self._invalidate_cache()

    def _fetch_announcement_titles(self, since: str, limit: int = _TITLE_LIMIT) -> list[dict]:
        """类方法薄委托（保持既有调用点/测试用法）；实现见模块级 `_fetch_announcement_titles`。"""
        return _fetch_announcement_titles(self.mgr_db, since, limit)

    def _send_notifications(self, result: dict[str, Any], source: str, since: str = "") -> None:
        """派发公告检查通知事件：检查汇总 + 全站失败告警 + 逐站计数 + 新增/异常明细。"""
        total = result.get("total_announcements", 0)
        adapters = result.get("adapters", [])
        has_error = any(a.get("status") == "error" for a in adapters)
        failure_count = sum(1 for a in adapters if a.get("status") == "error")

        try:
            self.notification_mgr.send_event(
                "announcement_check_complete",
                {
                    "source": source or "手动",
                    "total_announcements": total,
                    "gb_count": result.get("gb_count", 0),
                    "hb_count": result.get("hb_count", 0),
                    "db_count": result.get("db_count", 0),
                    "total_standards": result.get("total_standards", 0),
                    "matched": result.get("matched", 0),
                    "updated": result.get("updated", 0),
                    "failures": failure_count,
                    "missed_gap_hours": result.get("missed_gap_hours", 0),
                },
            )
        except Exception as exc:  # noqa: BLE001 — 通知失败不得影响抓取主流程
            logger.warning("公告通知发送失败 (announcement_check_complete): %s", exc)

        # 全站失败（0 条公告且存在失败站点）→ 独立紧急告警（事件本身绕过聚合，实时发送）
        if total == 0 and has_error:
            try:
                self.notification_mgr.send_event(
                    "announcement_fetch_failed",
                    {
                        "source": source or "手动",
                        "error": next(
                            (a.get("error_msg") or "" for a in adapters if a.get("status") == "error"),
                            "所有站点检查失败",
                        ),
                    },
                )
            except Exception as exc:  # noqa: BLE001 — 通知失败不得影响抓取主流程
                logger.warning("公告通知发送失败 (announcement_fetch_failed): %s", exc)

        # 有适配器明细 → 逐站计数（事件本身绕过聚合，实时发送）
        if adapters:
            try:
                from pilotstd.announce.crawler_service import build_fetch_summary

                self.notification_mgr.send_event("announce_fetch_summary", build_fetch_summary(adapters))
            except Exception as exc:  # noqa: BLE001 — 通知失败不得影响抓取主流程
                logger.warning("公告通知发送失败 (announce_fetch_summary): %s", exc)

        # "拉取完成"只承担**新增/异常**：无新增且无失败时**不发**（避免与 summary 同义双发、
        # 也避免"新增 0 条"这种纯噪声）。明细仅在本次窗口确有新增公告时附上。
        new_count = _new_announcement_count(result)
        if new_count <= 0 and not has_error:
            return
        try:
            self.notification_mgr.send_event(
                "announcement_fetch_complete",
                {
                    "count": new_count,
                    "source": source or "手动",
                    "gb_count": result.get("gb_count", 0),
                    "hb_count": result.get("hb_count", 0),
                    "db_count": result.get("db_count", 0),
                    "announcements": self._fetch_announcement_titles(since) if new_count > 0 else [],
                    "failed_sites": _failed_sites(adapters),
                    "failed_count": failure_count,
                },
            )
        except Exception as exc:  # noqa: BLE001 — 通知失败不得影响抓取主流程
            logger.warning("公告通知发送失败 (announcement_fetch_complete): %s", exc)  # i18n-allow: 内部日志

    def _invalidate_cache(self) -> None:
        """通过 CacheManager 失效公告缓存。"""
        try:
            from pilotstd.core.cache_manager import CacheManager, DataSource

            CacheManager(self.mgr_db).invalidate_by_source(DataSource.ANNOUNCEMENT)
        except Exception as exc:  # noqa: BLE001 — 缓存失效失败不得影响抓取主流程
            logger.warning("公告缓存失效失败: %s", exc)  # i18n-allow: 内部日志
