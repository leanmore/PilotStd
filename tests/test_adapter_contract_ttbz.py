"""解析契约快照：ttbz（全国团体标准信息平台，JSON POST API）。

fixture 来源：2026-11-29 真实抓取（`--site ttbz --live`），关键词 `T/BSCA`，响应 5.2KB。
fixture 保留原始字段名（`data.rows` / `standardNo` / `standardStatusName` …）作为改版哨兵。

覆盖点：
- 响应壳：`result` / `code` / `data.rows[]` / `data.total`；
- 记录字段：`standardNo` 标准号 / `standardTitleCn` 名称 / `standardStatusName` 状态 /
  `standardUniqueId` 详情 ID / `publishDate` / `implementDate` / `organName` / `abolishDate`；
- 解析字段：标准号、名称、状态、日期、hcno、登记单位、英文名动态属性、
  `replaces` 恒空（接口无该字段，不臆造）。
"""

from typing import Any
from unittest import mock

import pytest

from pilotstd.query.adapters.ttbz import TTBZAdapter
from tests._adapter_contract import (
    assert_field,
    load_json,
    require,
    require_keys,
)

SITE = "ttbz"
FIXTURE = "search_tbsca.json"
KEYWORD = "T/BSCA"

# 真实响应快照（2026-11-29 抓取）
EXPECTED = {
    "rows": 6,
    "total": 6,
    "standard_number": "T/BSCA 0006—2026",
    "standard_name": "多元艺术疗愈师资综合素养培训与评价",
    "status": "现行",
    "publish_date": "2026-11-12",
    "implementation_date": "2026-12-01",
    "hcno": "7f4dd20ea2404a16b507453cc0256cdd",
    "responsible_dept": "北京丝路文化发展协会",
    "standard_name_en": "Comprehensive Literacy Training and Evaluation for Multimodal Art Healing Instructors",
}

# 响应记录必须保留的原始字段（字段名变化 = 站点 API 改版）
ROW_KEYS = (
    "standardUniqueId",
    "standardNo",
    "standardTitleCn",
    "standardStatusName",
    "publishDate",
    "implementDate",
    "organName",
    "abolishDate",
)


class _FakeResponse:
    """最小响应替身：只实现 _fetch_page 用到的 status_code/json。"""

    status_code = 200

    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload


class _BadJsonResponse:
    """模拟站点返回 HTML 错误页（JSON 解析失败）的响应替身。"""

    status_code = 200

    def json(self) -> dict[str, Any]:
        raise ValueError("Expecting value: line 1 column 1 (char 0)")


@pytest.fixture(scope="module")
def payload() -> dict[str, Any]:
    """API 完整响应。"""
    data = load_json(SITE, FIXTURE)
    require(isinstance(data, dict), SITE, "fixture 顶层应为 JSON 对象")
    return data


@pytest.fixture(scope="module")
def adapter() -> TTBZAdapter:
    """适配器实例（只调纯解析函数，不联网）。"""
    return TTBZAdapter()


class TestApiEnvelope:
    """第一层：响应壳（result/data.rows/data.total）。"""

    def test_envelope_keys(self, payload: dict[str, Any]) -> None:
        require_keys(payload, ["result", "code", "data"], SITE, "API 响应顶层")
        require_keys(payload["data"], ["rows", "total"], SITE, "API 响应 data")

    def test_rows_and_total(self, adapter: TTBZAdapter, payload: dict[str, Any]) -> None:
        rows, total = adapter._parse_page_payload(payload)
        assert_field(len(rows), EXPECTED["rows"], SITE, "data.rows 条数")
        assert_field(total, EXPECTED["total"], SITE, "data.total")

    def test_record_fields(self, payload: dict[str, Any]) -> None:
        require_keys(payload["data"]["rows"][0], ROW_KEYS, SITE, "data.rows[0] 记录")

    def test_missing_data_shell_returns_empty(self, adapter: TTBZAdapter) -> None:
        """契约：响应无 `data` 对象时按「无结果」处理（由 defense_probe 负责告警）。"""
        assert_field(adapter._parse_page_payload({"result": False}), ([], 0), SITE, "缺 data 壳解析")
        assert_field(adapter._parse_page_payload(None), ([], 0), SITE, "None 响应解析")


class TestParsedFields:
    """第二层：离线解析结果（字段级快照）。"""

    def _first(self, adapter: TTBZAdapter, payload: dict[str, Any]):
        rows, _ = adapter._parse_page_payload(payload)
        return adapter._parse_result(rows[0], KEYWORD)

    def test_standard_number_and_name(self, adapter: TTBZAdapter, payload: dict[str, Any]) -> None:
        result = self._first(adapter, payload)
        assert_field(result.standard_number, EXPECTED["standard_number"], SITE, "标准号")
        assert_field(result.standard_name, EXPECTED["standard_name"], SITE, "标准名称")

    def test_status_and_dates(self, adapter: TTBZAdapter, payload: dict[str, Any]) -> None:
        result = self._first(adapter, payload)
        assert_field(result.status, EXPECTED["status"], SITE, "状态")
        assert_field(result.publish_date, EXPECTED["publish_date"], SITE, "发布日期")
        assert_field(result.implementation_date, EXPECTED["implementation_date"], SITE, "实施日期")

    def test_hcno_and_dept(self, adapter: TTBZAdapter, payload: dict[str, Any]) -> None:
        result = self._first(adapter, payload)
        assert_field(result.hcno, EXPECTED["hcno"], SITE, "hcno（standardUniqueId）")
        assert_field(result.responsible_dept, EXPECTED["responsible_dept"], SITE, "归口单位")

    def test_dynamic_attributes(self, adapter: TTBZAdapter, payload: dict[str, Any]) -> None:
        result = self._first(adapter, payload)
        assert_field(
            getattr(result, "standard_name_en", None), EXPECTED["standard_name_en"], SITE, "standard_name_en"
        )
        assert_field(result.source_site, SITE, SITE, "source_site")

    def test_replaces_not_fabricated(self, adapter: TTBZAdapter, payload: dict[str, Any]) -> None:
        """契约：接口不返回代替标准，`replaces` 必须为空——不臆造。"""
        assert_field(self._first(adapter, payload).replaces, "", SITE, "replaces（接口无此字段）")


class TestEnvelopeEndToEnd:
    """第三层：注入响应替身，验证 `data.rows` 壳被真正读取（离线，不联网）。"""

    def test_query_standards_reads_data_rows(self, adapter: TTBZAdapter, payload: dict[str, Any]) -> None:
        adapter._session_ready = True  # 跳过 JSESSIONID 会话引导（离线）
        with mock.patch("pilotstd.query.adapters.ttbz.safe_post", return_value=_FakeResponse(payload)):
            results = adapter.query_standards(KEYWORD)
        assert_field(len(results), EXPECTED["rows"], SITE, "data.rows 解析条数")
        assert_field(results[0].standard_number, EXPECTED["standard_number"], SITE, "首条标准号")

    def test_bad_json_returns_empty_and_warns(self, adapter: TTBZAdapter, caplog: pytest.LogCaptureFixture) -> None:
        """契约：JSON 解析失败返回空（不能抛），并留 warning——站点改版的典型形态。"""
        with mock.patch("pilotstd.query.adapters.ttbz.safe_post", return_value=_BadJsonResponse()):
            rows, total = adapter._fetch_page({"pageNo": 1})
        assert_field((rows, total), ([], 0), SITE, "坏 JSON 响应")
        require(
            any("JSON 解析失败" in record.message for record in caplog.records),
            SITE,
            "JSON 解析失败必须留 warning（否则站点改版会被静默当成无结果）",
        )
