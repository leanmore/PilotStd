"""本地公告源的并行执行与独立超时（PF-01）。

本地源不再在外部站点等待结束后同步查询；它从 search 开始时就在独立 daemon 线程中
运行。结果超过自身 timeout 时只产生 local 的 timeout SiteOutcome，不影响外部站点
结果合并，也不会被外部总预算反向拖长。
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

from .aggregation_models import SiteOutcome

logger = logging.getLogger(__name__)


# 本地源使用 daemon 线程，超时后由调用方丢弃结果，不阻塞聚合返回。
class LocalSourceRunner:
    """启动一次本地源查询，并在调用方给定的时间预算内取结果。"""

    def __init__(self, source: Callable[[str], list[Any]] | None, query: str, label: str) -> None:
        self._source = source
        self._label = label
        self._started = time.monotonic()
        self._finished_at = self._started
        self._rows: list[Any] = []
        self._error: Exception | None = None
        self._done = threading.Event()
        self._query = query
        if source is not None:
            # 线程从 search 开始即并行运行，不与外部站点等待串行。
            threading.Thread(target=self._run, name="aggregate-local", daemon=True).start()

    def _run(self) -> None:
        """在独立线程中执行本地源；异常只记录，交给 finish 降级。"""
        try:
            self._rows = list(self._source(self._query) or [])  # type: ignore[misc]
        except Exception as exc:  # noqa: BLE001 - 本地源失败只降级，不阻断聚合
            self._error = exc
        finally:
            self._finished_at = time.monotonic()
            self._done.set()

    def finish(self, timeout: float) -> tuple[list[Any], SiteOutcome | None]:
        """返回 (本地行, 本地站点摘要)。超时/失败不抛出，只把结果降级为失败摘要。"""
        if self._source is None:
            return [], None
        timeout = max(0.0, timeout)
        if not self._done.is_set():
            remaining = timeout - (time.monotonic() - self._started)
            # 本地预算独立计算；即使外部站点已返回，仍按自身 deadline 判定。
            if remaining > 0:
                self._done.wait(remaining)
        if not self._done.is_set():
            return [], self._failure("timeout", "timeout", timeout)
        elapsed = self._finished_at - self._started
        if elapsed > timeout:
            return [], self._failure("timeout", "timeout", timeout)
        if self._error is not None:
            logger.warning("aggregate local source failed: %s", self._error)
            return [], self._failure(
                type(self._error).__name__, "exception", elapsed, detail=str(self._error)
            )
        rows = [
            row for row in self._rows
            if row is not None and str(getattr(row, "standard_number", "") or "")
        ]
        if not rows:
            return [], None
        return rows, SiteOutcome(
            site=self._label, ok=True, elapsed_ms=int(elapsed * 1000), count=len(rows)
        )

    def _failure(
        self, error: str, error_kind: str, elapsed: float, detail: str = "timeout"
    ) -> SiteOutcome:
        """构造本地源失败摘要；调用方只降级，不抛出。"""
        return SiteOutcome(
            site=self._label,
            ok=False,
            elapsed_ms=int(max(0.0, elapsed) * 1000),
            error=error,
            error_kind=error_kind,
            detail=detail,
        )
