# tests/unit/query/test_defense_probe_no_docker.py
"""V2 架构越界修复验收（`pilotstd/query/defense_probe_report.py`）。

架构矩阵 §六 V2：Core 的 query 模块不得 `import docker.manager`（反向依赖 Server 宿主），
否则 CLI/桌面端导入即失败风险。修复后：
- 模块源码不再出现 docker 导入；
- 通知管理器通过 `manager_provider` 注入（默认 None → 离线场景安全跳过）；
- 阻断 `docker` 导入时模块仍可重新加载（Core 真正去依赖）。
"""

from __future__ import annotations

import ast
import importlib
import inspect
import sys
from typing import Any

import pytest

from pilotstd.query import defense_probe as defense_probe_module
from pilotstd.query import defense_probe_report as dpr


class _Manager:
    """带 notification_mgr 的管理器替身。"""

    def __init__(self) -> None:
        self.notification_mgr = object()


class _BadProvider:
    """抛异常的 provider（管理器不可用路径）。"""

    def __call__(self) -> Any:
        raise RuntimeError("manager down")


class _BadMgr:
    """send_event 抛异常的通知管理器（通知失败不得影响巡检结果）。"""

    def send_event(self, *_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("channel down")


class _GoodMgr:
    """记录 send_event 调用的通知管理器。"""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def send_event(self, *args: Any, **kwargs: Any) -> None:
        self.calls.append((args, kwargs))


def _docker_imports(source: str) -> list[str]:
    """AST 扫描源码里所有 docker.* 的 import 语句（字符串里出现不算）。"""
    tree = ast.parse(source)
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "docker" or alias.name.startswith("docker."):
                    hits.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "docker" or node.module.startswith("docker."):
                hits.append(node.module)
    return hits


def test_source_has_no_docker_import() -> None:
    """源码层面不再 import docker（防回潮：有人再次写 `from docker.manager import`）。"""
    source = inspect.getsource(dpr)
    assert _docker_imports(source) == []


def test_module_reloads_with_docker_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    """阻断 docker 导入时模块仍可重新加载（Core 真正不依赖宿主）。"""

    class _BlockDocker:
        """阻止任何 docker.* 导入的 meta_path finder。"""

        def find_spec(self, name: str, _path: Any = None, _target: Any = None) -> Any:
            if name == "docker" or name.startswith("docker."):
                raise ImportError(f"docker blocked in V2 test: {name}")
            return None

    monkeypatch.setattr(sys, "meta_path", [_BlockDocker(), *sys.meta_path])
    reloaded = importlib.reload(dpr)
    assert hasattr(reloaded, "run_probe_and_notify")


class TestManagerProviderInjection:
    """通知管理器解析：直接传参优先 / provider 注入 / 默认离线。"""

    def test_direct_manager_has_priority(self) -> None:
        """直接传入 notification_mgr 仍是最优先路径（既有行为不变）。"""
        sentinel = object()
        assert dpr._resolve_notification_mgr(sentinel, lambda: _Manager()) is sentinel

    def test_provider_returns_notification_mgr(self) -> None:
        """provider 注入时返回其管理器上的 notification_mgr。"""
        manager = _Manager()
        assert dpr._resolve_notification_mgr(None, lambda: manager) is manager.notification_mgr

    def test_default_is_offline_safe(self) -> None:
        """未注入且未传参：返回 None（离线/CLI 场景不阻断巡检）。"""
        assert dpr._resolve_notification_mgr(None) is None

    def test_bad_provider_returns_none(self) -> None:
        """provider 抛异常按不可用处理，不向调度器冒泡。"""
        assert dpr._resolve_notification_mgr(None, _BadProvider()) is None

    def test_provider_missing_notification_mgr(self) -> None:
        """provider 返回的对象没有 notification_mgr 时安全返回 None。"""
        assert dpr._resolve_notification_mgr(None, lambda: object()) is None


class TestRunProbeAndNotifyWithProvider:
    """`run_probe_and_notify` 注入 provider 的端到端路径。"""

    def test_provider_used_for_alert(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """告警时用注入 provider 取管理器并发送事件。"""
        mgr = _GoodMgr()
        monkeypatch.setattr(
            defense_probe_module,
            "run_probe",
            lambda **_kwargs: {"alerts": [{"site": "cssn", "phase": "search", "error_class": "blocked"}]},
        )
        dpr.run_probe_and_notify(cfg=None, manager_provider=lambda: _ManagerWith(mgr))
        assert mgr.calls
        assert mgr.calls[0][0][0] == "defense_probe_alert"

    def test_notify_failure_swallowed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """通知渠道异常不影响巡检结果返回。"""
        monkeypatch.setattr(
            defense_probe_module,
            "run_probe",
            lambda **_kwargs: {"alerts": [{"site": "cssn", "phase": "search", "error_class": "blocked"}]},
        )
        report = dpr.run_probe_and_notify(notification_mgr=_BadMgr(), cfg=None)
        assert report.get("alerts")


class _ManagerWith:
    """返回指定通知管理器的 provider 包装。"""

    def __init__(self, mgr: Any) -> None:
        self._mgr = mgr
        self.notification_mgr = mgr
