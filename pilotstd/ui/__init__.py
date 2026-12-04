"""Win 端 UI 包入口（惰性导出，v0.263.0）。

## 为什么改为惰性

`--selfcheck`（`pilotstd/core/selfcheck.py`）必须在 Qt 初始化之前返回，
`tests/test_selfcheck.py` 用 `builtins.__import__` 守卫禁止自检路径 import PyQt6。
v0.263.0 起自检要校验「主题/QSS 生成产物一致」，需要 import
`pilotstd.ui.tokens_generated` / `pilotstd.ui.themes`——若本文件仍在包导入期
`from .main_window import MainWindow`（会拉起 PyQt6 全量控件），自检就会违反该契约。

故把 `MainWindow` / `run` / `WelcomeDialog` 的导入推迟到属性访问（PEP 562 `__getattr__`）：
`from pilotstd.ui import MainWindow` / `import pilotstd.ui; pilotstd.ui.run` 等既有写法
行为不变，只是 PyQt6 延迟到真正取用时才加载。
"""

from __future__ import annotations

from typing import Any

__all__ = ["MainWindow", "run", "WelcomeDialog"]


def __getattr__(name: str) -> Any:
    """按需导入公开符号（避免包导入期拉起 PyQt6）。"""
    if name in ("MainWindow", "run"):
        from .main_window import MainWindow, run

        globals().update({"MainWindow": MainWindow, "run": run})
        return globals()[name]
    if name == "WelcomeDialog":
        from .welcome_dialog import WelcomeDialog

        globals()["WelcomeDialog"] = WelcomeDialog
        return WelcomeDialog
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
