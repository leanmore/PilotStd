"""国家法律法规数据库 flk 的 HTTP 客户端（列表 / 详情 / 官方文档下载）。

只负责协议与响应留痕钩子；限速节奏与日配额由调用方/钩子控制。
实测：详情 `content.children` 只有目录标题，没有条文正文；正文必须走
`/law-search/download/pc?format=docx&bbbs=...` 取官方 DOCX。
"""

# 协议约定：
# 一、列表、详情、取下载链接都走官方公开接口，签名文档链接只按响应原样使用。
# 二、每次收到响应都发出留痕事件（包括重定向、服务端错误、空响应），由调用方持久化。
# 三、307/429/空响应/非 JSON/5xx/网络异常归瞬态，交给采集层有界退避重试。
# 四、业务码非成功、下载链接非安全协议、对象路径不一致属协议错，不重试也不落库。
# 五、响应内容只计算 SHA-256；签名链接入留痕前去掉查询串，避免把签名写进数据库。
# 六、请求节流门可注入时钟/睡眠，用于离线测试与线上 1 QPS 起步。
# 七、本客户端仅负责传输，不直接写数据库或决定法规是否现行。

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

import httpx

FLK_ORIGIN = "https://flk.npc.gov.cn"
FLK_LIST_URL = f"{FLK_ORIGIN}/law-search/search/list"
FLK_DETAIL_URL = f"{FLK_ORIGIN}/law-search/search/flfgDetails"
FLK_DOWNLOAD_URL = f"{FLK_ORIGIN}/law-search/download/pc"
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)


class FlkError(Exception):
    """flk 采集错误基类。"""


class FlkTransientError(FlkError):
    """可退避重试的瞬态错误（空响应/5xx/非法 JSON）。"""


class FlkRateLimited(FlkTransientError):
    """疑似限流：307 跳转、429 或空响应。"""


class CircuitBreakError(FlkError):
    """连续限流/封禁达到阈值：来源熔断，必须暂停并转人工，不自动重试。"""


class FlkProtocolError(FlkError):
    """协议/字段异常（非瞬态，应显式失败并留痕）。"""


@dataclass(frozen=True, slots=True)
class ResponseEvent:
    """每次收到 HTTP 响应的留痕事件（由调用方决定如何持久化）。"""

    source_site: str
    request_url: str
    method: str
    request_params_json: str
    response_sha256: str
    http_status: int
    fetch_mode: str


@dataclass(frozen=True, slots=True)
class FlkPage:
    """列表页解析结果：动态 total、原始行与响应哈希。"""

    total: int
    rows: tuple[dict[str, Any], ...]
    sha256: str


@dataclass(frozen=True, slots=True)
class FlkPayload:
    """详情接口解析结果：data 对象与响应哈希。"""

    data: dict[str, Any]
    sha256: str


@dataclass(frozen=True, slots=True)
class FlkDownload:
    """官方文档下载结果：字节、哈希与校验用对象路径。"""

    content: bytes
    sha256: str
    object_path: str = ""


class _RateGate:
    """相邻请求最小间隔门（可注入时钟/睡眠，便于离线测试）。"""

    def __init__(
        self,
        interval_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = max(0.0, float(interval_seconds))
        self._clock = clock
        self._sleep = sleep
        self._next_at = 0.0

    def wait(self) -> None:
        """等待到下一个允许的请求时点，并预约再下一个间隔。"""
        if self._interval <= 0:
            return
        now = self._clock()
        delay = self._next_at - now
        if delay > 0:
            self._sleep(delay)
            now = self._clock()
        self._next_at = now + self._interval


def _strip_query(url: str) -> str:
    return url.split("?", 1)[0]


def _url_object_path(url: str) -> str:
    """取签名 URL 的对象路径并按 OSS 记录同口径去掉前导 `/`。"""
    return unquote(httpx.URL(url).path).lstrip("/")


class FlkClient:
    """flk 官方接口客户端。

    `on_response` 对每个收到的响应调用（含错误状态）；`before_request`
    在每次真正发请求前调用，可抛出配额耗尽异常阻止请求。
    """

    def __init__(
        self,
        http: httpx.Client | None = None,
        *,
        qps: float = 1.0,
        on_response: Callable[[ResponseEvent], None] | None = None,
        before_request: Callable[[], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        circuit_break_threshold: int = 5,
    ) -> None:
        self._owns_http = http is None
        self._http = http or httpx.Client(
            timeout=httpx.Timeout(30.0),
            follow_redirects=False,
            headers={"User-Agent": _USER_AGENT, "Referer": f"{FLK_ORIGIN}/"},
        )
        self._gate = _RateGate(1.0 / qps if qps > 0 else 0.0, clock=clock, sleep=sleep)
        self._on_response = on_response
        self._before_request = before_request
        self._circuit_break_threshold = int(circuit_break_threshold)
        self._consecutive_rate_limited = 0

    def _note_rate_limited(self, reason: str) -> None:
        """累计连续限流/封禁；达阈值转 CircuitBreakError，不交给普通重试。"""
        self._consecutive_rate_limited += 1
        if self._circuit_break_threshold > 0 and self._consecutive_rate_limited >= self._circuit_break_threshold:
            raise CircuitBreakError(
                f"circuit break after {self._consecutive_rate_limited} consecutive rate-limit/ban responses: {reason}"
            )
        raise FlkRateLimited(reason)

    def close(self) -> None:
        """只关闭自己创建的 httpx 客户端，外部注入的连接由注入方管理。"""
        if self._owns_http:
            self._http.close()

    def _emit(self, event: ResponseEvent) -> None:
        if self._on_response is not None:
            self._on_response(event)

    def _send(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Mapping[str, Any] | None = None,
        fetch_mode: str,
        log_url: str | None = None,
        log_params_json: str | None = None,
        follow_redirects: bool = False,
    ) -> tuple[httpx.Response, str]:
        self._gate.wait()
        if self._before_request is not None:
            self._before_request()
        try:
            response = self._http.request(method, url, params=params, json=json_body, follow_redirects=follow_redirects)
        except httpx.HTTPError as exc:
            # 网络层异常统一转瞬态错误，由采集器有界退避重试；不在这里吞掉失败。
            raise FlkTransientError(f"network error: {type(exc).__name__}") from exc
        digest = hashlib.sha256(response.content).hexdigest()
        if log_params_json is None:
            log_params_json = json.dumps(dict(params or json_body or {}), ensure_ascii=False, sort_keys=True)
        self._emit(
            ResponseEvent(
                source_site="flk",
                request_url=log_url or url,
                method=method,
                request_params_json=log_params_json,
                response_sha256=digest,
                http_status=response.status_code,
                fetch_mode=fetch_mode,
            )
        )
        # 实测连续快速请求后官方以 307/空响应限流；403 可能是封禁，纳入连续熔断计数。
        if response.status_code in (301, 302, 303, 307, 308, 403, 429):
            self._note_rate_limited(f"redirect/rate-limited HTTP {response.status_code}")
        # 5xx 属于服务端瞬态，避免当协议错误或成功空页，交退避重试处理。
        if response.status_code >= 500:
            raise FlkTransientError(f"upstream HTTP {response.status_code}")
        # 其余非 200 不能当成功数据继续解析，显式协议失败避免污染本地库。
        if response.status_code != 200:
            raise FlkProtocolError(f"unexpected HTTP {response.status_code}")
        # 空响应实测为限流症状之一，归入可重试瞬态，避免当成功空页继续。
        if not response.content:
            self._note_rate_limited("empty response body")
        # 成功收到非空 200 响应即打断连续限流计数；失败/瞬态不会清零。
        self._consecutive_rate_limited = 0
        return response, digest

    @staticmethod
    def _json_dict(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError as exc:
            # 限流时可能返回非 JSON 壳页；按瞬态处理交由采集器退避重试。
            raise FlkTransientError("non-JSON response (possible throttle page)") from exc
        # 顶层不是对象时无法按协议取字段，直接协议失败以免后续误读。
        if not isinstance(data, dict):
            raise FlkProtocolError("JSON root is not an object")
        code = data.get("code")
        # 业务码非成功时协议失败，避免把异常响应当空列表继续。
        if code is not None and str(code) not in ("200", "0"):
            raise FlkProtocolError(f"API code {code}: {data.get('msg', '')}")
        return data

    def list_page(
        self,
        page_num: int = 1,
        page_size: int = 50,
        *,
        search_content: str = "",
        search_type: int = 1,
        filters: Mapping[str, Any] | None = None,
    ) -> FlkPage:
        """调用 POST `/law-search/search/list`；默认无过滤全量分页。"""
        # 仅接受正整数页码与 1..200 页大小，防止越界参数破坏分页对账约定。
        if page_num < 1 or not 1 <= page_size <= 200:
            raise ValueError("page_num must be >= 1 and page_size in 1..200")
        body: dict[str, Any] = {
            "searchContent": search_content,
            "searchType": search_type,
            "searchRange": 1,
            "pageNum": page_num,
            "pageSize": page_size,
            "sxrq": [],
            "gbrq": [],
            "sxx": [],
            "gbrqYear": [],
            "flfgCodeId": [],
            "zdjgCodeId": [],
        }
        if filters:
            body.update(dict(filters))
        response, digest = self._send("POST", FLK_LIST_URL, json_body=body, fetch_mode="list")
        data = self._json_dict(response)
        try:
            total = int(data.get("total") or 0)
        except (TypeError, ValueError) as exc:
            raise FlkProtocolError("list total is not an integer") from exc
        rows = data.get("rows") or []
        # 行集结构不符时协议失败，避免把畸形/半截数据当完整列表。
        if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            raise FlkProtocolError("list rows is not a list of objects")
        return FlkPage(total=total, rows=tuple(rows), sha256=digest)

    def detail(self, bbbs: str) -> FlkPayload:
        """调用 GET `/law-search/search/flfgDetails?bbbs=...`。"""
        # 缺 bbbs 无法定位详情，拒绝请求以免查错文档。
        if not bbbs:
            raise ValueError("bbbs is required")
        response, digest = self._send("GET", FLK_DETAIL_URL, params={"bbbs": bbbs}, fetch_mode="detail")
        data = self._json_dict(response).get("data")
        # 详情 data 缺失/非对象时协议失败，不能把空响应当作没有正文。
        if not isinstance(data, dict):
            raise FlkProtocolError("detail data is missing")
        return FlkPayload(data=data, sha256=digest)

    def download_document(
        self, bbbs: str, fmt: str = "docx", *, expected_object_path: str | None = None
    ) -> FlkDownload:
        """取官方签名下载链接并下载原始文档字节；可选校验对象路径防串号。"""
        # 缺 bbbs 无法生成下载请求，拒绝以免下载错对象。
        if not bbbs:
            raise ValueError("bbbs is required")
        if fmt not in ("docx", "pdf"):
            raise ValueError("fmt must be docx or pdf")
        response, _ = self._send(
            "GET",
            FLK_DOWNLOAD_URL,
            params={"format": fmt, "bbbs": bbbs},
            fetch_mode=f"download_link:{fmt}",
        )
        data = self._json_dict(response).get("data")
        url = data.get("url") if isinstance(data, dict) else None
        # 只接受官方返回的 https 安全链接，防止落到非安全或非法 URL。
        if not isinstance(url, str) or not url.startswith("https://"):
            raise FlkProtocolError("download link is missing or not https")
        object_path = _url_object_path(url)
        # 仅在详情给出 ossFile 路径时做一致性校验；缺该字段不应阻断可下载文档。
        if expected_object_path is not None:
            expected = unquote(expected_object_path).lstrip("/")
            # 路径不一致说明可能串号，下载前拒绝，避免把别部法规的正文存进来。
            if expected and object_path != expected:
                raise FlkProtocolError(f"download object mismatch: expected={expected!r} actual={object_path!r}")
        file_response, digest = self._send(
            "GET",
            url,
            fetch_mode=f"download_file:{fmt}",
            log_url=_strip_query(url),
            log_params_json="{}",
            follow_redirects=True,
        )
        return FlkDownload(content=file_response.content, sha256=digest, object_path=object_path)
