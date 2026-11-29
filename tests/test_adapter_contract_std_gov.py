"""解析契约快照：std_gov（全国标准信息公共服务平台，搜索页 HTML）。

fixture 来源：2026-11-29 真实抓取（`scripts/ops/capture_adapter_fixtures.py --site std_gov --live`），
关键词 `GB/T 35081`，响应 9.2KB。站点改版时本文件的失败信息会指出缺失的 selector / 字段。

覆盖点：
- 搜索页结构：`div.panel.post` 结果块 / `span.en-code` 标准号 / `a[tid]` 详情入口 /
  `time.post-date` 发布与实施日期 / `span.s-status` 状态 / `div.nums span` 结果计数；
- 解析字段：标准号、名称、状态、日期、`hcno`（= pid）、采标与可下载标记。
- 回归：名称曾因「按 len(std_number) 切片 get_text(" ") 结果」丢成 "018 …"（本次修复）。
"""

import pytest
from bs4 import BeautifulSoup

from pilotstd.query.adapters.std_gov import StdGovAdapter
from tests._adapter_contract import (
    assert_field,
    load_text,
    require,
    select_all,
    select_one,
)

SITE = "std_gov"
FIXTURE = "search_gbt_35081.html"
KEYWORD = "GB/T 35081"

# 真实响应快照（2026-11-29 抓取；重抓后如需更新，逐字段复核再改本表）
EXPECTED = {
    "standard_number": "GB/T 35081-2018",
    "standard_name": "机械安全 GB/T 16855.1与GB/T 15706的关系",
    "status": "现行",
    "publish_date": "2018-05-14",
    "implementation_date": "2018-12-01",
    "hcno": "71F772D82C51D3A7E05397BE0A0AB82A",
}


@pytest.fixture(scope="module")
def html() -> str:
    """搜索页原文（UTF-8，抓取脚本已解码）。"""
    return load_text(SITE, FIXTURE)


@pytest.fixture(scope="module")
def doc(html: str) -> BeautifulSoup:
    """搜索页 DOM。"""
    return BeautifulSoup(html, "lxml")


@pytest.fixture(scope="module")
def results(html: str):
    """离线回放：直接喂 HTML 给解析函数（不联网）。"""
    return StdGovAdapter()._parse_search_html(KEYWORD, html)


class TestSearchPageStructure:
    """第一层：页面结构选择器（站点改版的最早信号）。"""

    def test_result_count_container(self, doc: BeautifulSoup) -> None:
        count = select_one(doc, "div.nums span", SITE, "搜索结果计数")
        assert_field(count.get_text(strip=True), "1", SITE, "结果计数")

    def test_result_panels(self, doc: BeautifulSoup) -> None:
        panels = select_all(doc, "div.panel.post", SITE, "搜索结果块", min_count=1)
        assert_field(len(panels), 1, SITE, "搜索结果块数量")

    def test_panel_fields_present(self, doc: BeautifulSoup) -> None:
        panel = select_one(doc, "div.panel.post", SITE, "搜索结果块")
        en_code = select_one(panel, "span.en-code", SITE, "标准号 span.en-code")
        # 站点原文在 <sacinfo> 标签间无空格（"GB/T35081-2018"），空格由适配器解析时补
        assert_field(en_code.get_text(strip=True), "GB/T35081-2018", SITE, "en-code 原始文本")
        link = select_one(panel, "a[tid]", SITE, "详情入口 a[tid]")
        assert_field(link.get("pid"), EXPECTED["hcno"], SITE, "详情入口 pid")
        times = select_all(panel, "time.post-date", SITE, "发布/实施日期", min_count=2)
        assert_field(
            [t.get_text(strip=True) for t in times],
            [EXPECTED["publish_date"], EXPECTED["implementation_date"]],
            SITE,
            "time.post-date 日期列表",
        )
        status = select_one(panel, "span.s-status.label-success", SITE, "状态标签 label-success")
        assert_field(status.get_text(strip=True), EXPECTED["status"], SITE, "状态标签文本")
        adopted = select_one(panel, "span.s-status.label-default", SITE, "采标标签 label-default")
        assert_field(adopted.get_text(strip=True), "采", SITE, "采标标签文本")

    def test_zero_result_page_marker(self, doc: BeautifulSoup) -> None:
        """结构契约：0 结果页以 `div.nums span == 0` 表示，解析函数据此提前返回空。"""
        require(
            doc.select_one("div.nums span") is not None,
            SITE,
            "0 结果判定依赖 div.nums span，未命中则空结果契约失效",
        )


class TestParsedFields:
    """第二层：离线解析结果（字段级快照）。"""

    def test_single_result(self, results) -> None:
        assert_field(len(results), 1, SITE, "解析结果条数")

    def test_standard_number(self, results) -> None:
        assert_field(results[0].standard_number, EXPECTED["standard_number"], SITE, "标准号")

    def test_standard_name_regression(self, results) -> None:
        """名称回归：不能因 get_text(" ") 的长度与 std_number 不等而截掉年份尾部。"""
        assert_field(results[0].standard_name, EXPECTED["standard_name"], SITE, "标准名称")
        require(
            not results[0].standard_name.startswith("018"),
            SITE,
            "名称以 '018' 开头说明又退回按 len(std_number) 切片（2026-11-29 已修）",
        )

    def test_status_and_dates(self, results) -> None:
        assert_field(results[0].status, EXPECTED["status"], SITE, "状态")
        assert_field(results[0].publish_date, EXPECTED["publish_date"], SITE, "发布日期")
        assert_field(results[0].implementation_date, EXPECTED["implementation_date"], SITE, "实施日期")

    def test_hcno_and_download_flags(self, results) -> None:
        assert_field(results[0].hcno, EXPECTED["hcno"], SITE, "hcno（搜索页 pid）")
        assert_field(results[0].is_adopted, True, SITE, "is_adopted（采标）")
        assert_field(results[0].is_downloadable, False, SITE, "is_downloadable（采标不可下载）")
        assert_field(results[0].source_site, SITE, SITE, "source_site")

    def test_zero_result_page_returns_empty(self) -> None:
        """结构契约：`div.nums span == 0` 必须解析为空列表（而不是把空面板当结果）。"""
        empty_html = '<div class="nums"><span>0</span></div><div class="panel post"></div>'
        assert_field(StdGovAdapter()._parse_search_html(KEYWORD, empty_html), [], SITE, "0 结果解析")
