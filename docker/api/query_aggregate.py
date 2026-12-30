# 容器//查询脚本—全局聚合搜索端点（P0）
"""全局聚合搜索 API：`GET /api/query/aggregate`。

行为：
- 默认开启（`query.aggregate.enabled=true`，2026-11-29 投产起）；**显式**关闭时
  （`query.aggregate.enabled=false`）⇒ 返回 409 + 明确错误，不发任何网络请求；
- 开启后：按路由链选候选站点（受 `max_sites` 限制）并行检索、合并去重、按置信度排序；
- 输入形态：响应回传 `query_kind`（number/keyword/mixed）与 `normalized_query`
  （编号形态规范化后用于精确匹配；关键词/混合保留原文）；
- 单站失败/超时不影响整体，响应里逐站给出 `sites[]` 摘要（UI 的「N 个站点暂不可用」数据源）；
- 站点级明细：`stats.sites_detail[]` 带每站命中数/耗时/失败分类（`error_kind`）与脱敏错误；
- 空结果归因：`reason` 为 `all_sites_failed`（全站失败）/ `not_found_any`（站点正常但 0 命中）/
  `partial_sites_failed`（部分失败但有命中），正常有结果且无失败时为空串。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import Depends, Query
from fastapi.responses import JSONResponse
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.archive_pdf.b_coverage import local_pdf_coverage
from pilotstd.archive_pdf.b_search import LocalPdfHit, SearchTimeoutError, search_local_pdf_text
from pilotstd.archive_pdf.b_settings import search_settings
from pilotstd.query.aggregation import AggregationService
from pilotstd.query.routing.router_v2 import RoutingService

from ..manager import get_manager_dep

logger = logging.getLogger(__name__)

# 聚合只读端点说明：不写库、不落盘、不改变任何站点状态；关闭时零网络请求。
router = APIRouter(tags=["query"])

# 能力模型路径：容器内仓库根相对路径（与 `docker/app.py` 同级布局一致）
_CAPABILITIES = Path(__file__).resolve().parents[2] / "config" / "site_capabilities.yaml"
# 本地检索单次 HTTP 请求时限（秒）：与 Win 面板共用 10s 口径，超时降级为空命中并留痕。
LOCAL_PDF_SEARCH_TIMEOUT_SECONDS = 10.0


class AggregateItemView(BaseModel):
    """聚合结果条目（`rank_score`/`rank_reason` 为 R7 新增字段，向后兼容）。

    C-03（颗粒度收口）：内联下载能力三字段，聚合页每条结果一次给全，前端不再必然二次请求
    `/api/download/capabilities`；能力服务不可用/解析异常时为 `None`（安全降级，不阻断聚合）。
    """

    standard_number: str
    standard_name: str = ""
    status: str = ""
    status_key: str = ""
    confidence: str
    sources: list[str]
    # 排序可解释性：rank_score 为加权总分；rank_reason 为机器键（前端三语本地化，不翻译 reason）
    rank_score: float = 0.0
    rank_reason: str = ""
    # 下载能力（C-03）：None = 能力服务不可用/解析异常 ⇒ 前端回退独立批量接口
    downloadable: bool | None = None
    # full_text / metadata_only / requires_login / unsupported
    download_type: str | None = None
    requires_hcno: bool | None = None
    # 本地公告缓存命中字段；外部站点结果为空
    announcement_no: str = ""
    publish_date: str = ""
    abolition_date: str = ""
    announcement_title: str = ""
    announcement_record_id: int | None = None
    record_id: int | None = None


class AggregateSiteView(BaseModel):
    """单站检索摘要。"""

    site: str
    ok: bool
    elapsed_ms: int
    count: int = 0
    error: str = ""


class LocalPdfHitView(BaseModel):
    """本地归档 PDF 正文命中（页级）；不含路径/正文全文。"""

    lineage_id: str
    standard_number: str = ""
    standard_name: str = ""
    status: str = ""
    page_no: int
    snippet: str = ""
    file_name: str = ""


class AggregateResponse(BaseModel):
    """聚合查询成功响应（`stats` 为聚合级指标，便于 UI 展示与线上观测）。"""

    enabled: bool
    query: str
    # 输入形态：number（标准号精确）/ keyword（名称/关键词）/ mixed（名称+编号）
    query_kind: str = "keyword"
    # 编号形态的规范化结果（精确匹配键）；keyword/mixed 保留用户原文
    normalized_query: str = ""
    # 空结果/部分失败归因："" / not_found_any / all_sites_failed / partial_sites_failed
    reason: str = ""
    elapsed_ms: int
    items: list[AggregateItemView]
    sites: list[AggregateSiteView]
    # 本地归档 PDF 正文命中：与外部站点 items 分开返回，不参与外部去重/排序；旧前端可忽略。
    local_pdf_hits: list[LocalPdfHitView] = []
    # 旧键（sites_total/ok/failed/items/rank_*）全部保留；新增 sites_detail[]
    stats: dict[str, Any] = {}


def _capability_resolver(mgr) -> Callable[[str, str], bool] | None:
    """构造 DB 感知的可下载性判定器（R7 排序加成用）。

    懒导入 `pilotstd.download.capability_service`：`pilotstd.query` 不得在模块级依赖下载层
    （避免循环依赖）；导入失败或判定异常一律降级为「不可下载」（不加分、不阻断查询）。
    """
    try:
        from pilotstd.download.capability_service import resolve as resolve_capability
    except Exception as exc:  # noqa: BLE001 - 能力服务不可用时聚合仍可用
        logger.warning("aggregate capability service unavailable: %s", exc)
        return None
    db = getattr(mgr, "db", None)

    def resolver(number: str, source_site: str) -> bool:
        """单条判定：异常降级为不可下载（只影响该条 +0.15，不影响查询主链）。"""
        try:
            return bool(resolve_capability(number, source_site, db=db).downloadable)
        except Exception as exc:  # noqa: BLE001 - 单条判定失败只影响该条加分
            logger.warning("aggregate capability resolve failed for %s: %s", number, exc)
            return False

    return resolver


def _build_service(mgr) -> AggregationService:
    """按管理器状态构造聚合服务（适配器来自查询引擎；路由来自能力模型）。"""
    engine = getattr(mgr, "query_engine", None)
    site_order: list[str] = []
    if engine is not None and hasattr(engine, "get_all_sites"):
        try:
            site_order = list(engine.get_all_sites() or [])
        except Exception as exc:  # noqa: BLE001 - 站点列表不可用时退回适配器注入
            logger.warning("aggregate site list unavailable: %s", exc)

    def adapter_getter(site: str):
        """取站点适配器（查询引擎可能未初始化/该站未装配，取不到返回 None）。"""
        if engine is None or not hasattr(engine, "get_adapter"):
            return None
        return engine.get_adapter(site)

    routing = None
    try:
        if _CAPABILITIES.exists():
            routing = RoutingService(str(_CAPABILITIES))
    except Exception as exc:  # noqa: BLE001 - 路由不可用时退回注册顺序，聚合仍可用
        logger.warning("aggregate routing init failed, fallback to site order: %s", exc)

    def local_source(query: str) -> list[Any]:
        """本地公告缓存源：查询命中转成聚合行；失败只降级，不影响外部站点。"""
        svc = getattr(mgr, "_announce_svc", None) or getattr(mgr, "announce_svc", None)
        if svc is None:
            return []
        try:
            rows = svc.search_announcements(query)
        except Exception as exc:  # noqa: BLE001 - 本地源失败不得阻断聚合
            logger.warning("aggregate local source failed: %s", exc)
            return []
        if not isinstance(rows, (list, tuple)):
            return []
        return [SimpleNamespace(**row) for row in rows if isinstance(row, dict)]

    return AggregationService(
        routing=routing,
        config=getattr(mgr, "cfg", None),
        adapter_getter=adapter_getter,
        site_order=site_order,
        capability_resolver=_capability_resolver(mgr),
        local_source=local_source,
    )


def _attach_capabilities(mgr, items: list[dict[str, Any]]) -> None:
    """给聚合条目内联下载能力（C-03）：批量解析 + 进程内缓存，异常只降级不改结果。

    依赖方向：**只在 API 层**懒导入下载层（`pilotstd/query` 不得反向依赖 `pilotstd/download`）。
    失败语义：导入/批量解析异常 ⇒ 三字段保持 `None`（前端回退独立批量接口），不阻断聚合。
    性能：`batch_resolve` 一次读整张能力矩阵（TTL 60s 进程内缓存），不逐条查库。
    """
    if not items:
        return
    try:
        from pilotstd.download.capability_service import batch_resolve
    except Exception as exc:  # noqa: BLE001 - 能力服务不可用时聚合仍可用
        logger.warning("aggregate capability service unavailable: %s", exc)
        return
    numbers = [str(item.get("standard_number") or "").strip() for item in items]
    source_sites = [str((item.get("sources") or [""])[0]) if item.get("sources") else "" for item in items]
    try:
        resolved = batch_resolve(numbers, source_sites, db=getattr(mgr, "db", None))
    except Exception as exc:  # noqa: BLE001 - 批量解析失败只影响展示字段
        logger.warning("aggregate capability batch failed: %s", exc)
        return
    for item in items:
        capability = resolved.get(str(item.get("standard_number") or "").strip())
        if capability is None:
            continue
        item["downloadable"] = bool(capability.downloadable)
        item["download_type"] = capability.download_type
        item["requires_hcno"] = bool(capability.requires_hcno)


def _local_pdf_result(mgr, query: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """附加本地 PDF 命中与状态；关闭/无 DB/超时/异常都降级为空，不影响外部聚合。"""
    ok_state = {"status": "ok", "error": ""}
    try:
        settings = search_settings(getattr(mgr, "cfg", None))
    except Exception as exc:  # noqa: BLE001 - 配置坏只影响本地命中，外部聚合仍可用
        logger.warning("local pdf search settings invalid: %s", exc)
        return [], {"status": "error", "error": "local_search_settings_invalid"}
    # 本地检索关闭时直接返回空，不能因本地配置关闭而阻断外部站点聚合结果。
    if not settings.enabled:
        return [], {"status": "disabled", "error": ""}
    db = getattr(mgr, "db", None)
    if db is None:
        return [], {"status": "unavailable", "error": ""}
    try:
        hits: list[LocalPdfHit] = search_local_pdf_text(
            db,
            query,
            limit=settings.limit,
            snippet_chars=settings.snippet_chars,
            timeout_seconds=LOCAL_PDF_SEARCH_TIMEOUT_SECONDS,
            source="web",
        )
    # 超时降级为 timeout 状态，不影响外部结果返回，便于前端提示重试。
    except SearchTimeoutError:
        logger.warning("local pdf search timed out after %.1fs", LOCAL_PDF_SEARCH_TIMEOUT_SECONDS)
        return [], {"status": "timeout", "error": "local_search_timeout"}
    except Exception as exc:  # noqa: BLE001 - 本地检索失败不得阻断外部站点结果
        logger.warning("local pdf search failed: %s", exc)
        return [], {"status": "error", "error": "local_search_failed"}
    return [hit.to_dict() for hit in hits], ok_state


def _local_pdf_coverage(mgr) -> dict[str, Any] | None:
    """附加本地索引覆盖率/B 作业状态；DB 缺失/异常降级为 None，不影响聚合与命中。"""
    db = getattr(mgr, "db", None)
    if db is None:
        return None
    try:
        return local_pdf_coverage(db).to_dict()
    except Exception as exc:  # noqa: BLE001 - 覆盖率只是辅助信息，失败不得阻断聚合/命中
        logger.warning("local pdf coverage failed: %s", exc)
        return None


@router.get("/api/query/aggregate", response_model=AggregateResponse)
def aggregate_query(
    query: str = Query(
        ...,
        min_length=1,
        max_length=200,
        description="standard number or keyword (max 200 chars)",
    ),
    max_sites: int | None = Query(None, description="override max candidate sites"),
    mgr=Depends(get_manager_dep),
):
    """跨站聚合检索（P0 **纯读**：GET + 不落库；关闭时 409 且零网络请求）。

    C-03：`items[]` 内联 `downloadable/download_type/requires_hcno`（能力服务批量解析）。
    """
    result = _build_service(mgr).search(query, max_sites=max_sites)
    if not result.enabled:
        return JSONResponse(
            {"error": "aggregate disabled (query.aggregate.enabled=false)"},
            status_code=409,
        )
    payload = result.to_dict()
    _attach_capabilities(mgr, payload["items"])
    local_hits, local_state = _local_pdf_result(mgr, query)
    payload["local_pdf_hits"] = local_hits
    payload.setdefault("stats", {})["local_pdf_hits"] = len(local_hits)
    payload["stats"]["local_pdf_state"] = local_state
    payload["stats"]["local_pdf_coverage"] = _local_pdf_coverage(mgr)
    return payload
