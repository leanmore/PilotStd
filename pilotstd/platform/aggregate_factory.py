# 模块：项目/平台/聚合搜索工厂
"""聚合搜索的 Desktop 侧构造器（Win B2，0.253.0）。

## 职责边界（架构矩阵 §四/§五）

本模块**只负责装配** Core 的 ``AggregationService``，不编排、不合并、不排序——
分类/排序/空结果归因的唯一事实源仍是 ``pilotstd/query/aggregation.py``。

放 Desktop 层的原因：装配需要两类宿主信息——
1. 便携 exe 的 config 搜索路径（``exe 同级 → _MEIPASS → 源码树``，不得假设安装目录）；
2. 本地 SQLite 能力判定（``pilotstd.download.capability_service`` 传 ``mgr.db``）。

依赖方向：Desktop → Core 允许；Core 不 import 本模块。**禁止 import docker/**
（两端外壳零 import），服务端 ``docker/api/query_aggregate.py::_build_service`` 与本
模块字段口径一致，但各自构造，不互相引用。

## 失败降级（聚合是只读辅助能力，不得阻断主链）

- config 找不到 → 无路由，``AggregationService`` 回退注册顺序（服务自身容忍）；
- 站点列表/适配器/能力服务不可用 → 逐项降级并记日志，仍能发起聚合；
- 本模块任何函数都不抛错给 UI 线程（异常在内部转日志/None）。
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from pilotstd.core.frozen import is_frozen
from pilotstd.query.aggregation import CONFIG_ENABLED, CONFIG_MAX_SITES, AggregationService
from pilotstd.query.routing.router_v2 import RoutingService

logger = logging.getLogger(__name__)

# 能力模型相对路径：便携 exe 打包进 config/，源码树位于仓库根 config/
CAPABILITIES_RELATIVE = Path("config") / "site_capabilities.yaml"


# ── 便携路径解析（exe 同级 → _MEIPASS → 源码树）──────────────────────────


def _frozen_capabilities_candidates() -> list[Path]:
    """便携 exe 的候选路径：先 exe 同级（用户可改），再 _MEIPASS（打包进单文件）。"""
    candidates: list[Path] = []
    executable = str(getattr(sys, "executable", "") or "")
    if executable:
        exe_dir = Path(executable).resolve().parent
        candidates.append(exe_dir / CAPABILITIES_RELATIVE)
    meipass = str(getattr(sys, "_MEIPASS", "") or "")
    if meipass:
        candidates.append(Path(meipass) / CAPABILITIES_RELATIVE)
    return candidates


def _source_capabilities_candidate() -> Path:
    """源码/开发模式候选路径：仓库根 config/（``pilotstd/platform/`` 上溯两级）。"""
    return Path(__file__).resolve().parents[2] / CAPABILITIES_RELATIVE


def capabilities_candidates() -> list[Path]:
    """返回候选配置文件路径（按优先级），供测试与排障复用，不访问网络。"""
    candidates = _frozen_capabilities_candidates() if is_frozen() else []
    candidates.append(_source_capabilities_candidate())
    return candidates


def resolve_capabilities_path() -> Path | None:
    """解析 ``site_capabilities.yaml`` 路径；找不到返回 None（聚合降级为无路由）。"""
    # 逐级探测（每级都容错）：命中即用；全部失败只说明"没有路由"，不是错误
    for candidate in capabilities_candidates():
        try:
            if candidate.is_file():
                return candidate
        except OSError as exc:  # 路径探测失败（权限/坏盘）不得阻断聚合
            logger.warning("aggregate capabilities probe failed for %s: %s", candidate, exc)
    logger.warning("aggregate capabilities file not found, fallback to site order")
    return None


# ── 配置开关 ─────────────────────────────────────────────────────────────


def configured_max_sites(config: Any) -> int | None:
    """读 ``query.aggregate.max_sites``；缺失/非法返回 None（交给服务默认值）。"""
    if config is None:
        return None
    try:
        value = config.get(CONFIG_MAX_SITES, None)
    except Exception as exc:  # noqa: BLE001 - 配置桩异常按取默认值处理
        logger.warning("aggregate max_sites unreadable: %s", exc)
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        # 配置来自 DB/JSON，不信任类型：非法值按「未配置」处理（服务用默认值）
        parsed = 0
    return parsed if parsed > 0 else None


def is_aggregate_enabled(config: Any) -> bool:
    """读 ``query.aggregate.enabled``（缺配置时按 Core 默认开启，读取异常不阻断 UI）。"""
    if config is None:
        return True
    try:
        return bool(config.get(CONFIG_ENABLED, True))
    except Exception as exc:  # noqa: BLE001 - 配置桩异常按默认开启处理
        logger.warning("aggregate enabled flag unreadable: %s", exc)
        return True


# ── 管理器 → 服务装配 ────────────────────────────────────────────────────


def _site_order(engine: Any) -> list[str]:
    """取查询引擎已装配站点顺序；引擎缺失/异常时返回空列表（服务回退适配器顺序）。"""
    if engine is None or not hasattr(engine, "get_all_sites"):
        return []
    try:
        return list(engine.get_all_sites() or [])
    except Exception as exc:  # noqa: BLE001 - 站点列表不可用不得阻断聚合
        logger.warning("aggregate site list unavailable: %s", exc)
        return []


def _adapter_getter(engine: Any) -> Callable[[str], Any]:
    """构造站点适配器取值器：取不到/抛错返回 None（单站失败由服务隔离）。"""

    def getter(site: str) -> Any:
        """按站点名取适配器；引擎未装配该站时返回 None。"""
        if engine is None or not hasattr(engine, "get_adapter"):
            return None
        try:
            return engine.get_adapter(site)
        except Exception as exc:  # noqa: BLE001 - 单站适配器异常按不可用处理
            logger.warning("aggregate adapter %s unavailable: %s", site, exc)
            return None

    return getter


def _routing_service(path: Path | None) -> Any:
    """按配置文件构造路由服务；路径缺失/解析失败返回 None（服务回退站点顺序）。"""
    if path is None:
        return None
    try:
        return RoutingService(str(path))
    except Exception as exc:  # noqa: BLE001 - 路由不可用时聚合仍可用
        logger.warning("aggregate routing init failed, fallback to site order: %s", exc)
        return None


def build_capability_resolver(mgr: Any) -> Callable[[str, str], bool] | None:
    """构造 R7 排序用的可下载性判定器（注入 ``mgr.db``；不可用时返回 None）。"""
    # 懒导入：能力服务属于下载层，装配失败只影响排序加分，不得阻断聚合
    try:
        from pilotstd.download.capability_service import resolve as resolve_capability
    except Exception as exc:  # noqa: BLE001 - 能力服务不可用时聚合仍可查询
        logger.warning("aggregate capability service unavailable: %s", exc)
        return None
    db = getattr(mgr, "db", None)

    def resolver(number: str, source_site: str) -> bool:
        """单条判定：异常降级为「不下载」（只影响该条加分，不丢结果）。"""
        try:
            return bool(resolve_capability(number, source_site, db=db).downloadable)
        except Exception as exc:  # noqa: BLE001 - 单条判定失败只影响加分
            logger.warning("aggregate capability resolve failed for %s: %s", number, exc)
            return False

    return resolver


def build_capability_lookup(
    mgr: Any,
) -> Callable[[Sequence[str], Sequence[str]], dict[str, Any]] | None:
    """构造结果表「可下载能力」列的批量查询器（C-03 对齐；不可用时返回 None）。"""
    # 展示用批量接口与排序判定共用同一能力服务；失败降级为表格占位符
    try:
        from pilotstd.download.capability_service import batch_resolve
    except Exception as exc:  # noqa: BLE001 - 能力服务不可用只影响展示字段
        logger.warning("aggregate capability batch service unavailable: %s", exc)
        return None
    db = getattr(mgr, "db", None)

    def lookup(numbers: Sequence[str], source_sites: Sequence[str]) -> dict[str, Any]:
        """批量解析标准号 → 能力对象；异常返回空映射（UI 显示占位符）。"""
        try:
            return dict(batch_resolve(list(numbers), list(source_sites), db=db))
        except Exception as exc:  # noqa: BLE001 - 批量解析失败只影响展示
            logger.warning("aggregate capability batch failed: %s", exc)
            return {}

    return lookup


def build_aggregation_service(
    mgr: Any,
    *,
    capabilities_path: Path | None = None,
    config: Any = None,
) -> AggregationService:
    """按管理器现状装配聚合服务（与服务端 ``_build_service`` 字段口径一致）。

    Args:
        mgr: ``StandardManager``（或测试替身），读取 ``query_engine``/``cfg``/``db``。
        capabilities_path: 显式配置路径（测试/排障用）；None 走便携路径解析。
        config: 显式配置桩；None 取 ``mgr.cfg``。
    """
    engine = getattr(mgr, "query_engine", None)
    path = capabilities_path if capabilities_path is not None else resolve_capabilities_path()
    return AggregationService(
        routing=_routing_service(path),
        config=config if config is not None else getattr(mgr, "cfg", None),
        adapter_getter=_adapter_getter(engine),
        site_order=_site_order(engine),
        capability_resolver=build_capability_resolver(mgr),
    )
