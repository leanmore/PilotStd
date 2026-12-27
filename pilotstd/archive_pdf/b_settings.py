"""归档 PDF B 通道 / 本地正文检索 / 异步队列的配置读取与默认值单源。

阈值仍不在 BChannelConfig 里设默认值；这里负责把实例配置（FACTORY_DEFAULTS 或
配置文件中同名键）显式组装成 BChannelConfig，并把无效值转成显式失败，供归档
入队/检索/worker 使用。默认值集中在 core.config.defaults，避免多处漂移。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pilotstd.core.config.defaults import FACTORY_DEFAULTS

from .b_config import BChannelConfig

_PREFIX = "archive_pdf."
B_KEYS = (
    "effective_chars_min",
    "coverage_min",
    "header_band_ratio",
    "footer_band_ratio",
    "repeated_line_min_pages",
    "repeated_line_page_ratio",
    "repeated_line_max_chars",
    "blank_render_dpi",
    "blank_nonwhite_max",
    "blank_pixel_threshold",
    "ocr_dpi",
    "ocr_max_pages",
    "ocr_max_side",
    "min_ocr_score",
)
_INT_FIELDS = frozenset(
    {
        "effective_chars_min",
        "repeated_line_min_pages",
        "repeated_line_max_chars",
        "blank_render_dpi",
        "blank_pixel_threshold",
        "ocr_dpi",
        "ocr_max_pages",
        "ocr_max_side",
    }
)
# 与 defaults.py 保持同键同值；测试锁定两者不漂移。
CONFIG_DEFAULTS: dict[str, Any] = {key: value for key, value in FACTORY_DEFAULTS.items() if key.startswith(_PREFIX)}


@dataclass(frozen=True)
class QueueSettings:
    """归档后 B 入队/后台执行参数；enabled=False 时不入队、不启动 worker。"""

    enabled: bool
    poll_interval_seconds: float
    batch_size: int
    worker_enabled: bool = True


@dataclass(frozen=True)
class SearchSettings:
    """本地正文检索参数；enabled=False 时聚合入口不返回本地命中。"""

    enabled: bool
    limit: int
    snippet_chars: int


def _raw(cfg: Any, key: str) -> Any:
    """读一个配置键：无配置桩/缺键时回退 FACTORY_DEFAULTS，读取异常也回退默认。"""
    default = CONFIG_DEFAULTS.get(key, FACTORY_DEFAULTS.get(key))
    if cfg is None:
        return default
    try:
        return cfg.get(key, default)
    except Exception:
        # 配置桩损坏不应让归档/检索整个失败；回退默认并在调用方日志可见。
        return default


def _as_int(value: Any, key: str) -> int:
    """配置值转 int；非整数/布尔字符串显式失败，避免静默用错阈值。"""
    if isinstance(value, bool):
        # i18n-allow: 内部配置校验
        raise ValueError(f"{key} 不能是布尔值")
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        # i18n-allow: 内部配置校验
        raise ValueError(f"{key} 必须是整数") from exc


def _as_float(value: Any, key: str) -> float:
    """配置值转 float；非法值显式失败。"""
    if isinstance(value, bool):
        # i18n-allow: 内部配置校验
        raise ValueError(f"{key} 不能是布尔值")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        # i18n-allow: 内部配置校验
        raise ValueError(f"{key} 必须是数值") from exc


def _as_bool(value: Any, key: str) -> bool:
    """配置值转 bool；兼容配置文件里的 true/false/1/0 字符串。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off", ""}:
        return False
    # i18n-allow: 内部配置校验
    raise ValueError(f"{key} 必须是布尔值")


def config_from_settings(cfg: Any) -> BChannelConfig:
    """从实例配置构造 BChannelConfig；14 个键全部读取并校验。"""
    values: dict[str, Any] = {}
    for field in B_KEYS:
        key = f"archive_pdf.b.{field}"
        raw = _raw(cfg, key)
        values[field] = _as_int(raw, key) if field in _INT_FIELDS else _as_float(raw, key)
    return BChannelConfig(**values)


def queue_settings(cfg: Any) -> QueueSettings:
    """读取队列/worker 参数；batch_size 下限 1、轮询间隔下限 0.5 秒。"""
    enabled = _as_bool(_raw(cfg, "archive_pdf.queue.enabled"), "archive_pdf.queue.enabled")
    worker_enabled = _as_bool(_raw(cfg, "archive_pdf.queue.worker_enabled"), "archive_pdf.queue.worker_enabled")
    poll = max(
        0.5, _as_float(_raw(cfg, "archive_pdf.queue.poll_interval_seconds"), "archive_pdf.queue.poll_interval_seconds")
    )
    batch = max(1, _as_int(_raw(cfg, "archive_pdf.queue.batch_size"), "archive_pdf.queue.batch_size"))
    return QueueSettings(enabled=enabled, poll_interval_seconds=poll, batch_size=batch, worker_enabled=worker_enabled)


def search_settings(cfg: Any) -> SearchSettings:
    """读取本地正文检索参数；limit 限制在 1..50，snippet 长度 40..300。"""
    enabled = _as_bool(_raw(cfg, "archive_pdf.search.enabled"), "archive_pdf.search.enabled")
    limit = min(50, max(1, _as_int(_raw(cfg, "archive_pdf.search.limit"), "archive_pdf.search.limit")))
    snippet = min(
        300,
        max(40, _as_int(_raw(cfg, "archive_pdf.search.snippet_chars"), "archive_pdf.search.snippet_chars")),
    )
    return SearchSettings(enabled=enabled, limit=limit, snippet_chars=snippet)
