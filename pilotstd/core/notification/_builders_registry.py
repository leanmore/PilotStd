# 模块：项目/核心//_构建器注册表脚本
"""通知构建器**静态注册表**——让打包器看得见每一条 `builder_ref`。

## 为什么需要本模块（v0.260.0 Win 启动崩溃根因）

`event_spec_data.py` 的 47 条 `builder_ref` 是**字符串**，`event_spec` 按设计不静态
import 构建器（避免 `mapping` / `defaults` 这类轻消费方被动加载渲染链路）。PyInstaller
只做静态分析：字符串里的模块名不会进 PYZ；此前依赖 `collect_submodules("pilotstd")`
兜底，但 v0.259.0 Release 产物的 PYZ 中 14 个 `_builders_*` 只收了 13 个
（缺 `_builders_monitor`，仅被 event_spec_data 字符串引用、无静态 import 链），用户
启动即 `ModuleNotFoundError`。**结论：collect_submodules 不是契约，静态 import 才是。**

## 契约

1. 14 个 `_builders_*` 模块在此**全部静态 import**（`BUILDER_MODULE_NAMES` 是稳定名单）；
2. `builder_ref -> callable` 注册表在模块导入期构建；`resolve_builder()` 优先查表；
3. 查不到时才走 importlib 兼容兜底（历史/测试动态注入的 ref），仍失败抛
   `BuilderResolutionError`（含 ref，便于日志定位）；
4. `missing_builder_refs()` / `assert_all_builders_resolvable()` 供 `--selfcheck`、
   打包期校验与单测使用——**缺失必须在启动/构建期显式暴露，不能静默**。
"""

from __future__ import annotations

import importlib
import logging
from types import ModuleType
from typing import Any, Callable, Iterable

# 14 个构建器模块的**静态 import**（顺序即契约名单顺序；新增 `_builders_*` 必须在此登记，
# 否则 tests/test_notification_builder_registry.py 的 14 模块契约与 spec 构建期断言会失败）。
from . import (
    _builders_announce,
    _builders_archive,
    _builders_auto_backup,
    _builders_backup_drill,
    _builders_batch,
    _builders_batch_download,
    _builders_common,
    _builders_defense,
    _builders_monitor,
    _builders_system,
    _builders_system_health,
    _builders_system_security,
    _builders_task_results,
    _builders_validity,
)
from .event_spec_data import EVENT_SPECS

logger = logging.getLogger(__name__)

__all__ = [
    "BUILDER_MODULE_NAMES",
    "BuilderResolutionError",
    "assert_all_builders_resolvable",
    "builder_module_names",
    "init_event_builders",
    "iter_expected_builder_refs",
    "missing_builder_refs",
    "resolve_builder",
]

# 稳定名单：14 个 `_builders_*` 模块（打包态与源码态必须一致）
_BUILDER_MODULES: tuple[ModuleType, ...] = (
    _builders_announce,
    _builders_archive,
    _builders_auto_backup,
    _builders_backup_drill,
    _builders_batch,
    _builders_batch_download,
    _builders_common,
    _builders_defense,
    _builders_monitor,
    _builders_system,
    _builders_system_health,
    _builders_system_security,
    _builders_task_results,
    _builders_validity,
)

BUILDER_MODULE_NAMES: tuple[str, ...] = tuple(module.__name__ for module in _BUILDER_MODULES)
_MODULE_BY_NAME: dict[str, ModuleType] = {module.__name__: module for module in _BUILDER_MODULES}


class BuilderResolutionError(RuntimeError):
    """构建器无法解析（注册表与 importlib 兜底均失败）。

    携带 `builder_ref` 原值：启动/自检日志与用户可见提示都靠它定位到具体事件。
    """

    def __init__(self, builder_ref: str, detail: str = "") -> None:
        self.builder_ref = builder_ref
        suffix = f": {detail}" if detail else ""
        super().__init__(f"无法解析通知构建器 {builder_ref!r}{suffix}")  # i18n-allow: 内部异常（日志/自检）


def iter_expected_builder_refs() -> tuple[str, ...]:
    """规格声明的全部 `builder_ref`（当前 47 条，去重后 11 个模块 + 47 个函数）。"""
    return tuple(spec.builder_ref for spec in EVENT_SPECS)


def _split_ref(builder_ref: str) -> tuple[str, str]:
    """拆分 `模块全名:函数名`；格式非法时抛 `BuilderResolutionError`。"""
    module_name, sep, func_name = builder_ref.partition(":")
    if not sep or not module_name or not func_name:
        raise BuilderResolutionError(  # i18n-allow: 内部异常（日志/自检）
            builder_ref, "格式应为 '模块全名:函数名'"
        )
    return module_name, func_name


def _build_registry() -> dict[str, Callable[..., Any]]:
    """模块导入期构建注册表：只查静态 import 的 14 个模块，不触发 importlib。"""
    registry: dict[str, Callable[..., Any]] = {}
    for builder_ref in iter_expected_builder_refs():
        module_name, _, func_name = builder_ref.partition(":")
        module = _MODULE_BY_NAME.get(module_name)
        if module is None or not func_name:
            # 非法/越界 ref 不在此处吞掉：由 `missing_builder_refs()` 汇总后显式暴露
            continue
        func = getattr(module, func_name, None)
        if callable(func):
            registry[builder_ref] = func
    return registry


_REGISTRY: dict[str, Callable[..., Any]] = _build_registry()


def resolve_builder(builder_ref: str) -> Callable[..., Any]:
    """把静态指针解析为构建器函数。

    主路径是注册表查表（打包后不依赖运行期 import 动态模块）；未登记的 ref 才走
    importlib 兼容兜底（历史行为/测试动态注入）。未知 ref 一律抛
    `BuilderResolutionError`（含 ref 原值），不再泄漏裸 ImportError/AttributeError。
    """
    resolved = _REGISTRY.get(builder_ref)
    if resolved is not None:
        return resolved
    try:
        module_name, func_name = _split_ref(builder_ref)
        func = getattr(importlib.import_module(module_name), func_name)
    except Exception as exc:  # noqa: BLE001 — 兜底路径的任何失败都归一到带 ref 的明确异常
        raise BuilderResolutionError(builder_ref, str(exc)) from exc
    if not callable(func):
        raise BuilderResolutionError(builder_ref, "目标属性不可调用")  # i18n-allow: 内部异常（日志/自检）
    resolved_func: Callable[..., Any] = func
    return resolved_func


def builder_module_names() -> list[str]:
    """14 个构建器模块的稳定名单（打包期/自检断言用）。"""
    return list(BUILDER_MODULE_NAMES)


def missing_builder_refs() -> list[str]:
    """返回注册表中解析不到的 `builder_ref`（预期为空列表）；供自检与测试断言。"""
    return [builder_ref for builder_ref in iter_expected_builder_refs() if builder_ref not in _REGISTRY]


def assert_all_builders_resolvable() -> None:
    """全部 `builder_ref` 可解析则通过；否则抛 `BuilderResolutionError` 并列出缺失项。"""
    missing = missing_builder_refs()
    if missing:
        raise BuilderResolutionError(  # i18n-allow: 内部异常（日志/自检）
            "; ".join(missing), f"{len(missing)} 个 builder_ref 未解析"
        )


def init_event_builders(
    specs: Iterable[Any],
) -> tuple[dict[str, Callable[..., Any]], dict[str, str]]:
    """按事件规格逐个解析构建器，**单个失败只禁用该事件**，绝不抛异常。

    返回 `(event_key -> builder, event_key -> builder_ref)`：第二项为禁用清单，
    由 `NotificationManager` 暴露为 `_disabled_event_builders`，供诊断/自检与
    后续 GUI 提示使用。启动期一次坏 ref 不允许拖死整条通知/UI 初始化链。
    """
    builders: dict[str, Callable[..., Any]] = {}
    disabled: dict[str, str] = {}
    for spec in specs:
        try:
            builders[spec.key] = resolve_builder(spec.builder_ref)
        except Exception as exc:  # noqa: BLE001 — 隔离边界：任何单事件失败都只禁用该事件
            disabled[spec.key] = spec.builder_ref
            # i18n-allow: 内部运维日志（面向开发者/日志文件，不进 UI 文案）
            logger.error(
                "builder 初始化失败，已禁用事件 %s: %s: %s",  # i18n-allow: 内部运维日志
                spec.key,
                spec.builder_ref,
                exc,
                exc_info=True,
            )
    return builders, disabled
