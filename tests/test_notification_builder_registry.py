"""构建器静态注册表契约（v0.260.0 Win 启动崩溃修复）。

背景：v0.259.0 Release exe 启动即 `ModuleNotFoundError: _builders_monitor`。根因是
`event_spec_data.py` 的 `builder_ref` 是字符串、PyInstaller 静态分析看不到，CI 的
`collect_submodules` 又静默返回 []。修复：静态注册表 + 显式模块清单 + 产物级校验。

本文件锁定三条不变量：
1. **14 模块契约**：`builder_module_names()` 是稳定名单，和磁盘 `_builders_*.py` 一致；
2. **全量覆盖**：event_spec_data 的 47 条 ref 在注册表中 **0 missing** 且全部可解析；
3. **注册表优先**：猴补 `importlib.import_module` 抛异常时仍全部可解析（打包后不依赖
   运行期动态 import）；未登记 ref 才走 importlib 兼容兜底，未知 ref 报明确异常。
"""

from __future__ import annotations

import importlib
from pathlib import Path
from unittest.mock import patch

import pytest

from pilotstd.core.notification import _builders_registry as registry
from pilotstd.core.notification.event_spec import EVENT_SPECS, builder_callable

ROOT = Path(__file__).resolve().parents[1]
BUILDER_DIR = ROOT / "pilotstd" / "core" / "notification"

EXPECTED_BUILDER_MODULES = (
    "pilotstd.core.notification._builders_announce",
    "pilotstd.core.notification._builders_archive",
    "pilotstd.core.notification._builders_auto_backup",
    "pilotstd.core.notification._builders_backup_drill",
    "pilotstd.core.notification._builders_batch",
    "pilotstd.core.notification._builders_batch_download",
    "pilotstd.core.notification._builders_common",
    "pilotstd.core.notification._builders_defense",
    "pilotstd.core.notification._builders_monitor",
    "pilotstd.core.notification._builders_system",
    "pilotstd.core.notification._builders_system_health",
    "pilotstd.core.notification._builders_system_security",
    "pilotstd.core.notification._builders_task_results",
    "pilotstd.core.notification._builders_validity",
)


def test_builder_module_names_contract() -> None:
    """14 个 `_builders_*` 模块名单稳定，且每个都真实存在（新增构建器必须显式登记）。"""
    assert tuple(registry.builder_module_names()) == EXPECTED_BUILDER_MODULES
    assert len(registry.builder_module_names()) == 14
    for module_name in EXPECTED_BUILDER_MODULES:
        rel = module_name.replace(".", "/") + ".py"
        assert (ROOT / rel).is_file(), f"注册表登记的模块文件不存在: {module_name}"


def test_all_event_spec_refs_resolve_with_zero_missing() -> None:
    """event_spec_data 的全部 builder_ref：注册表 0 missing、逐个可调用、模块名一致。"""
    refs = registry.iter_expected_builder_refs()
    assert len(refs) == 47  # 与 event_spec_data 的 builder_ref 条数同源
    assert registry.missing_builder_refs() == []
    registry.assert_all_builders_resolvable()
    for spec in EVENT_SPECS:
        builder = builder_callable(spec)
        assert callable(builder), spec.key
        module_name, _, func_name = spec.builder_ref.partition(":")
        assert builder.__module__ == module_name, spec.key
        assert builder.__name__ == func_name, spec.key


def test_registry_survives_broken_importlib() -> None:
    """打包态保障：猴补 importlib.import_module 抛异常，注册表仍能解析全部 ref。

    这是「不靠运行期动态 import 正确性」的核心断言——v0.259.0 崩溃正是动态解析失败。
    """
    real_import_module = importlib.import_module

    def _boom(name: str, *args: object, **kwargs: object) -> object:
        raise ImportError(f"blocked by test: {name}")

    with patch.object(importlib, "import_module", side_effect=_boom):
        assert registry.missing_builder_refs() == []
        for spec in EVENT_SPECS:
            assert callable(builder_callable(spec)), spec.key
        registry.assert_all_builders_resolvable()
    assert importlib.import_module is real_import_module


def test_importlib_still_works_as_compatibility_fallback() -> None:
    """注册表未登记的 ref（历史/动态注入）仍能走 importlib 兜底解析。"""
    fallback_ref = "pilotstd.core.notification._builders_common:_make_link"
    assert fallback_ref not in registry.iter_expected_builder_refs()
    assert callable(registry.resolve_builder(fallback_ref))


def test_unknown_ref_raises_clear_error() -> None:
    """未知 ref 抛 `BuilderResolutionError` 且携带 ref 原件（日志可定位），不泄漏裸 ImportError。"""
    with pytest.raises(registry.BuilderResolutionError) as exc_info:
        registry.resolve_builder("pilotstd.core.notification._builders_nope:_missing")
    assert "pilotstd.core.notification._builders_nope:_missing" in str(exc_info.value)
    assert exc_info.value.builder_ref == "pilotstd.core.notification._builders_nope:_missing"

    with pytest.raises(registry.BuilderResolutionError):
        registry.resolve_builder("not-a-valid-ref")


def test_init_event_builders_isolates_single_bad_event() -> None:
    """坏 ref 只禁用该事件，其余事件正常注册，且不抛异常（启动期隔离契约）。"""
    from types import SimpleNamespace

    good_spec = SimpleNamespace(
        key="good_event",
        builder_ref="pilotstd.core.notification._builders_defense:_build_defense_probe_alert_message",
    )
    bad_spec = SimpleNamespace(
        key="bad_event",
        builder_ref="pilotstd.core.notification._builders_monitor:_not_exist_function",
    )
    builders, disabled = registry.init_event_builders([good_spec, bad_spec])
    assert "good_event" in builders and callable(builders["good_event"])
    assert "bad_event" not in builders
    assert disabled == {"bad_event": "pilotstd.core.notification._builders_monitor:_not_exist_function"}
