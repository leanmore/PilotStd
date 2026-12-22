"""广域来源适配协议与数据对象（部委来源共用，不替换 P1 flk 专用状态机）。"""

# 约定：
# 一、每个适配器自带 source_site 身份；fetch_page 返回已规范化行，行内必须有 source_doc_id。
# 二、collect_row 必须返回与 P1 相同状态集合；日期窗口不满足时返回 skipped 且不落库。
# 三、来源请求、留痕、日预算由 SourceHttp 统一处理；适配器不直接绕过预算。
# 四、来源差异（页面结构/筛选/正文容器）留在适配器内，不泄漏给同步编排。

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SourcePage:
    """来源列表的一页：rows 已带 source_doc_id；total 为来源公布总数（未知可 None）。"""

    rows: tuple[Mapping[str, Any], ...]
    total: int | None = None
    has_more: bool = False
    next_cursor: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SourceResult:
    """单个来源文档采集结果（状态名与 P1 DocumentSyncResult 兼容）。"""

    source_doc_id: str
    document_id: int | None
    status: str
    clause_count: int = 0
    error: str = ""


class SourceAdapter(Protocol):
    """来源适配器必须实现的最小面。"""

    source_site: str
    display_name: str
    kind: str
    supports_date_window: bool

    def fetch_page(self, *, page_num: int, page_size: int, run: Mapping[str, Any] | None = None) -> SourcePage: ...

    def collect_row(
        self,
        row: Mapping[str, Any],
        *,
        window_start: str = "",
        window_end: str = "",
        now: str = "",
    ) -> SourceResult:
        """采集单行并返回结果；增量窗口不满足时必须 skipped 且不落库。"""
        ...

    def close(self) -> None: ...


class SourceError(Exception):
    """来源协议/结构异常（显式失败，不静默当空列表）。"""


def is_official_gov_url(url: str) -> bool:
    """local_path 条目的来源凭证必须是官方 gov.cn 的 http(s) 链接。"""
    try:
        parsed = urlparse(url)
    # 非法 URL 解析异常只判非官方凭证，避免把坏输入当官方链接。
    except ValueError:
        logger.warning("invalid official url: %r", url)
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme in ("http", "https") and (host == "gov.cn" or host.endswith(".gov.cn"))
