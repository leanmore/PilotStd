# 模块：项目/核心/db—通知日志业务级别落库迁移（N-01）
# v79：notification_log 追加 `level` 列（真实业务级别 info/warning/error）
"""v79：`notification_log` 追加 `level` 列（N-01，颗粒度审计批次2）。

**为什么需要这一列**：`notification_log` 建表（v17）没有 level 列。日志接口
（`docker/api/notification_logs.py::_business_level`）只能按"事件声明里级别唯一 → 取声明；
否则按类别名映射"反推——同一事件按分支产出 info/warning/error（`batch_query_summary`、
`archive_complete`、`scan_complete`…）时真实级别**不可还原**，生产抽样 59/200 条
info 正文含失败措辞。写入端 `NotificationOps.log` 已持有 `msg.level`，加列即可如实落库。

**历史行回填口径（保守）**：
· 事件声明里级别唯一的事件（如 `archive_failed`→error、`query_empty`→warning）按声明回填；
· 类别名映射（`security_alert`/`anomaly_alert`→warning、`task_failure`→error）；
· **其余一律 info**——尤其是"多级别事件"的历史行（回填时无法知道当时分支），
  故历史 level 是**保守推断值，不可用于统计断言**（见 `docs/onboarding/27-implementation-log.md`）。
  新行由写入端落真实级别，可与 builder 实际级别 100% 对齐。

**幂等**：先 `PRAGMA table_info` 探测列；已存在则跳过建列，仅做一次 `level='info'` 的
保守回填（不覆盖已有非 info 值）。历史行语义在回填后稳定，可安全重入。

**不加索引**：读路径（列表/分布）按 `sent_at` 过滤、按行取 level 着色，没有"按 level 过滤"
的查询；加索引只增写放大。若未来出现级别筛选再补迁移。

P-106：已执行迁移源码不可变——本文件是**新增**版本号，未改任何历史迁移。
"""

from typing import Any

from ._constants import migration

# 事件声明里级别唯一的非 info 事件（v79 时点的快照，迁移必须自包含、不运行期 import 通知包）：
# 回填口径 = 审计矩阵 N-01"按 notify_event/event 语义回填"的 event 侧。
_EVENT_LEVELS: dict[str, str] = {
    "validity_standard_failed": "error",
    "validity_system_failed": "error",
    "auto_scan_failed": "error",
    "query_failed": "error",
    "query_empty": "warning",
    "download_failed": "error",
    "normalize_failed": "error",
    "archive_failed": "error",
    "archive_abandoned": "error",
    "replacement_not_found": "warning",
    "announcement_fetch_failed": "error",
    "worker_error": "error",
    "task_execution_failed": "error",
    "quota_exhausted": "warning",
    "notification_delivery_failed": "error",
    "favorite_abandoned_summary": "warning",
    "notification_credential_changed": "warning",
    "security_password_changed": "warning",
    "security_token_refreshed": "warning",
    "security_login_failed": "warning",
}

# 类别名 → 级别（聚合行/旧行的 `event_type` 或 `notify_event` 可能就是类别名）
_CATEGORY_LEVELS: dict[str, str] = {
    "security_alert": "warning",
    "anomaly_alert": "warning",
    "task_failure": "error",
}


def _columns(db: Any, table: str) -> set[str]:
    """读取表列名（SQLite 对不存在的表返回空 PRAGMA 结果，不抛；无需吞异常）。"""
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({table})")}


@migration(79)
def _migrate_v79_notification_log_level(db: Any) -> None:
    """notification_log 补 `level` 列并保守回填历史行（幂等；缺表跳过）。"""
    tables = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
    if "notification_log" not in tables:
        return
    if "level" not in _columns(db, "notification_log"):
        db.execute(
            "ALTER TABLE notification_log ADD COLUMN level TEXT NOT NULL DEFAULT 'info'"
        )
    # 保守回填：只动仍为默认 info 的行，已有非 info 值的行不覆盖（幂等/可重入）
    for event_type, level in _EVENT_LEVELS.items():
        db.execute(
            "UPDATE notification_log SET level = ? WHERE level = 'info' AND event_type = ?",
            (level, event_type),
        )
    for category, level in _CATEGORY_LEVELS.items():
        db.execute(
            "UPDATE notification_log SET level = ? "
            "WHERE level = 'info' AND (event_type = ? OR notify_event = ?)",
            (level, category, category),
        )
