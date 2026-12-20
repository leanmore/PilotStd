# 模块：项目/管理器/门面/____脚本
"""StandardManager — 业务逻辑门面，统一 API 封装扫描→查询→下载→归类完整流程。

组合模式重构：所有 Mixin 已拆分为独立 Handler，通过 BaseFacade 组合。
"""

import json
import logging
from typing import Any, Optional, cast

from ._base import BaseFacade

logger = logging.getLogger(__name__)


class StandardManager(BaseFacade):
    """标准管理统一 API — 业务逻辑门面。"""

    @property
    def pipeline_store(self):
        """代理底层核心组件的管道运行存储。"""
        return self._core.pipeline_store

    # ===== 兼容旧代码：静态方法 =====

    @staticmethod
    def _resolve_industry_in_path(rel_path: str) -> str:
        """解析相对路径第一段中的行业代号为完整目录名（委托 OrganizeHandler）。"""
        from ._organize import OrganizeHandler

        return OrganizeHandler._resolve_industry_in_path(rel_path)

    # =====公告检查（→）=====

    def check_announcements(self) -> dict[str, Any]:
        """检查各公告源的新公告，匹配本地标准。"""
        return cast("dict[str, Any]", self._announce_svc.check_announcements())

    def check_announcements_filtered(
        self,
        std_type: Optional[str] = None,
        since_date: str = "",
        progress_callback: Any = None,
        types: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """带类型过滤和日期筛选的公告检查。供 CLI / API 调用。"""
        return self._announce_svc.check_announcements_filtered(  # type: ignore[no-any-return]
            std_type=std_type,
            since_date=since_date,
            progress_callback=progress_callback,
            types=types,
        )

    def get_announcement_match(self, limit: int = 500) -> list[dict[str, Any]]:
        """从 announcement_match 表读取最近公告结果。"""
        rows = self.db.fetchall(
            "SELECT standard_number, source_site, result_json, cached_at "
            "FROM announcement_match ORDER BY cached_at DESC LIMIT ?",
            (limit,),
        )
        items: list[dict[str, Any]] = []
        for row in rows:
            item: dict[str, Any] = {
                "std_code": row.get("standard_number", ""),
                "source_site": row.get("source_site", "gb"),
            }
            rj = row.get("result_json", "")
            if rj:
                try:
                    extra = json.loads(rj) if isinstance(rj, str) else rj
                    if isinstance(extra, dict):
                        item["std_name"] = extra.get("standard_name", "")
                        item["replaces_code"] = extra.get("replaces", "")
                        item["publish_date"] = extra.get("publish_date", "")
                except (json.JSONDecodeError, TypeError) as e:
                    logger.debug("standard_info_cache result_json invalid: %s", e)
            items.append(item)
        return items

    def announce_stream(
        self,
        since_date: str = "",
        on_progress: Any = None,
        on_adapter_done: Any = None,
        backfill: bool = False,
    ) -> dict[str, Any]:
        """流式公告检查（线程安全）。逐适配器检查并通过回调通知进度。"""
        # P0（B1 实测）：原实现调 `AnnounceService._get_or_create_engine/_get_ocr_provider`，
        # 这两个方法不存在 → Win「立即抓取」必抛 AttributeError。改走 crawler 的公开属性/方法。
        engine = self._announce_svc.crawler.engine
        ocr = self._announce_svc.crawler._get_ocr_provider()
        total = len(engine.adapters)
        results: dict[str, Any] = {}
        matched_total = 0

        for idx, adapter in enumerate(engine.adapters):
            log_row = self.db.fetchone(
                "SELECT last_notice_date FROM fetch_checkpoint WHERE source_site=?",
                (adapter.source_site,),
            )
            checkpoint = str(log_row["last_notice_date"] or "") if log_row else ""
            # 普通增量取配置起始日与检查点的较晚者；显式改早回填才允许按新日期越过旧检查点一次。
            since = str(since_date or "") if backfill else max(str(since_date or ""), checkpoint)

            result = engine.check_one(adapter.standard_type, since_date=since, ocr_provider=ocr)
            results[adapter.standard_type] = result
            if isinstance(result, dict) and "error" in result:
                # B1：Win 流式抓取与定时/手动同口径登记失败（此前只进内存 + JSON 文件）
                self._announce_svc.persistence.record_failure(adapter.source_site, str(result.get("error", "")))
            elif isinstance(result, dict):
                # 成功：推进 checkpoint（Win 此前只读不写）并核销历史失败
                self._announce_svc.persistence.write_checkpoint(
                    adapter.source_site,
                    str(result.get("last_notice_date", "") or ""),
                    force=bool(result.get("checkpoint_force")),
                )
                self._announce_svc.persistence.resolve_site_failures(adapter.source_site)
            matched_total += result.get("matched", 0)

            if on_adapter_done:
                on_adapter_done(adapter.standard_type, result)
            if on_progress:
                on_progress(idx + 1, total, matched_total)

        return {"matched": matched_total, "results": results}

    # ===== WG-01..04 本机公告管理（不触网、不写Web账号表）=====

    def list_local_announcements(self, **filters: Any) -> dict[str, Any]:
        """本机公告头分页/筛选；委托纯本地查询，列表永不自动抓取。"""
        from pilotstd.announce.local_management import list_local_announcements

        return list_local_announcements(self.db, **filters)

    def get_local_announcement(self, announce_no: str, source_site: str = "") -> dict[str, Any] | None:
        """本机公告详情/明细/有效状态；同号多来源未指定时抛确定性错误。"""
        from pilotstd.announce.local_management import get_local_announcement

        return get_local_announcement(self.db, announce_no, source_site)

    def list_announcement_failures(self, **filters: Any) -> dict[str, Any]:
        """fetch_failures 本地分页；只读不做公告级归因。"""
        from pilotstd.announce.local_management import list_failure_records

        return list_failure_records(self.db, **filters)

    def resolve_announcement_failure(self, failure_id: int) -> int:
        """人工标记失败已解决：仅 resolved=1，非重试、不删行。"""
        from pilotstd.announce.local_management import resolve_failure_record

        return resolve_failure_record(self.db, failure_id)

    def list_local_favorites(self) -> list[dict[str, Any]]:
        """本机收藏清单（标准号主键）；与 Web 收藏不互通。"""
        from pilotstd.announce.local_management import list_local_favorites

        return list_local_favorites(self.db)

    def add_local_favorite(self, standard_number: str) -> bool:
        """幂等收藏标准号；空号/本机无记录拒绝。"""
        from pilotstd.announce.local_management import add_local_favorite

        return add_local_favorite(self.db, standard_number)

    def remove_local_favorite(self, standard_number: str) -> bool:
        """幂等取消本机收藏标准号。"""
        from pilotstd.announce.local_management import remove_local_favorite

        return remove_local_favorite(self.db, standard_number)

    def run_local_reparse(self, announce_no: str, source_site: str) -> dict[str, Any]:
        """Win 后台来源重解析任务体；复用旧导出/审计内核并保持失败旧数据。"""
        from pilotstd.announce.local_tasks import run_local_reparse

        return run_local_reparse(self, announce_no, source_site)

    def record_local_query_history(self, inputs: list[Any], results: list[Any], **meta: Any) -> int:
        """仅手动查询 worker 完成时调用：保存本机查询历史快照。"""
        from pilotstd.query.local_history import record_local_query_history

        return record_local_query_history(self.db, inputs, results, **meta)

    def list_local_query_history(self, **filters: Any) -> dict[str, Any]:
        """分页读本机查询历史头（WG-06）。"""
        from pilotstd.query.local_history import list_local_query_history

        return list_local_query_history(self.db, **filters)

    def get_local_query_history(self, history_id: int) -> dict[str, Any] | None:
        """读本机查询历史详情/逐条结果快照（WG-06）。"""
        from pilotstd.query.local_history import get_local_query_history

        return get_local_query_history(self.db, history_id)

    def local_announcement_overview(self, **kwargs: Any) -> dict[str, Any]:
        """WG-11 本机公告概览只读统计；供公告管理统计页与仪表盘共用同一口径。"""
        from pilotstd.announce.local_stats import announcement_overview

        return announcement_overview(self.db, **kwargs)

    def local_announcement_reconcile(self) -> dict[str, Any]:
        """WG-11 只读对账：复用现有声明/实际差异内核，并返回 checked/unchecked 覆盖。"""
        from pilotstd.announce.local_stats import announcement_reconcile

        return announcement_reconcile(self.db)

    def download_queue_summary(self) -> dict[str, Any]:
        """WG-10 全量download摘要只读统计；筛选不改变摘要口径。"""
        from pilotstd.download.local_queue_view import download_queue_summary

        return download_queue_summary(self.db)

    def list_download_queue(self, **filters: Any) -> dict[str, Any]:
        """WG-10 下载队列只读分页/筛选；不取消/不重试/不改预算。"""
        from pilotstd.download.local_queue_view import list_download_queue

        return list_download_queue(self.db, **filters)

    def get_local_dashboard_snapshot(self, **kwargs: Any) -> dict[str, Any]:
        """WG-09 本机只读仪表盘快照：复用WG-11/10/07/06统计，不触发网络/后台任务。"""
        from pilotstd.manager.dashboard_snapshot import get_dashboard_snapshot

        return get_dashboard_snapshot(self, **kwargs)


__all__ = ["StandardManager"]
