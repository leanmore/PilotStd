# 模块：项目/查询/结果元数据回填
"""查询结果元数据（输入形态 / 用户原文 / 名称搜索引导）的补全规则（0.246.0）。

## 背景（生产 v0.245 实测）

`POST /api/query` 输入 `TSG 气瓶安全技术规程 23-2021` → 结果行 `standard_number=TSG 23-2021`、
`result_kind=matched`，但 `input_kind=""`、`raw_input=""`（只有 unrecognized 行有值）。
根因：`ScheduledService.query_by_numbers` 只在**自建**的 unrecognized 占位行上写这两个字段；
命中/未收录/站点失败行直接是查询引擎返回对象，从未按输入下标回填。

## 口径（唯一实现）

- `input_kind` / `raw_input` 对**所有**结果行都有值：
  `query_by_numbers` 按**原输入下标**回填（与 Q-02 下载目标错位修复同一索引对齐思路）；
  管道查询 `_finalize_query` 按条目下标回填（管道输入来自扫描文件名，无用户原文，
  `raw_input` 回显规范编号）。
- `guidance` / `guidance_url` 只对**未识别输入**（`result_kind=unrecognized`，即
  `input_kind ∈ {name_only, unrecognized}`）填充：可读引导 + 聚合页深链
  `/aggregate?q=<原文 URL 编码>`（Q-07：名称查询统一走聚合搜索，前端直接消费深链）。
"""

from __future__ import annotations

from typing import Any, Sequence
from urllib.parse import quote

from pilotstd.core.query_input import KIND_NUMBER, QUERY_INPUT_KINDS

from .models import RESULT_KIND_UNRECOGNIZED

# 未识别输入的可读引导（i18n 键；三语见 `pilotstd/i18n/*.json`）
GUIDANCE_KEY = "query.result.guidance.name_search"
# 聚合搜索页路由（前端 `web/src/router.ts` 的同名路由；`?q=` 深链 0.245 已支持）
AGGREGATE_PATH = "/aggregate"


def apply_number_input_meta(inputs: Sequence[Any], results: Sequence[Any]) -> None:
    """按**原输入下标**给每条结果回填 `input_kind` / `raw_input`（就地修改）。

    只在字段为空时回填，不覆盖已有值（引擎/占位行已标注时以既有口径为准）。
    结果比输入短时按能对齐的部分回填——**绝不按结果自带编号反查**，避免同名/同号串行。
    """
    for index, result in enumerate(results):
        if index >= len(inputs):
            break
        query_input = inputs[index]
        kind = str(getattr(query_input, "kind", "") or "")
        if not str(getattr(result, "input_kind", "") or "") and kind in QUERY_INPUT_KINDS:
            result.input_kind = kind
        if not str(getattr(result, "raw_input", "") or ""):
            result.raw_input = str(getattr(query_input, "original", "") or "")


def apply_pipeline_input_meta(items: Sequence[Any], results: Sequence[Any]) -> None:
    """管道查询按条目下标回填元数据（长度不等时跳过，宁可缺字段也不串号）。

    管道输入是扫描阶段从文件名解析出的条目，没有「用户原串」；`raw_input` 回显条目的
    规范编号（`get_full_number()`），`input_kind` 恒为 `number`（条目已通过结构化解析）。
    """
    if len(items) != len(results):
        return
    for item, result in zip(items, results):
        if not str(getattr(result, "input_kind", "") or ""):
            result.input_kind = KIND_NUMBER
        if not str(getattr(result, "raw_input", "") or ""):
            getter = getattr(item, "get_full_number", None)
            number = getter() if callable(getter) else ""
            result.raw_input = str(number or getattr(result, "standard_number", "") or "")


def apply_guidance(results: Sequence[Any], text: str = "") -> None:
    """给未识别结果补可读引导与聚合页深链（就地修改；幂等）。

    `text` 为空时取 i18n 文案（`query.result.guidance.name_search`）；深链 `q` 参数
    取用户原文并整体 URL 编码（`/`、空格、中文都由 `quote(safe="")` 转义）。
    """
    keys = [result for result in results if getattr(result, "resolved_kind", lambda: "")() == RESULT_KIND_UNRECOGNIZED]
    if not keys:
        return
    from pilotstd.i18n import t

    guidance = text or t(GUIDANCE_KEY)
    for result in keys:
        raw = str(getattr(result, "raw_input", "") or getattr(result, "standard_number", "") or "").strip()
        result.guidance = guidance
        result.guidance_url = f"{AGGREGATE_PATH}?q={quote(raw, safe='')}" if raw else ""
