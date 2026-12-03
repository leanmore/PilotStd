"""通知管理器「单事件构建器失败隔离」测试（v0.260.0 Win 启动崩溃修复）。

v0.259.0 的 `_init_event_builders` 是一次性 dict 推导：任意一条 `builder_ref` 解析失败
都会抛异常冒泡到 Qt 槽 → 整个 GUI 静默失效。修复后契约：

- `init_event_builders` 逐事件 try/except，坏 ref 只写入 `_disabled_event_builders`；
- `NotificationManager._init_event_builders` 永远不抛异常，构建器缺失时 `_build_message`
  仍走兜底构建器，通知模块部分不可用不拖死核心/工具栏/扫描。
"""

from __future__ import annotations

from types import SimpleNamespace

from pilotstd.core.notification import _builders_registry as registry
from pilotstd.core.notification import manager as manager_module
from pilotstd.core.notification.manager import NotificationManager

GOOD_REF = "pilotstd.core.notification._builders_defense:_build_defense_probe_alert_message"
BAD_REF = "pilotstd.core.notification._builders_monitor:_missing_builder_for_isolation_test"


def test_manager_init_event_builders_disables_only_bad_event(monkeypatch) -> None:
    """坏 ref 只禁用该事件，其余事件正常注册，`_init_event_builders` 不抛异常。"""
    specs = [
        SimpleNamespace(key="good_event", builder_ref=GOOD_REF),
        SimpleNamespace(key="bad_event", builder_ref=BAD_REF),
    ]
    monkeypatch.setattr(manager_module, "EVENT_SPECS", specs)
    mgr = NotificationManager.__new__(NotificationManager)  # 只测初始化这一环，不碰 DB/渠道

    mgr._init_event_builders()  # 不应抛异常

    assert callable(mgr._EVENT_BUILDERS["good_event"])
    assert "bad_event" not in mgr._EVENT_BUILDERS
    assert mgr._disabled_event_builders == {"bad_event": BAD_REF}


def test_manager_init_event_builders_all_good_has_no_disabled(monkeypatch) -> None:
    """全量真实规格：0 禁用，47 个事件键全部登记（不因注册表改造丢事件）。"""
    monkeypatch.setattr(manager_module, "EVENT_SPECS", manager_module.EVENT_SPECS)
    mgr = NotificationManager.__new__(NotificationManager)

    mgr._init_event_builders()

    assert mgr._disabled_event_builders == {}
    assert len(mgr._EVENT_BUILDERS) == len(list(manager_module.EVENT_SPECS))
    assert all(callable(builder) for builder in mgr._EVENT_BUILDERS.values())


def test_builder_resolution_error_is_scoped_to_registry() -> None:
    """坏 ref 的异常类型明确（带 ref 原件），便于日志/自检定位，而非裸 ImportError。"""
    try:
        registry.resolve_builder(BAD_REF)
    except registry.BuilderResolutionError as exc:
        assert exc.builder_ref == BAD_REF
    else:  # pragma: no cover - 防御性：若未来 BAD_REF 变成合法 ref，本测试需同步更新
        raise AssertionError("坏 ref 必须抛 BuilderResolutionError")
