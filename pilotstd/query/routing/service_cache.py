# 模块：项目/查询/路由/路由服务单例与能力书热加载（2026-12-06，v0.271.0 P0）
"""`RoutingService` 进程级单例 + 能力书 mtime 热加载。

背景：`config/site_capabilities.yaml` 原为手写 SSOT，旧实现的
`_ROUTING_SERVICE_SINGLETON` 只有 `None → 构建` 一条路径，**进程内永不重读 YAML**。
能力书回写 P0 的维护 op（`pilotstd/monitor/capability_book_apply.py`）写回后，查询引擎
4 处 `get_routing_service()` 调用方（`_routing` / `_single` / `_mini_bucket` / `_overflow`）
仍会拿旧能力模型，必须重启容器才生效。本模块把「单例缓存键 + 锁内重建 + 失败回退」收敛到
一处，`router_v2.py` 只做再导出（守 G-010：单文件有效代码行 ≤400）。

契约
----
- 缓存键 = `(realpath, st_mtime_ns, st_size)`：`get_routing_service()` 每次 stat 一次
  （µs 级），键变即锁内重建；键不变直接返回同一实例（配额计数连续）。
- `reload_routing_service(path, force=True)`：供维护 op apply 后**强制**重建；apply 刚写盘，
  不依赖 mtime 分辨率与调用顺序（避免同一事务内再触发一次 stat 判定）。
- `reload_if_changed(path)`：键变才重建，返回是否重建；供轮询/测试。
- **重建失败保留旧对象** + `logger.error`：能力书临时写坏（或文件被占）时查询不中断；
  同一失败缓存键只尝试一次（避免每个查询都 stat + 解析 + 打日志）。
- **QuotaManager 状态按站点集对齐**：重建时复用旧配额管理器的 `_used`——仍存在的站点保留
  已用计数、YAML 新增站点初始化 0、删除站点自然清理（不把旧站点状态带进新模型）。
- `reset_routing_service()` 仅测试用：清空单例/缓存键，保证用例隔离。

线程安全：单例引用与缓存键的读路径无锁（Python 属性读原子）；写路径统一在
`_SERVICE_LOCK` 内「再检查 + 重建 + 替换」，因此并发查询不会拿到半初始化对象。
`_carry_quota_usage` 按「旧配额锁 → 新配额锁」固定顺序取锁，且查询路径不会反向持有
路由服务锁，无死锁环。
"""

from __future__ import annotations

import logging
import os
import threading
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:  # pragma: no cover - 仅类型检查用
    from .router_v2 import RoutingService

logger = logging.getLogger("pilotstd.query.routing.service_cache")

#: 单例与缓存键（进程级；`reset_routing_service()` 是唯一测试复位入口）
_SERVICE_LOCK = threading.Lock()
_SINGLETON: RoutingService | None = None
_CACHE_KEY: tuple[str, int, int] | None = None
#: 最近一次「重建失败」的缓存键：同键不再重试（防每个查询反复解析坏文件/刷日志）
_FAILED_KEY: tuple[str, int, int] | None = None
#: router_v2 模块缓存（延迟导入：router_v2 顶层 import 本模块，避免初始化期循环）
_ROUTER_V2: Any = None
#: 能力书路径 override（宿主注入；2026-12-07 #7：Win 启动比对后读**用户书**=Docker 卷优先语义）
_PATH_OVERRIDE: str | None = None


def _router_v2() -> Any:
    """返回 `router_v2` 模块（延迟导入 + 进程内缓存）。"""
    global _ROUTER_V2
    if _ROUTER_V2 is None:
        from . import router_v2 as module

        _ROUTER_V2 = module
    return _ROUTER_V2


def set_capabilities_path_override(path: str | None) -> None:
    """注入能力书路径（宿主层调用；`None` 清除）。

    桌面入口在能力书启动比对后，用 exe 同级**用户文件**覆盖默认的包内/源码树路径
    （Docker 的“卷优先”语义；本模块属 Core，不 import `pilotstd.platform`，只接收注入值）。
    注入不清空已建单例——下一次 `get_routing_service()` 会按新路径与缓存键重建。
    """
    global _PATH_OVERRIDE
    _PATH_OVERRIDE = str(path) if path else None


def capabilities_path_override() -> str | None:
    """返回当前注入的能力书路径（诊断/测试用）。"""
    return _PATH_OVERRIDE


def _resolve_path(capabilities_path: str | None) -> str:
    """解析能力书路径：显式入参 > 宿主注入 override > `router_v2.default_capabilities_path()`。"""
    if capabilities_path:
        return str(capabilities_path)
    if _PATH_OVERRIDE:
        return _PATH_OVERRIDE
    return str(_router_v2().default_capabilities_path())


def _stat_key(path: str) -> tuple[str, int, int]:
    """计算缓存键 `(realpath, mtime_ns, size)`；文件不可读时由调用方处理异常。"""
    # mtime_ns 单独不够：某些文件系统（FAT/容器 overlay）时间粒度粗，同一秒内连续写两次
    # 可能得到相同 mtime；因此把 size 也纳入缓存键（维护 op 写回必然改变 mtime 或 size）。
    stat = os.stat(path)
    return (os.path.realpath(path), stat.st_mtime_ns, stat.st_size)


def _carry_quota_usage(previous: Any, current: Any) -> None:
    """把旧 QuotaManager 的已用计数按**站点集**对齐到新实例。

    - 新模型仍存在的站点：保留 `_used`（能力书只改测量状态时配额不因 reload 清零）；
    - 新模型新增的站点：初始 0；
    - 新模型删除的站点：不复制（新 `_used` 只按新 `_capabilities` 构造）。
    """
    if previous is None:
        return
    with previous._lock:  # noqa: SLF001 - 同包内状态对齐，QuotaManager 未暴露公开拷贝接口
        old_used = dict(previous._used)  # noqa: SLF001
    with current._lock:  # noqa: SLF001
        current._used = {  # noqa: SLF001
            site_id: int(old_used.get(site_id, 0))
            for site_id in current._capabilities  # noqa: SLF001
        }


def _build(path: str, previous: Any) -> RoutingService:
    """构造新 `RoutingService`，并复用旧实例配额计数；失败原样抛出给调用方处理。"""
    service = cast("RoutingService", _router_v2().RoutingService(path))
    _carry_quota_usage(previous.quota if previous is not None else None, service.quota)
    setattr(service, "capabilities_path", os.path.realpath(path))  # noqa: B010 - 动态元数据，不改类契约
    return service


def get_routing_service(capabilities_path: str | None = None) -> RoutingService:
    """返回全局单例；能力书 mtime/size 变化时重建，重建失败回退旧实例。

    首次构建失败（无旧实例）仍抛异常——与改造前一致，让调用方看到真实配置错误。
    """
    global _SINGLETON, _CACHE_KEY, _FAILED_KEY
    path = _resolve_path(capabilities_path)
    try:
        key: tuple[str, int, int] | None = _stat_key(path)
    except OSError:
        key = None
    service = _SINGLETON
    if service is not None and key is not None and _CACHE_KEY == key:
        return service
    with _SERVICE_LOCK:
        service = _SINGLETON
        try:
            key = _stat_key(path)
        except OSError:
            key = None
        if service is not None:
            if key is not None and _CACHE_KEY == key:
                return service
            if key is not None and _FAILED_KEY == key:
                return service  # 同一坏版本只报一次错
        same_path = service is not None and getattr(service, "capabilities_path", None) == os.path.realpath(path)
        try:
            rebuilt = _build(path, service if same_path else None)
        except Exception as exc:  # noqa: BLE001 - 热加载边界：旧对象可继续服务
            if service is None:
                raise
            _FAILED_KEY = key
            logger.error("routing service reload failed, keep previous instance: %s", exc, exc_info=True)
            return service
        _SINGLETON = rebuilt
        _CACHE_KEY = key
        _FAILED_KEY = None
        return rebuilt


def reload_routing_service(capabilities_path: str | None = None, *, force: bool = False) -> RoutingService:
    """重建单例并返回；`force=False` 时缓存键未变则直接返回现有实例。

    与 `get_routing_service()` 的差别：**失败必须抛出**（维护 op 需要据此回滚文件并返回 5xx），
    且单例保持旧实例不变（调用方回滚后可再强制 reload 恢复）。
    """
    global _SINGLETON, _CACHE_KEY, _FAILED_KEY
    path = _resolve_path(capabilities_path)
    with _SERVICE_LOCK:
        service = _SINGLETON
        try:
            key: tuple[str, int, int] | None = _stat_key(path)
        except OSError:
            key = None
        if not force and service is not None and key is not None and _CACHE_KEY == key:
            return service
        same_path = service is not None and getattr(service, "capabilities_path", None) == os.path.realpath(path)
        rebuilt = _build(path, service if same_path else None)
        _SINGLETON = rebuilt
        _CACHE_KEY = key
        _FAILED_KEY = None
        return rebuilt


def reload_if_changed(capabilities_path: str | None = None) -> bool:
    """缓存键变化时重建；返回是否发生了重建（未变返回 False）。"""
    path = _resolve_path(capabilities_path)
    try:
        key: tuple[str, int, int] | None = _stat_key(path)
    except OSError:
        key = None
    if _SINGLETON is not None and key is not None and _CACHE_KEY == key:
        return False
    reload_routing_service(path, force=True)
    return True


def reset_routing_service() -> None:
    """清空单例/缓存键/失败标记（仅测试用；生产刷新请走 `reload_*`）。"""
    global _SINGLETON, _CACHE_KEY, _FAILED_KEY
    with _SERVICE_LOCK:
        _SINGLETON = None
        _CACHE_KEY = None
        _FAILED_KEY = None


def reset_capabilities_path_override() -> None:
    """清空宿主注入的能力书路径（仅测试用；生产入口只设置不清除）。"""
    global _PATH_OVERRIDE
    _PATH_OVERRIDE = None


__all__ = [
    "capabilities_path_override",
    "get_routing_service",
    "reload_if_changed",
    "reload_routing_service",
    "reset_capabilities_path_override",
    "reset_routing_service",
    "set_capabilities_path_override",
]
