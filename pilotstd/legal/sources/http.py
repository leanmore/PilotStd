"""部委来源 HTTP 小工具：1 QPS、日预算共享、每响应 snapshot 留痕与有界瞬态重试。"""

# 约定：
# 一、每个请求先占共享日预算（scope=all），再发 HTTP；日配额耗尽显式抛错交编排暂停。
# 二、收到响应即写 legal_source_snapshot（含错误状态），签名查询串不写入 URL。
# 三、429/5xx/网络异常按有界退避重试；最后一次仍失败显式抛错，不当成功。
# 四、只做传输与留痕；页面解析/入库由来源适配器负责。

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from ..budget import reserve_daily_request
from ..flk_client import ResponseEvent
from ..repository import now_iso, record_snapshot

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"


class SourceDailyCapReached(Exception):
    """共享日预算耗尽（编排层据此暂停 run，不静默少抓）。"""


class SourceHttpError(Exception):
    """来源 HTTP 协议/网络最终失败。"""


class SourceHttp:
    """来源专用 HTTP；与 flk 客户端隔离，但共用预算/快照/限速语义。"""

    def __init__(
        self,
        db: Any,
        source_site: str,
        *,
        http: httpx.Client | None = None,
        qps: float = 1.0,
        daily_cap: int = 5000,
        today_provider: Callable[[], str] = lambda: time.strftime("%Y-%m-%d"),
        now_provider: Callable[[], str] = now_iso,
        sleep: Callable[[float], None] = time.sleep,
        max_retries: int = 3,
        backoff_base: float = 5.0,
    ) -> None:
        self._db = db
        self._source = source_site
        self._owns_http = http is None
        self._http = http or httpx.Client(
            timeout=httpx.Timeout(30.0),
            follow_redirects=True,
            headers={"User-Agent": _UA},
        )
        self._qps = float(qps)
        self._daily_cap = int(daily_cap)
        self._today = today_provider
        self._now = now_provider
        self._sleep = sleep
        self._max_retries = max(0, int(max_retries))
        self._backoff_base = float(backoff_base)
        self._last = 0.0

    def close(self) -> None:
        """仅关闭自有 httpx 客户端；注入的测试/共享客户端由调用方管理。"""
        if self._owns_http:
            self._http.close()

    @property
    def db(self) -> Any:
        """共享数据库句柄；适配器用同一连接写 snapshot 之外的数据。"""
        return self._db

    def _pace(self) -> None:
        if self._qps <= 0:
            return
        interval = 1.0 / self._qps
        wait = interval - (time.monotonic() - self._last)
        # 仅当距上次请求太近才等待，避免无谓拖慢；qps=1 时保持 1 秒间隔。
        if wait > 0:
            self._sleep(wait)
        self._last = time.monotonic()

    def _record(
        self, method: str, url: str, params: Mapping[str, Any] | None, response: httpx.Response, mode: str
    ) -> None:
        """每响应写 snapshot（含 4xx/5xx）；请求参数不含签名查询串。"""
        digest = hashlib.sha256(response.content).hexdigest()
        event = ResponseEvent(
            source_site=self._source,
            request_url=url,
            method=method,
            request_params_json=json.dumps(dict(params or {}), ensure_ascii=False, sort_keys=True),
            response_sha256=digest,
            http_status=response.status_code,
            fetch_mode=mode,
        )
        record_snapshot(self._db, event, fetched_at=self._now())

    def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        data: Mapping[str, Any] | None = None,
        json_body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        fetch_mode: str = "list",
    ) -> httpx.Response:
        """带限速/预算/快照/退避的请求；成功后返回 200 响应。"""
        last_error = ""
        for attempt in range(self._max_retries + 1):
            self._pace()
            # 先占共享日预算再发请求；额度不足必须暂停，不能绕过配额继续抓取。
            if not reserve_daily_request(
                self._db, day=self._today(), cap=self._daily_cap, scope="all", now=self._now()
            ):
                raise SourceDailyCapReached(f"daily cap {self._daily_cap} reached")
            try:
                response = self._http.request(method, url, params=params, data=data, json=json_body, headers=headers)
            except httpx.HTTPError as exc:
                # 网络层异常按瞬态有界重试；已占用的预算不退回，保证失败请求也计入。
                last_error = f"network error: {type(exc).__name__}"
            else:
                self._record(method, url, params, response, fetch_mode)
                if response.status_code == 200:
                    return response
                last_error = f"unexpected HTTP {response.status_code}"
                # 仅 429/5xx 属可重试瞬态；其他非 200 当协议错立即失败。
                if response.status_code not in (429, 500, 502, 503, 504):
                    raise SourceHttpError(f"{last_error}: {url}")
            if attempt >= self._max_retries:
                break
            self._sleep(self._backoff_base * (2**attempt))
        raise SourceHttpError(f"{last_error}: {url}")
