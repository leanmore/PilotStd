# 模块：项目/核心/通知/日志字段回填
"""`notification_log` 结果字段回填（从 `_manager_ops` 拆出，守 G-049/G-010）。

两阶段写（阶段 3 · P5b）的 **UPDATE 段**：按钮 token 回填、发送结果、投递态与原因码。
拆出的原因：B2 给 `update_log_fields` 增加 `delivery_status/reason_code` 后，
`_manager_ops.py` 有效行超过热点文件 350 行硬线；本模块只依赖 DB 与脱敏函数，是叶子。

**失败口径**：回填失败只记 warning，绝不回滚/重发消息；0 行受影响视为失败
（防“没写进去却当成功”）。
"""

from __future__ import annotations

import logging
from typing import Any

from ._redact import redact_secrets

logger = logging.getLogger(__name__)


def update_log_fields(
    db: Any,
    log_id: int,
    status: str | None = None,
    error_msg: str | None = None,
    callback_data: str | None = None,
    delivery_status: str | None = None,
    reason_code: str | None = None,
) -> bool:
    """按 `log_id` 更新日志行的结果字段；返回是否真的命中一行。"""
    sets: list[str] = []
    params: list[object] = []
    if status is not None:
        sets.append("status = ?")
        params.append(status)
    if error_msg is not None:
        sets.append("error_msg = ?")
        # N-05：同一出口统一脱敏（占位行回填与渠道异常两条路径都经这里）
        params.append(redact_secrets(error_msg))
    if callback_data is not None:
        sets.append("callback_data = ?")
        params.append(callback_data)
    if delivery_status is not None:
        # B2：投递态终态（pending → sent/failed/skipped），与业务 status 分开
        sets.append("delivery_status = ?")
        params.append(delivery_status)
    if reason_code is not None:
        sets.append("reason_code = ?")
        params.append(reason_code)
    if not sets:
        return False
    params.append(log_id)
    try:
        cur = db.execute(
            f"UPDATE notification_log SET {', '.join(sets)} WHERE id = ?", tuple(params)
        )
        affected = int(getattr(cur, "rowcount", 0) or 0)
        if affected <= 0:
            logger.warning("notification log update affected 0 rows (id=%s)", log_id)
            return False
        return True
    # 回填写的是已投递通知的结果/原因码，不是发送本身；UPDATE 失败只告警返回 False，绝不重发或回滚消息。
    # 调用方若忽略返回值，这行会停在占位状态（delivery_status 非 sent），事后统计少计送达，只剩 warning 可查。
    except Exception as e:
        # ASCII 开发者日志（G-047 只管用户可见文案走 i18n）
        logger.warning("notification log update failed (id=%s): %s", log_id, e)
        return False
