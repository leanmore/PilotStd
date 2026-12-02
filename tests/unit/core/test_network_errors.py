# tests/unit/core/test_network_errors.py
"""B0.6 网络错误分类纯函数（`pilotstd/core/network_errors.py`）。

验收点：
- 状态码 / 异常 / 文案三入口分类正确，全无依据回退 `unknown`；
- 可重试判定与下载链 `failures.is_retryable()/download_reason()` **表驱动对齐**（单一事实源）；
- 三语文案键齐备（`network.reason.*`）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pilotstd.core import network_errors as ne
from pilotstd.download import failures

I18N_DIR = Path(__file__).resolve().parents[3] / "pilotstd" / "i18n"


class _TimeoutError(Exception):
    """类名含 timeout 的替身异常（不依赖 requests）。"""


class _ConnectionResetError(Exception):
    """类名含 connection 的替身异常。"""


class TestClassifyStatus:
    """HTTP 状态码 → reason。"""

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (401, ne.REASON_PERMISSION),
            (403, ne.REASON_BLOCKED),
            (404, ne.REASON_NOT_FOUND),
            (408, ne.REASON_TIMEOUT),
            (410, ne.REASON_NOT_FOUND),
            (429, ne.REASON_BLOCKED),
            (500, ne.REASON_SERVER),
            (502, ne.REASON_SERVER),
            (503, ne.REASON_SERVER),
            (504, ne.REASON_TIMEOUT),
        ],
    )
    def test_status_table(self, status: int, expected: str) -> None:
        """状态码表格：4xx 精确码优先，5xx 统一服务端错误。"""
        assert ne.classify_status(status) == expected

    @pytest.mark.parametrize("status", [None, "", "abc", 200, 302, 0])
    def test_unknown_status_returns_empty(self, status: object) -> None:
        """200/3xx/非法值不产生 reason（由异常/文案继续判定）。"""
        assert ne.classify_status(status) == ""


class TestClassifyException:
    """异常对象 → reason。"""

    def test_timeout_like_class_name(self) -> None:
        """类名包含 timeout 即判超时。"""
        assert ne.classify_exception(_TimeoutError("slow")) == ne.REASON_TIMEOUT

    def test_connection_like_class_name(self) -> None:
        """类名包含 connection 即判连接故障。"""
        assert ne.classify_exception(_ConnectionResetError("reset")) == ne.REASON_CONNECTION

    def test_falls_back_to_text(self) -> None:
        """类名无信息时回退 str(exc) 文案分类。"""
        assert ne.classify_exception(RuntimeError("SSL handshake failed")) == ne.REASON_CONNECTION


class TestClassifyText:
    """错误文案 → reason（关键词来自源站/requests 真实文案）。"""

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Read timed out. (timeout=15)", ne.REASON_TIMEOUT),
            ("Connection reset by peer", ne.REASON_CONNECTION),
            ("HTTP 403 Forbidden", ne.REASON_BLOCKED),
            ("401 Unauthorized (cookie expired)", ne.REASON_PERMISSION),
            ("404 Not Found", ne.REASON_NOT_FOUND),
            ("502 Bad Gateway", ne.REASON_SERVER),
        ],
    )
    def test_text_table(self, text: str, expected: str) -> None:
        """常见文案归类。"""
        assert ne.classify_text(text) == expected

    def test_empty_text(self) -> None:
        """空文案不产生 reason。"""
        assert ne.classify_text("") == ""


class TestClassifyEntry:
    """统一入口：状态码 → 异常 → 文案 → unknown。"""

    def test_status_has_priority(self) -> None:
        """确定性最高的 HTTP 状态码优先于文案。"""
        assert ne.classify(status=429, text="timeout") == ne.REASON_BLOCKED

    def test_all_empty_returns_unknown(self) -> None:
        """全无依据回退 unknown（UI 仍有可读原因，不回显空串）。"""
        assert ne.classify() == ne.REASON_UNKNOWN


class TestRetryableAlignment:
    """可重试口径与下载链既有 `reason_code` 单一事实源对齐。"""

    @pytest.mark.parametrize("reason", ne.ALL_REASONS)
    def test_retryable_matches_download_failures(self, reason: str) -> None:
        """映射到下载链 reason 后可重试判定必须一致（避免第二套口径）。"""
        mapped = ne.download_reason(reason)
        assert mapped in failures.ALL_REASONS
        assert ne.is_retryable(reason) is failures.is_retryable(mapped)

    def test_not_found_is_terminal(self) -> None:
        """内容不存在是业务终态：不吃重试预算。"""
        assert ne.is_retryable(ne.REASON_NOT_FOUND) is False
        assert ne.download_reason(ne.REASON_NOT_FOUND) == failures.REASON_NOT_FOUND

    def test_timeout_maps_to_network(self) -> None:
        """超时归下载链 network（可重试）。"""
        assert ne.download_reason(ne.REASON_TIMEOUT) == failures.REASON_NETWORK

    def test_unknown_reason_maps_to_other(self) -> None:
        """未知原因归 other（下载链可重试），不丢队列预算。"""
        assert ne.download_reason("not-a-reason") == failures.REASON_OTHER


class TestReasonText:
    """三语文案键齐备且可翻译。"""

    def test_keys_exist_in_all_locales(self) -> None:
        """`network.reason.<reason>` 在 zh_CN/zh_TW/en 三语都存在。"""
        for path in sorted(I18N_DIR.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            for reason in ne.ALL_REASONS:
                assert f"network.reason.{reason}" in data, f"{path.name} 缺 network.reason.{reason}"

    def test_reason_text_returns_translated(self) -> None:
        """分类文案返回非键名（缺键会 fail-loud 返回键，这里断言已配置）。"""
        text = ne.reason_text(ne.REASON_TIMEOUT)
        assert text and text != "network.reason.timeout"

    def test_unknown_reason_text_falls_back(self) -> None:
        """未知 reason 回退 unknown 文案，不回显裸机器码。"""
        assert ne.reason_text("bogus") == ne.reason_text(ne.REASON_UNKNOWN)
