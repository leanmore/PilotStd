"""Win 本机公告数据可用性/更新时间只读探针；空库不是命中，也不伪造可用。"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def _db(service: Any) -> Any:
    get_db = getattr(service, "_get_db", None)
    return get_db() if callable(get_db) else getattr(getattr(service, "_file_index", None), "_db", None)


def has_local_announcement_data(service: Any) -> bool:
    """announcement_match 至少一行才算本机可用；无服务/空表/读取异常均返回 False。"""
    if service is None:
        return False
    try:
        db = _db(service)
        # 只看真实匹配表行；配置开或公告记录表有内容都不等于本机可查询命中。
        return bool(db and db.fetchone("SELECT 1 AS present FROM announcement_match LIMIT 1"))
    except Exception as exc:  # noqa: BLE001 - 可用性探针失败按不可用保守处理，不让查询崩
        logger.warning("本机公告数据可用性检查失败: %s", exc)  # i18n-allow: 内部运维日志
        return False


def local_announcements_updated_at(service: Any) -> str:
    """本机公告数据最近入库时间；无数据/读取失败返回空串交由界面显示未采集。"""
    if service is None:
        return ""
    try:
        db = _db(service)
        # fetched_at 取最近入库时间；空表返回空串交由界面显示未采集。
        row = db.fetchone("SELECT MAX(fetched_at) AS updated_at FROM announcement_record") if db else None
        if not row:  # 空表/无记录仅返回空串，由界面显示未采集，不伪造更新时间。
            return ""
        value = row["updated_at"] if hasattr(row, "__getitem__") else None
        return str(value or "")
    except Exception as exc:  # noqa: BLE001 - 展示时间失败不能影响查询与采集
        logger.warning("本机公告更新时间读取失败: %s", exc)  # i18n-allow: 内部运维日志
        return ""
