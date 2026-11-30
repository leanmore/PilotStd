# 模块：项目/任务/逐条状态脚本
"""管道逐条（每条标准）状态机与失败原因分类（2026-11-30 颗粒度审计 D-01~D-06）。

**唯一事实源**：一条标准在「查询 → 下载 → 规范化 → 归档」链路上只有一个当前状态，
状态推进写进 `pipeline_items` 子表（见 `pipeline_store.PipelineItemStore`），
通知/API/页面都从这里取"哪条、到哪一步、为什么失败、耗时多少"，不再各自拼字符串。

**为什么状态是枚举而不是"阶段 × 结果"**：阶段可以从前一状态推出（`archiving` 只可能
来自 `normalized`），拆成两维后每个消费方都要自己组合，迟早出现"下载成功但状态写 failed"。
阶段历史（`stage_history`）另存每阶段时间与耗时，满足"阶段细分/阶段时间"（D-02 同源需求）。

**失败原因复用下载分类**：`pilotstd/download/failures.py` 已有 7 类下载 reason；
归档/规范化新增 7 类（file_missing/permission/parse_error/move_error/timeout/conflict/other），
机器键统一进 `reason_code`，**不翻译**；可读文案走 i18n（`reason_text`）。
"""

from __future__ import annotations

from typing import Any

# ── 逐条状态（稳定机器键；API/DB/前端共用，顺序即页面展示顺序）──
STATUS_PENDING = "pending"  # 扫描入列，尚未查询
STATUS_QUERYING = "querying"  # 查询中（瞬态，供长任务可见）
STATUS_FOUND = "found"  # 查询命中
STATUS_NOT_FOUND = "not_found"  # 查询未命中/不可下载（业务终态，非失败）
STATUS_DOWNLOADING = "downloading"
STATUS_DOWNLOADED = "downloaded"
STATUS_NORMALIZING = "normalizing"
STATUS_NORMALIZED = "normalized"
STATUS_ARCHIVING = "archiving"
STATUS_ARCHIVED = "archived"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped"

ALL_ITEM_STATUSES: tuple[str, ...] = (
    STATUS_PENDING,
    STATUS_QUERYING,
    STATUS_FOUND,
    STATUS_NOT_FOUND,
    STATUS_DOWNLOADING,
    STATUS_DOWNLOADED,
    STATUS_NORMALIZING,
    STATUS_NORMALIZED,
    STATUS_ARCHIVING,
    STATUS_ARCHIVED,
    STATUS_FAILED,
    STATUS_SKIPPED,
)

# 批级 partial 判定的"成功"侧：真正推进过链路的终态（not_found/skipped 不算成功也不算失败）
SUCCESS_STATUSES: frozenset[str] = frozenset({STATUS_ARCHIVED, STATUS_NORMALIZED, STATUS_DOWNLOADED})
FAILURE_STATUSES: frozenset[str] = frozenset({STATUS_FAILED})

# ── 失败原因 reason_code ──
# 下载侧复用 `pilotstd/download/failures.py` 的机器键（network/auth 等），归档/规范化补：
REASON_FILE_MISSING = "file_missing"
REASON_PERMISSION = "permission"
REASON_PARSE = "parse_error"
REASON_MOVE = "move_error"
REASON_TIMEOUT = "timeout"
REASON_CONFLICT = "conflict"
REASON_ADOPTED = "adopted"
REASON_NETWORK = "network"
REASON_NOT_FOUND = "not_found"
REASON_OTHER = "other"

ARCHIVE_REASONS: tuple[str, ...] = (
    REASON_FILE_MISSING,
    REASON_PERMISSION,
    REASON_PARSE,
    REASON_MOVE,
    REASON_TIMEOUT,
    REASON_CONFLICT,
    REASON_NETWORK,
    REASON_ADOPTED,
    REASON_OTHER,
)

# 归档/规范化文案关键词规则：**顺序有意义**——先判"具备可操作性的原因"（权限/源缺失/超时），
# 再判解析/移动/冲突；同一文案含多关键词时按此优先级归类（与下载分类器同款设计）。
_ARCHIVE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        REASON_PERMISSION,
        ("permission", "access is denied", "拒绝访问", "权限"),  # i18n-allow: 源错误文案关键词
    ),
    (REASON_FILE_MISSING, ("无源文件", "文件不存在", "源文件缺失", "no such file", "not found")),  # i18n-allow
    (REASON_TIMEOUT, ("超时", "timeout", "timed out")),  # i18n-allow
    (REASON_NETWORK, ("network", "网络", "connection", "ssl", "dns")),  # i18n-allow
    (REASON_PARSE, ("无法解析", "解析", "parse", "无法确定规范标准号")),  # i18n-allow
    (REASON_MOVE, ("无法计算目标路径", "移动", "move", "rename", "目标路径")),  # i18n-allow
    (REASON_CONFLICT, ("冲突", "conflict", "同名", "已存在")),  # i18n-allow
    (REASON_ADOPTED, ("采标", "版权受限", "adopted")),  # i18n-allow
)

# reason → 通知 4 列"错误类型"的**兼容映射**：通知构建器当前只认
# {not_found/parse/network/timeout/unknown} 五个取值（`_builders_archive._ERROR_TYPE_KEYS`，
# 闭合集由 `tests/test_notification_failed_items.py` 锁定）。本模块不改通知构建器
# （与 notif-hardening lane 同文件），故先在生产者侧映射到已登记取值；`reason_code`
# 保留细分类，待 notif-hardening 合并后由主线扩展 `_ERROR_TYPE_KEYS` 接线。
_LEGACY_ERROR_TYPES: dict[str, str] = {
    REASON_FILE_MISSING: "not_found",
    REASON_PERMISSION: "unknown",
    REASON_PARSE: "parse",
    REASON_MOVE: "unknown",
    REASON_TIMEOUT: "timeout",
    REASON_CONFLICT: "unknown",
    REASON_ADOPTED: "unknown",
    REASON_NETWORK: "network",
    REASON_NOT_FOUND: "not_found",
    REASON_OTHER: "unknown",
    # 下载侧 reason 也统一映射，保证同一条链路 error_type 口径一致
    "no_adapter": "unknown",
    "requires_hcno": "unknown",
    "auth": "unknown",
}

_REASON_LABEL_PREFIX = "notification.archive_failure_reason."


def classify_archive_message(message: str, *, default: str = REASON_OTHER) -> str:
    """按文案给归档/规范化失败归类；无法判定返回 `default`（默认 other，不吞原文）。"""
    text = (message or "").strip().lower()
    if text:
        for reason, keywords in _ARCHIVE_RULES:
            if any(keyword in text for keyword in keywords):
                return reason
    return default


def classify_archive_exception(exc: BaseException) -> str:
    """按异常类型优先归类，再回退文案关键词（PermissionError/FileNotFoundError 最可靠）。"""
    if isinstance(exc, PermissionError):
        return REASON_PERMISSION
    if isinstance(exc, FileNotFoundError):
        return REASON_FILE_MISSING
    if isinstance(exc, TimeoutError):
        return REASON_TIMEOUT
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return classify_archive_message(str(exc), default=REASON_PARSE)
    return classify_archive_message(str(exc))


def legacy_error_type(reason_code: str) -> str:
    """reason_code → 通知 4 列错误类型（仅五个已登记取值；未知归 unknown）。"""
    return _LEGACY_ERROR_TYPES.get((reason_code or "").strip(), "unknown")


def reason_text(reason_code: str) -> str:
    """reason_code → 可读文案（i18n；未知 reason 回退 other，不把机器键漏给用户）。"""
    from ..i18n import t

    key = _REASON_LABEL_PREFIX + (reason_code if reason_code in ARCHIVE_REASONS else REASON_OTHER)
    return t(key)


def batch_status(by_status: dict[str, int]) -> str:
    """批级状态：有成功且有失败 ⇒ partial；全失败 ⇒ failed；否则 completed。

    `by_status` 为 `{status: count}`（来自 PipelineItemStore.summary）。只统计
    `SUCCESS_STATUSES`/`FAILURE_STATUSES`；`not_found`/`skipped` 是业务终态但不是失败，
    不应让"全部未收录"的批次变成 failed（与下载 `BatchDownloadStats` 口径一致）。
    """
    succeeded = sum(int(by_status.get(s, 0) or 0) for s in SUCCESS_STATUSES)
    failed = sum(int(by_status.get(s, 0) or 0) for s in FAILURE_STATUSES)
    if failed == 0:
        return "completed"
    if succeeded == 0:
        return "failed"
    return "partial"


def item_stage(status: str) -> str:
    """状态 → 所属阶段（供 stage_history/展示分组；未知状态归 other）。"""
    if status in (STATUS_PENDING, STATUS_QUERYING, STATUS_FOUND, STATUS_NOT_FOUND):
        return "query"
    if status in (STATUS_DOWNLOADING, STATUS_DOWNLOADED):
        return "download"
    if status in (STATUS_NORMALIZING, STATUS_NORMALIZED):
        return "normalize"
    if status in (STATUS_ARCHIVING, STATUS_ARCHIVED):
        return "archive"
    return "other"


def normalize_status(value: Any) -> str:
    """把外部传入状态归一为合法枚举；非法值返回 pending（不静默丢条目）。"""
    text = str(value or "").strip()
    return text if text in ALL_ITEM_STATUSES else STATUS_PENDING
