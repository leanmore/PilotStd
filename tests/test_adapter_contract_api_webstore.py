"""解析契约快照：api_webstore（API Webstore / Coveo Search JSON）。

fixture 来源：2026-11-29 真实抓取（`--site api_webstore --live`），精确检索 productcode=`610`，响应 2.9KB。
fixture 是**完整 Coveo 响应**（results[].raw 字段集）作为改版哨兵。

覆盖点：
- 响应壳：`results[].raw`（业务字段在 raw 内，顶层字段不可依赖）；
- raw 字段：`productcode` / `type` / `status` / `publisheddate` / `title` / `permanentid` / `committee`；
- 请求构造：`_build_body` 精确过滤 `@productcode=="610" @producttype=="Standard"`；
- 解析字段：标准号重建（API <type> <code>-<year>）、名称、状态、发布日期、hcno、可下载标记。
"""

from typing import Any

import pytest

from pilotstd.query.adapters.api_webstore import ApiWebstoreAdapter
from tests._adapter_contract import (
    assert_field,
    load_json,
    require,
    require_keys,
)

SITE = "api_webstore"
FIXTURE = "search_api_610.json"
KEYWORD = "API STD 610"

# 真实响应快照（2026-11-29 抓取）
EXPECTED = {
    "results": 1,
    "standard_number": "API STD 610-2026",
    "standard_name": "Centrifugal Pumps for Petroleum, Petrochemical and Natural Gas Industries",
    "status": "现行",
    "publish_date": "2026-06-29",
    "hcno": "12c588567517c655fb336e10063670fa87338fb6ec97c66fdab2735ef2b2",
    "responsible_dept": "CRE: Committee on Refinery Equipment",
}

# raw 必须保留的原始字段（字段名变化 = 站点索引结构改版）
RAW_KEYS = ("productcode", "type", "status", "publisheddate", "title", "permanentid", "committee")


@pytest.fixture(scope="module")
def payload() -> dict[str, Any]:
    """Coveo 完整响应。"""
    data = load_json(SITE, FIXTURE)
    require(isinstance(data, dict), SITE, "fixture 顶层应为 JSON 对象")
    return data


@pytest.fixture(scope="module")
def adapter() -> ApiWebstoreAdapter:
    """适配器实例（只调纯解析函数，不联网）。"""
    return ApiWebstoreAdapter()


class TestApiEnvelope:
    """第一层：响应壳（results[].raw）。"""

    def test_results_envelope(self, payload: dict[str, Any]) -> None:
        require_keys(payload, ["results"], SITE, "Coveo 响应顶层")
        assert_field(len(payload["results"]), EXPECTED["results"], SITE, "results 条数")

    def test_raw_fields(self, payload: dict[str, Any]) -> None:
        record = payload["results"][0]
        require_keys(record, ["raw"], SITE, "results[0]（业务字段在 raw 内）")
        require_keys(record["raw"], RAW_KEYS, SITE, "results[0].raw")


class TestRequestConstruction:
    """请求构造契约：精确检索必须走 productcode 过滤，否则会命中培训/数据表条目。"""

    def test_exact_productcode_filter(self, adapter: ApiWebstoreAdapter) -> None:
        body = adapter._build_body(KEYWORD, 0, 10)
        assert_field(body.get("q"), "", SITE, "精确检索时 q 应为空串")
        assert_field(body.get("aq"), '@productcode=="610" @producttype=="Standard"', SITE, "aq 精确过滤")

    def test_free_text_fallback(self, adapter: ApiWebstoreAdapter) -> None:
        """契约：提不出 productcode 的自由文本（如 centrifugal pumps）回退全文检索。"""
        body = adapter._build_body("centrifugal pumps", 0, 10)
        assert_field(body.get("q"), "centrifugal pumps", SITE, "全文检索 q")
        assert_field(body.get("aq"), '@producttype=="Standard"', SITE, "全文检索 aq")


class TestParsedFields:
    """第二层：离线解析结果（字段级快照）。"""

    def _first(self, adapter: ApiWebstoreAdapter, payload: dict[str, Any]):
        results = adapter._parse_candidates_payload(payload, KEYWORD)
        require(len(results) == 1, SITE, "results 应解析出 1 条")
        return results[0]

    def test_standard_number_rebuilt(self, adapter: ApiWebstoreAdapter, payload: dict[str, Any]) -> None:
        """契约：标准号由 `API <type> <code>-<year>` 重建（站点不直接给标准号）。"""
        assert_field(self._first(adapter, payload).standard_number, EXPECTED["standard_number"], SITE, "标准号")

    def test_standard_name(self, adapter: ApiWebstoreAdapter, payload: dict[str, Any]) -> None:
        assert_field(self._first(adapter, payload).standard_name, EXPECTED["standard_name"], SITE, "标准名称")

    def test_status_and_date(self, adapter: ApiWebstoreAdapter, payload: dict[str, Any]) -> None:
        result = self._first(adapter, payload)
        assert_field(result.status, EXPECTED["status"], SITE, "状态（Current → 现行）")
        assert_field(result.publish_date, EXPECTED["publish_date"], SITE, "发布日期（MM/DD/YYYY → ISO）")

    def test_hcno_and_dept(self, adapter: ApiWebstoreAdapter, payload: dict[str, Any]) -> None:
        result = self._first(adapter, payload)
        assert_field(result.hcno, EXPECTED["hcno"], SITE, "hcno（permanentid）")
        assert_field(result.responsible_dept, EXPECTED["responsible_dept"], SITE, "归口委员会")

    def test_download_flag(self, adapter: ApiWebstoreAdapter, payload: dict[str, Any]) -> None:
        """契约：API 标准是付费商店，不通过 openstd 下载链，恒 is_downloadable=False。"""
        assert_field(self._first(adapter, payload).is_downloadable, False, SITE, "is_downloadable")

    def test_missing_results_returns_empty(self, adapter: ApiWebstoreAdapter) -> None:
        assert_field(adapter._parse_candidates_payload({"totalCount": 0}, KEYWORD), [], SITE, "空 results 解析")
        assert_field(adapter._parse_candidates_payload(None, KEYWORD), [], SITE, "None 响应解析")
