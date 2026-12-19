# 模块：项目/下载/失败分类脚本
"""下载失败分类与重试策略（叶子模块，不依赖 engine / task_store，避免环）。

把原先散落在各失败分支的**自然语言错误文案**归一为稳定机器键 `reason_code`：

| reason_code | 含义 | 可重试 |
|---|---|---|
| `no_adapter` | 该标准类型没有下载适配器（非国标等能力边界） | 否 |
| `requires_hcno` | openstd 搜索页取不到 hcno（含 pid 不能当 hcno 用） | 否 |
| `adopted` | 采标标准，版权受限自动跳过 | 否 |
| `network` | 连接/超时/DNS/TLS 等瞬时网络故障 | **是** |
| `auth` | 鉴权/登录/验证码/会话授权环节失败（多可重试） | **是** |
| `not_found` | 标准或全文不存在（404/未收录/暂无全文） | 否 |
| `other` | 其余未知失败（含落盘校验失败）；未知异常不吞栈 | **是** |

可重试集合是**白名单**：只有 `RETRYABLE_REASONS` 进入重试队列，其余不消耗重试预算。
退避参数见 `RETRY_BACKOFF_SECONDS`（30s → 2min → 10min，最多 `MAX_QUEUE_ATTEMPTS` 次），
由 `failure_queue` 落库为 `next_retry_at`，调度器每分钟消费到期任务。

分类只能用文案/异常归一，**不反向修改适配器**：适配器仍按既有契约返回 `None` + `error_message`，
本模块在引擎失败出口统一打标（`DownloadTask.reason_code`），保证「一个事实一套口径」。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Iterable

from ..i18n import t
from .models import ADOPTED_SKIP_MESSAGE, DownloadStatus

if TYPE_CHECKING:  # 仅类型检查期导入：models 是本模块的运行时依赖，此处只为返回类型标注服务
    from .models import DownloadTask

logger = logging.getLogger(__name__)

# 失败原因枚举（稳定机器键：落 task_queue、API 响应与通知分组都用它，不翻译）
REASON_NO_ADAPTER = "no_adapter"
REASON_REQUIRES_HCNO = "requires_hcno"
REASON_ADOPTED = "adopted"
REASON_NETWORK = "network"
REASON_OUTBOUND_BLOCKED = "outbound_blocked"
REASON_AUTH = "auth"
REASON_NOT_FOUND = "not_found"
REASON_OTHER = "other"

# 顺序即 API/通知里展示的枚举顺序（也是人工排查的常见优先级）
ALL_REASONS: tuple[str, ...] = (
    REASON_NO_ADAPTER,
    REASON_REQUIRES_HCNO,
    REASON_ADOPTED,
    REASON_NETWORK,
    REASON_OUTBOUND_BLOCKED,
    REASON_AUTH,
    REASON_NOT_FOUND,
    REASON_OTHER,
)

# 可重试 = 瞬时故障（白名单，非白名单一律不排队，避免浪费重试预算）
RETRYABLE_REASONS: frozenset[str] = frozenset({REASON_NETWORK, REASON_AUTH, REASON_OTHER})
NON_RETRYABLE_REASONS: frozenset[str] = frozenset(set(ALL_REASONS) - RETRYABLE_REASONS)

# 重试队列参数：最多 3 次，退避 30s → 2min → 10min（指数级；不引入新依赖）
MAX_QUEUE_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS: tuple[int, ...] = (30, 120, 600)
# 失败明细里每个 reason 携带的样本标准号上限（通知只给样本，不逐条刷屏）
SAMPLE_LIMIT = 3

# reason → i18n 文案键的**命名约定**：`notification.failure_reason.<reason>`。
# 通知构建器与 API/统计都按同一约定取文案（不维护第二份映射表）；
# 三语词典缺键由 `tests/test_download_failure_classification.py` 逐个 reason 断言。
_REASON_LABEL_PREFIX = "notification.failure_reason."

# 文案关键词规则：顺序有意义（先判业务终态与能力边界，再判瞬时故障）。
# 注意 `viewGb 返回空内容（会话未通过验证码，或该标准暂无全文）` 同时含"验证码/暂无全文"，
# 归 `auth`（可重试）：空内容常因会话授权未落地，直接判 not_found 会过早放弃。
_MESSAGE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (REASON_OUTBOUND_BLOCKED, ("[winerror 10013]", "winerror 10013", "wsaeacces")),
    (REASON_ADOPTED, ("采标", "版权受限", "adopted")),  # i18n-allow: 源站错误文案关键词（分类依据，非 UI 文案）
    (REASON_REQUIRES_HCNO, ("hcno", "下载标识")),  # i18n-allow: 源站错误文案关键词
    (REASON_NO_ADAPTER, ("无下载适配器", "适配器未注册", "没有匹配的下载适配器")),  # i18n-allow: 源站错误文案关键词
    (
        REASON_AUTH,
        (
            "401",
            "403",
            "unauthorized",
            "forbidden",
            "鉴权",  # i18n-allow: 源站错误文案关键词
            "认证",  # i18n-allow: 源站错误文案关键词
            "登录",  # i18n-allow: 源站错误文案关键词
            "权限",  # i18n-allow: 源站错误文案关键词
            "验证码",  # i18n-allow: 源站错误文案关键词
            "captcha",
            "cookie",
            "session",
            "会话",  # i18n-allow: 源站错误文案关键词
        ),
    ),
    # i18n-allow: 源站错误文案关键词（分类依据，非 UI 文案）
    (REASON_NOT_FOUND, ("404", "not found", "不存在", "暂无全文", "未收录", "未匹配", "no match", "no result")),
    (
        REASON_NETWORK,
        (
            "timeout",
            "timed out",
            "超时",  # i18n-allow: 源站错误文案关键词
            "connect",
            "connection",
            "network",
            "网络",  # i18n-allow: 源站错误文案关键词
            "ssl",
            "dns",
            "refused",
            "reset",
            "proxy",
            "代理",  # i18n-allow: 源站错误文案关键词
            "请求失败",  # i18n-allow: 源站错误文案关键词
            "http 50",
            "http 51",
            "http 52",
            "http 53",
            "http 54",
        ),
    ),
)


def classify_message(message: str) -> str:
    """按错误文案判定 reason_code；无法判定返回空串（调用方决定是否回退 other）。"""
    text = (message or "").strip().lower()
    if not text:
        return ""
    for reason, keywords in _MESSAGE_RULES:
        if any(keyword in text for keyword in keywords):
            return reason
    return ""


def classify_task(task: Any) -> str:
    """判定单个下载任务的 reason_code（幂等：已打标则原样返回）。

    - 成功/待处理/运行中 → 空串（不是失败，不进失败统计）；
    - 采标跳过（`SKIPPED` + `ADOPTED_SKIP_MESSAGE`）→ `adopted`；
    - 其余跳过（文件已存在等）→ 空串；
    - 失败/重试中 → 文案关键词；判不出统一 `other`（未知异常也归此，不吞栈由引擎日志负责）。
    """
    existing = str(getattr(task, "reason_code", "") or "")
    if existing:
        return existing
    status = getattr(task, "status", None)
    message = str(getattr(task, "error_message", "") or "")
    if status in (DownloadStatus.PENDING, DownloadStatus.RUNNING, DownloadStatus.SUCCESS):
        return ""
    if status == DownloadStatus.SKIPPED:
        return REASON_ADOPTED if message == ADOPTED_SKIP_MESSAGE else ""
    return classify_message(message) or REASON_OTHER


def is_retryable(reason: str) -> bool:
    """reason_code 是否属于瞬时故障（可进重试队列）。"""
    return reason in RETRYABLE_REASONS


def finalize_task(task: "DownloadTask") -> "DownloadTask":
    """失败出口统一打标：`reason_code` + `retryable`（幂等；成功/跳过得到空串/False）。"""
    task.reason_code = getattr(task, "reason_code", "") or classify_task(task)
    task.retryable = is_retryable(task.reason_code)
    return task


def retry_backoff_seconds(attempts: int) -> int | None:
    """第 `attempts` 次队列重试前的退避秒数；超出上限返回 None（终态，不再排队）。"""
    if attempts < 0:
        return None
    if attempts >= len(RETRY_BACKOFF_SECONDS):
        return None
    return RETRY_BACKOFF_SECONDS[attempts]


def failure_reason_text(reason: str) -> str:
    """reason_code → 可读文案（i18n；未知 reason 回退 other）。"""
    key = _REASON_LABEL_PREFIX + (reason if reason in ALL_REASONS else REASON_OTHER)
    return t(key)


def build_failure_groups(tasks: Iterable[Any], sample_limit: int = SAMPLE_LIMIT) -> list[dict[str, Any]]:
    """把一批已完成任务聚合成「失败分类计数 + 样本标准号」（通知/日报只展示汇总）。

    返回按 count 降序、reason 升序的列表：`[{"reason": ..., "count": N, "samples": [...]}]`。
    只统计 `FAILED`；`RETRYING` 尚未终态、`SKIPPED` 属业务终态，均不计入失败分组。
    """
    buckets: dict[str, dict[str, Any]] = {}
    for task in tasks:
        if getattr(task, "status", None) != DownloadStatus.FAILED:
            continue
        reason = classify_task(task) or REASON_OTHER
        bucket = buckets.setdefault(reason, {"reason": reason, "count": 0, "samples": []})
        bucket["count"] = int(bucket["count"]) + 1
        number = str(getattr(task, "standard_number", "") or "")
        if number and len(bucket["samples"]) < sample_limit:
            bucket["samples"].append(number)
    return sorted(buckets.values(), key=lambda item: (-item["count"], item["reason"]))
