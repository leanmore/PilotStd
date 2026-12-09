# tests/gui/test_half_mechanism_b4_win.py
"""B4 反例测试：Win 设置页整页保存必须带审计标志（配置链 Win Q3）。"""

from __future__ import annotations

from types import SimpleNamespace


class _Cfg:
    def __init__(self) -> None:
        self.audit = None

    def save(self, audit: bool = False) -> None:
        self.audit = audit


def test_save_all_configs_passes_audit_true() -> None:
    """`save_all_configs()` 必须调用 `save(audit=True)`，否则 Win 设置改动无审计。"""
    from pilotstd.ui.core.handlers._settings_io import SettingsConfigIO

    cfg = _Cfg()
    handler = SimpleNamespace(_parent=None)
    io = SettingsConfigIO(cfg, handler)
    for name in ("_save_general", "_save_appearance", "_save_library", "_save_advanced"):
        setattr(io, name, lambda: None)

    io.save_all_configs()

    assert cfg.audit is True
