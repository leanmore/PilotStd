"""导入下载完成后的 manager 状态替换纯逻辑（GUI-03）。"""

from __future__ import annotations

import os
from typing import Any

from ...models import ParsedStdInfo


def adopt_import_download_results(core: Any, tasks: list[Any]) -> list[ParsedStdInfo]:
    """以本次落盘任务重建全部查询/下载阶段列表，返回可归档的 ParsedStdInfo 行。"""
    rows: list[ParsedStdInfo] = []
    for task in tasks:
        # 只接有 saved_path 的任务：采标跳过/失败没有本地文件，不能进入后续归档输入。
        saved_path = str(getattr(task, "saved_path", "") or "")
        if not saved_path:
            continue
        # 必须用规范标准号解析（不能按下载文件名解析，避免 GB/T 被转义成 GB 的已知坑）。
        parsed = core.parser.parse(str(getattr(task, "standard_number", "") or ""))
        if parsed is None:
            continue
        qr = getattr(task, "query_result", None)
        parsed.raw_filename = os.path.basename(saved_path)
        parsed.source_path = saved_path
        saved_ext = os.path.splitext(saved_path)[1]
        if saved_ext:
            parsed.ext = saved_ext
        standard_name = str(getattr(qr, "standard_name", "") or "")
        if standard_name:
            parsed.std_name = standard_name
            parsed.found_name = standard_name
        for src_attr, dst_attr in (
            ("status", "effect_status"),
            ("match_status", "match_status"),
            ("is_adopted", "is_adopted"),
            ("publish_date", "found_publish_date"),
            ("implementation_date", "found_impl_date"),
            ("responsible_dept", "found_responsible_dept"),
            ("replaces", "found_replaces"),
            ("source_site", "found_source_site"),
        ):
            value = getattr(qr, src_attr, None)
            if value is not None:
                setattr(parsed, dst_attr, value)
        parsed.next_action = "archive"
        parsed.stage_status = "archive_ready"
        rows.append(parsed)

    # 旧批次的全部队列引用一并替换，防止 get_stage_queue("all")/按钮状态/归档继续读旧对象。
    core.parsed_results.clear()
    core.parsed_results.extend(rows)
    core.queried_items.clear()
    core.queried_items.extend(rows)
    core.query_results.clear()
    core.download_list.clear()
    core.expire_list.clear()
    core.pending_list.clear()
    core.download_tasks.clear()
    core.download_tasks.extend(tasks)
    return rows
