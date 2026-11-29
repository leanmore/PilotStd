"""解析契约快照：dbba（地方标准信息服务平台，JSON POST API）。

fixture 来源：2026-11-29 真实抓取（`--site dbba --live`），关键词 `DB11/T 1000`，响应 1.9KB。
fixture 保留原始字段名（`records` / `total` / `chName` / `reviseStdCodes` …）作为改版哨兵。

覆盖点：
- 响应壳：`records[]` / `total`（由 BaseAdapter._post_search_candidates 读取）；
- 记录字段：`code` 标准号 / `chName` 名称 / `status` 状态 / `pk` 详情 ID /
  `issueDate` 发布 / `actDate` 实施 / `chargeDept` 归口 / `reviseStdCodes` 代替；
- 解析字段：标准号、名称、状态、日期、hcno、代替标准、可下载标记（DB 标准恒 False）。
"""

from typing import Any
from unittest import mock

import pytest

from pilotstd.query.adapters.dbba import DbbaAdapter
from tests._adapter_contract import (
    assert_field,
    load_json,
    require,
    require_keys,
)

SITE = "dbba"
FIXTURE = "search_db11_1000.json"
KEYWORD = "DB11/T 1000"

# 真实响应快照（2026-11-29 抓取）
EXPECTED = {
    "records": 4,
    "total": 4,
    "standard_number": "DB11/T 1000.2-2021",
    "standard_name": "企业产品标准编写导则 第2部分:主要技术内容的编写",
    "status": "现行",
    "publish_date": "2021-12-28",
    "implementation_date": "2022-04-01",
    "hcno": "367d9207634b5fdda4ced9da05cbb6a630d587f397d37f700d1200255a34b637",
    "responsible_dept": "北京市市场监督管理局",
    "replaces": "DB11/T 1000.2-2009",
}

# 响应记录必须保留的原始字段（字段名变化 = 站点 API 改版）
RECORD_KEYS = ("code", "chName", "status", "pk", "issueDate", "actDate", "chargeDept", "reviseStdCodes")


class _FakeResponse:
    """最小响应替身：只实现 _post_search_candidates 用到的 status_code/json。"""

    status_code = 200

    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload


@pytest.fixture(scope="module")
def payload() -> dict[str, Any]:
    """API 完整响应。"""
    data = load_json(SITE, FIXTURE)
    require(isinstance(data, dict), SITE, "fixture 顶层应为 JSON 对象")
    return data


@pytest.fixture(scope="module")
def adapter() -> DbbaAdapter:
    """适配器实例（只调纯解析函数，不联网）。"""
    return DbbaAdapter()


class TestApiEnvelope:
    """第一层：响应壳（records/total）+ 请求参数契约。"""

    def test_envelope_keys(self, payload: dict[str, Any]) -> None:
        require_keys(payload, ["records", "total"], SITE, "API 响应顶层")

    def test_records_and_total(self, payload: dict[str, Any]) -> None:
        assert_field(len(payload["records"]), EXPECTED["records"], SITE, "records 条数")
        assert_field(payload["total"], EXPECTED["total"], SITE, "total")

    def test_record_fields(self, payload: dict[str, Any]) -> None:
        require_keys(payload["records"][0], RECORD_KEYS, SITE, "records[0] 记录")

    def test_search_data_includes_status_filter(self, adapter: DbbaAdapter) -> None:
        """契约：地方标准 API 必须带 `status=""`，否则会漏掉已废止标准。"""
        data = adapter._build_search_data(KEYWORD)
        assert_field(data.get("key"), KEYWORD, SITE, "请求参数 key")
        assert_field(data.get("status"), "", SITE, "请求参数 status（空串 = 不限状态）")


class TestParsedFields:
    """第二层：离线解析结果（字段级快照）。"""

    def test_standard_number_and_name(self, adapter: DbbaAdapter, payload: dict[str, Any]) -> None:
        result = adapter._parse_result(payload["records"][0], KEYWORD)
        assert_field(result.standard_number, EXPECTED["standard_number"], SITE, "标准号")
        assert_field(result.standard_name, EXPECTED["standard_name"], SITE, "标准名称")

    def test_status_and_dates(self, adapter: DbbaAdapter, payload: dict[str, Any]) -> None:
        result = adapter._parse_result(payload["records"][0], KEYWORD)
        assert_field(result.status, EXPECTED["status"], SITE, "状态")
        assert_field(result.publish_date, EXPECTED["publish_date"], SITE, "发布日期")
        assert_field(result.implementation_date, EXPECTED["implementation_date"], SITE, "实施日期")

    def test_hcno_dept_and_replaces(self, adapter: DbbaAdapter, payload: dict[str, Any]) -> None:
        result = adapter._parse_result(payload["records"][0], KEYWORD)
        assert_field(result.hcno, EXPECTED["hcno"], SITE, "hcno（pk）")
        assert_field(result.responsible_dept, EXPECTED["responsible_dept"], SITE, "归口单位")
        assert_field(result.replaces, EXPECTED["replaces"], SITE, "代替标准（reviseStdCodes）")

    def test_download_flag(self, adapter: DbbaAdapter, payload: dict[str, Any]) -> None:
        """契约：DB 标准无法通过 openstd 下载，恒 is_downloadable=False。"""
        result = adapter._parse_result(payload["records"][0], KEYWORD)
        assert_field(result.is_downloadable, False, SITE, "is_downloadable")
        assert_field(result.source_site, SITE, SITE, "source_site")


class TestEnvelopeEndToEnd:
    """第三层：注入响应替身，验证 `records[]` 壳被真正读取（离线，不联网）。"""

    def test_search_candidates_reads_records_envelope(self, payload: dict[str, Any]) -> None:
        adapter = DbbaAdapter()
        with mock.patch("pilotstd.query.network.safe_post", return_value=_FakeResponse(payload)):
            results = adapter._search_candidates(KEYWORD)
        assert_field(len(results), EXPECTED["records"], SITE, "records 解析条数")
        assert_field(results[0].standard_number, EXPECTED["standard_number"], SITE, "首条标准号")

    def test_missing_records_key_returns_empty(self, adapter: DbbaAdapter) -> None:
        """契约：响应壳缺 `records` 时按「无结果」处理，由 defense_probe.schema_drop 负责告警。"""
        with mock.patch(
            "pilotstd.query.network.safe_post", return_value=_FakeResponse({"total": 0})
        ):
            assert_field(adapter._search_candidates(KEYWORD), [], SITE, "缺 records 壳解析")
