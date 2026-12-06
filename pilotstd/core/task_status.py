# 模块：项目/核心/_脚本
# 定时任务执行状态内存缓存 + 执行记录落库（阶段1基础设施 → 阶段3任务可观测性）

import functools
import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Callable, Iterator, Optional

from . import task_single_flight
from .task_reason import (
    REASON_LOCKED,
    build_summary,
    classify_failure,
    counts_from_result,
    derive_status,
    normalize_counts,
)

logger = logging.getLogger(__name__)

# 结果状态：与既有契约保持一致——异常沿用历史值 `error`（老 API/老记录兼容），
# 新增 `skipped` 表示任务被主动跳过、`partial` 表示「有成功也有失败」；
# 读取端把 `error`/`failed` 统一归一为 `failed`。
STATUS_SUCCESS = "success"
STATUS_ERROR = "error"
STATUS_SKIPPED = "skipped"
STATUS_PARTIAL = "partial"

# 触发方式：默认按定时器（APScheduler 调用），手动/启动补跑由调用端显式指定
TRIGGER_CRON = "cron"
TRIGGER_MANUAL = "manual"
TRIGGER_STARTUP = "startup"

# 已知任务名单一来源：cron 观测入口与手动触发入口共用，避免两处字符串漂移导致锁失效。
TASK_VALIDITY_NAME_BACKFILL = "validity_name_backfill"

# ── 上下文标记（线程/异步安全）─────────────────────────────
# 定时任务由不同线程执行，用 ContextVar 而不是模块全局变量，避免并发时串味。
_trigger_var: ContextVar[str] = ContextVar("task_trigger", default=TRIGGER_CRON)
_skip_var: ContextVar[Optional[str]] = ContextVar("task_skip_reason", default=None)
_fail_var: ContextVar[Optional[str]] = ContextVar("task_fail_reason", default=None)
_partial_var: ContextVar[Optional[str]] = ContextVar("task_partial_reason", default=None)
_counts_var: ContextVar[Optional[dict[str, int]]] = ContextVar("task_counts", default=None)
_reason_var: ContextVar[Optional[str]] = ContextVar("task_reason_code", default=None)
# 显式摘要覆盖（任务自带口径时用，如名称回填的「补名/无名称/失败/剩余」）；
# 仅成功/部分成功状态采用，跳过/异常仍用 `build_summary` 的标准模板（不掩盖错误）。
_summary_var: ContextVar[Optional[str]] = ContextVar("task_summary", default=None)

# ── 内存缓存 ──────────────────────────────────────────────

_task_status_cache: dict[str, dict] = {}


def record_task_result(
    task_name: str,
    status: str,
    error_msg: Optional[str] = None,
    *,
    reason_code: Optional[str] = None,
    summary: Optional[str] = None,
    counts: Optional[dict[str, int]] = None,
) -> None:
    """记录任务最近一次执行结果（内存缓存，Phase1 API 使用）。

    `reason_code` / `summary` / `counts` 是批次4新增维度：老调用方只传前三个参数时
    行为不变；读取端按缺省值展示（不伪造计数）。
    """
    _task_status_cache[task_name] = {
        "last_run_time": datetime.now(timezone.utc).isoformat(),
        "last_run_status": status,
        "last_error_message": error_msg,
        "last_reason_code": reason_code,
        "last_summary": summary,
        "last_counts": counts,
    }


def get_task_status(task_name: str) -> Optional[dict]:
    """获取任务最近执行状态，未执行过返回 None。"""
    return _task_status_cache.get(task_name)


def get_all_task_status() -> dict[str, dict]:
    """获取所有任务的最近执行状态。"""
    return dict(_task_status_cache)


# ── 触发方式 / 跳过标记（调用端使用）───────────────────────


def get_task_trigger() -> str:
    """返回当前执行上下文的触发方式（cron / manual / startup）。"""
    return _trigger_var.get()


@contextmanager
def task_trigger(trigger: str) -> Iterator[None]:
    """临时切换当前执行上下文的触发方式（手动入口包裹业务调用即可）。"""
    normalized = (trigger or TRIGGER_CRON).strip().lower() or TRIGGER_CRON
    token = _trigger_var.set(normalized)
    try:
        yield
    finally:
        _trigger_var.reset(token)


def mark_task_skipped(reason: str = "") -> None:
    """标记本次执行被主动跳过（如挂载保护触发），装饰器据此落库 `skipped`。"""
    _skip_var.set(reason or STATUS_SKIPPED)


def mark_task_failed(reason: str, reason_code: Optional[str] = None) -> None:
    """标记本次执行「正常返回但业务失败」（如备份返回 False），装饰器据此落库 `error`。

    `reason_code` 可选：业务侧已知稳定原因（network/auth/...）时直接给码，
    避免读取端再按文案猜测；不给则按 `reason` 文案分类。
    """
    _fail_var.set(reason)
    if reason_code:
        _reason_var.set(reason_code)


def mark_task_partial(reason: str = "", reason_code: Optional[str] = None) -> None:
    """标记本次执行「部分成功」（如 10 条中 2 条失败），装饰器据此落库 `partial`。

    能拿到底层计数的任务优先用 `mark_task_counts()`（装饰器会自动判定 partial），
    本函数用于只知道"部分成功"但拿不到计数的任务。
    """
    _partial_var.set(reason or STATUS_PARTIAL)
    if reason_code:
        _reason_var.set(reason_code)


def mark_task_counts(
    processed: Optional[int] = None,
    succeeded: Optional[int] = None,
    failed: Optional[int] = None,
    skipped: Optional[int] = None,
    summary: Optional[str] = None,
) -> None:
    """回报本次执行的处理计数；有失败且有成功时装饰器自动落 `partial`。

    计数缺省项补 0，`processed` 缺省按其余三项之和推导（见 `task_reason.normalize_counts`）。
    `summary` 可选：任务有专属口径时覆盖自动摘要（如名称回填的补名/无名称/失败/剩余）；
    不传则行为与旧版完全一致（`build_summary` 按状态+计数生成）。
    """
    _counts_var.set(normalize_counts(processed, succeeded, failed, skipped))
    if summary:
        _summary_var.set(str(summary))


# ── 内部助手 ──────────────────────────────────────────────


def _now_iso() -> str:
    """当前 UTC 时间（ISO 8601，带时区偏移）。"""
    return datetime.now(timezone.utc).isoformat()


def _elapsed_ms(began: float) -> int:
    """单调时钟差值转毫秒（避免系统时间回拨导致负耗时）。"""
    return int((time.monotonic() - began) * 1000)


def _resolve_outcome() -> tuple[str, Optional[str]]:
    """按上下文标记推导本次执行状态与错误摘要（跳过 > 显式失败 > partial > 计数）。"""
    skip_reason = _skip_var.get()
    fail_reason = _fail_var.get()
    partial_reason = _partial_var.get()
    if skip_reason:
        return STATUS_SKIPPED, skip_reason
    if fail_reason:
        return STATUS_ERROR, fail_reason
    if partial_reason:
        return STATUS_PARTIAL, partial_reason if partial_reason != STATUS_PARTIAL else None
    counts = _counts_var.get()
    return derive_status(counts), None


def _record(
    task_name: str,
    status: str,
    error_msg: Optional[str],
    began: float,
    started_at: str,
    db: Optional[Any] = None,
) -> None:
    """更新内存缓存并写执行历史；写库失败走兜底链并**非静默**留痕，不拖垮任务本身。"""
    duration_ms = _elapsed_ms(began)
    counts = _counts_var.get()
    reason_code = _reason_var.get() or classify_failure(error_msg, status)
    summary = _summary_var.get()
    if not summary or status == STATUS_SKIPPED or (status == STATUS_ERROR and error_msg):
        # 跳过必须用标准模板；异常 error（有 error_msg）不得被自定义摘要掩盖；
        # 业务失败（error_msg 为空、仅计数失败）保留业务侧摘要，便于落失败原因。
        summary = build_summary(
            status,
            counts=counts,
            error_message=error_msg,
            skip_reason=error_msg if status == STATUS_SKIPPED else None,
        )
    record_task_result(
        task_name,
        status,
        error_msg,
        reason_code=reason_code or None,
        summary=summary,
        counts=counts,
    )
    persisted = False
    try:
        from .task_history import write_execution_record

        persisted = bool(
            write_execution_record(
                task_name,
                status,
                error_msg,
                duration_ms,
                started_at=started_at,
                trigger=get_task_trigger(),
                reason_code=reason_code or None,
                summary=summary,
                counts=counts,
                db=db,
            )
        )
    except Exception as exc:  # noqa: BLE001 — 历史写失败不得拖垮任务，但必须 ERROR 留痕
        logger.error("write execution record raised for %s: %s", task_name, exc, exc_info=True)
    if not persisted:
        # 非静默：即使已进补偿 spool，也要在进程日志里留下明确失败信号
        logger.error(
            "task execution history NOT persisted in db (spool fallback used): task=%s status=%s",
            task_name,
            status,
        )
        cached = get_task_status(task_name)
        if cached is not None:
            cached["history_write_ok"] = False


def _notify_failure(task_name: str, exc: Exception) -> None:
    """异常上报（复用现有通知渠道），失败不影响任务返回。"""
    try:
        from pilotstd.manager.facade import StandardManager

        mgr = StandardManager()
        if mgr and mgr.notification_mgr:
            mgr.notification_mgr.send_event(
                "task_execution_failed",
                {"task_name": task_name, "error": str(exc)[:500]},
            )
    except Exception:
        logger.exception("Failed to emit error notification for %s", task_name)


def _handle_failure(
    task_name: str,
    exc: Exception,
    began: float,
    started_at: str,
    notify: bool,
    db: Optional[Any] = None,
) -> None:
    """记录异常执行（failed + 错误摘要），可选上报通知。"""
    logger.exception("Task %s failed: %s", task_name, exc)
    _record(task_name, STATUS_ERROR, str(exc), began, started_at, db=db)
    if notify:
        _notify_failure(task_name, exc)


# ── 异常捕获装饰器（定时任务主入口）───────────────────────


def _push_observation_context() -> tuple[Any, ...]:
    """进入一次观测作用域：清空上一次的跳过/失败/partial/计数/原因标记。

    返回各类 ContextVar 的 reset token，由 `_pop_observation_context` 精确还原，
    避免同一线程内嵌套调用时标记串味。
    """
    return (
        _skip_var.set(None),
        _fail_var.set(None),
        _partial_var.set(None),
        _counts_var.set(None),
        _reason_var.set(None),
        _summary_var.set(None),
    )


def _pop_observation_context(tokens: tuple[Any, ...]) -> None:
    """退出观测作用域：按入栈逆序还原 ContextVar（嵌套安全）。"""
    skip_token, fail_token, partial_token, counts_token, reason_token, summary_token = tokens
    _summary_var.reset(summary_token)
    _reason_var.reset(reason_token)
    _counts_var.reset(counts_token)
    _partial_var.reset(partial_token)
    _fail_var.reset(fail_token)
    _skip_var.reset(skip_token)


# ── 单飞锁跳过（统一入口共用）─────────────────────────────


class TaskSkippedLocked(RuntimeError):
    """同一任务已有执行者：本次未执行（已落 `skipped / reason_code=locked` 历史）。

    由 `observe_task_run(..., single_flight=True)` 在**进入 with 之前**抛出，
    保证任务体不执行；需要「跳过而不抛」的调用方改用 `try_observe_task_run()`。
    """

    def __init__(self, task_name: str) -> None:
        super().__init__(f"task already running, skipped (locked): {task_name}")
        self.task_name = task_name


def _record_locked_skip(
    task_name: str,
    *,
    trigger: Optional[str] = None,
    db: Optional[Any] = None,
) -> None:
    """落一条 `skipped / reason_code=locked` 执行历史（**不执行任务体**）。

    `trigger` 不传时沿用当前执行上下文（cron 入口默认 cron）；手动入口显式传 manual。
    记录走与正常执行相同的 `_record`，计数保持 NULL（本轮未处理任何条目，不伪造 0）。
    """
    started_at = _now_iso()
    began = time.monotonic()
    tokens = _push_observation_context()
    trigger_token = None
    if trigger:
        trigger_token = _trigger_var.set((trigger or TRIGGER_CRON).strip().lower() or TRIGGER_CRON)
    try:
        _skip_var.set(REASON_LOCKED)
        _reason_var.set(REASON_LOCKED)
        _record(task_name, STATUS_SKIPPED, REASON_LOCKED, began, started_at, db=db)
    finally:
        if trigger_token is not None:
            _trigger_var.reset(trigger_token)
        _pop_observation_context(tokens)


def _execute_captured(
    task_name: str,
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    *,
    notify: bool,
    reraise: bool,
) -> Any:
    """执行任务体并记录本次运行（调用方已持有该任务单飞锁）。"""
    started_at = _now_iso()
    began = time.monotonic()
    tokens = _push_observation_context()
    try:
        try:
            result = func(*args, **kwargs)
        except Exception as exc:
            _handle_failure(task_name, exc, began, started_at, notify)
            if reraise:
                raise
            return None
        # 统一产出计数：任务返回计数 dict（扫描/下载/归档等）时自动摘取，
        # 有失败且有成功即落 partial；显式 mark_task_counts 优先。
        if _counts_var.get() is None:
            auto_counts = counts_from_result(result)
            if auto_counts:
                _counts_var.set(auto_counts)
        status, message = _resolve_outcome()
        _record(task_name, status, message, began, started_at)
        return result
    finally:
        _pop_observation_context(tokens)


def capture_task_error(task_name: str, notify: bool = True, reraise: bool = False):
    """定时任务执行记录装饰器：内存缓存 + DB 持久化 + 异常上报 + **进程级单飞**。

    - `notify=False`：不重复发送失败通知（任务自身已有通知链路）；
    - `reraise=True`：记录后原样抛出（保留既有异常链路），默认吞掉异常保证线程不退出；
    - 默认参数保持旧调用方式 `capture_task_error(job_id)` 兼容；
    - **单飞**：同一 `task_name` 已有执行者时，后到者落一条 `skipped / reason_code=locked`
      历史并**不执行任务体**（关键：APScheduler 周期任务与手动入口共用同一把锁）。
    """

    def decorator(func):
        """把观测逻辑包到目标函数外层。"""

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            """执行任务并记录本次运行（成功 / 部分成功 / 异常 / 跳过 / locked）。"""
            if not task_single_flight.acquire(task_name):
                logger.info("task %s is already running, skip this run (locked)", task_name)
                _record_locked_skip(task_name)
                return None
            try:
                return _execute_captured(task_name, func, args, kwargs, notify=notify, reraise=reraise)
            finally:
                task_single_flight.release(task_name)

        return wrapper

    return decorator


def observe_task_error(task_name: str):
    """仅落库/缓存、不发送通知、异常原样抛出（有效性与自动备份等独立链路使用）。"""
    return capture_task_error(task_name, notify=False, reraise=True)


@contextmanager
def observe_task_run(
    task_name: str,
    trigger: str = TRIGGER_MANUAL,
    db: Optional[Any] = None,
    *,
    single_flight: bool = True,
) -> Iterator[None]:
    """手动触发路径的轻量记录：包住业务调用，成功/异常都落库并更新内存缓存。

    用于 API 立即执行类端点（如手动备份演练）：这些入口不走 APScheduler 装饰器，
    但同样需要出现在任务执行历史里，且触发方式标成 `manual`。
    块内可调用 `mark_task_skipped` / `mark_task_failed` 标记业务失败（不抛异常的场景）。

    `db`（v0.267.0）：调用方已有**可用数据库连接**时传入，执行历史直接复用该连接写库，
    避免后台线程里新建 `Database`（pragma/迁移校验/新连接）这条更脆弱的路径；不传则
    由 `task_history` 走默认连接 + 直连/spool 兜底链。

    `single_flight`（2026-12-06）：默认 `True` ⇒ 与 cron 装饰器**共用同一把进程级单飞锁**；
    拿不到锁时先落一条 `skipped / reason_code=locked` 历史，再抛 `TaskSkippedLocked`
    （**在 yield 之前**，因此 with 块内的任务体不会执行）。需要"跳过但不抛异常"时用
    `try_observe_task_run()`；调用方已自行持有该任务锁（如手动触发线程）时传
    `single_flight=False`，避免非重入锁被二次获取而误判 locked；维护 op 已有 op 级锁，
    同样传 `False`（不重复实现）。
    """
    acquired = False
    if single_flight:
        if not task_single_flight.acquire(task_name):
            logger.info("task %s is already running, skip this manual run (locked)", task_name)
            _record_locked_skip(task_name, trigger=trigger, db=db)
            raise TaskSkippedLocked(task_name)
        acquired = True
    started_at = _now_iso()
    began = time.monotonic()
    trigger_token = _trigger_var.set((trigger or TRIGGER_MANUAL).strip().lower() or TRIGGER_MANUAL)
    tokens = _push_observation_context()
    try:
        try:
            yield
        except Exception as exc:
            _handle_failure(task_name, exc, began, started_at, notify=False, db=db)
            raise
        else:
            status, message = _resolve_outcome()
            _record(task_name, status, message, began, started_at, db=db)
    finally:
        _pop_observation_context(tokens)
        _trigger_var.reset(trigger_token)
        if acquired:
            task_single_flight.release(task_name)


def try_observe_task_run(
    task_name: str,
    body: Callable[[], Any],
    *,
    trigger: str = TRIGGER_MANUAL,
    db: Optional[Any] = None,
    lock_held: bool = False,
) -> tuple[bool, Any]:
    """**可跳过任务体**的手动/统一入口：单飞获取锁 → 执行 body → 落执行历史。

    与 `observe_task_run` 共用观测/落库逻辑，但以「回调」而不是 `with` 块表达任务体，
    因此拿不到锁时可以**真的不执行 body**（contextmanager 的 with 块无法在 yield 前跳过）。

    返回 `(ran, result)`：
    - `ran=True`：已执行 body 并落入本次执行历史（异常按 observe 语义记录后原样抛出）；
    - `ran=False`：同一任务已有执行者，已落 `skipped / reason_code=locked` 历史，
      body **未执行**、`result is None`。

    `lock_held=True` 表示**调用方已持有同一任务锁**（如手动触发线程先 `acquire` 再交接给
    本入口），此时不再二次获取、也不释放，交由持有方 finally 释放。
    """
    if not lock_held and not task_single_flight.acquire(task_name):
        logger.info("task %s is already running, skip manual run (locked)", task_name)
        _record_locked_skip(task_name, trigger=trigger, db=db)
        return False, None
    try:
        with observe_task_run(task_name, trigger=trigger, db=db, single_flight=False):
            return True, body()
    finally:
        if not lock_held:
            task_single_flight.release(task_name)
