# 模块：项目/核心/_脚本
"""任务失败原因分类与执行摘要（颗粒度审计批次4 T-01/T-03 的公共口径）。

设计要点：

- **稳定机器键**：失败原因统一为 6 个 reason_code（`network|auth|timeout|data_missing|
  permission|unknown`），落库为 `task_execution_history.reason_code`，前端/统计只按码分支，
  不解析自然语言；
- **展示侧脱敏**：`error_message` 可能带绝对路径/带签名查询串/令牌样长串，对外透出前
  复用通知模块既有的 `redact_message()`（落库存真、展示脱敏，与 P3 口径一致）；
- **可读摘要**：`build_summary()` 用后端三语词典（`task_run.summary.*`）拼摘要，写库时
  固化；历史行没有摘要时保持 `NULL`（不按当前规则反推历史）；
- **纯函数**：无 IO/无 DB，可单测；分类只按关键词，不做根因推断。
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from ..i18n import t

logger = logging.getLogger(__name__)

# 失败原因稳定机器键（顺序即展示/统计顺序）
REASON_NETWORK = "network"
REASON_OUTBOUND_BLOCKED = "outbound_blocked"
REASON_AUTH = "auth"
REASON_TIMEOUT = "timeout"
REASON_DATA_MISSING = "data_missing"
REASON_PERMISSION = "permission"
REASON_UNKNOWN = "unknown"

# 跳过原因码（**不是失败码**，不进 `ALL_REASON_CODES`）：同一任务已有执行者时，
# 后到者跳过并落 `status=skipped`；`reason_code/skip reason` 固定为 `locked`，
# 任务历史与摘要据此区分「任务出错」和「本轮被人/定时器抢先」。
REASON_LOCKED = "locked"
# 调度器跳过码（B3）：APScheduler 重叠/错过触发。与 locked 一样是 skip 语义，
# 不进失败原因统计，但必须有稳定机器键供历史/前端区分。
REASON_OVERLAP = "overlap"
REASON_MISSED = "missed"
SKIP_REASON_CODES: tuple[str, ...] = (REASON_LOCKED, REASON_OVERLAP, REASON_MISSED)

ALL_REASON_CODES: tuple[str, ...] = (
    REASON_NETWORK,
    REASON_OUTBOUND_BLOCKED,
    REASON_AUTH,
    REASON_TIMEOUT,
    REASON_DATA_MISSING,
    REASON_PERMISSION,
    REASON_UNKNOWN,
)

# reason_code → 前端三语 message_key 的命名约定（web 语言包 `monitor_tasks.run_reason.*`）
_REASON_MESSAGE_KEY_PREFIX = "monitor_tasks.run_reason."

# 摘要模板键（后端三语词典 `task_run.summary.*`）
_SUMMARY_SUCCESS = "task_run.summary.success"
_SUMMARY_PARTIAL = "task_run.summary.partial"
_SUMMARY_FAILED = "task_run.summary.failed"
_SUMMARY_SKIPPED = "task_run.summary.skipped"
_SUMMARY_LOCKED = "task_run.summary.locked"
_SUMMARY_ERROR = "task_run.summary.error"

# 关键词规则：顺序有意义（先判超时这类最具体的瞬时故障，再判网络/权限/鉴权，
# 最后数据缺失；均未命中归 unknown）。中文关键词仅用于分类，不构成 UI 文案。
# i18n-allow: 源站/异常错误文案关键词（分类依据，非 UI 文案）
_KEYWORD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        REASON_OUTBOUND_BLOCKED,
        ("[winerror 10013]", "winerror 10013", "wsaeacces"),
    ),
    (
        REASON_TIMEOUT,
        (
            "timeout",
            "timed out",
            "deadline exceeded",
            "超时",  # i18n-allow: 异常文案关键词
        ),
    ),
    (
        REASON_NETWORK,
        (
            "connection",
            "connect error",
            "connection refused",
            "network",
            "dns",
            "ssl",
            "tls",
            "proxy",
            "unreachable",
            "reset by peer",
            "网络",  # i18n-allow: 异常文案关键词
            "连接失败",  # i18n-allow: 异常文案关键词
            "连接被拒绝",  # i18n-allow: 异常文案关键词
        ),
    ),
    (
        REASON_PERMISSION,
        (
            "permission denied",
            "access denied",
            "forbidden",
            "无权限",  # i18n-allow: 异常文案关键词
            "权限不足",  # i18n-allow: 异常文案关键词
        ),
    ),
    (
        REASON_AUTH,
        (
            "401",
            "403",
            "unauthorized",
            "auth",
            "token",
            "credential",
            "login",
            "captcha",
            "鉴权",  # i18n-allow: 异常文案关键词
            "认证",  # i18n-allow: 异常文案关键词
            "登录",  # i18n-allow: 异常文案关键词
            "验证码",  # i18n-allow: 异常文案关键词
        ),
    ),
    (
        REASON_DATA_MISSING,
        (
            "not found",
            "no such file",
            "missing",
            "does not exist",
            "empty",
            "不存在",  # i18n-allow: 异常文案关键词
            "缺失",  # i18n-allow: 异常文案关键词
            "未找到",  # i18n-allow: 异常文案关键词
            "未收录",  # i18n-allow: 异常文案关键词
        ),
    ),
)

# 摘要/展示的最大长度：与 task_history._MAX_ERROR_LEN 的截断口径同源但更短
_SUMMARY_DETAIL_LIMIT = 120

# 计数键（与 DB 列 processed_count/succeeded_count/failed_count/skipped_count 一一对应）
COUNT_KEYS: tuple[str, ...] = ("processed", "succeeded", "failed", "skipped")

# 业务返回值里的计数别名：调度任务统一回传 dict 即可自动产出计数维度，
# 不需要每个任务单独调 mark_task_counts（"所有调度任务包装统一产出"）。
_RESULT_COUNT_ALIASES: dict[str, str] = {
    "processed": "processed",
    "total": "processed",
    "count": "processed",
    "scanned": "processed",
    "succeeded": "succeeded",
    "success": "succeeded",
    "indexed": "succeeded",
    "moved": "succeeded",
    "archived": "succeeded",
    "failed": "failed",
    "failures": "failed",
    "error_count": "failed",
    "skipped": "skipped",
    "skipped_exists": "skipped",
    "dedup_skipped": "skipped",
    "skipped_count": "skipped",
}
# 递归深度：允许 {"download": {"success": 1, "failed": 2}} 这类按阶段分组的返回值
_RESULT_COUNT_DEPTH = 2


def classify_error(message: Optional[str]) -> str:
    """按错误文案判定 reason_code；无法判定返回 `unknown`（永不返回空串）。"""
    text = str(message or "").strip().lower()
    if not text:
        return REASON_UNKNOWN
    for reason, keywords in _KEYWORD_RULES:
        if any(keyword in text for keyword in keywords):
            return reason
    return REASON_UNKNOWN


def classify_failure(message: Optional[str], status: Optional[str]) -> str:
    """失败行 → reason_code：优先按文案分类，文案不可判且状态是异常则 unknown。"""
    normalized = (status or "").strip().lower()
    if normalized not in {"error", "failed"}:
        return ""
    return classify_error(message)


def reason_message_key(reason_code: Optional[str]) -> str:
    """reason_code → 前端三语 message_key（跳过码 locked 有专用键；未知码回退 unknown 的 key）。"""
    code = str(reason_code or "").strip()
    if code in SKIP_REASON_CODES:
        return f"{_REASON_MESSAGE_KEY_PREFIX}{code}"
    code = code if code in ALL_REASON_CODES else REASON_UNKNOWN
    return f"{_REASON_MESSAGE_KEY_PREFIX}{code}"


def redact_error(message: Any) -> str:
    """错误文案展示侧脱敏（复用通知模块既有工具；失败时兜底截断并留痕）。

    落库存真、展示脱敏：DB 里的 `error_message` 保留原始报文供排障，
    API/摘要等对外透出的一律先过本函数。
    """
    if not isinstance(message, str) or not message.strip():
        return ""
    redact: Any = None
    try:
        from .notification._redact import redact_message

        redact = redact_message
    except Exception as exc:  # noqa: BLE001 - 脱敏工具不可用时必须留痕，并退回截断
        logger.warning("redact_message unavailable, fallback to truncate: %s", exc)
    if redact is None:
        return message.strip()[:_SUMMARY_DETAIL_LIMIT]
    return str(redact(message))


def normalize_counts(
    processed: Optional[int] = None,
    succeeded: Optional[int] = None,
    failed: Optional[int] = None,
    skipped: Optional[int] = None,
) -> Optional[dict[str, int]]:
    """把业务回报的计数归一为完整四元组；全部未知时返回 None（不伪造 0）。

    - 任一非空视为有计数：缺省项补 0，`processed` 缺省按其余三项之和推导；
    - 负数/非数字按 0（防御异常回报，避免把脏值写库）。
    """
    raw = {"processed": processed, "succeeded": succeeded, "failed": failed, "skipped": skipped}
    if all(value is None for value in raw.values()):
        return None

    counts: dict[str, int] = {}
    for key in ("succeeded", "failed", "skipped"):
        counts[key] = _as_non_negative(raw[key])
    counts["processed"] = (
        _as_non_negative(raw["processed"])
        if raw["processed"] is not None
        else counts["succeeded"] + counts["failed"] + counts["skipped"]
    )
    return counts


def _as_non_negative(value: Any) -> int:
    """把任意计数归一为非负整数（非法值按 0，防御脏回报）。"""
    try:
        return max(0, int(value))
    except (TypeError, ValueError) as exc:
        # 计数来自业务返回值，脏值不阻断任务收尾；按 0 计并留痕（不静默吞错）
        logger.info("invalid task count value %r (%s), treated as 0", value, exc)
        return 0


def counts_from_result(result: Any, depth: int = _RESULT_COUNT_DEPTH) -> Optional[dict[str, int]]:
    """从业务返回值里自动摘出执行计数（支持一层阶段分组 dict 求和）。

    调度任务（扫描/下载/归档等）大多返回 `{indexed, skipped, failed}` 这类计数 dict；
    装饰器据此统一产出 `processed/succeeded/failed/skipped`，任务侧无需逐个改签名。
    没有可识别计数字段时返回 None（历史语义：不伪造 0）。
    """
    if not isinstance(result, dict):
        return None
    totals: dict[str, int] = {}
    _collect_counts(result, totals, depth)
    if not totals:
        return None
    return normalize_counts(
        processed=totals.get("processed"),
        succeeded=totals.get("succeeded"),
        failed=totals.get("failed"),
        skipped=totals.get("skipped"),
    )


def _collect_counts(payload: dict, totals: dict[str, int], depth: int) -> None:
    """递归累加计数字段（布尔值不算计数；嵌套 dict 只向下展开 depth 层）。"""
    for key, value in payload.items():
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            target = _RESULT_COUNT_ALIASES.get(str(key))
            if target:
                totals[target] = totals.get(target, 0) + max(0, int(value))
        elif isinstance(value, dict) and depth > 1:
            _collect_counts(value, totals, depth - 1)


def derive_status(
    counts: Optional[dict[str, int]],
    explicit_failure: Optional[str] = None,
    skip_reason: Optional[str] = None,
) -> str:
    """按「跳过优先、异常次之、计数判定」推导数据库状态值。

    - 显式跳过 → `skipped`；
    - 显式业务失败（mark_task_failed / 异常）→ `error`（DB 历史值，读取端归一为 failed）；
    - 计数有失败且同时有成功 → `partial`（这是"全绿假象"要消除的核心维度）；
    - 计数全失败 → `error`；无失败或没有计数 → `success`。
    """
    if skip_reason:
        return "skipped"
    if explicit_failure:
        return "error"
    if counts and counts.get("failed", 0) > 0:
        return "partial" if counts.get("succeeded", 0) > 0 else "error"
    return "success"


def build_summary(
    status: str,
    counts: Optional[dict[str, int]] = None,
    error_message: Optional[str] = None,
    skip_reason: Optional[str] = None,
) -> Optional[str]:
    """生成可读摘要（后端三语模板）；没有可用信息时返回 None（不写空串）。"""
    if status == "skipped":
        if (skip_reason or "").strip() == REASON_LOCKED:
            # 单飞锁跳过是固定语义（不是业务跳过原因）：用专用模板，避免被误读成任务自身出错
            return t(_SUMMARY_LOCKED)
        detail = redact_error(skip_reason)
        return t(_SUMMARY_SKIPPED).format(reason=detail) if detail else t(_SUMMARY_SKIPPED).format(reason="-")
    if status in {"error", "failed"}:
        detail = redact_error(error_message)
        return t(_SUMMARY_ERROR).format(detail=detail) if detail else t(_SUMMARY_ERROR).format(detail="-")
    if not counts:
        return None
    if status == "partial":
        return t(_SUMMARY_PARTIAL).format(
            processed=counts["processed"],
            succeeded=counts["succeeded"],
            failed=counts["failed"],
            skipped=counts["skipped"],
        )
    if counts.get("failed", 0) > 0:
        return t(_SUMMARY_FAILED).format(processed=counts["processed"], failed=counts["failed"])
    return t(_SUMMARY_SUCCESS).format(processed=counts["processed"])
