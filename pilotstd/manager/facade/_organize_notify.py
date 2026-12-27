# 模块：项目/管理器/门面/_归档通知脚本
"""归档链路的通知发送（从 `_organize.py` 抽出，守 G-010 行数上限）。

**批级汇总（2026-11-29 通知颗粒度 P0）**：一次归档 = 一个批次。

- `notify_archive_complete`：一批只发 **1 条** `archive_complete`。载荷带本批口径：
  `total`（本批标准数）/ `success`（搬移成功数）/ `failed` / `failed_items`（失败明细，
  构建器渲染失败标准号 top3）/ `elapsed_ms`（归档耗时）。正文信息量由
  `_builders_batch.build_archive_complete_body` 保证。
- `register_moved_standards`：逐标准登记 `standard_validity` 键，但**新登记标准汇总为 1 条**
  `standard_first_registered`（载荷 `standards` 列表；构建器已支持单条/批量两种模式）。
  批量链路（收藏下载 cron）调 `archive_standards(..., notify=False)` 时**不逐条发**，
  由运行汇总 `batch_download_complete` 承载计数（避免"一标准一条"刷屏）。

**为什么不做成新的通知事件**：逐条事件本身语义正确，问题只在**粒度**。故在发送源头
（批量入口）按批收敛，单事件场景（手动归档/单条收藏下载）保持默认逐条语义。
"""

from __future__ import annotations

import logging
import os
import time
from collections import Counter
from typing import Any

from ...core.notification import EVENT_ARCHIVE_COMPLETE
from ...core.notification.context import NotificationContext
from ...core.std_utils import classify_std_code, parse_std_number
from ...i18n import t
from ...organizer.industry_lookup import INDUSTRY_MAP
from ._archive_pdf_hook import enqueue_archived_pdfs
from ._organize_keys import standard_number_for_item, standard_number_from_parsed

logger = logging.getLogger(__name__)


def _archive_category_stats(items: list[Any]) -> dict[str, int]:
    """按标准代号分类统计归档条目（C-2：复用 std_utils.classify_std_code）。

    行业标准进一步按行业映射细分（如 SH→石油化工、HG→化工），
    与模板"国标：N 条，石化：N 条，化工：N 条"对齐；未知代号归入"其他"。
    """
    cat: Counter[str] = Counter()
    for p in items:
        code = getattr(p, "logical_code", "") or ""
        cls = classify_std_code(code)
        if cls == "gb":
            label = t("notification.archive.category.national")
        elif cls == "db":
            label = t("notification.archive.category.local")
        elif cls == "iso_iec":
            label = t("notification.archive.category.international")
        elif cls == "foreign":
            label = t("notification.archive.category.foreign")
        elif cls == "group":
            label = t("notification.archive.category.group")
        elif cls == "enterprise":
            label = t("notification.archive.category.enterprise")
        elif cls == "industry":
            base = code.replace("/", "").upper()
            label = INDUSTRY_MAP.get(base, t("notification.archive.category.industry"))
        else:
            label = t("notification.archive.category.other")
        cat[label] += 1
    return dict(cat)


def notify_archive_complete(
    core: Any,
    items: list[Any],
    result: dict[str, Any],
    ctx: NotificationContext,
    batch_key: str,
    elapsed_ms: int,
) -> None:
    """发送**本批唯一**的归档完成通知（`count`/`total`/`success`/`failed`/失败明细/耗时）。"""
    if not core.notification_mgr:
        return
    moved = int(result.get("moved", 0) or 0)
    directories = sorted({os.path.dirname(d.split(" -> ", 1)[1]) for d in result.get("details", []) if " -> " in d})
    payload = {
        "count": moved,
        "total": len(items),
        "success": moved,
        "skipped_exists": int(result.get("skipped_exists", 0) or 0),
        "failed": int(result.get("failed", 0) or 0),
        "directories": directories,
        "category_stats": _archive_category_stats(items),
        # 通知聚合 B1 · E2：批次键随载荷透传（分发层搬到消息字段）
        "correlation_id": batch_key,
        # 通知聚合 B1-1：失败明细（4 列口径；本方法内 `result` 来自 organize() 的返回值，
        # 无该键时降级为空列表 ⇒ 契约（G-045：声明的 key 必须由生产者提供）得到满足）
        "failed_items": result.get("failed_items", []),
        # 颗粒度审计 D-06：结构化逐条结果（`{number,name,from,to,outcome,reason_code,...}`）。
        # 通知构建器尚无消费方（与 notif-hardening 同文件，本 lane 不改 core/notification）：
        # 数据先随载荷发出，待合并后由主线在 `build_archive_blocks` 接线。
        "items": result.get("items", []),
        # 颗粒度审计 D-05：本批是否为 partial（有成功且有失败）；级别语义由 N-02 分支接线
        "partial": bool(result.get("moved", 0)) and bool(result.get("failed", 0)),
        # 2026-11-29 通知颗粒度 P1：归档耗时进正文（构建器格式化为"耗时 N 秒"）
        "elapsed_ms": elapsed_ms,
    }
    try:
        core.notification_mgr.send_event(EVENT_ARCHIVE_COMPLETE, payload, context=ctx)
    except Exception as e:  # noqa: BLE001 — 通知失败不得影响归档主流程
        logger.warning("发送归档完成通知失败: %s", e)  # i18n-allow: 内部日志


def register_moved_standards(
    core: Any,
    items: list[Any],
    ctx: NotificationContext,
    expire_statuses: Any,
    *,
    notify: bool = True,
    result: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """归档成功后登记 validity 键；新登记标准**汇总为 1 条** `standard_first_registered`。

    - 废止标准搬移（`expire_standard_moved`）仍按条发：它是单事件告警（告诉用户
      "哪个标准被移入过期作废"），且生产近 7 日出现频次极低，不是噪声源。
    - `notify=False`（批量下载链）：新登记不发逐条通知，由运行汇总承载计数。
    返回本批**新登记**标准列表（`{"number", "name"}`），供调用方/测试核对。
    """
    started = time.monotonic()
    registered: list[dict[str, str]] = []
    for p in items:
        std_no = standard_number_for_item(p)
        if not std_no:
            parsed = parse_std_number(getattr(p, "raw_filename", "") or "")
            if parsed:
                std_no = standard_number_from_parsed(parsed)
        if not std_no:
            logger.warning(
                "跳过标准登记：无法确定规范标准号（code=%r number=%r）",  # i18n-allow: 内部日志
                p.logical_code,
                p.number,
            )
            continue
        try:
            if core.validity_checker and core.validity_checker.register_new_standard(std_no):
                registered.append({"number": std_no, "name": getattr(p, "std_name", "") or ""})
        except Exception as e:  # noqa: BLE001 — 单条登记失败不得中断整批
            logger.warning("注册新标准失败: %s, error=%s", std_no, e)  # i18n-allow: 内部日志
        try:
            if core.notification_mgr and getattr(p, "effect_status", "") in expire_statuses:
                payload = {"standard_number": std_no, "target_path": getattr(p, "source_path", "")}
                if getattr(p, "std_name", ""):
                    payload["standard_name"] = p.std_name
                core.notification_mgr.send_event("expire_standard_moved", payload, context=ctx)
        except Exception as e:  # noqa: BLE001 — 单条通知失败不得中断整批
            logger.warning("发送废止标准通知失败: %s, error=%s", std_no, e)  # i18n-allow: 内部日志
    if notify and core.notification_mgr and registered:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        try:
            core.notification_mgr.send_event(
                "standard_first_registered",
                {"standards": registered, "count": len(registered), "elapsed_ms": elapsed_ms},
                context=ctx,
            )
        except Exception as e:  # noqa: BLE001 — 通知失败不得影响归档主流程
            logger.warning("发送首次登记汇总通知失败: %s", e)  # i18n-allow: 内部日志
    if result is not None:
        # 归档成功后把移动的 PDF 轻量入队 B 只读索引；钩子内部吞异常，不改变登记/通知结果。
        enqueue_archived_pdfs(core, result)
    return registered
