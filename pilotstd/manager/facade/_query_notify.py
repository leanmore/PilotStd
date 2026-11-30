# 模块：项目/管理器/门面/_查询_通知脚本
"""查询结果四分类 → 通知计划（0.240.0，fix/query-input-classification）。

## 背景（生产真机）

旧 `_finalize_query` 把**任何** `error_message` 都当「查询失败」逐条发 `query_failed`(error)：
站点「未收录」与输入「无法识别」因此都被报成「标准查询失败：未找到匹配结果」，
用户既看不出是数据没有，也看不出是自己输错了。

## 本模块的口径（唯一实现）

| `result_kind` | 通知动作 |
|---------------|---------|
| `matched` | 只计入汇总「成功」 |
| `not_found` | 计入汇总「未收录」+ 明细（说明性 warning，不发单条 error） |
| `unrecognized` | 汇总为**一条引导**（检查格式/名称搜索），不发单条 error |
| `site_failed` | **唯一**逐条发 `query_failed`(error) 的类别（≤5 条防轰炸） |

汇总事件路由（与既有互斥口径兼容）：
- 全部可解析输入都未命中（无未识别/站点失败）⇒ `query_empty`（"共 N 条均未查询到结果"）；
- 全部输入都未识别 ⇒ `query_empty` 的**引导形态**（标题切「标准号未识别」+ 原文前 5 条）；
- 其余 ⇒ `batch_query_summary`（四分类计数 + 未收录/未识别明细 + 站点失败明细）。

级别（`batch_query_summary`）：有站点失败 → error；有未收录/未识别/待确认 → warning；
全成功 → info。说明性缺口不惊扰（warning 而非 error），站点故障才 error。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from ...query.models import (
    RESULT_KIND_NOT_FOUND,
    RESULT_KIND_SITE_FAILED,
    RESULT_KIND_UNRECOGNIZED,
    BatchQueryStats,
)

# 单条失败通知上限（防轰炸；明细仍在批量汇总里全量保留）
MAX_QUERY_FAILED_EVENTS = 5
# 引导型通知附「原输入」前 N 条（任务包口径）
MAX_UNRECOGNIZED_SAMPLES = 5


@dataclass(frozen=True)
class QueryNotificationPlan:
    """一次批量查询收尾要发的事件：`event` 只能是 query_empty / batch_query_summary。"""

    event: str
    payload: dict[str, Any]


def _std_number(result: Any) -> str:
    """取结果的可读编号/原输入（未识别时优先回显用户原文）。"""
    raw_input = str(getattr(result, "raw_input", "") or "").strip()
    number = str(getattr(result, "standard_number", "") or "").strip()
    return raw_input or number


def group_results(results: Sequence[Any]) -> dict[str, list[Any]]:
    """按四分类分组（顺序保持结果原序）。"""
    groups: dict[str, list[Any]] = {
        RESULT_KIND_NOT_FOUND: [],
        RESULT_KIND_UNRECOGNIZED: [],
        RESULT_KIND_SITE_FAILED: [],
    }
    for result in results:
        kind = result.resolved_kind()
        if kind in groups:
            groups[kind].append(result)
    return groups


def build_query_failed_payloads(results: Sequence[Any]) -> list[dict[str, Any]]:
    """逐条 `query_failed` 载荷：**只取 site_failed**（≤5 条）。

    站点/网络/鉴权/配额异常才需要用户介入；未收录与未识别不进这里（见模块 docstring）。
    """
    payloads: list[dict[str, Any]] = []
    for result in results:
        if result.resolved_kind() != RESULT_KIND_SITE_FAILED:
            continue
        number = str(getattr(result, "standard_number", "") or "").strip()
        if not number:
            continue
        payload: dict[str, Any] = {
            "standard_number": number,
            "error": str(getattr(result, "error_message", "") or ""),
        }
        std_name = str(getattr(result, "standard_name", "") or "").strip()
        if std_name:
            payload["standard_name"] = std_name
        payloads.append(payload)
        if len(payloads) >= MAX_QUERY_FAILED_EVENTS:
            break
    return payloads


def _unrecognized_payload(groups: dict[str, list[Any]]) -> dict[str, Any]:
    """全部未识别时的引导载荷（标题切换 + 原文前 5 条）。"""
    items = [_std_number(result) for result in groups[RESULT_KIND_UNRECOGNIZED]]
    samples = [item for item in items if item][:MAX_UNRECOGNIZED_SAMPLES]
    return {
        "total": len(items),
        "standards": samples,
        "unrecognized": samples,
        "unrecognized_total": len(items),
        "name_only": any(
            str(getattr(result, "input_kind", "") or "") == "name_only"
            for result in groups[RESULT_KIND_UNRECOGNIZED]
        ),
    }


def _failed_item_rows(results: Sequence[Any]) -> list[dict[str, Any]]:
    """站点失败的 4 列明细（复用 `build_failed_items_block` 的载荷口径）。"""
    rows: list[dict[str, Any]] = []
    for result in results:
        if result.resolved_kind() != RESULT_KIND_SITE_FAILED:
            continue
        rows.append(
            {
                "standard_number": str(getattr(result, "standard_number", "") or "-"),
                "standard_name": str(getattr(result, "standard_name", "") or "-"),
                "error_type": "unknown",
                "error_message": str(getattr(result, "error_message", "") or "-"),
            }
        )
    return rows


def build_query_summary_plan(
    stats: BatchQueryStats,
    results: Sequence[Any],
    correlation_id: str,
    pending_count: int = 0,
) -> QueryNotificationPlan:
    """按四分类产出**一条**汇总通知的事件与载荷（互斥口径见模块 docstring）。"""
    groups = group_results(results)
    not_found = groups[RESULT_KIND_NOT_FOUND]
    unrecognized = groups[RESULT_KIND_UNRECOGNIZED]

    if stats.total > 0 and stats.found == 0 and stats.failed == 0 and not not_found and unrecognized:
        return QueryNotificationPlan("query_empty", _unrecognized_payload(groups))
    if stats.total > 0 and stats.found == 0 and stats.failed == 0 and not unrecognized:
        standards = [r.standard_number for r in results if getattr(r, "standard_number", "")]
        return QueryNotificationPlan("query_empty", {"total": stats.total, "standards": standards})

    payload: dict[str, Any] = {
        "total": stats.total,
        "found": stats.found,
        "not_found": stats.not_found,
        "unrecognized": stats.unrecognized,
        "failed": stats.failed,
        "pending": pending_count,
        "results": [],
        "not_found_items": [r.standard_number for r in not_found if getattr(r, "standard_number", "")],
        "unrecognized_items": [_std_number(r) for r in unrecognized if _std_number(r)],
        "failed_items": _failed_item_rows(groups[RESULT_KIND_SITE_FAILED]),
        "correlation_id": correlation_id,
    }
    return QueryNotificationPlan("batch_query_summary", payload)


def summary_level(payload: dict[str, Any]) -> str:
    """汇总级别（与构建器同口径）：站点失败 error > 未收录/未识别 warning > info。

    `pending`（需人工确认）**不改变级别**——0.237 真机实证它曾被误当失败映射成 warning。
    """
    if int(payload.get("failed") or 0) > 0:
        return "error"
    if int(payload.get("not_found") or 0) > 0 or int(payload.get("unrecognized") or 0) > 0:
        return "warning"
    return "info"
