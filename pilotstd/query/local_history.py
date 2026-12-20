"""WG-06 本机查询历史：仅用户主动查询入口写入，最多保留最近200批，无 user_id/不写 Web。"""

from __future__ import annotations

import dataclasses
import json
from typing import Any

from pilotstd.core.time_utils import iso_now

# 保留上限固定为最近200批：仅裁剪最旧历史，确保库有界且不丢最近查询。
MAX_LOCAL_QUERY_HISTORY = 200


# 输入对象字段优先保留用户原始文本，避免保存内部解析对象导致界面回显失真。
def _input_text(item: Any) -> str:
    """输入可能是原始字符串或解析对象，只保存用户输入文本，不写内部上下文。"""
    if isinstance(item, str):
        return item
    for name in ("raw_input", "raw", "text", "standard_number"):
        value = getattr(item, name, None)
        if value:
            return str(value)
    return str(item)


# 只保存可序列化的展示快照字段，复杂对象转字符串，不能把Qt对象写进库。
def _result_dict(item: Any) -> dict[str, Any]:
    """结果只存可JSON化快照；dataclass统一转字典，其他对象保守转字符串。"""
    # dataclass实例统一转字典；其他类型走后续保守快照，避免直接序列化失败。
    if dataclasses.is_dataclass(item) and not isinstance(item, type):
        data = dataclasses.asdict(item)
        return {str(k): v if isinstance(v, (str, int, float, bool, type(None))) else str(v) for k, v in data.items()}
    if isinstance(item, dict):
        return {str(k): v if isinstance(v, (str, int, float, bool, type(None))) else str(v) for k, v in item.items()}
    return {"raw": str(item)}


# 仅用户主动查询完成后写一批快照；裁剪超过上限的最旧记录，确保本机历史有界。
def record_local_query_history(
    db_or_service: Any,
    inputs: list[Any],
    results: list[Any],
    *,
    site: str = "",
    force_refresh: bool = False,
) -> int:
    """用户主动查询完成时落一批快照；删除最旧仅保留200批，失败不得被上游吞成成功。"""
    db = getattr(db_or_service, "db", db_or_service)
    now = iso_now()
    data_in = [_input_text(item) for item in inputs]
    data_out = [_result_dict(item) for item in results]
    cur = db.execute(
        "INSERT INTO win_query_history(queried_at,source,site,force_refresh,input_count,result_count,"
        "inputs_json,results_json) VALUES(?, 'manual', ?, ?, ?, ?, ?, ?)",
        (
            now,
            str(site or ""),
            int(bool(force_refresh)),
            len(data_in),
            len(data_out),
            json.dumps(data_in, ensure_ascii=False),
            json.dumps(data_out, ensure_ascii=False),
        ),
    )
    new_id = int(getattr(cur, "lastrowid", 0) or 0)
    db.execute(
        "DELETE FROM win_query_history WHERE id NOT IN (SELECT id FROM win_query_history ORDER BY id DESC LIMIT ?)",
        (MAX_LOCAL_QUERY_HISTORY,),
    )
    return new_id


# 列表只读头信息并解析短输入，不加载全部逐条结果避免大库页面卡顿。
def list_local_query_history(db_or_service: Any, *, page: int = 1, page_size: int = 50) -> dict[str, Any]:
    """分页读历史头，不在列表解析全部结果JSON，详情按需要另读。"""
    db = getattr(db_or_service, "db", db_or_service)
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 200))
    count = db.fetchone("SELECT COUNT(*) AS total FROM win_query_history")
    rows = db.fetchall(
        "SELECT id,queried_at,source,site,force_refresh,input_count,result_count,inputs_json "
        "FROM win_query_history ORDER BY id DESC LIMIT ? OFFSET ?",
        (page_size, (page - 1) * page_size),
    )
    items = []
    for row in rows:
        item = dict(row)
        item["inputs"] = json.loads(item.pop("inputs_json") or "[]")
        items.append(item)
    return {"items": items, "total": int(count["total"] if count else 0), "page": page, "page_size": page_size}


# 详情才解析完整结果快照；不存在返回空让界面显示空态而不是崩溃。
def get_local_query_history(db_or_service: Any, history_id: int) -> dict[str, Any] | None:
    """读取一批历史详情，解析输入与逐条结果快照供离线回看。"""
    db = getattr(db_or_service, "db", db_or_service)
    row = db.fetchone("SELECT * FROM win_query_history WHERE id=?", (int(history_id),))
    if row is None:
        return None
    item = dict(row)
    item["inputs"] = json.loads(item.get("inputs_json") or "[]")
    item["results"] = json.loads(item.get("results_json") or "[]")
    return item
