# 模块：项目/查询/适配器/脚本
# 查询网站适配器抽象基类

import logging
from abc import ABC, abstractmethod
from typing import Any, Optional, Tuple

from ..models import RESULT_KIND_NOT_FOUND, QueryResult
from ..search_strategy import (
    MATCH_SCORE,
    MATCH_SCORE_CONFIRMED,
    MATCH_SCORE_HIGH_CONFIDENCE,
    _parse_result_number,
    build_code_variants,
    build_query_target,
    match_result,
)

logger = logging.getLogger(__name__)


def pick_best_result(
    candidates: list[QueryResult], search_term: str
) -> Optional[QueryResult]:
    """从候选结果中挑最佳：精确匹配优先，否则取发布日期最新。

    2026-10-25 从 6 个适配器（ccsn/sppt/sppt_local/jtst/mee/nrsis）抽取，
    与原实现**逐行等价**：
    - 精确匹配用 `for + return`，首个命中即返回，不会走到 max 分支；
    - 无精确匹配时用 `max(..., key=publish_date)`；并列时返回输入顺序第一条。
    """
    if not candidates:
        return None
    for c in candidates:
        if c.standard_number == search_term:
            return c
    return max(candidates, key=lambda c: getattr(c, "publish_date", "") or "")


class BaseAdapter(ABC):
    """所有查询网站适配器的抽象基类。"""

    # 能力声明：是否支持从详情页补查替代关系
    supports_replaces_detail: bool = False

    @property
    @abstractmethod
    def site_name(self) -> str: ...

    @property
    @abstractmethod
    def site_label(self) -> str: ...

    def get_search_url(self) -> str:
        """获取查询 URL，优先级：site_config.search_url > 硬编码 SEARCH_URL/API_URL > base_url。

        渐进式迁移：适配器逐步用 site_config 的 search_url 替代硬编码，
        未配置时回退到硬编码常量（类属性 SEARCH_URL/API_URL），最终回退 base_url。
        """
        from ..site_config import get_site_config

        config = get_site_config(self.site_name)
        # 1. 配置中心 search_url（迁移后由配置驱动）
        if config and config.search_url:
            return config.search_url
        # 2. 硬编码回退（SEARCH_URL / API_URL，命名不统一）
        for attr in ("SEARCH_URL", "API_URL"):
            url = getattr(self, attr, "")
            if url:
                return str(url)
        # 3. base_url 回退（BaseAdapter 无 base_url 属性，从配置读）
        return config.base_url if config else ""

    # ──搜索（子类通常不需要重写，只需实现__和钩子）──

    def _search(self, search_term: str) -> Optional[QueryResult]:
        """单结果兼容接口。调 _search_candidates，精确匹配优先，否则选最新。
        子类可重写以满足特定站点逻辑。"""
        candidates = self._search_candidates(search_term)
        if not candidates:
            return None
        for c in candidates:
            if c.standard_number == search_term:
                self._post_process_result(c)
                return c
        best = max(candidates, key=lambda c: getattr(c, "publish_date", "") or "")
        self._post_process_result(best)
        return best

    def _try_exact_search(
        self,
        search_term: str,
        logical_code: str,
        number: int,
        year: int,
        part: int | None,
        accepted_statuses: set[str] | None = None,
    ) -> Optional[QueryResult]:
        """通用精确搜索：搜索→匹配状态→后处理。匹配到接受的状态则返回 QueryResult，否则 None。

        `accepted_statuses` 默认 `{"exact"}`：2026-11-25 修掉可变默认参数（set 会在调用间共享）。
        """
        if accepted_statuses is None:
            accepted_statuses = {"exact"}
        result = self._search(search_term)
        if result and result.is_found():
            _, status = match_result(
                logical_code, number, year, result.standard_name, result.standard_number, local_part=part
            )
            if status in accepted_statuses:
                result.match_status = status
                self._post_process_result(result)
                return result
        return None

    def _search_progressive(
        self,
        logical_code: str,
        number: int,
        year: int,
        part: int | None,
        num_prefix: str,
        num_suffix: str,
        target: str,
    ) -> Optional[QueryResult]:
        """渐进式搜索前4步：完整号直搜 → 空格回退 → 去前缀 → 去年份。

        target 已由 `build_query_target` 统一构造（批次10 B-12）。
        """
        no_year_target = build_query_target(logical_code, number, 0, part, num_prefix, num_suffix)

        # 第一步：完整标准号直接搜
        result = self._try_exact_search(target, logical_code, number, year, part)
        if result is not None:
            return result

        # 第二步：年份用空格分隔的回退（`GB/T 1 2020` 这类站点写法）
        if year:
            space_target = f"{no_year_target} {year}"
            if space_target != target:
                result = self._try_exact_search(space_target, logical_code, number, year, part)
                if result is not None:
                    return result

        # 第三步：去除类型词/系列词回退（如 `API STD 610` → `API 610`），保留字母后缀
        if num_prefix:
            no_prefix = build_query_target(logical_code, number, year, part, "", num_suffix)
            if no_prefix != target:
                result = self._try_exact_search(no_prefix, logical_code, number, year, part)
                if result is not None:
                    return result

        # 第四步：去年份回退
        result = self._try_exact_search(
            no_year_target, logical_code, number, year, part, accepted_statuses={"exact", "newer", "older"}
        )
        if result is not None:
            return result

        return None

    def query_with_strategy(
        self,
        logical_code: str,
        number: int,
        year: int,
        std_name: str = "",
        part: int | None = None,
        num_prefix: str = "",
        num_suffix: str = "",
    ) -> Optional[QueryResult]:
        """渐进式搜索：完整号直搜 → 空格回退 → 去前缀 → 去年份 → 代号变体。"""
        target = build_query_target(logical_code, number, year, part, num_prefix, num_suffix)

        result = self._search_progressive(logical_code, number, year, part, num_prefix, num_suffix, target)
        if result is not None:
            return result

        # 第五步：代号变体补充（接口/、、等）
        variants = build_code_variants(logical_code, number, year, num_prefix, part)
        best_score = -1
        best_result: Optional[QueryResult] = None
        best_match_status = ""
        for term in variants:
            candidates = self._search_candidates(term)
            if not candidates:
                continue
            for result in candidates:
                if result is None:
                    continue
                _, status = match_result(
                    logical_code,
                    number,
                    year,
                    result.standard_name,
                    result.standard_number,
                    local_part=part,
                )
                score = MATCH_SCORE.get(status, 0)
                if score > best_score:
                    best_score = score
                    best_result = result
                    best_match_status = status
                if score >= MATCH_SCORE_CONFIRMED:
                    break
            if best_score >= MATCH_SCORE_HIGH_CONFIDENCE:
                break

        if best_result is not None:
            best_result.match_status = best_match_status
            self._post_process_result(best_result)
            return best_result

        return QueryResult(
            standard_number=target,
            error_message="未找到匹配结果",
            source_site=self.site_name,
            result_kind=RESULT_KIND_NOT_FOUND,
        )

    def _search_candidates(self, search_term: str) -> list[QueryResult]:
        """搜索候选项，默认逐条搜索。子类可重写以返回多个结果（翻页等）。"""
        result = self._search(search_term)
        if result and result.is_found():
            return [result]
        return []

    def _build_search_data(self, search_term: str) -> dict[str, Any]:
        """构建搜索请求 data。子类可重写以添加额外字段（如 status 过滤）。"""
        return {"current": 1, "size": 15, "key": search_term}

    def _post_search_candidates(self, search_term: str) -> list[QueryResult]:
        """POST 搜索候选（通用实现）。子类的 _search_candidates 可委托此方法。

        注意：safe_post 通过懒加载导入（pilotstd.query.network），测试 mock 时
        需 patch 'pilotstd.query.network.safe_post' 而非本模块。"""
        data = self._build_search_data(search_term)
        from ..network import safe_post

        resp = safe_post(
            self._session,  # type: ignore[attr-defined]
            self.get_search_url(),
            self.site_name,
            data=data,
            timeout=15,
        )
        if resp is None or resp.status_code != 200:
            return []

        try:
            payload = resp.json()
        except ValueError as e:
            logger.warning(
                "适配器 %s 搜索响应解析失败（本次返回空结果）: %s",  # i18n-allow: 内部运维日志
                getattr(self, "site_name", "?"),
                e,
            )
            return []

        records = payload.get("records", [])
        if not records:
            return []

        return [self._parse_result(rec, search_term) for rec in records]  # type: ignore[attr-defined]

    def _post_process_result(self, result: QueryResult) -> None:
        """结果后处理钩子。基类为空实现，子类按需重写（如 csres/hbba/njbz365）。"""

    @staticmethod
    def _detect_split_parts(candidates: list[Tuple[QueryResult, int]], local_number: int) -> str:
        """检测标准是否被拆分为多个部分。

        同 number 出现 ≥2 个不同 part 时，返回逗号分隔的部分编号列表。
        """
        if len(candidates) < 2:
            return ""
        part_nums = set()
        for result, score in candidates:
            parsed = _parse_result_number(result.standard_number)
            if not parsed:
                continue
            if parsed.get("number") == local_number:
                p = parsed.get("part")
                if p is not None:
                    part_nums.add(result.standard_number)
        if len(part_nums) >= 2:
            return ", ".join(sorted(part_nums))
        return ""
