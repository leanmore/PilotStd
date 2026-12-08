# tests/test_archive_pipeline_v2_daily_wiring.py
"""归档管道 v2 每日五数报告 cron 接线（配置键 + 调度入口可调用）。"""

from __future__ import annotations

from pilotstd.core.config.defaults import FACTORY_DEFAULTS
from pilotstd.monitor.data_reconcile import run_scheduled_daily


def test_daily_reconcile_config_keys_registered() -> None:
    assert FACTORY_DEFAULTS["monitor.data_reconcile.daily_enabled"] is True
    assert FACTORY_DEFAULTS["monitor.data_reconcile.daily_cron"] == "30 4 * * *"


def test_daily_entrypoint_is_callable() -> None:
    assert callable(run_scheduled_daily)
