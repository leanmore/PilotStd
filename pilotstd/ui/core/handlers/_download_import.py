"""导入下载完成后的工作台同步（GUI-03）。

从 `_download.py` 拆出以守 G-010；只读取 manager 重建出的行并更新注入的 UI 回调。
"""

from __future__ import annotations

from typing import Any

from ....i18n import _
from ...workers import RowUpdate


# 调用方 `DownloadFlowEngine.replace_workspace_with_import_downloads` 只做委托；
# 这里负责从 handler 注入的可选回调清旧表、写新下载行，未注入回调时保持无 UI 副作用。
def replace_workspace_with_import_downloads(handler: Any, tasks: Any) -> None:
    """撤销旧查询行，把本次导入下载落盘任务渲染到工作台（无结果的旧行也清掉）。"""
    rows = handler._mgr.adopt_import_download_results(tasks)
    parsed_results = getattr(handler, "_parsed_results", None)
    if parsed_results is None:
        return
    clear_table = getattr(handler, "_clear_table", None)
    if clear_table is not None:
        clear_table()
    parsed_results.clear()
    parsed_results.extend(rows)
    for index, parsed in enumerate(rows):
        handler._add_table_row(
            RowUpdate(
                seq=index + 1,
                parsed=parsed,
                work_status=_("work_status_downloaded"),
                total=len(rows),
            )
        )
    update_button_states = getattr(handler, "_update_button_states", None)
    if update_button_states is not None:
        update_button_states()
