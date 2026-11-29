# 模块：项目/核心/_脚本
# 定时任务执行状态内存缓存 + 执行记录落库（阶段1基础设施 → 阶段3任务可观测性）

import functools
import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Iterator, Optional

logger = logging.getLogger(__name__)

# 结果状态：与既有契约保持一致——异常沿用历史值 `error`（老 API/老记录兼容），
# 新增 `skipped` 表示任务被主动跳过；读取端把 `error`/`failed` 统一归一为 `failed`。
STATUS_SUCCESS = "success"
STATUS_ERROR = "error"
STATUS_SKIPPED = "skipped"

# 触发方式：默认按定时器（APScheduler 调用），手动/启动补跑由调用端显式指定
TRIGGER_CRON = "cron"
TRIGGER_MANUAL = "manual"
TRIGGER_STARTUP = "startup"

# ── 上下文标记（线程/异步安全）─────────────────────────────
# 定时任务由不同线程执行，用 ContextVar 而不是模块全局变量，避免并发时串味。
_trigger_var: ContextVar[str] = ContextVar("task_trigger", default=TRIGGER_CRON)
_skip_var: ContextVar[Optional[str]] = ContextVar("task_skip_reason", default=None)
_fail_var: ContextVar[Optional[str]] = ContextVar("task_fail_reason", default=None)

# ── 内存缓存 ──────────────────────────────────────────────

_task_status_cache: dict[str, dict] = {}


def record_task_result(task_name: str, status: str, error_msg: Optional[str] = None) -> None:
    """记录任务最近一次执行结果（内存缓存，Phase1 API 使用）。"""
    _task_status_cache[task_name] = {
        "last_run_time": datetime.now(timezone.utc).isoformat(),
        "last_run_status": status,
        "last_error_message": error_msg,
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


def mark_task_failed(reason: str) -> None:
    """标记本次执行「正常返回但业务失败」（如备份返回 False），装饰器据此落库 `error`。"""
    _fail_var.set(reason)


# ── 内部助手 ──────────────────────────────────────────────


def _now_iso() -> str:
    """当前 UTC 时间（ISO 8601，带时区偏移）。"""
    return datetime.now(timezone.utc).isoformat()


def _elapsed_ms(began: float) -> int:
    """单调时钟差值转毫秒（避免系统时间回拨导致负耗时）。"""
    return int((time.monotonic() - began) * 1000)


def _record(
    task_name: str,
    status: str,
    error_msg: Optional[str],
    began: float,
    started_at: str,
) -> None:
    """更新内存缓存并写执行历史；写库失败只留痕，不拖垮任务本身。"""
    duration_ms = _elapsed_ms(began)
    record_task_result(task_name, status, error_msg)
    try:
        from .task_history import write_execution_record

        write_execution_record(
            task_name,
            status,
            error_msg,
            duration_ms,
            started_at=started_at,
            trigger=get_task_trigger(),
        )
    except Exception:
        logger.exception("Failed to write execution record for %s", task_name)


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
) -> None:
    """记录异常执行（failed + 错误摘要），可选上报通知。"""
    logger.exception("Task %s failed: %s", task_name, exc)
    _record(task_name, STATUS_ERROR, str(exc), began, started_at)
    if notify:
        _notify_failure(task_name, exc)


# ── 异常捕获装饰器（定时任务主入口）───────────────────────


def capture_task_error(task_name: str, notify: bool = True, reraise: bool = False):
    """定时任务执行记录装饰器：内存缓存 + DB 持久化 + 异常上报。

    - `notify=False`：不重复发送失败通知（任务自身已有通知链路）；
    - `reraise=True`：记录后原样抛出（保留既有异常链路），默认吞掉异常保证线程不退出；
    - 默认参数保持旧调用方式 `capture_task_error(job_id)` 兼容。
    """

    def decorator(func):
        """把观测逻辑包到目标函数外层。"""

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            """执行任务并记录本次运行（成功 / 异常 / 跳过）。"""
            started_at = _now_iso()
            began = time.monotonic()
            skip_token = _skip_var.set(None)
            fail_token = _fail_var.set(None)
            try:
                try:
                    result = func(*args, **kwargs)
                except Exception as exc:
                    _handle_failure(task_name, exc, began, started_at, notify)
                    if reraise:
                        raise
                    return None
                skip_reason = _skip_var.get()
                fail_reason = _fail_var.get()
                status = STATUS_SKIPPED if skip_reason else (STATUS_ERROR if fail_reason else STATUS_SUCCESS)
                _record(task_name, status, skip_reason or fail_reason, began, started_at)
                return result
            finally:
                _skip_var.reset(skip_token)
                _fail_var.reset(fail_token)

        return wrapper

    return decorator


def observe_task_error(task_name: str):
    """仅落库/缓存、不发送通知、异常原样抛出（有效性与自动备份等独立链路使用）。"""
    return capture_task_error(task_name, notify=False, reraise=True)


@contextmanager
def observe_task_run(task_name: str, trigger: str = TRIGGER_MANUAL) -> Iterator[None]:
    """手动触发路径的轻量记录：包住业务调用，成功/异常都落库并更新内存缓存。

    用于 API 立即执行类端点（如手动备份演练）：这些入口不走 APScheduler 装饰器，
    但同样需要出现在任务执行历史里，且触发方式标成 `manual`。
    块内可调用 `mark_task_skipped` / `mark_task_failed` 标记业务失败（不抛异常的场景）。
    """
    started_at = _now_iso()
    began = time.monotonic()
    trigger_token = _trigger_var.set((trigger or TRIGGER_MANUAL).strip().lower() or TRIGGER_MANUAL)
    skip_token = _skip_var.set(None)
    fail_token = _fail_var.set(None)
    try:
        try:
            yield
        except Exception as exc:
            _handle_failure(task_name, exc, began, started_at, notify=False)
            raise
        else:
            skip_reason = _skip_var.get()
            fail_reason = _fail_var.get()
            status = STATUS_SKIPPED if skip_reason else (STATUS_ERROR if fail_reason else STATUS_SUCCESS)
            _record(task_name, status, skip_reason or fail_reason, began, started_at)
    finally:
        _skip_var.reset(skip_token)
        _fail_var.reset(fail_token)
        _trigger_var.reset(trigger_token)
