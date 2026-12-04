# tests/unit/platform/test_network_probe_config.py
"""网络探测参数解析（`pilotstd/platform/network_probe_config.py`）单测。

覆盖 2026-12-04（v0.264.0）收口契约：
- 默认值与改造前硬编码逐字一致（223.5.5.5:443 / 1.1.1.1:443、1.5s、5.0s）；
- `network.probe_targets` 三种写法（"host:port" / {host,port} / 二元组）与去重；
- 非法/空配置**回退默认并 WARNING**，不抛异常、不静默；
- 超时/间隔读取配置，非法回退；间隔低于 1s 夹紧（防高频探测）；
- `probe_settings_from_config` 从配置对象读取三个键（`config=None` 用默认值）。
"""

from __future__ import annotations

import logging

from pilotstd.platform import network_probe_config as pc


class _FakeConfig:
    """最小配置替身：只实现 `get(key, default)`。"""

    def __init__(self, values: dict[str, object]) -> None:
        self._values = values

    def get(self, key: str, default: object = None) -> object:
        """返回注入值；缺失返回默认。"""
        return self._values.get(key, default)


def _settings(**values: object) -> pc.ProbeSettings:
    """用假配置构造 ProbeSettings。"""
    return pc.probe_settings_from_config(_FakeConfig(values))


class TestDefaultsUnchanged:
    """默认值必须与改造前硬编码一致（不改变现行为）。"""

    def test_default_targets(self) -> None:
        """默认目标仍是 223.5.5.5:443 / 1.1.1.1:443。"""
        assert pc.DEFAULT_PROBE_TARGETS == (("223.5.5.5", 443), ("1.1.1.1", 443))

    def test_default_timeout_and_interval(self) -> None:
        """默认超时 1.5s、间隔 5.0s（改造前值）。"""
        assert pc.DEFAULT_PROBE_TIMEOUT_SECONDS == 1.5
        assert pc.DEFAULT_PROBE_INTERVAL_SECONDS == 5.0
        assert pc.ProbeSettings() == pc.ProbeSettings(
            targets=pc.DEFAULT_PROBE_TARGETS,
            timeout_seconds=1.5,
            interval_seconds=5.0,
        )

    def test_no_config_uses_defaults_silently(self, caplog) -> None:
        """`config=None`（无配置）直接用默认值，不产生 WARNING。"""
        with caplog.at_level(logging.WARNING):
            settings = pc.probe_settings_from_config(None)
        assert settings.targets == pc.DEFAULT_PROBE_TARGETS
        assert not caplog.records


class TestParseTargets:
    """`network.probe_targets` 解析（合法/非法/空）。"""

    def test_string_form(self) -> None:
        """`"host:port"` 字符串形式。"""
        assert pc.parse_probe_targets(["10.0.0.1:8443", "intranet.local:443"]) == (
            ("10.0.0.1", 8443),
            ("intranet.local", 443),
        )

    def test_dict_form(self) -> None:
        """`{"host","port"}` 对象形式（端口也接受数字字符串）。"""
        assert pc.parse_probe_targets([{"host": "10.0.0.2", "port": 80}]) == (("10.0.0.2", 80),)
        assert pc.parse_probe_targets([{"host": "10.0.0.3", "port": "443"}]) == (("10.0.0.3", 443),)

    def test_tuple_form_and_dedupe(self) -> None:
        """二元组形式可用；重复目标去重保序。"""
        assert pc.parse_probe_targets([("1.1.1.1", 443), "1.1.1.1:443", ("8.8.8.8", 53)]) == (
            ("1.1.1.1", 443),
            ("8.8.8.8", 53),
        )

    def test_invalid_entries_skipped_with_warning(self, caplog) -> None:
        """坏条目跳过并 WARNING，好条目保留。"""
        with caplog.at_level(logging.WARNING):
            targets = pc.parse_probe_targets(["bad-no-port", {"host": ""}, ["only-one"], "ok:443"])
        assert targets == (("ok", 443),)
        assert any("entry ignored" in r.getMessage() for r in caplog.records)

    def test_empty_list_falls_back_with_warning(self, caplog) -> None:
        """空列表回退默认并 WARNING。"""
        with caplog.at_level(logging.WARNING):
            assert pc.parse_probe_targets([]) == pc.DEFAULT_PROBE_TARGETS
        assert any("empty" in r.getMessage() for r in caplog.records)

    def test_all_invalid_falls_back_with_warning(self, caplog) -> None:
        """全部条目非法时回退默认并 WARNING（不得变成空目标集）。"""
        with caplog.at_level(logging.WARNING):
            assert pc.parse_probe_targets([{"port": 443}, "x"]) == pc.DEFAULT_PROBE_TARGETS
        assert any("empty after parsing" in r.getMessage() or "entry ignored" in r.getMessage() for r in caplog.records)

    def test_non_list_falls_back_with_warning(self, caplog) -> None:
        """非列表（字符串/数字）回退默认并 WARNING。"""
        with caplog.at_level(logging.WARNING):
            assert pc.parse_probe_targets("223.5.5.5:443") == pc.DEFAULT_PROBE_TARGETS
        assert any("must be a list" in r.getMessage() for r in caplog.records)

    def test_port_out_of_range_skipped(self) -> None:
        """端口 0 / 65536 / 非数字都视为非法条目。"""
        assert pc.parse_probe_targets(["h:0", "h:65536", "h:abc", "h:443"]) == (("h", 443),)


class TestParseSeconds:
    """超时/间隔解析与回退。"""

    def test_valid_values(self) -> None:
        """合法正数原样读取。"""
        assert pc.parse_probe_timeout(3) == 3.0
        assert pc.parse_probe_interval("2.5") == 2.5

    def test_invalid_falls_back_with_warning(self, caplog) -> None:
        """非数字/<=0/NaN 回退默认并 WARNING。"""
        with caplog.at_level(logging.WARNING):
            assert pc.parse_probe_timeout("abc") == pc.DEFAULT_PROBE_TIMEOUT_SECONDS
            assert pc.parse_probe_timeout(0) == pc.DEFAULT_PROBE_TIMEOUT_SECONDS
            assert pc.parse_probe_timeout(-1) == pc.DEFAULT_PROBE_TIMEOUT_SECONDS
            assert pc.parse_probe_interval(float("nan")) == pc.DEFAULT_PROBE_INTERVAL_SECONDS
        assert caplog.records

    def test_interval_too_small_clamped_with_warning(self, caplog) -> None:
        """间隔低于 1s 夹到下限并 WARNING（避免高频探测）。"""
        with caplog.at_level(logging.WARNING):
            assert pc.parse_probe_interval(0.2) == pc.MIN_PROBE_INTERVAL_SECONDS
        assert any("clamp" in r.getMessage() for r in caplog.records)


class TestProbeSettingsFromConfig:
    """配置对象 → ProbeSettings 的完整读取链路。"""

    def test_reads_all_three_keys(self) -> None:
        """三个配置键都生效。"""
        settings = _settings(
            **{
                "network.probe_targets": ["192.168.1.1:443"],
                "network.probe_timeout_seconds": 2.5,
                "network.probe_interval_seconds": 10,
            }
        )
        assert settings.targets == (("192.168.1.1", 443),)
        assert settings.timeout_seconds == 2.5
        assert settings.interval_seconds == 10.0

    def test_invalid_config_object_falls_back_with_warning(self, caplog) -> None:
        """配置对象没有 get() 时回退默认并 WARNING（不抛异常）。"""
        with caplog.at_level(logging.WARNING):
            settings = pc.probe_settings_from_config(object())
        assert settings.targets == pc.DEFAULT_PROBE_TARGETS
        assert any("has no get" in r.getMessage() for r in caplog.records)

    def test_config_get_raises_falls_back_with_warning(self, caplog) -> None:
        """配置读取抛异常时回退默认并 WARNING（网络底座不得不可用）。"""

        class _BoomConfig:
            def get(self, key: str, default: object = None) -> object:
                raise RuntimeError("config broken")

        with caplog.at_level(logging.WARNING):
            settings = pc.probe_settings_from_config(_BoomConfig())
        assert settings.targets == pc.DEFAULT_PROBE_TARGETS
        assert any("read network.probe_targets failed" in r.getMessage() for r in caplog.records)
