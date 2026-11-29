"""解析契约快照：cssn（中国标准服务网，JSON API）。

fixture 来源：2026-11-29 真实抓取（`--site cssn --live`），关键词 `GB/T 35081`，响应 44KB。
fixture 是**完整 API 响应**（含 count/next/aggregations），保留原始字段名作为改版哨兵。

覆盖点：
- 响应壳：`results[]` / `count` / `next`（分页终点判定）；
- 记录字段：`a100` 标准号 / `a298` 名称 / `a000` 状态 / `yf001` 详情 ID /
  `a101` 发布 / `a205` 实施 / `a104name` 类型 / `a825name` CCS / `a826name` ICS；
- 解析字段：标准号、名称、状态、日期、hcno、类型/CCS/ICS 动态属性、匹配状态。
"""

from typing import Any

import pytest

from pilotstd.query.adapters.cssn import CSSNAdapter
from tests._adapter_contract import (
    assert_field,
    load_json,
    require,
    require_keys,
)

SITE = "cssn"
FIXTURE = "search_gbt_35081.json"
KEYWORD = "GB/T 35081"

# 真实响应快照（2026-11-29 抓取）
EXPECTED = {
    "results": 20,
    "count": 10000,
    "next": "/standards/?page=2",
    "standard_number": "GB/T 35081-2018",
    "standard_name": "机械安全 GB/T 16855.1与GB/T 15706的关系",
    "status": "现行",
    "publish_date": "2018-05-14",
    "implementation_date": "2018-12-01",
    "hcno": "7b008b838d9a085aa40d0c1c85300a0e",
    "standard_type": "国家标准",
    "ccs": "卫生、安全、劳动保护",
    "ics": "机械安全",
    "match_status": "newer",  # 查询串无年份 → 站点返回同年份更全的记录，判 newer
}

# 响应记录必须保留的原始字段（字段名变化 = 站点 API 改版）
ROW_KEYS = ("a100", "a298", "a000", "yf001", "a101", "a205", "a104name", "a825name", "a826name")


class _FakeResponse:
    """最小响应替身：只实现 query_standards 用到的 status_code/json。"""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.status_code = 200
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload


class _FakeClient:
    """最小 httpx.Client 替身：记录请求参数并回放同一份 fixture。"""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get(self, url: str, params: dict[str, Any] | None = None, **_kwargs: Any) -> _FakeResponse:
        self.calls.append((url, params or {}))
        return _FakeResponse(self.payload)


@pytest.fixture(scope="module")
def payload() -> dict[str, Any]:
    """API 完整响应。"""
    data = load_json(SITE, FIXTURE)
    require(isinstance(data, dict), SITE, "fixture 顶层应为 JSON 对象")
    return data


@pytest.fixture(scope="module")
def adapter() -> CSSNAdapter:
    """适配器实例（只调纯解析函数，不联网）。"""
    return CSSNAdapter()


class TestApiEnvelope:
    """第一层：响应壳（results/count/next）。"""

    def test_envelope_keys(self, payload: dict[str, Any]) -> None:
        require_keys(payload, ["results", "count", "next"], SITE, "API 响应顶层")

    def test_results_and_pagination(self, payload: dict[str, Any]) -> None:
        assert_field(len(payload["results"]), EXPECTED["results"], SITE, "results 条数")
        assert_field(payload["count"], EXPECTED["count"], SITE, "count")
        assert_field(payload["next"], EXPECTED["next"], SITE, "next（翻页终点判定）")

    def test_record_fields(self, payload: dict[str, Any]) -> None:
        require_keys(payload["results"][0], ROW_KEYS, SITE, "results[0] 记录")


class TestParsedFields:
    """第二层：离线解析结果（字段级快照）。"""

    def test_standard_number_and_name(self, adapter: CSSNAdapter, payload: dict[str, Any]) -> None:
        result = adapter._parse_result(payload["results"][0], KEYWORD)
        assert_field(result.standard_number, EXPECTED["standard_number"], SITE, "标准号")
        assert_field(result.standard_name, EXPECTED["standard_name"], SITE, "标准名称")

    def test_status_and_dates(self, adapter: CSSNAdapter, payload: dict[str, Any]) -> None:
        result = adapter._parse_result(payload["results"][0], KEYWORD)
        assert_field(result.status, EXPECTED["status"], SITE, "状态")
        assert_field(result.publish_date, EXPECTED["publish_date"], SITE, "发布日期")
        assert_field(result.implementation_date, EXPECTED["implementation_date"], SITE, "实施日期")

    def test_hcno_and_match_status(self, adapter: CSSNAdapter, payload: dict[str, Any]) -> None:
        result = adapter._parse_result(payload["results"][0], KEYWORD)
        assert_field(result.hcno, EXPECTED["hcno"], SITE, "hcno（yf001）")
        assert_field(result.match_status, EXPECTED["match_status"], SITE, "match_status")
        assert_field(result.source_site, SITE, SITE, "source_site")

    def test_dynamic_attributes(self, adapter: CSSNAdapter, payload: dict[str, Any]) -> None:
        result = adapter._parse_result(payload["results"][0], KEYWORD)
        assert_field(getattr(result, "standard_type", None), EXPECTED["standard_type"], SITE, "standard_type")
        assert_field(getattr(result, "ccs", None), EXPECTED["ccs"], SITE, "ccs")
        assert_field(getattr(result, "ics", None), EXPECTED["ics"], SITE, "ics")


class TestEnvelopeEndToEnd:
    """第三层：注入替身客户端，验证 `results[]` 壳被真正读取（离线，不联网）。"""

    def test_query_standards_reads_results_envelope(self, payload: dict[str, Any]) -> None:
        client = _FakeClient(payload)
        adapter = CSSNAdapter(client=client)  # type: ignore[arg-type]  # 构造契约允许注入 client
        results = adapter.query_standards(KEYWORD, max_pages=1)
        require(len(client.calls) == 1, SITE, "max_pages=1 应只请求一次")
        assert_field(client.calls[0][1].get("keyword"), KEYWORD, SITE, "请求参数 keyword")
        assert_field(len(results), EXPECTED["results"], SITE, "results 解析条数")
        assert_field(results[0].standard_number, EXPECTED["standard_number"], SITE, "首条标准号")

    def test_empty_results_stops_pagination(self, payload: dict[str, Any]) -> None:
        empty = dict(payload, results=[], next=None)
        adapter = CSSNAdapter(client=_FakeClient(empty))  # type: ignore[arg-type]
        assert_field(adapter.query_standards(KEYWORD, max_pages=3), [], SITE, "空 results 解析")
