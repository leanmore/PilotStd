"""解析契约快照：csres（工标网，搜索页 HTML/GBK 表格）。

fixture 来源：2026-11-29 真实抓取（`--site csres --live`），关键词 `GB/T 35081`，响应 9.6KB。
抓取时按站点声明编码 GBK 解码、统一存 UTF-8；本测试直接回放文本。

覆盖点：
- 搜索页结构：含「标准编号」表头的结果表 / 详情链接 `/detail/<id>.html` / 总页数正则；
- 解析字段：标准号、名称、状态、实施日期、归口单位、详情链接、可下载标记。
"""

import pytest
from bs4 import BeautifulSoup

from pilotstd.query.adapters.csres import CsresAdapter
from tests._adapter_contract import (
    assert_field,
    load_text,
    require,
)

SITE = "csres"
FIXTURE = "search_gbt_35081.html"

# 真实响应快照（2026-11-29 抓取）。工标网页面不提供发布日期分类，故固定字符串。
EXPECTED = {
    "standard_number": "GB/T 35081-2018",
    "standard_name": "机械安全 GB/T 16855.1与GB/T 15706的关系",
    "status": "现行",
    "implementation_date": "2018-12-01",
    "publish_date": "网站无此分类",
    "responsible_dept": "国家市场监督管理总局.",
    "detail_url": "http://www.csres.com/detail/313935.html",
}


@pytest.fixture(scope="module")
def html() -> str:
    """搜索页原文（UTF-8）。"""
    return load_text(SITE, FIXTURE)


@pytest.fixture(scope="module")
def adapter() -> CsresAdapter:
    """适配器实例（只调纯解析函数，不联网）。"""
    return CsresAdapter()


@pytest.fixture(scope="module")
def results(adapter: CsresAdapter, html: str):
    """离线回放：单页 HTML → 候选结果列表。"""
    return adapter._find_all_matches_in_page(html)


class TestSearchPageStructure:
    """第一层：搜索页结构（表格定位 + 详情链接 + 总页数）。"""

    def test_result_table_header(self, html: str) -> None:
        doc = BeautifulSoup(html, "lxml")
        tables = [
            table
            for table in doc.find_all("table")
            if table.find_all("tr") and "标准编号" in table.find_all("tr")[0].get_text()
        ]
        require(bool(tables), SITE, "未找到含「标准编号」表头的结果表（表格布局可能改版）")

    def test_total_pages_regex(self, adapter: CsresAdapter, html: str) -> None:
        """总页数依赖「共找到N条」「共N页」两个中文正则，改版会先从这里断。"""
        require("共找到" in html, SITE, "页面缺少「共找到N条」计数文案，总页数解析会失效")
        assert_field(adapter._parse_total_pages(html), 1, SITE, "总页数")

    def test_detail_link_shape(self, results, html: str) -> None:
        doc = BeautifulSoup(html, "lxml")
        result_table = next(
            (
                table
                for table in doc.find_all("table")
                if table.find_all("tr") and "标准编号" in table.find_all("tr")[0].get_text()
            ),
            None,
        )
        require(result_table is not None, SITE, "未找到含「标准编号」表头的结果表")
        data_rows = result_table.find_all("tr")[1:]
        require(len(data_rows) >= 1, SITE, "结果表没有数据行（表头之外应为数据行）")
        anchor = data_rows[0].find("a")
        require(anchor is not None, SITE, "数据行缺少 <a> 详情链接（详情替代关系解析会失效）")
        href = anchor.get("href", "")
        require(
            str(href).startswith("/detail/"),
            SITE,
            f"详情链接应以 /detail/ 开头（实际 {href!r}；站点改版会让替代关系解析失效）",
        )
        assert_field(
            getattr(results[0], "_csres_detail_url", ""), EXPECTED["detail_url"], SITE, "详情链接绝对地址"
        )


class TestParsedFields:
    """第二层：离线解析结果（字段级快照）。"""

    def test_single_result(self, results) -> None:
        assert_field(len(results), 1, SITE, "解析结果条数")

    def test_standard_number_and_name(self, results) -> None:
        assert_field(results[0].standard_number, EXPECTED["standard_number"], SITE, "标准号")
        assert_field(results[0].standard_name, EXPECTED["standard_name"], SITE, "标准名称")

    def test_status_and_dates(self, results) -> None:
        assert_field(results[0].status, EXPECTED["status"], SITE, "状态")
        assert_field(results[0].publish_date, EXPECTED["publish_date"], SITE, "发布日期")
        assert_field(results[0].implementation_date, EXPECTED["implementation_date"], SITE, "实施日期")

    def test_dept_and_download_flags(self, results) -> None:
        assert_field(results[0].responsible_dept, EXPECTED["responsible_dept"], SITE, "归口单位")
        require(
            results[0].is_downloadable is True,
            SITE,
            "非采标标准应可下载（is_downloadable=True）；若为 False 说明采标判定误伤",
        )
        assert_field(results[0].source_site, SITE, SITE, "source_site")

    def test_no_result_page_returns_empty(self, adapter: CsresAdapter) -> None:
        """结构契约：无结果页（无「标准编号」表头）必须解析为空列表。"""
        empty_html = "<html><body><table><tr><td>没有结果</td></tr></table></body></html>"
        assert_field(adapter._find_all_matches_in_page(empty_html), [], SITE, "无结果页解析")

    def test_zero_count_regex(self, adapter: CsresAdapter) -> None:
        """结构契约：「共找到0条」→ 总页数 0（解析函数据此提前结束翻页）。"""
        assert_field(adapter._parse_total_pages("<div>共找到0条</div>"), 0, SITE, "零结果总页数")
