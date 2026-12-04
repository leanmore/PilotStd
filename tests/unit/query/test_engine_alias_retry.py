# tests/unit/query/test_engine_alias_retry.py
"""`_single._query_one` 有界重试（别名代号 + DB 已知分部）单测。

不联网、不建真实 QueryEngine：直接用 `SingleQueryHandler` 子类把 `_query_one_core`
替换成可编程替身，锁住「首次 not_found 后按候选顺序重试、命中即止、总量有界」。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from pilotstd.query.engine._single import SingleQueryHandler
from pilotstd.query.engine._single_retry import build_alias_retries, build_part_retries
from pilotstd.query.models import (
    RESULT_KIND_MATCHED,
    RESULT_KIND_NOT_FOUND,
    RESULT_KIND_SITE_FAILED,
    QueryResult,
)


def _not_found(code: str, part: int | None) -> QueryResult:
    return QueryResult(
        standard_number=f"{code} {part}",
        error_message="所有来源均未找到该标准",
        result_kind=RESULT_KIND_NOT_FOUND,
    )


def _found(code: str, part: int | None) -> QueryResult:
    return QueryResult(
        standard_number=f"{code} {part}",
        standard_name="标准名称",
        result_kind=RESULT_KIND_MATCHED,
    )


class _HandlerStub(SingleQueryHandler):
    """可编程单条查询内核替身：记录每次入参，按谓词决定命中。"""

    def __init__(self, found_when: Any, part_lookup: Any = None, first_kind: str = RESULT_KIND_NOT_FOUND) -> None:
        self._core = SimpleNamespace(part_lookup=part_lookup)
        self._routing = None
        self.found_when = found_when
        self.first_kind = first_kind
        self.calls: list[dict[str, Any]] = []

    def _query_one_core(self, **kwargs: Any) -> QueryResult:
        self.calls.append(kwargs)
        code = kwargs["logical_code"]
        part = kwargs.get("part")
        if len(self.calls) == 1 and self.first_kind == RESULT_KIND_SITE_FAILED:
            return QueryResult(
                standard_number=f"{code}",
                error_message="链上所有站点均失败",
                result_kind=RESULT_KIND_SITE_FAILED,
            )
        if self.found_when(code, part):
            return _found(code, part)
        return _not_found(code, part)


class TestBuildCandidates:
    def test_alias_candidates_skip_original(self) -> None:
        assert build_alias_retries("ANSI API") == ["API", "ANSI/API"]
        assert build_alias_retries("NBSHT") == ["NB/SH/T"]
        assert build_alias_retries("GB/T") == []

    def test_part_candidates_bounded_and_prefer_one(self) -> None:
        assert build_part_retries(lambda code, _number: [3, 1, 2], "GB/T", 150) == [1, 2]
        assert build_part_retries(None, "GB/T", 150) == []
        assert build_part_retries(lambda code, _number: [], "GB/T", 150) == []

    def test_part_lookup_exception_degrades(self) -> None:
        def _boom(code: str, _number: int) -> list[int]:
            raise RuntimeError("db down")

        assert build_part_retries(_boom, "GB/T", 150) == []


@pytest.fixture()
def allow_retry(monkeypatch: pytest.MonkeyPatch):
    """让 v2 分支的 site_failed 也走重试（生产默认 v2）。"""
    monkeypatch.setattr("pilotstd.query.engine._single_retry.is_v2_enabled", lambda: True)


@pytest.mark.usefixtures("allow_retry")
class TestRetryOnAlias:
    def test_alias_code_rescues_not_found(self) -> None:
        handler = _HandlerStub(lambda code, part: code == "API")
        result = handler._query_one("ANSI API", 610, 2004)
        assert result.is_found()
        assert [call["logical_code"] for call in handler.calls] == ["ANSI API", "API"]

    def test_no_alias_no_retry(self) -> None:
        handler = _HandlerStub(lambda code, part: False)
        result = handler._query_one("GB/T", 150, 2024)
        assert not result.is_found()
        assert len(handler.calls) == 1

    def test_site_failed_v2_also_retries(self) -> None:
        handler = _HandlerStub(lambda code, part: code == "API", first_kind=RESULT_KIND_SITE_FAILED)
        result = handler._query_one("ANSI/API", 610, 2004)
        assert result.is_found()
        assert [call["logical_code"] for call in handler.calls] == ["ANSI/API", "API"]

    def test_site_failed_v2_does_not_part_fallback(self) -> None:
        """v2 site_failed 语义可能混有站点故障：只试别名，不追加分部请求。"""
        handler = _HandlerStub(
            lambda code, part: True,
            part_lookup=lambda code, _number: [1, 2],
            first_kind=RESULT_KIND_SITE_FAILED,
        )
        handler._query_one("GB/T", 150, 2024)
        assert len(handler.calls) == 1

    def test_network_error_does_not_retry(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """网络故障期不放大请求：monitor 计数增长时直接返回原结果。"""
        import pilotstd.query.engine._single_retry as retry_mod

        monitor = SimpleNamespace(total_errors=0)
        monkeypatch.setattr(retry_mod, "get_monitor", lambda: monitor)
        handler = _HandlerStub(lambda code, part: True)

        def _core_with_network_error(**kwargs: Any) -> QueryResult:
            handler.calls.append(kwargs)
            monitor.total_errors += 1
            return _not_found(kwargs["logical_code"], kwargs.get("part"))

        handler._query_one_core = _core_with_network_error  # type: ignore[method-assign]
        result = handler._query_one("ANSI API", 610, 2004)
        assert not result.is_found()
        assert len(handler.calls) == 1


@pytest.mark.usefixtures("allow_retry")
class TestRetryOnPartFallback:
    def test_known_part_rescues(self) -> None:
        handler = _HandlerStub(lambda code, part: part == 1, part_lookup=lambda code, _number: [1, 2])
        result = handler._query_one("GB/T", 150, 2024)
        assert result.is_found()
        assert [call["part"] for call in handler.calls] == [None, 1]

    def test_no_known_parts_no_retry(self) -> None:
        handler = _HandlerStub(lambda code, part: False, part_lookup=lambda code, _number: [])
        handler._query_one("GB/T", 150, 2024)
        assert len(handler.calls) == 1

    def test_part_already_present_no_part_retry(self) -> None:
        handler = _HandlerStub(lambda code, part: False, part_lookup=lambda code, _number: [1, 2])
        handler._query_one("GB/T", 150, 2024, part=2)
        assert len(handler.calls) == 1

    def test_part_retry_bounded_to_two(self) -> None:
        """已知分部候选最多 2 个：原始 1 次 + 分部 2 次 = 3 次，不会无限试。"""
        handler = _HandlerStub(lambda code, part: False, part_lookup=lambda code, _number: [1, 2, 3, 4])
        handler._query_one("GB/T", 150, 2024)
        assert len(handler.calls) == 3
        assert [call["part"] for call in handler.calls] == [None, 1, 2]

    def test_alias_then_part_order(self) -> None:
        """ANSI/API 且基号无 part：先别名（API），再按 DB 已知分部回退。"""
        handler = _HandlerStub(
            lambda code, part: part == 1,
            part_lookup=lambda code, _number: [1],
        )
        result = handler._query_one("ANSI API", 610, 2004)
        assert result.is_found()
        assert [(call["logical_code"], call["part"]) for call in handler.calls] == [
            ("ANSI API", None),
            ("API", None),
            ("ANSI/API", None),
            ("ANSI API", 1),
        ]
