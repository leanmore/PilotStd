# 模块：项目/查询/引擎/单条查询有界重试（别名代号 + 分部回退）
"""`_query_one` 的 not_found 有界重试：别名变体（≤2）→ DB 已知分部（≤2），命中即止。

## 为什么需要
- **别名**：站点/公告把同一标准写成 `ANSI/API 610`、`NBSHT 137`、`JBZQ 4763` 等，
  首次用原始代号查询 not_found 时，用 `canonical_code` 与家族变体再查一次即可命中；
- **分部回退**：生产实证 `GB/T 150-2024` 正常查询能命中 `GB/T 150.1-2024`（有名称），
  说明「基号 → 分部系列」是真实可回退路径。但**只允许从 DB 已知分部取候选**
  （`file_index`/`standard_validity`），不得对任意基号盲拼 `.1`。

## 边界（用户确认）
- 请求放大有界：单条最多 2 个别名代号 + 2 个分部号，且只在**首次 not_found** 后触发；
- 网络故障不触发：`get_monitor().total_errors` 增长时直接返回原结果（避免故障期放大请求）；
- 带日志留痕（`[ALIAS_RETRY]`/`[PART_FALLBACK]`），便于生产按标准号 grep；
- 重试结果原样返回（站点返回的标准号/名称不被改写），原始输入由调用方/DB 键保留。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from ...core.std_code_alias import (
    MAX_ALIAS_RETRY,
    canonical_code,
    part_fallback_candidates,
    query_code_candidates,
)
from ..models import RESULT_KIND_NOT_FOUND, RESULT_KIND_SITE_FAILED, QueryResult
from ..network import get_monitor
from ..routing.router_v2 import is_v2_enabled

if TYPE_CHECKING:
    from ._single import SingleQueryHandler

logger = logging.getLogger(__name__)


def query_with_retry(
    handler: "SingleQueryHandler",
    logical_code: str,
    number: int,
    year: int,
    std_name: str = "",
    part: int | None = None,
    force_refresh: bool = False,
    num_prefix: str = "",
    preferred_site: str | None = None,
    num_suffix: str = "",
) -> QueryResult:
    """单条查询：先查一次，首次无结果时按别名/分部**有界重试**。

    - 命中或网络故障（`get_monitor().total_errors` 增长）⇒ 直接返回原结果；
    - 明确 `not_found` ⇒ 别名代号（≤2）+ DB 已知分部（≤2）；
    - v2 路由把「全链无结果」收敛成 `site_failed`，该分支只放宽到别名代号
      （不追加分部请求，避免把站点故障放大成分部轰炸）。
    """
    network_errors_before = get_monitor().total_errors
    result = handler._query_one_core(
        logical_code=logical_code,
        number=number,
        year=year,
        std_name=std_name,
        part=part,
        force_refresh=force_refresh,
        num_prefix=num_prefix,
        preferred_site=preferred_site,
        num_suffix=num_suffix,
    )
    if result is None or result.is_found() or get_monitor().total_errors > network_errors_before:
        return result
    kind = result.resolved_kind()
    v2_site_failed = kind == RESULT_KIND_SITE_FAILED and is_v2_enabled()
    if kind != RESULT_KIND_NOT_FOUND and not v2_site_failed:
        return result
    retried = retry_with_variants(
        handler,
        logical_code=logical_code,
        number=number,
        year=year,
        std_name=std_name,
        part=part,
        num_prefix=num_prefix,
        num_suffix=num_suffix,
        preferred_site=preferred_site,
        allow_part_fallback=kind == RESULT_KIND_NOT_FOUND,
    )
    return retried if retried is not None else result


def build_alias_retries(logical_code: str) -> list[str]:
    """首次失败后的别名代号候选（跳过原始写法），最多 `MAX_ALIAS_RETRY` 个。"""
    return list(query_code_candidates(logical_code, limit=MAX_ALIAS_RETRY + 1)[1:])


def build_part_retries(part_lookup: Any, code: str, number: int) -> list[int]:
    """从 DB 已知分部生成受限候选（优先 `.1`）；无 lookup/查询失败返回空列表。"""
    if part_lookup is None or not code or not number:
        return []
    try:
        known_parts = part_lookup(code, number)
    except Exception as exc:  # noqa: BLE001 — 分部查询失败只降级为"不回退"
        # G-050：except 内不得只用 debug；真实故障（缺表/DB 异常）按 warning 留痕。
        logger.warning("分部回退查询失败 code=%s number=%s: %s", code, number, exc)  # i18n-allow: 内部运维日志
        return []
    return list(part_fallback_candidates(known_parts))


def retry_with_variants(
    handler: "SingleQueryHandler",
    *,
    logical_code: str,
    number: int,
    year: int,
    std_name: str,
    part: int | None,
    num_prefix: str,
    num_suffix: str,
    preferred_site: str | None,
    allow_part_fallback: bool = True,
) -> QueryResult | None:
    """按「别名代号 → DB 已知分部」顺序有界重试；命中返回结果，否则 None。

    `allow_part_fallback=False` 时只试别名代号（用于 v2 `site_failed` 的保守分支）。
    """
    core = handler._core
    for alias_code in build_alias_retries(logical_code):
        result = handler._query_one_core(
            logical_code=alias_code,
            number=number,
            year=year,
            std_name=std_name,
            part=part,
            force_refresh=False,
            num_prefix=num_prefix,
            preferred_site=preferred_site,
            num_suffix=num_suffix,
        )
        if result is not None and result.is_found():
            logger.info(
                "[ALIAS_RETRY] %s %s-%s 经别名 %s 命中 @%s",  # i18n-allow: 内部运维日志
                logical_code,
                number,
                year,
                alias_code,
                getattr(result, "source_site", ""),
            )
            return result
    # 分部回退只在「基号无 part」时启用以避免把已有分部号改错
    if allow_part_fallback and part is None:
        for part_candidate in build_part_retries(
            getattr(core, "part_lookup", None), canonical_code(logical_code), number
        ):
            result = handler._query_one_core(
                logical_code=logical_code,
                number=number,
                year=year,
                std_name=std_name,
                part=part_candidate,
                force_refresh=False,
                num_prefix=num_prefix,
                preferred_site=preferred_site,
                num_suffix=num_suffix,
            )
            if result is not None and result.is_found():
                logger.info(
                    "[PART_FALLBACK] %s %s-%s 经已知分部 .%s 命中 @%s",  # i18n-allow: 内部运维日志
                    logical_code,
                    number,
                    year,
                    part_candidate,
                    getattr(result, "source_site", ""),
                )
                return result
    return None


__all__ = ["build_alias_retries", "build_part_retries", "query_with_retry", "retry_with_variants"]
