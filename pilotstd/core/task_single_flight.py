# 模块：项目/核心—周期任务进程级单飞锁
"""周期任务的**进程级单飞锁**（single-flight lock，2026-12-06）。

背景（生产实证，2026-12-04 / 12-06）
----------------------------------
名称回填 `validity_name_backfill` 的 cron 轮次与运维手动触发会**重叠执行**：

- 12-04 三轮任务历史 149776（12:04:37–12:09:41）、149783（12:07:23–12:12:14）、
  149794（12:09:57–12:15:09）时间交叠；
- 12-06 09:31 cron（157041）与 09:32 manual（157045）同样交叠：两轮都报 found=3 / found=2、
  remaining 都=9，而实际空名只从 12→9——说明两轮**重复查/重复写同一批空名行**，
  `found` 无法与 `remaining` 直接相减。

维护操作（`pilotstd/monitor/maintenance_ops.py`）自带 op 级单飞锁，但**周期任务没有**：
这是能力缺失，不是偶发。本模块提供**进程级、按 task_name 粒度**的非阻塞锁：

- 同一 task_name 同时只允许一个执行者；后到者 `acquire()` 返回 `False`，由统一任务入口
  落一条 `status=skipped / reason_code=locked` 历史后**不执行任务体**；
- **不同 task_name 互不阻塞**（每任务一把锁）；
- 线程安全注册：`dict[task_name, threading.Lock]` 的读写都在 `_REGISTRY_GUARD` 内；
- **不泄漏**：调用方必须 `try/finally` 或使用 `single_flight()` 上下文管理器；
  异常/进程退出都不会留下永久占用的逻辑锁（进程退出时内核回收）；
- **纯 Python**：只依赖标准库，不 import Qt / docker / 业务模块（Core 层可独立使用）。

边界
----
- **只保证单进程内互斥**：多副本/多 worker 部署（如容器横向扩容）需要 DB 或文件级锁，
  本模块不提供跨进程语义；当前部署形态是单容器单进程调度器（见
  `docs/onboarding/08-known-boundaries.md` 并发回填边界）。
- **锁是线程级所有权**：`threading.Lock` 本身不记录持有线程，`release()` 允许由其它线程
  调用——`docker/name_backfill_trigger.py` 正是「请求线程 acquire → 后台线程 finally release」，
  这是**有意的交接**，不要改成 owner 校验的锁。
- 不能用 `is_running()` 做互斥判断再执行：检查与执行之间存在竞态；互斥必须靠 `acquire()`。
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from typing import Iterator

logger = logging.getLogger(__name__)

# task_name → 非阻塞互斥锁（线程安全注册；进程生命周期内不回收单个锁对象）
_LOCKS: dict[str, threading.Lock] = {}
# 注册表自身的守卫锁：只保护 dict 读写，不参与任务互斥
_REGISTRY_GUARD = threading.Lock()


def _normalize(task_name: str) -> str:
    """归一任务名（去首尾空白）；空名直接拒绝，避免落到同一把共享锁上误杀其它任务。"""
    key = str(task_name or "").strip()
    if not key:
        raise ValueError("task_name must be a non-empty string")
    return key


def _lock_for(task_name: str) -> threading.Lock:
    """取（必要时创建）该任务的锁对象；注册表读写受 `_REGISTRY_GUARD` 保护。"""
    key = _normalize(task_name)
    with _REGISTRY_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


def acquire(task_name: str) -> bool:
    """非阻塞获取该任务的单飞锁。

    返回 `True` = 拿到锁，调用方**必须**在 finally 里 `release(task_name)`；
    返回 `False` = 同一任务已有执行者在跑（本次应跳过，不得执行任务体）。
    """
    return _lock_for(task_name).acquire(blocking=False)


def release(task_name: str) -> None:
    """释放该任务的单飞锁（允许由非持有线程调用，供手动触发线程交接）。

    未获取就释放属于调用方程序错误：未注册/未持有的锁会抛异常，不静默吞掉。
    """
    key = _normalize(task_name)
    with _REGISTRY_GUARD:
        lock = _LOCKS.get(key)
    if lock is None:
        raise RuntimeError(f"task single-flight lock never acquired: {key}")
    lock.release()


def is_running(task_name: str) -> bool:
    """只读观测：该任务当前是否被占用（不改变锁状态，供 API/测试等待判据）。

    实现是「尝试获取再立即释放」：能拿到即空闲；拿不到即有人在跑。仅用于观测，
    **不能**替代 `acquire()` 做互斥（检查与执行之间存在竞态）。
    """
    lock = _lock_for(task_name)
    if lock.acquire(blocking=False):
        lock.release()
        return False
    return True


def reset() -> None:
    """清空锁注册表（**仅测试使用**：丢弃锁对象，让用例互不污染）。

    生产路径不得调用：清空后正在运行的任务仍持有旧锁对象，新建的同名锁会让
    「同一任务只允许一个执行者」的语义失效。
    """
    with _REGISTRY_GUARD:
        _LOCKS.clear()


@contextmanager
def single_flight(task_name: str) -> Iterator[bool]:
    """单飞上下文：`with single_flight(name) as acquired:` 自解释获取/释放。

    `acquired=False` 表示同任务已有执行者，块内**不得**执行任务体（调用方负责判分支）；
    退出时只释放本次真正获取到的锁，异常路径同样释放。
    """
    acquired = acquire(task_name)
    try:
        yield acquired
    finally:
        if acquired:
            release(task_name)
