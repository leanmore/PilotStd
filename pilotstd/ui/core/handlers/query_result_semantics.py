# 模块：项目/界面/核心/处理器/查询结果语义
"""查询结果四分类的界面消费层（Win B1，0.250.0）。

## 背景（0.240/0.246 共享层已具备、Win UI 未消费）

共享查询结果 `QueryResult` 已带四分类 `result_kind`（`matched` / `not_found` /
`unrecognized` / `site_failed`，见 `pilotstd/query/models.py`）、输入形态 `input_kind`
（`number` / `mixed_with_name` / `name_only` / `unrecognized`，见
`pilotstd/core/query_input.py`）、用户原文 `raw_input` 与未识别引导 `guidance` /
`guidance_url`（见 `pilotstd/query/result_meta.py`）。Win 查询 UI 此前只写「已查询/空」
简化状态，站点失败被折叠进「待确认」且不展示原因。

## 职责边界（单一事实源）

- **只消费**共享语义：分类读 `QueryResult.resolved_kind()`，计数读
  `BatchQueryStats.from_results()`（唯一统计口径）；本模块**禁止**读取
  `error_message` 自行 if/else 重新分类（否则 UI 会出现第二套事实源）。
- 只把共享枚举值翻译为 i18n 文案（键见 `pilotstd/i18n/*.json`），不写死中文（G-047）。
- 零 Qt 依赖：Qt 控件构建在 `query_result_kind_panel.py`，本模块可直接单测。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from pilotstd.core.query_input import (
    KIND_MIXED,
    KIND_NAME_ONLY,
    KIND_NUMBER,
    KIND_UNRECOGNIZED,
)
from pilotstd.i18n import _ as tr
from pilotstd.i18n.datetime_format import format_datetime
from pilotstd.query.models import (
    CACHE_STATE_STALE,
    RESULT_KIND_MATCHED,
    RESULT_KIND_NOT_FOUND,
    RESULT_KIND_SITE_FAILED,
    RESULT_KIND_UNRECOGNIZED,
    BatchQueryStats,
)
from pilotstd.query.result_meta import GUIDANCE_KEY

# 四分类 → i18n 键（键集与 `pilotstd.query.models.RESULT_KINDS` 一致；本模块不定义类别）
RESULT_KIND_LABEL_KEYS: dict[str, str] = {
    RESULT_KIND_MATCHED: "query.result.kind.matched",
    RESULT_KIND_NOT_FOUND: "query.result.kind.not_found",
    RESULT_KIND_UNRECOGNIZED: "query.result.kind.unrecognized",
    RESULT_KIND_SITE_FAILED: "query.result.kind.site_failed",
}
# 输入形态 → i18n 键（闭集与 `pilotstd.core.query_input.QUERY_INPUT_KINDS` 一致）
INPUT_KIND_LABEL_KEYS: dict[str, str] = {
    KIND_NUMBER: "query.input.kind.number",
    KIND_MIXED: "query.input.kind.mixed_with_name",
    KIND_NAME_ONLY: "query.input.kind.name_only",
    KIND_UNRECOGNIZED: "query.input.kind.unrecognized",
}
# 四类计数文案复用共享通知模板：UI 与通知对同一事实使用同一措辞（避免两套计数文案）
_COUNTS_KEY = "notification.query.batch_query_summary.body.stats"


@dataclass(frozen=True)
class QueryResultSummary:
    """一次批量查询的四分类汇总（计数来自 `BatchQueryStats.from_results`）。

    `failed` / `unrecognized` 保留结果对象本身，供汇总明细与名称搜索引导展示；
    分类由 `QueryResult.resolved_kind()` 决定，本类不做二次判定。
    """

    stats: BatchQueryStats
    failed: tuple[Any, ...] = ()
    unrecognized: tuple[Any, ...] = ()

    @property
    def total(self) -> int:
        """本次汇总覆盖的结果条数（与 `stats.total` 同口径）。"""
        return self.stats.total

    @property
    def has_issues(self) -> bool:
        """是否存在需要用户关注的结果（站点失败或未识别）。"""
        return bool(self.failed or self.unrecognized)


def result_kind(result: Any) -> str:
    """读取共享四分类（唯一来源 `QueryResult.resolved_kind()`，本层不重新判定）。"""
    # 用**类型**判定方法是否存在：替身对象会把任意属性名都伪造为可调用对象，
    # 直接读实例属性会调用到假方法。真实 QueryResult 的方法定义在类上。
    resolver = getattr(type(result), "resolved_kind", None)
    if callable(resolver):
        return str(result.resolved_kind())
    # 兼容旧替身/夹具：没有 resolved_kind 时只认显式字段，不推断（不制造第二套分类）
    explicit = getattr(result, "result_kind", "")
    explicit = explicit if isinstance(explicit, str) else ""
    return explicit if explicit in RESULT_KIND_LABEL_KEYS else ""


def result_kind_label(result: Any) -> str:
    """四分类的中文/三语文案（未知枚举值回退为原始值，便于发现契约漂移）。"""
    kind = result_kind(result)
    key = RESULT_KIND_LABEL_KEYS.get(kind)
    return tr(key) if key else kind


def input_kind_label(result: Any) -> str:
    """输入形态的中文/三语文案；空/未知形态返回空串（不展示原始英文枚举）。"""
    kind = getattr(result, "input_kind", "")
    kind = kind if isinstance(kind, str) else ""
    key = INPUT_KIND_LABEL_KEYS.get(kind)
    return tr(key) if key else ""


def raw_input_text(result: Any) -> str:
    """结果回显的用户原文（共享 `raw_input`，管道查询为规范编号）。"""
    value = getattr(result, "raw_input", "")
    return value.strip() if isinstance(value, str) else ""


def source_label(result: Any) -> str:
    """结果来源站点标签（空时用共享「未知」文案）。"""
    value = getattr(result, "source_site", "")
    value = value if isinstance(value, str) else ""
    return value or tr("query.result.source_unknown")


def work_status_text(result: Any, source: str = "") -> str:
    """工作状态列文本：命中沿用「已查询(站点)」，其余三类直接显示分类名。

    分类名全部来自共享四分类 + i18n，不在 UI 侧根据“有没有名称/错误”自行判断。
    B0.6：`cache_state="stale"`（网络失败回退旧缓存）在状态后追加"缓存，可能过期"标注。
    """
    kind = result_kind(result)
    if kind == RESULT_KIND_MATCHED:
        text = tr("query.result.work_status.matched").format(source=source or source_label(result))
        if getattr(result, "cache_state", "") == CACHE_STATE_STALE:
            text += tr("query.result.cache.stale_suffix")
        return text
    return result_kind_label(result)


def failure_reason(result: Any) -> str:
    """站点失败原因（共享 `error_message` 原文，仅折叠换行/多余空白）。"""
    message = getattr(result, "error_message", "")
    if not isinstance(message, str):
        return ""
    return " ".join(message.split())


def failure_reason_code(result: Any) -> str:
    """站点失败稳定原因码（B1：与任务历史同一分类器，界面可分组）。"""
    from pilotstd.core.task_reason import classify_error

    return classify_error(failure_reason(result))


def failure_reason_label(result: Any) -> str:
    """站点失败原因的中文/三语标签（未知码回退 unknown 文案）。"""
    return tr(f"query.result.failure_reason_code.{failure_reason_code(result)}")


def guidance_text(result: Any) -> str:
    """未识别结果的名称搜索引导：优先共享 `guidance`，缺失时取共享 i18n 键文案。"""
    if result_kind(result) != RESULT_KIND_UNRECOGNIZED:
        return ""
    guidance = getattr(result, "guidance", "")
    if isinstance(guidance, str) and guidance:
        return guidance
    return tr(GUIDANCE_KEY)


def build_cell_tooltip(result: Any) -> str:
    """结果行 tooltip：分类 + 输入形态 + 原始输入（+ 站点失败原因/名称搜索引导/缓存时间）。"""
    kind = result_kind(result)
    lines = [tr("query.result.tooltip.kind").format(kind=result_kind_label(result))]
    input_label = input_kind_label(result)
    if input_label:
        lines.append(tr("query.result.tooltip.input_kind").format(kind=input_label))
    raw = raw_input_text(result)
    if raw:
        lines.append(tr("query.result.tooltip.raw_input").format(text=raw))
    if getattr(result, "cache_state", "") == CACHE_STATE_STALE:
        lines.append(tr("query.result.tooltip.cache_stale"))
        cached_at = getattr(result, "cached_at", "")
        if isinstance(cached_at, str) and cached_at:
            lines.append(tr("query.result.tooltip.cached_at").format(time=format_datetime(cached_at)))
    if kind == RESULT_KIND_SITE_FAILED:
        reason = failure_reason(result)
        if reason:
            lines.append(tr("query.result.tooltip.failure_reason").format(reason=reason))
    if kind == RESULT_KIND_UNRECOGNIZED:
        lines.append(tr("query.result.tooltip.guidance").format(guidance=guidance_text(result)))
    return "\n".join(line for line in lines if line)


def build_result_summary(results: Sequence[Any] | None) -> QueryResultSummary:
    """按共享口径汇总查询结果（计数 = `BatchQueryStats.from_results`）。

    Args:
        results: 本次查询的逐条结果（`QueryResult`）；`None`/空按 0 条处理。
    """
    items = [result for result in (results or ()) if result is not None]
    stats = BatchQueryStats.from_results(items)
    failed = tuple(result for result in items if result_kind(result) == RESULT_KIND_SITE_FAILED)
    unrecognized = tuple(result for result in items if result_kind(result) == RESULT_KIND_UNRECOGNIZED)
    return QueryResultSummary(stats=stats, failed=failed, unrecognized=unrecognized)


def build_counts_text(summary: QueryResultSummary) -> str:
    """四类计数的一行文案：成功 / 未收录 / 未识别 / 站点失败（复用共享通知模板）。"""
    return tr(_COUNTS_KEY).format(
        found=summary.stats.found,
        not_found=summary.stats.not_found,
        unrecognized=summary.stats.unrecognized,
        failed=summary.stats.failed,
    )


def failure_lines(summary: QueryResultSummary) -> list[str]:
    """站点失败明细行：编号（或原文）— 站点 — 原因标签 + 原文，供汇总弹窗单列。"""
    lines: list[str] = []
    for result in summary.failed:
        number = str(getattr(result, "standard_number", "") or "") or raw_input_text(result)
        reason = failure_reason(result) or tr("query.result.failure_reason_unknown")
        lines.append(
            tr("query.result.summary.failed_item").format(
                number=number,
                site=source_label(result),
                reason=f"{failure_reason_label(result)}：{reason}",
            )
        )
    return lines


def guidance_lines(summary: QueryResultSummary) -> list[str]:
    """未识别明细行：原文 — 名称搜索引导，供汇总弹窗单列。"""
    lines: list[str] = []
    for result in summary.unrecognized:
        raw = raw_input_text(result) or str(getattr(result, "standard_number", "") or "")
        lines.append(
            tr("query.result.summary.unrecognized_item").format(
                raw=raw,
                guidance=guidance_text(result),
            )
        )
    return lines


def guidance_placeholder() -> str:
    """「按名称搜索」不可用时的回退说明（无宿主回调的独立使用场景；B2 起正常路径是按钮）。"""
    return tr("query.result.summary.aggregate_placeholder")
