"""B 通道测试公用的显式配置工厂（所有阈值必须传入，不依赖生产默认值）。"""

from __future__ import annotations

import pytest

from pilotstd.archive_pdf.b_config import BChannelConfig

_BASE_CONFIG = {
    "effective_chars_min": 50,
    "coverage_min": 0.01,
    "header_band_ratio": 0.05,
    "footer_band_ratio": 0.05,
    "repeated_line_min_pages": 3,
    "repeated_line_page_ratio": 0.5,
    "repeated_line_max_chars": 120,
    "blank_render_dpi": 72,
    "blank_nonwhite_max": 0.001,
    "blank_pixel_threshold": 245,
    "ocr_dpi": 72,
    "ocr_max_pages": 10,
    "ocr_max_side": 2000,
    "min_ocr_score": 0.5,
}


@pytest.fixture
def b_config_factory():
    """按需覆盖单个阈值生成 BChannelConfig。"""

    def _make(**overrides):
        values = dict(_BASE_CONFIG)
        values.update(overrides)
        return BChannelConfig(**values)

    return _make


@pytest.fixture
def b_config(b_config_factory):
    """默认测试配置（显式阈值与阈值 v2/A PoC 同口径，仅用于测试）。"""
    return b_config_factory()


@pytest.fixture(autouse=True)
def _reset_ulid_monotonic_state():
    """ULID 单调时钟是进程级全局；逐用例重置，避免用例顺序影响显式时间戳断言。"""
    from pilotstd.archive_pdf import ids

    ids._last_ms = -1
    ids._last_rand = 0
    yield
