# 模块：项目//引擎脚本
# 公告引擎—编排多个适配器，//数据库并发抓取

import concurrent.futures
import logging
from datetime import date, timedelta
from typing import Any

from .base import BaseAnnounceCrawler
from .matcher import AnnouncementMatcher

logger = logging.getLogger(__name__)


class AnnounceEngine:
    """公告抓取编排器。GB/HB/DB 并发执行，互不阻塞。"""

    def __init__(self, adapters: list[BaseAnnounceCrawler], matcher: AnnouncementMatcher):
        # 用按_索引，(1)查找适配器
        self._adapters = {a.standard_type: a for a in adapters}
        self._matcher = matcher

    @property
    def adapters(self) -> list[BaseAnnounceCrawler]:
        return list(self._adapters.values())

    @property
    def matcher(self) -> AnnouncementMatcher:
        """当前公告匹配器（供单条重解析等维护操作复用，避免另开 DB 连接）。"""
        return self._matcher

    def check_all(self, since_date: str = "", ocr_provider: Any = None) -> dict[str, dict[str, Any]]:
        """GB/HB/DB 并发抓取，单个失败不影响其他。
        返回 {gb: {matched, updated}, hb: ..., db: ...}。
        """
        result: dict[str, dict[str, Any]] = {}
        std_types = ("gb", "hb", "db")

        # 三个适配器独立抓取，互不阻塞，用线程池并发
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            futures = {}
            for std_type in std_types:
                adapter = self._adapters.get(std_type)
                if adapter is None:
                    continue
                # 提交抓取任务，→_映射用于收集结果时识别来源
                futures[executor.submit(self._check_one_adapter, adapter, since_date, ocr_provider)] = std_type

            for future in concurrent.futures.as_completed(futures):
                std_type = futures[future]
                try:
                    result[std_type] = future.result()
                except Exception:
                    # 单个适配器失败不影响其他适配器，记录异常后填默认兜底值
                    logger.exception("公告适配器 %s 异常", std_type)
                    result[std_type] = {
                        "matched": 0,
                        "updated": 0,
                        "total_announcements": 0,
                        "last_notice_date": "",
                        "error": "执行异常",
                    }

        return result

    def check_one(
        self,
        standard_type: str,
        since_date: str = "",
        ocr_provider: Any = None,
        progress_callback: Any = None,
    ) -> dict[str, Any]:
        """查单个公告类型（gb/hb/db），返回匹配和更新统计。"""
        adapter = self._adapters.get(standard_type)
        if adapter is None:
            return {"error": f"未知公告类型: {standard_type}"}
        return self._check_one_adapter(adapter, since_date, ocr_provider, progress_callback)

    def _check_one_adapter(
        self,
        adapter: BaseAnnounceCrawler,
        since_date: str,
        ocr_provider: Any = None,
        progress_callback: Any = None,
    ) -> dict[str, Any]:
        """单适配器运行：跳过已完全解析的公告 → 抓取 → 交叉比对。"""
        # 先查已完全解析的，跳过重复抓取详情页以节省资源
        complete_pids = self._matcher._get_complete_pids(adapter.source_site)
        logger.info("公告 %s: 已完全解析 %d 条，将跳过详情页抓取", adapter.standard_type, len(complete_pids))
        try:
            items = adapter.fetch_announcements(
                since_date=since_date,
                ocr_provider=ocr_provider,
                progress_callback=progress_callback,
                complete_pids=complete_pids,
            )
        except Exception:
            logger.exception("公告适配器 %s 抓取异常", adapter.source_site)
            return {"matched": 0, "updated": 0, "total_announcements": 0, "last_notice_date": "", "error": "抓取异常"}
        # items 为空时直接返回无 error 的全零结果，与上面的“抓取异常”分支区分。
        # 但列表为空、全部已完全解析或详情全失败都会得到空 items，调用方仍按成功记入适配器结果并解决站点历史失败，
        # 排障要结合熔断计数和日志。
        if not items:
            return {"matched": 0, "updated": 0, "total_announcements": 0, "last_notice_date": ""}
        # 交叉比对：将公告清单与本地_索引匹配，更新缓存
        result = self._matcher.match_and_update(
            items,
            source_site=adapter.source_site,
            standard_category=getattr(adapter, "standard_category", None),
        )
        result["total_announcements"] = len(items)
        # 提取本次抓取中最晚的公告日期，用于下次抓取的_基准
        max_date = ""
        for item in items:
            d = item.get("notice_date", "")
            if d and d > max_date:
                max_date = d
        raw_failed = getattr(adapter, "failed_notice_dates", [])
        failed_dates = (
            [d for d in raw_failed if isinstance(d, str) and d]
            if isinstance(raw_failed, (list, tuple, set))
            else []
        )
        if failed_dates:
            # 失败项不能被 `checkpoint` 跨过：退到最早失败日期的前一天，下一轮重试
            earliest = min(d for d in failed_dates if d)
            try:
                safe_date = (date.fromisoformat(earliest) - timedelta(days=1)).isoformat()
            # 失败日期无法解析成 ISO 时把 safe_date 置空、仍设 checkpoint_force；write_checkpoint 见空日期直接返回。
            # 所以本轮检查点不会前移也不会写成猜测日期，下轮仍从旧检查点重抓、有机会覆盖失败公告，代价是多翻页。
            except ValueError:
                safe_date = ""
            result["last_notice_date"] = safe_date
            result["checkpoint_force"] = True
            logger.warning(
                "announcement %s: %d detail fetch failures, checkpoint regressed to %s",
                adapter.standard_type,
                len(failed_dates),
                safe_date or "(unchanged)",
            )
        else:
            result["last_notice_date"] = max_date
        return result
