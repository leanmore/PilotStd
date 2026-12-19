# 模块：项目/查询/适配器/脚本
"""
中国工程建设标准化协会标准查询适配器

URL: https://www.ccsn.org.cn/Zbbz/ZbbzList.aspx
技术特征: ASP.NET WebForms
搜索: GET ?KeyWord=关键词（简单 URL 参数，无需 ViewState）
分页: POST __doPostBack（需逐页提取 ViewState）
编码: GBK
"""

import logging
from typing import Any, Optional

import httpx
from bs4 import BeautifulSoup

from pilotstd.core.status import Status

from ..models import QueryResult
from ..search_strategy import _parse_result_number, match_result
from ._shared_ssl import default_ssl_context
from .base import BaseAdapter, pick_best_result

DISPLAY_NAME = "工程建设标准化"

logger = logging.getLogger(__name__)


class CCSNAdapter(BaseAdapter):
    """中国工程建设标准化协会标准查询适配器。"""

    BASE_URL = "https://www.ccsn.org.cn"

    # 0确认的字段列索引:[0]序号[1]标准名称[2]标准编号[3]发布日期[4]实施日期
    COL_STANDARD_NUMBER = 2
    COL_STANDARD_NAME = 1
    COL_PUBLISH_DATE = 3
    COL_IMPLEMENT_DATE = 4

    # 空结果/错误关键词
    NO_RESULT_KEYWORDS = ["没有找到", "暂无数据", "无相关标准"]

    # 首屏另算，下面的 range(1, MAX_PAGES) 最多再翻 4 页，合计 5 页；这是防止异常分页把单次查询拖死的上限。
    # 达到上限会静默截断、不告警，后面的标准当轮看不到；为何取 5 待作者确认。
    MAX_PAGES = 5  # 安全阀

    def __init__(self, client: httpx.Client | None = None):
        self._client = client or httpx.Client(
            timeout=15.0,
            verify=default_ssl_context(),
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/125.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Referer": "https://www.ccsn.org.cn/Zbbz/ZbbzList.aspx",
            },
        )

    @property
    def site_name(self) -> str:
        return "ccsn"

    @property
    def site_label(self) -> str:
        return "中国工程建设标准化协会"

    # ──提取──

    def _extract_state_from_html(self, html: str) -> tuple[Optional[str], Optional[str]]:
        """从 HTML 提取 __VIEWSTATE 和 __VIEWSTATEGENERATOR。"""
        soup = BeautifulSoup(html, "lxml")
        vs = soup.find("input", id="__VIEWSTATE")
        vsg = soup.find("input", id="__VIEWSTATEGENERATOR")
        # 标签取值方法返回联合类型，此处显式转为字符串或空
        vs_val: Optional[str] = str(vs.get("value")) if vs and vs.get("value") else None
        vsg_val: Optional[str] = str(vsg.get("value")) if vsg and vsg.get("value") else None
        return (vs_val, vsg_val)

    # ── 数据表定位 ──

    def _find_data_rows(self, soup: BeautifulSoup) -> list[Any]:
        """定位数据表格并返回数据行（跳过表头）。

        策略：找所有表格，筛选其中首列是纯数字序号的数据行。
        """
        for table in soup.find_all("table"):
            rows = table.find_all("tr")
            if len(rows) < 2:
                continue
            # 收集不含的行
            data_rows = [r for r in rows if not r.find("th")]
            # 检查：每行 5 列，且首列是纯数字
            valid_rows = []
            for r in data_rows:
                cols = r.find_all("td")
                if len(cols) == 5:
                    first = cols[0].text.strip()
                    if first.isdigit():
                        valid_rows.append(r)
            # CCSN 页面含多张布局表；这里要求至少 3 条“5 列且首列纯数字”的数据行才认作结果表，用来排除布局表噪声。
            # 代价是真实结果只有 1–2 条时会整表被跳过、返回空；3 这个经验值依据待作者确认。
            if len(valid_rows) >= 3:
                return valid_rows
        return []

    # ── 指令层 ──

    def query_standards(self, standard_number: str, **kwargs: Any) -> list[QueryResult]:
        """按标准号或关键词查询工程建设标准。"""
        keyword = standard_number.strip() if standard_number else ""
        if not keyword:
            return []

        # 第1页：搜索
        try:
            resp = self._client.get(self.get_search_url(), params={"KeyWord": keyword}, timeout=15)
        # CCSN 首页搜索 GET 抛任何异常都在这里 warning 并返回空候选，让单站故障不阻断其它来源/聚合。
        # 代价是异常与真实无结果同为空列表，调用方无从分辨，排障依赖这条 warning；翻页失败另有截断告警。
        except Exception as e:
            # i18n-allow: 内部运维日志
            logger.warning("ccsn.org.cn GET 搜索失败: %s url=%s", e, self.get_search_url())
            return []

        if resp.status_code != 200:
            logger.warning(
                # i18n-allow: 内部运维日志
                "ccsn.org.cn GET 搜索失败: status=%d url=%s", resp.status_code, self.get_search_url()
            )
            return []

        html = resp.text

        # 空结果
        for kw in self.NO_RESULT_KEYWORDS:
            if kw in html:
                return []

        soup = BeautifulSoup(html, "lxml")
        rows = self._find_data_rows(soup)
        if not rows:
            return []

        all_results: list[QueryResult] = []
        for row in rows:
            r = self._parse_result(row, keyword)
            if r:
                all_results.append(r)

        # 分页：逐页获取
        for _ in range(1, self.MAX_PAGES):
            vs, vsg = self._extract_state_from_html(html)
            if not vs:
                break

            data = {
                "__EVENTTARGET": "ID_ucZbbzList$ucPager1$btnNext",
                "__EVENTARGUMENT": "",
                "__VIEWSTATE": vs,
                "__VIEWSTATEGENERATOR": vsg or "",
                "ID_ucZbbzList$txtKeyWord": keyword,
            }
            try:
                resp = self._client.post(self.get_search_url(), data=data, timeout=15)
            except Exception as e:
                logger.warning(
                    # i18n-allow: 内部运维日志
                    "ccsn.org.cn 分页 POST 失败，已获取 %d 条后截断: %s", len(all_results), e
                )
                break

            if resp.status_code != 200:
                logger.warning(
                    # i18n-allow: 内部运维日志
                    "ccsn.org.cn 分页响应异常: status=%d url=%s", resp.status_code, self.get_search_url()
                )
                break

            html = resp.text
            soup = BeautifulSoup(html, "lxml")
            page_rows = self._find_data_rows(soup)
            if not page_rows:
                break

            page_results = []
            for row in page_rows:
                r = self._parse_result(row, keyword)
                if r:
                    page_results.append(r)

            if not page_results:
                break

            all_results.extend(page_results)

            # 检查是否还有下一页（结果数不足一页说明是最后一页）
            if len(page_results) < len(rows):
                break

        return all_results

    # ── 引擎层 ──

    def _search(self, search_term: str) -> Optional[QueryResult]:
        """搜索并返回最佳匹配。"""
        return pick_best_result(self.query_standards(search_term), search_term)

    def _parse_result(self, row: Any, search_term: str = "") -> Optional[QueryResult]:
        """从表格行解析标准信息。"""
        cols = row.find_all("td")
        if len(cols) < 4:
            return None

        std_no = cols[self.COL_STANDARD_NUMBER].text.strip() if len(cols) > self.COL_STANDARD_NUMBER else ""
        name = cols[self.COL_STANDARD_NAME].text.strip() if len(cols) > self.COL_STANDARD_NAME else ""

        if not std_no and not name:
            return None

        pub_date = cols[self.COL_PUBLISH_DATE].text.strip() if len(cols) > self.COL_PUBLISH_DATE else ""
        imp_date = cols[self.COL_IMPLEMENT_DATE].text.strip() if len(cols) > self.COL_IMPLEMENT_DATE else ""

        target = _parse_result_number(search_term) if search_term else {}
        _, match_status = match_result(
            target.get("code", ""),
            target.get("number", 0),
            target.get("year", 0),
            name,
            std_no,
        )

        result = QueryResult(
            standard_number=std_no,
            standard_name=name,
            status=Status.UNKNOWN.value,
            match_status=match_status,
            implementation_date=imp_date,
            publish_date=pub_date,
            responsible_dept="中国工程建设标准化协会",
            source_site=self.site_name,
        )
        return result
