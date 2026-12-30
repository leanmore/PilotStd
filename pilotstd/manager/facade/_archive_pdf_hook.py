# 模块：项目/管理器/门面—归档后 B 通道入队钩子
"""归档成功后把 PDF 目标路径轻量入队；失败只告警，不回滚/不阻塞归档。"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_MOVED_OUTCOMES = frozenset({"moved", "word_mirrored"})


def enqueue_archived_pdfs(core: Any, result: dict[str, Any]) -> None:
    """从归档逐条结果收集成功 PDF 的 `to` 路径并入 PENDING 队列。

    归档主流程不等待 OCR：这里只读取 PDF 字节做哈希并登记 PENDING 作业；后台 worker
    在 Web/Win 启动后消费。配置关闭/无数据库/单文件入队失败都只告警，归档结果不变。
    """
    try:
        cfg = getattr(core, "cfg", None)
        db = getattr(core, "db", None)
        if db is None:
            return
        from pilotstd.archive_pdf.b_queue import enqueue_archived_paths
        from pilotstd.archive_pdf.b_settings import config_from_settings, queue_settings

        # 队列关闭时直接返回，避免在归档路径上做无谓的入队写入。
        if not queue_settings(cfg).enabled:
            return
        items = result.get("items") or []
        paths = [
            str(item.get("to") or "")
            for item in items
            if isinstance(item, dict)
            and str(item.get("outcome") or "") in _MOVED_OUTCOMES
            and str(item.get("to") or "").lower().endswith(".pdf")
        ]
        # 没有可入队的 .pdf 移动项则直接返回，避免空批次触发 worker/写入。
        if not paths:
            return
        summary = enqueue_archived_paths(db, paths, config_from_settings(cfg), requested_by="archive")
        if summary.errors:
            # i18n-allow: 内部日志
            logger.warning("archive_pdf 入队存在失败项: %d (%s)", len(summary.errors), ";".join(summary.errors[:5]))
    except Exception:
        # B 是归档的后置能力；钩子异常不能影响已完成的归档/通知/审计主流程。
        # i18n-allow: 内部日志
        logger.warning("archive_pdf 归档后入队失败（归档结果不变）", exc_info=True)
