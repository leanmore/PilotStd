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
                self._announce_svc.persistence.record_failure(
                    adapter.source_site, str(result.get("error", ""))
                )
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


__all__ = ["StandardManager"]
