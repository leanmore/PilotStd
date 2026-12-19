# 模块：项目/管理器/_服务脚本
# 公告检查、任务状态与用户偏好。
# 抓取/爬取逻辑已提取至项目.组件。

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any, cast

from pilotstd.announce.crawler_service import AnnounceCrawler
from pilotstd.announce.notifier import AnnounceNotifier
from pilotstd.announce.persistence import AnnouncePersistence
from pilotstd.announce.task_runner import AnnounceTaskRunner
from pilotstd.core.time_utils import iso_now

logger = logging.getLogger(__name__)

_ANNOUNCEMENT_SELECT = (
    "SELECT r.id AS record_id, r.standard_number, r.std_name, r.fetched_at, r.source_site, "
    "r.announcement_id, r.status, r.superseded_by, r.expiry_date, r.implement_date, "
    "COALESCE(a.announce_no, r.announce_no) AS announcement_no, "
    "COALESCE(a.publish_date, r.publish_date, '') AS publish_date, "
    "COALESCE(a.title, '') AS announcement_title "
    "FROM announcement_record r LEFT JOIN announcements a ON a.id = ("
    "SELECT a2.id FROM announcements a2 WHERE a2.source_site=r.source_site "
    "AND TRIM(a2.announce_no)=TRIM(r.announce_no) ORDER BY a2.id DESC LIMIT 1) "
)
_ANNOUNCEMENT_ORDER = (
    "ORDER BY publish_date DESC, r.fetched_at DESC, r.id DESC"
)


class AnnounceService:
    """公告检查服务 — 委托至公告子系统。"""

    def __init__(self, file_index: Any,
                 ocr_config: dict[str, Any] | None = None,
                 manager: Any = None):
        self._mgr = manager
        self._file_index = file_index
        self._ocr_config = ocr_config or {}
        self._last_check_start: str = ""

        self.persistence = AnnouncePersistence(file_index._db)
        self.crawler = AnnounceCrawler(file_index=file_index,
                                       persistence=self.persistence,
                                       ocr_config=ocr_config)
        # 通知器/_运行器依赖爬取，在设置后连线
        self._notifier: AnnounceNotifier | None = None
        self._task_runner: AnnounceTaskRunner | None = None

    def _init_notifier(self) -> AnnounceNotifier:
        """延迟初始化通知器，接入 mgr.notification_mgr 和 mgr.db。"""
        if self._notifier is None:
            self._notifier = AnnounceNotifier(
                notification_mgr=self._mgr.notification_mgr if self._mgr else None,
                mgr_db=self._mgr.db if self._mgr else None,
            )
        return self._notifier

    def _init_task_runner(self) -> AnnounceTaskRunner:
        """延迟初始化任务运行器，接入 persistence + crawler + notifier。"""
        if self._task_runner is None:
            self._task_runner = AnnounceTaskRunner(
                persistence=self.persistence,
                crawler=self.crawler,
                notifier=self._init_notifier(),
            )
        return self._task_runner

    # -- 并发锁 -------------------------------------------- 分隔

    def _acquire_manual_lock(self) -> bool:
        """获取独占式手动抓取锁，防止定时器冲突。"""
        try:
            self._file_index._db.execute(
                "INSERT OR REPLACE INTO fetch_locks "
                "(lock_key, locked_at, locked_by) VALUES ('manual', ?, 'manual')",
                (iso_now(),),
            )
            return True
        except Exception as e:
            # 锁写入失败会被上层当成「锁被占用」⇒ 手动抓取静默不执行，必须留痕。
            # i18n-allow: 内部运维日志
            logger.warning("公告抓取锁写入失败，手动抓取跳过: %s", e)
            return False

    def _release_manual_lock(self) -> None:
        self._file_index._db.execute(
            "DELETE FROM fetch_locks WHERE lock_key='manual'"
        )

    def _is_manual_running(self) -> bool:
        row = self._file_index._db.fetchone(
            "SELECT 1 FROM fetch_locks WHERE lock_key='manual'"
        )
        return row is not None

    # -- 用户偏好 ------------------------------------------- 分隔

    def _get_user_since_date(self) -> str:
        """读取「待一次性回填」的起始日期（`app_preferences.announce_since_date`）。

        注意：Web 端日期选择器写的是 `user_preferences`（`PUT /api/user/preferences
        /announce_since_date`，按用户存）而不是本表；本表的写入方只有迁移默认值与
        `save_user_preference`。因此线上这条回填通道当前不会被 UI 触发，
        手动抓取（`check_announcements_filtered`）才是日期生效的实际路径。
        """
        row = self._file_index._db.fetchone(
            "SELECT value FROM app_preferences WHERE key='announce_since_date'"
        )
        return row["value"] if row and row["value"] else ""

    def _clear_user_since_date(self) -> None:
        """清空一次性回填偏好。

        用 upsert 而不是 `UPDATE`：行缺失时 `UPDATE` 影响 0 行会静默失败，
        导致每个定时周期都重复回填同一个日期。
        """
        self._file_index._db.execute(
            "INSERT OR REPLACE INTO app_preferences (key, value, updated_at) "
            "VALUES ('announce_since_date', '', ?)",
            (iso_now(),),
        )

    def save_user_preference(self, key: str, value: str) -> None:
        """持久化用户偏好键值对（upsert）。"""
        self._file_index._db.execute(
            "INSERT OR REPLACE INTO app_preferences (key, value, updated_at) "
            "VALUES (?, ?, ?)",
            (key, value, iso_now()),
        )

    # -- 定时入口 -------------------------------------- 分隔

    def check_announce_scheduled(self) -> dict[str, Any]:
        """定时任务：手动运行时跳过 → 回填 → 增量。"""
        if self._is_manual_running():
            logger.info("manual fetch running, scheduled task skipped")
            return {"skipped": True, "reason": "manual_running"}

        self._last_check_start = iso_now()
        missed_gap = self._missed_gap_hours()
        lookback_override: int | None = None
        if missed_gap:
            logger.warning("公告定时任务疑似漏跑: 距上次成功抓取约 %s 小时", missed_gap)
            # 版本更新/停机可能超过默认 7 天回看；按实际 `gap` 向上取整，至少覆盖漏跑窗口。
            lookback_override = max(1, math.ceil(missed_gap / 24))

        # 运行期防御：应用偏好设置表缺失时降级为全量增量检查，
        # 避免自动公告定时任务每日崩溃（根因由第五十八版迁移补建解决）
        try:
            user_since = self._get_user_since_date()
        except Exception as e:
            logger.warning("获取 announce_since_date 失败，降级为全量增量检查: %s", e)
            user_since = ""
        # 一次性回填（设计意图）：读到用户日期 → 按该日期补抓一轮 → 立即清空，
        # 避免每个定时周期都从很久以前重抓。抓取抛异常时不清空，下一轮自动重试。
        if user_since:
            logger.info("backfill fetch from user date: %s", user_since)
            result = self.check_announcements_filtered(since_date=user_since)
            self._clear_user_since_date()
        else:
            result = self.check_announcements(lookback_days=lookback_override)

        if isinstance(result, dict) and missed_gap:
            result["missed_gap_hours"] = missed_gap
        self._after_fetch(result, source="定时")  # i18n-allow: 通知来源文案
        return result

    def _missed_gap_hours(self) -> int:
        """返回最久未成功抓取的 checkpoint 间隔（小时）；无记录/未超阈值返回 0。"""
        try:
            threshold = int(self._mgr.cfg.get("announcement.missed_after_hours", 36) or 36) if self._mgr else 36
            rows = self._get_db().fetchall(
                "SELECT last_fetched_at FROM fetch_checkpoint WHERE last_fetched_at IS NOT NULL"
            )
        except Exception as exc:
            logger.warning("公告漏跑检测失败: %s", exc)  # i18n-allow: 内部运维日志
            return 0
        now = datetime.now(timezone.utc)
        max_gap = 0
        for row in rows or []:
            raw = row["last_fetched_at"] if isinstance(row, dict) or hasattr(row, "keys") else row[0]
            if not raw:
                continue
            try:
                dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                gap = int((now - dt).total_seconds() // 3600)
                max_gap = max(max_gap, gap)
            except (TypeError, ValueError):
                continue
        return max_gap if max_gap >= threshold else 0

    # 胶水方法：委托至爬取/_运行器------------分隔

    def check_announcements(self, lookback_days: int | None = None) -> dict[str, Any]:
        # 定时/手动共用：`checkpoint` 之外多回看几天，覆盖晚发布和停机漏抓。
        lookback = 0
        if self._mgr is not None:
            try:
                lookback = int(self._mgr.cfg.get("announcement.lookback_days", 7) or 0)
            # announcement.lookback_days 不是数字时回看窗口按 0 继续本轮抓取，避免一个配置笔误让整轮公告检查失败。
            # 代价是回看窗口比预期短、可能漏抓历史公告；调用方显式传入的 lookback_days 仍会在下方参与取较大值。
            except (TypeError, ValueError):
                lookback = 0
        if lookback_days is not None:
            lookback = max(lookback, lookback_days)
        return self.crawler.check_all(lookback_days=lookback)

    def check_announcements_filtered(
        self,
        std_type: str | None = None,
        since_date: str = "",
        progress_callback: Any = None,
        types: list[str] | None = None,
    ) -> dict[str, Any]:
        """筛选式公告检查 — 委托至 crawler.check_filtered。

        `since_date` = 抓取起点（含当日）；空串 = 不限起点（全量历史）。
        """
        return self.crawler.check_filtered(types=types, since_date=since_date)

    def trigger_fetch(self, adapter_name: str = "") -> dict[str, Any]:
        return self._init_task_runner().trigger(adapter_name)

    def _after_fetch(self, result: dict[str, Any], source: str = "") -> None:
        """抓取后处理：归一化载荷 + 补全统计 + 通知 + 缓存失效。

        since 传本次抓取窗口起点（与统计口径同源），通知明细据此只列本次新增公告。
        """
        normalized = self._normalize_fetch_result(result)
        self._init_notifier().after_fetch(normalized, source, since=self._last_check_start or "")

    def _normalize_fetch_result(self, result: dict[str, Any]) -> dict[str, Any]:
        """将 check_filtered 的 {std_type: {...}} 结构归一化为扁平结构，并补全统计字段。

        check_all 已返回扁平结构（含 gb_count/hb_count/db_count/total_standards）；
        回填路径的 check_filtered 返回 {gb: {...}, hb: {...}, db: {...}}，
        此处合并为扁平结构并注入本次抓取窗口的数据库统计。
        """
        if not isinstance(result, dict) or not result:
            return dict(result)

        # 判定是否为 {std_type: {...}} 分组结构（check_filtered 返回）
        is_grouped = (
            all(isinstance(v, dict) for v in result.values())
            and not any(k in result for k in ("matched", "updated", "total_announcements", "adapters"))
        )
        if is_grouped:
            flat: dict[str, Any] = {
                "matched": 0,
                "updated": 0,
                "total_announcements": 0,
                "adapters": [],
                "errors": [],
            }
            for std_type, r in result.items():
                if not isinstance(r, dict):
                    continue
                flat["matched"] += r.get("matched", 0)
                flat["updated"] += r.get("updated", 0)
                flat["total_announcements"] += r.get("total_announcements", 0)
                if r.get("error"):
                    flat["errors"].append({"source": std_type, "error": r["error"]})
        else:
            flat = dict(result)

        # 补全分类统计字段（本次抓取窗口内新增公告），已有值不覆盖
        if self._last_check_start:
            stats = self._get_announcement_stats(self._last_check_start)
            for k, v in stats.items():
                flat.setdefault(k, v)
        return flat

    # -- 任务状态查询 ---------------------------------------- 分隔

    def get_task_status(self, task_id: str) -> dict[str, Any]:
        """按 ID 查询异步抓取任务进度；运行中超时先收敛为 failed 终态。"""
        db = self._get_db()
        row = db.fetchone("SELECT * FROM fetch_task WHERE id=?", (task_id,))
        if row is None:
            return {"error": "task not found"}
        row = self._reap_stale_task(row)
        return {
            "task_id": row["id"],
            "status": row["status"],
            "progress": row["progress"],
            "error_msg": row["error_msg"],
            "reason_code": row["reason_code"] or "",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _reap_stale_task(self, row: dict[str, Any]) -> dict[str, Any]:
        """运行中任务超过 `announcement.fetch_timeout_minutes` 未更新 ⇒ failed/timeout。

        B1：抓取线程没有超时控制，进程还活着但抓取挂死时任务会永远 `running`；
        读侧收敛保证「运行中」一定有终态（重启场景由 `docker/app.py` 的启动清理兜底）。
        """
        if str(row.get("status") or "") != "running":
            return row
        from pilotstd.core.time_utils import now, parse_iso

        started = parse_iso(row.get("updated_at") or row.get("created_at"))
        timeout_minutes = self._fetch_timeout_minutes()
        if started is None or (now() - started).total_seconds() < timeout_minutes * 60:
            return row
        self.persistence.update_task(
            str(row["id"]),
            "failed",
            int(row.get("progress") or 0),
            f"抓取任务超时（超过 {timeout_minutes} 分钟无进展）",  # i18n-allow: 内部任务状态
            reason_code="timeout",
        )
        return cast(
            dict[str, Any],
            self._get_db().fetchone("SELECT * FROM fetch_task WHERE id=?", (row["id"],)),
        )

    def _fetch_timeout_minutes(self) -> int:
        """抓取任务超时阈值（分钟）；配置缺失/非法回退 60。"""
        try:
            value = self._mgr.cfg.get("announcement.fetch_timeout_minutes", 60) if self._mgr else 60
            return max(1, int(value or 60))
        except (TypeError, ValueError):
            return 60

    def get_task_results(self, task_id: str) -> dict[str, Any]:
        """获取异步抓取任务结果数据（从 result_data 列的 JSON）。"""
        import json as _json

        db = self._get_db()
        row = db.fetchone("SELECT * FROM fetch_task WHERE id=?", (task_id,))
        if row is None:
            return {"error": "task not found"}
        row = self._reap_stale_task(row)
        status = row["status"]
        if status == "success":
            data = {}
            corrupt = False
            if row["result_data"]:
                try:
                    data = _json.loads(row["result_data"])
                except (_json.JSONDecodeError, TypeError) as e:
                    corrupt = True
                    # 解析失败仍按原行为返回 `success` + 空数据，但不能再静默
                    logger.warning(
                        # i18n-allow: 内部运维日志
                        "公告任务结果 JSON 解析失败（task=%s），按 success 返回但 data 为空: %s",
                        task_id,
                        e,
                    )
            result: dict[str, Any] = {"task_id": task_id, "status": "success", "data": data}
            if corrupt:
                # 用 `schema` 里已有的可选 `message` 字段标记，避免消费方把「空 `data`」误读成「本来就没数据」。
                # i18n-allow: 内部运维日志
                result["message"] = "结果数据损坏（invalid JSON），已返回空结果"
            return result
        elif status in ("pending", "running"):
            return {"task_id": task_id, "status": status,
                    "message": "task not yet complete"}
        else:
            return {"task_id": task_id, "status": status,
                    "error": row["error_msg"] or "task failed",
                    "reason_code": row["reason_code"] or ""}

    def get_fetch_failures(self, limit: int = 20, unresolved_only: bool = False) -> dict[str, Any]:
        """读取公告抓取失败历史（P1-03）。

        读侧：公告页/管理员诊断。`total` 是全量行数，`unresolved` 是未解决数，
        `items` 按 unresolved_only 过滤后的最近 N 条。
        """
        counts = self.persistence.failure_counts()
        items = self.persistence.list_failures(limit=limit, unresolved_only=unresolved_only)
        return {
            "total": counts["total"],
            "unresolved": counts["unresolved"],
            "items": items,
        }

    def resolve_fetch_failure(self, failure_id: int) -> int:
        """把一条失败标记为已解决（人工确认/后续重试成功时调用）。"""
        return self.persistence.resolve_failure(failure_id)

    def get_announcement_sources(self, limit: int = 200) -> list[dict[str, Any]]:
        """返回去重公告记录（standard_number + source + title）。"""
        db = self._get_db()
        rows = db.fetchall(
            "SELECT DISTINCT standard_number, source_site, std_name, fetched_at "
            "FROM announcement_record ORDER BY fetched_at DESC LIMIT ?",
            (limit,),
        )
        return [
            {
                "standard_number": r["standard_number"],
                "source_site": r["source_site"],
                "title": r["std_name"] or "",
                "fetched_at": r["fetched_at"],
            }
            for r in rows
        ]

    def lookup_announcement(self, number: str) -> dict[str, Any] | None:
        """按标准号精确匹配查询公告缓存。"""
        db = self._get_db()
        rows = db.fetchall(
            _ANNOUNCEMENT_SELECT + "WHERE r.standard_number = ? " + _ANNOUNCEMENT_ORDER + " LIMIT 1",
            (str(number or "").strip(),),
        )
        if not rows:
            return None
        return self._announcement_payload(rows[0])

    def search_announcements(self, query: str, limit: int = 50) -> list[dict[str, Any]]:
        """按标准号/名称/公告号/标题搜索本地公告缓存；走 FTS5 trigram，不做前导 LIKE。"""
        q = str(query or "").strip()
        if not q:
            return []
        match = '"' + q.replace('"', '""') + '"'
        db = self._get_db()
        rows = db.fetchall(
            _ANNOUNCEMENT_SELECT
            + "WHERE r.id IN (SELECT rowid FROM announcement_search_fts "
            "WHERE announcement_search_fts MATCH ?) "
            + _ANNOUNCEMENT_ORDER
            + " LIMIT ?",
            (match, max(1, min(int(limit), 200))),
        )
        return [self._announcement_payload(row) for row in rows]

    @staticmethod
    def _announcement_payload(row: Any) -> dict[str, Any]:
        """统一公告缓存返回字段；供查询优先与聚合搜索共用同一口径。"""
        std_name = str(row["std_name"] or "")
        expiry = str(row["expiry_date"] or "")
        title = str(row["announcement_title"] or "")
        implement = str(row["implement_date"] or "")
        return {
            "record_id": int(row["record_id"]),
            "announcement_record_id": int(row["record_id"]),
            "standard_number": str(row["standard_number"] or ""),
            "standard_name": std_name,
            "std_name": std_name,
            "announcement_no": str(row["announcement_no"] or ""),
            "publish_date": str(row["publish_date"] or ""),
            "abolition_date": expiry,
            "expiry_date": expiry,
            "implement_date": implement,
            "implementation_date": implement,
            "source_site": str(row["source_site"] or ""),
            "fetched_at": str(row["fetched_at"] or ""),
            "announcement_title": title,
            "announcement_id": row["announcement_id"],
            "superseded_by": str(row["superseded_by"] or ""),
        }

    def _get_db(self) -> Any:
        if self._mgr:
            return self._mgr.db
        return self._file_index._db

    def _get_announcement_stats(self, since: str) -> dict[str, Any]:
        """查询自 since 起新增公告的分类统计（委托公共函数，统一正确口径）。"""
        from pilotstd.announce.crawler_service import query_announcement_stats

        return query_announcement_stats(self._file_index._db, since)
