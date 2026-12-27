"""B 通道配置读取/默认值单源/快照还原测试。"""

from __future__ import annotations

from pilotstd.archive_pdf.b_config import BChannelConfig
from pilotstd.archive_pdf.b_settings import (
    B_KEYS,
    CONFIG_DEFAULTS,
    config_from_settings,
    queue_settings,
    search_settings,
)
from pilotstd.core.config.defaults import FACTORY_DEFAULTS


class _Cfg:
    def __init__(self, values=None) -> None:
        self._values = values or {}

    def get(self, key, default=None):
        return self._values.get(key, default)


def test_config_defaults_are_single_sourced_from_factory_defaults() -> None:
    expected = {f"archive_pdf.b.{field}" for field in B_KEYS} | {
        "archive_pdf.queue.enabled",
        "archive_pdf.queue.worker_enabled",
        "archive_pdf.queue.poll_interval_seconds",
        "archive_pdf.queue.batch_size",
        "archive_pdf.search.enabled",
        "archive_pdf.search.limit",
        "archive_pdf.search.snippet_chars",
    }
    assert expected <= set(CONFIG_DEFAULTS)
    for key, value in CONFIG_DEFAULTS.items():
        assert FACTORY_DEFAULTS[key] == value, f"默认值漂移: {key}"
    assert all(key.startswith("archive_pdf.") for key in CONFIG_DEFAULTS)


def test_config_from_settings_matches_explicit_contract(b_config_factory) -> None:
    config = config_from_settings(None)
    explicit = b_config_factory(ocr_dpi=200, ocr_max_pages=200, ocr_max_side=2400)
    assert config == explicit
    assert config_from_settings(_Cfg()).snapshot_hash() == explicit.snapshot_hash()


def test_config_from_settings_coerces_numeric_values() -> None:
    values = {f"archive_pdf.b.{field}": FACTORY_DEFAULTS[f"archive_pdf.b.{field}"] for field in B_KEYS}
    values["archive_pdf.b.ocr_dpi"] = "150"
    values["archive_pdf.b.min_ocr_score"] = "0.7"
    config = config_from_settings(_Cfg(values))
    assert config.ocr_dpi == 150 and config.min_ocr_score == 0.7


def test_invalid_b_settings_raise_value_error() -> None:
    values = {f"archive_pdf.b.{field}": FACTORY_DEFAULTS[f"archive_pdf.b.{field}"] for field in B_KEYS}
    for bad in ("abc", True):
        values["archive_pdf.b.ocr_dpi"] = bad
        try:
            config_from_settings(_Cfg(values))
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected ValueError for {bad!r}")


def test_queue_and_search_settings_defaults_and_boolean_strings() -> None:
    queue = queue_settings(None)
    assert queue.enabled is True and queue.worker_enabled is True
    assert queue.poll_interval_seconds >= 0.5 and queue.batch_size >= 1
    search = search_settings(None)
    assert search.enabled is True and 1 <= search.limit <= 50 and 40 <= search.snippet_chars <= 300
    cfg = _Cfg(
        {
            "archive_pdf.queue.enabled": "false",
            "archive_pdf.queue.worker_enabled": "off",
            "archive_pdf.queue.poll_interval_seconds": "0.1",
            "archive_pdf.queue.batch_size": "0",
            "archive_pdf.search.enabled": "true",
            "archive_pdf.search.limit": "999",
            "archive_pdf.search.snippet_chars": "1",
        }
    )
    queue2 = queue_settings(cfg)
    assert queue2.enabled is False and queue2.worker_enabled is False
    assert queue2.poll_interval_seconds == 0.5 and queue2.batch_size == 1
    search2 = search_settings(cfg)
    assert search2.enabled is True and search2.limit == 50 and search2.snippet_chars == 40


def test_snapshot_roundtrip_and_invalid_snapshot(b_config) -> None:
    restored = BChannelConfig.from_snapshot_json(b_config.snapshot_json())
    assert restored == b_config
    assert restored.snapshot_hash() == b_config.snapshot_hash()
    for bad in ("[]", "{}", b_config.snapshot_json().replace("b-text-v1", "b-other-v1")):
        try:
            BChannelConfig.from_snapshot_json(bad)
        except ValueError:
            continue
        raise AssertionError(f"expected ValueError for {bad[:20]}")
