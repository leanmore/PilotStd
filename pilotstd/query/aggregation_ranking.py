"""聚合搜索排序模型（R7）——纯函数可单测，`AggregationService` 只负责调用。

设计目标（用户裁定「先给能直接用的」）：
1. **置信度（既有契约保留）**：`exact` 恒在 `keyword` 前（+2.0），保证「查具体标准号时精确命中排第一」
   不回退；
2. **状态优先**：现行 > 即将实施 > 未知（中性）> 废止/作废；
3. **多站交叉验证**：同一标准号被多站命中说明可信度更高（2 站 +0.1、3 站及以上 +0.2 封顶）；
4. **站点权重**：`query.aggregate.site_weights` 可配（默认 gov 类高、样例/企业类低，未知 1.0），
   取 `sources` 中最高权重 ×0.2 —— 多站命中时由最可信站点决定站点分；
5. **可下载性**：能力表 `downloadable=true` +0.15（不可下载**不加负分**，避免把「拿不到文件」
   压到正常标准之后）；
6. **稳定排序**：`(-rank_score, standard_number)`，同分按标准号，结果确定可断言。

`rank_reason` 是稳定机器键：`<status_key>[/<N>sites][/downloadable]`，前端按 `/` 分段做三语本地化
（Python 侧不写死中文，同时满足 G-047 与三语要求）。
"""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

# 配置值来自 DB/JSON，类型不可信；非法权重只告警一次，避免每次聚合检索都刷日志
logger = logging.getLogger(__name__)
_invalid_weight_warned = False

# 站点权重配置键（`pilotstd/core/config/defaults.py` 同步登记；缺配置时用内置默认）
CONFIG_SITE_WEIGHTS = "query.aggregate.site_weights"

# 默认站点权重：gov/官方权威源 > 1.0，样例/商业聚合源 < 1.0；未登记站点回退 1.0。
# 只登记「有明确可信度差异」的站点，避免维护一张永远追不上新适配器的全量表。
DEFAULT_SITE_WEIGHTS: dict[str, float] = {
    # 政府/官方权威源（高）
    "std_gov": 1.3,
    "dbba": 1.2,
    "hbba": 1.2,
    "ahbz": 1.2,
    "cqis": 1.2,
    "mee": 1.2,
    "miit": 1.2,
    "ncha": 1.2,
    "nrsis": 1.2,
    "jtst": 1.2,
    "jjg": 1.2,
    # 官方平台/国际权威源（中高）
    "energy": 1.1,
    "sppt": 1.1,
    "sppt_local": 1.1,
    "ttbz": 1.1,
    "cssn": 1.1,
    "iso_gov": 1.1,
    "asme": 1.1,
    "api_webstore": 1.1,
    # 样例/商业聚合源（低）：题录可参考，但权威性与可下载性弱于官方源
    "gongbiaoku": 0.8,
    "njbz365": 0.7,
    "csres": 0.9,
    "tdpress": 0.9,
}

# 状态分档：与 `AggregationItem.status_key`（pilotstd/core/status.py）对齐；未知/缺失一律中性 0
STATUS_SCORES: dict[str, float] = {
    "active": 0.4,
    "upcoming": 0.2,
    "pending": 0.1,
    "unknown": 0.0,
    "withdrawn": -0.2,
    "superseded": -0.2,
    "voided": -0.2,
    "expired": -0.2,
}

# 置信度基础分：沿用「精确命中优先」的既有排序契约（既有单测锁定 exact 在 keyword 前）
EXACT_CONFIDENCE_BONUS = 2.0
# 多站交叉验证加成：2 站 +0.1、3 站及以上 +0.2（封顶，不随站点数线性增长）
CROSS_SITE_BONUS_2 = 0.1
CROSS_SITE_BONUS_CAP = 0.2
# 可下载性加成：只有 true 加分，false 不加负分
DOWNLOADABLE_BONUS = 0.15
# 站点权重缩放系数：权重 1.3 → +0.26、0.7 → +0.14；站点分不压过状态/多站因子
SITE_WEIGHT_FACTOR = 0.2


def _warn_invalid_weight(value: Any) -> None:
    """非法权重只告警一次（配置错误要可见，但不能每轮聚合检索刷屏）。"""
    global _invalid_weight_warned
    if _invalid_weight_warned:
        return
    _invalid_weight_warned = True
    logger.warning("aggregate site weight invalid, ignored: %r", value)


def _to_weight(value: Any) -> float | None:
    """配置权重转正数；非法/非有限值返回 None（调用方回退默认）。"""
    try:
        weight = float(value)
    except (TypeError, ValueError):
        _warn_invalid_weight(value)
        return None
    if not math.isfinite(weight):  # NaN/Inf 不能进排序
        return None
    return weight if weight > 0 else None


def normalize_site_weights(raw: Any) -> dict[str, float]:
    """把配置值归一为 {站点: 权重}：内置默认打底，配置项覆盖，非法值忽略。

    未知站点由 `site_weight()` 回退 1.0；配置不是映射（缺配置/类型错误）时返回内置默认副本。
    """
    merged = dict(DEFAULT_SITE_WEIGHTS)
    if not isinstance(raw, Mapping):
        return merged
    for site, value in raw.items():
        weight = _to_weight(value)
        if site and weight is not None:
            merged[str(site)] = weight
    return merged


def status_score(status_key: str) -> float:
    """状态分：现行 0.4 / 即将实施 0.2 / 未知中性 0 / 废止作废 -0.2。"""
    return STATUS_SCORES.get(str(status_key or "").strip().lower(), 0.0)


def site_weight(site: str, weights: Mapping[str, float] | None = None) -> float:
    """单站权重：配置/默认表命中用命中值，未知站点回退 1.0。"""
    source = weights if isinstance(weights, Mapping) else DEFAULT_SITE_WEIGHTS
    weight = _to_weight(source.get(str(site or "")))
    return weight if weight is not None else 1.0


def top_site_weight(sources: Iterable[str], weights: Mapping[str, float] | None = None) -> float:
    """多站命中取最高权重（最可信来源决定站点分）；空来源回退 1.0。"""
    best = 1.0
    for site in sources:
        best = max(best, site_weight(site, weights))
    return best


def cross_site_bonus(source_count: int) -> float:
    """多站交叉验证加成：2 站 +0.1，3 站及以上 +0.2（封顶）。"""
    if source_count >= 3:
        return CROSS_SITE_BONUS_CAP
    if source_count == 2:
        return CROSS_SITE_BONUS_2
    return 0.0


def downloadable_bonus(downloadable: bool) -> float:
    """可下载性加成：仅 true 加分；false/未标注不加负分。"""
    return DOWNLOADABLE_BONUS if downloadable else 0.0


def score_item(
    *,
    status_key: str,
    confidence: str,
    sources: Sequence[str],
    downloadable: bool = False,
    weights: Mapping[str, float] | None = None,
) -> float:
    """单条聚合结果的最终排序分（保留 4 位小数，便于 API 断言与稳定排序）。"""
    score = EXACT_CONFIDENCE_BONUS if str(confidence or "") == "exact" else 0.0
    score += status_score(status_key)
    score += cross_site_bonus(len(sources))
    score += downloadable_bonus(downloadable)
    score += top_site_weight(sources, weights) * SITE_WEIGHT_FACTOR
    return round(score, 4)


def rank_reason(*, status_key: str, sources: Sequence[str], downloadable: bool = False) -> str:
    """排序理由机器键：`<status>[/<N>sites][/downloadable]`（前端三语本地化）。"""
    tokens = [str(status_key or "").strip().lower() or "unknown"]
    if len(sources) >= 2:
        tokens.append(f"{len(sources)}sites")
    if downloadable:
        tokens.append("downloadable")
    return "/".join(tokens)


def rank_sort_key(score: float, standard_number: str) -> tuple[float, str]:
    """稳定排序键：分数降序、同分按标准号升序（结果确定，不依赖输入顺序）。"""
    return (-float(score), str(standard_number or ""))
