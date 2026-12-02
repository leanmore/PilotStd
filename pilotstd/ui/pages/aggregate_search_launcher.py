# 模块：项目/界面/页面/聚合搜索入口
"""聚合搜索窗口的打开函数（Win B2，0.253.0；从对话框模块拆出以控制单文件规模）。

薄封装：构造 ``AggregateSearchDialog`` 并进入模态事件循环；入口参数包含
管理器/配置与 B1 名称引导传入的 ``initial_query``（预填并自动检索）。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtWidgets import QWidget

from .aggregate_search import AggregateSearchDialog


def open_aggregate_search(
    parent: QWidget | None = None,
    *,
    manager: Any = None,
    config: Any = None,
    initial_query: str = "",
) -> AggregateSearchDialog:
    """打开聚合搜索窗口（模态）；返回对话框实例供测试/调用方检查。"""
    dialog = AggregateSearchDialog(
        parent,
        manager=manager,
        config=config,
        initial_query=initial_query,
    )
    dialog.exec()
    return dialog


__all__ = ["open_aggregate_search"]
