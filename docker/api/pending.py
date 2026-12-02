# 容器//脚本—待确认标准重新查询接口
from typing import Any

from fastapi import Body, Depends, Query, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.core.db.database import Database
from pilotstd.core.name_resolution import fetch_resolved_names, resolve_name
from pilotstd.core.status import status_key

from ..auth import require_role
from ..manager import get_manager_dep

# 复用收藏模块已定义的"请求级 Database 依赖"（请求结束自动关闭连接），避免在多个路由模块
# 里各自实现连接口径（双口径易产生连接泄漏与事务差异）。
from .favorites import get_db

router = APIRouter(tags=["pending"])


def _text(value: Any) -> str:
    """把查询结果对象字段收敛为字符串：测试替身/脏数据给非字符串时返回空串（不 500）。"""
    return value if isinstance(value, str) else ""


def _result_kind(result: Any) -> str:
    """四分类机器键：优先显式 `result_kind`，否则调 `resolved_kind()`（只接受字符串结果）。"""
    kind = _text(getattr(result, "result_kind", ""))
    if kind:
        return kind
    resolver = getattr(result, "resolved_kind", None)
    if not callable(resolver):
        return ""
    resolved = resolver()
    return resolved if isinstance(resolved, str) else ""

# ════════════════════════════════════════════════════════════════ 分隔
# 响应模型：与各路由成功返回的字典键一一对应
# ════════════════════════════════════════════════════════════════ 分隔


class PendingMarkMissingResponse(BaseModel):
    """缺失标记结果：检查数 / 缺失数 / 更新数 / 是否因挂载异常跳过 / 是否强制绕过保护。"""

    checked: int
    missing: int
    updated: int
    skipped: bool
    # 是否以 protect=false 强制执行（跳过挂载保护）。便于运维事后审计「谁强制跑过」。
    forced: bool = False


class PendingRequeryItem(BaseModel):
    """重新查询结果条目：标准号、名称、状态、状态键、来源与匹配状态。

    Q-08（0.245.0）：多行粘贴**输入 N 行 ⇒ 输出 N 条**，每条带 `line_no` / `raw_input` /
    `result_kind`（四分类）/ `input_kind`（输入形态）——不可解析行也占位返回，
    前端可逐行标「无法识别」，不再丢失第几行。
    """

    # 行号（1-based，与提交的 numbers 顺序一一对应）
    line_no: int = 0
    # 用户原始输入（回显；`standard_number` 在同号归一后可能与原文不同）
    raw_input: str = ""
    # 四分类：matched / not_found / unrecognized / site_failed（`QueryResult.resolved_kind`）
    result_kind: str = ""
    # 输入形态：number / mixed_with_name / name_only / unrecognized
    input_kind: str = ""
    standard_number: str
    standard_name: str
    status: str
    status_key: str
    source_site: str
    match_status: Any = ""  # 真实值为字符串；保留任意类型以兼容外部占位值


class PendingRequeryResponse(BaseModel):
    """待确认标准重新查询响应：逐条查询结果。"""

    results: list[PendingRequeryItem]


class PendingListResponse(BaseModel):
    """待确认列表响应：数据表原始行原样透传（列集随迁移演进）。

    0.255.0 起兼容扩展 `total`（pending 总数）：旧调用不传 `limit` 时 `items` 仍为全量，
    `total == len(items)`；卡片传 `limit=6` 时 `items` 仅前 N 条，`total` 仍是全表 pending 数，
    避免前端「只显示 6 条却把总数算成 6」。行内另有只读计算字段（`in_local_index` /
    `source_known` / `reason_key` / `age_days`，见 `pending_service.enrich_pending_items`）。
    """

    items: list[dict[str, Any]]
    total: int = 0


class PendingStatsResponse(BaseModel):
    """待确认清单只读统计（`GET /api/pending/stats`）：总数 / 本地已有 / 未知来源 / 文件缺失。"""

    total: int
    in_local_index: int
    source_unknown: int
    file_missing: int


@router.get("/api/pending", response_model=PendingListResponse)
def get_pending(
    limit: int = Query(
        0,
        ge=0,
        description=(
            "Return at most N pending rows (0 = all, backward compatible). "
            "`total` always reports the full pending count."
        ),
    ),
    db: Database = Depends(get_db),
    mgr=Depends(get_manager_dep),
):
    """获取所有待确认项（来自 pending_lookup 表；名称统一为「最高可得阶段名」）。

    为什么在接口层取回退链：本表行内只有 ①`std_name`（解析名）与 ②`found_name`（查询名）；
    ③决策名的**权威落点是 `announcement_record.final_name`**（迁移 v66 引入，批次二写入点负责落库）。
    自 **v67-a** 起本接口**不再读取本表的 `final_name`**（该列已解耦，仅历史兼容保留），
    改为经 `fetch_resolved_names()` **一次批量**取「③→②→①」（B3-a：固定两条数据查询，严禁 N+1）。

    为什么还要保留行内回退：批量映射只覆盖"公告表中查得到"的标准号；查不到的号必须沿用
    行内 ②/① ⇒ 展示名**绝不返回 None/空串**（前端名称列不空白的最后防线）。

    0.255.0：`limit` 只影响 `items` 条数（卡片 `?limit=6`），`total` 始终是 pending 总数；
    名称回退链只对**返回行**批量查询（limit 生效时不再为全表取名称）。
    """
    all_items = mgr.get_pending_items()
    total = len(all_items)
    # 直接调用（非 FastAPI 请求）时 `limit` 可能是 `Query` 默认对象 ⇒ 回退为 0（全部）
    effective_limit = limit if isinstance(limit, int) else 0
    items = all_items[:effective_limit] if effective_limit else all_items
    numbers = [str(item.get("standard_number") or "") for item in items]
    resolved = fetch_resolved_names(db, numbers)  # 一次批量（内部已降级，不抛）
    for item in items:
        number = str(item.get("standard_number") or "")
        # 权威源命中 ⇒ 用回退链结果；否则回退行内 ②查询名 → ①解析名
        item["standard_name"] = resolved.get(number) or resolve_name(
            item.get("found_name"), item.get("std_name")
        )
        item.pop("std_name", None)  # D8：对外不再暴露旧键
    return {"items": items, "total": total}


@router.get("/api/pending/stats", response_model=PendingStatsResponse)
@require_role("admin")
def get_pending_stats(request: Request, mgr=Depends(get_manager_dep)) -> PendingStatsResponse:
    """待确认清单只读统计（admin 只读；不落库、不改任何 pending 行）。

    回答「811 条 pending 里有多少条本地索引已有同号文件 / 来源未知 / 文件缺失」——
    供首页卡片副标题与运维排查使用。为什么不直接 resolve 这些行：见
    `docs/ops/2026-12-02-pending-linkage-analysis.md` §4.3「三种候选策略」。
    """
    from pilotstd.manager.pending_service import summarize_pending

    stats = summarize_pending(mgr.get_pending_items())
    return PendingStatsResponse(**stats)


@router.post("/api/pending/requery", response_model=PendingRequeryResponse)
@require_role("admin")
def requery_pending(request: Request, numbers: list[str] = Body(), site: str = "", mgr=Depends(get_manager_dep)):
    """对待确认标准进行重新查询。指定 site 时置顶该站点，否则引擎自动路由。

    Q-08（0.245.0）：`query_by_numbers` 0.241 起对不可解析输入按原顺序回填
    `result_kind=unrecognized` 占位（不再静默丢弃）⇒ 本接口**输出条数 == 输入行数**；
    逐条透出 `line_no/raw_input/result_kind/input_kind`，前端据此逐行显示状态。
    """
    results, _ = mgr.query_by_numbers(numbers, preferred_site=site)

    # 31:查询成功的条目从待确认列表移除
    confirmed: list[str] = []
    for r in results:
        if _text(r.standard_name):
            confirmed.append(_text(r.standard_number))
    if confirmed:
        mgr.resolve_pending_by_numbers(confirmed, "confirmed")

    return {
        "results": [
            {
                "line_no": index,
                "raw_input": _text(getattr(r, "raw_input", "")) or _text(r.standard_number),
                "result_kind": _result_kind(r),
                "input_kind": _text(getattr(r, "input_kind", "")),
                "standard_number": _text(r.standard_number),
                "standard_name": _text(r.standard_name),
                "status": _text(r.status),
                "status_key": status_key(_text(r.status)),
                "source_site": _text(r.source_site),
                "match_status": _text(getattr(r, "match_status", "")),
            }
            for index, r in enumerate(results, start=1)
        ]
    }

@router.post("/api/pending/mark-missing", response_model=PendingMarkMissingResponse)
@require_role("admin")
def mark_pending_missing(
    request: Request,
    protect: bool = Query(
        True,
        description=(
            "Enable mount/collapse guard (default true). "
            "Pass false to force the run after confirming files are genuinely missing."
        ),
    ),
    db=Depends(get_db),
) -> PendingMarkMissingResponse:
    """把“有路径但文件已不存在”的待确认行标成 `file_missing`（幂等，不删行、不移文件）。

    挂载保护：缺失行数 ≥50 且占比 ≥90% 视为 `/standards` 未挂载，整轮跳过并返回 `skipped=true`，
    避免一次根目录异常把整表 pending 误标成文件缺失（与 `file_index.validate_paths` 同一判据）。

    ── 为什么加 `protect` 参数（2026-11-24，生产实测驱动）──
    实测该保护会**误报**：挂载确实正常、路径也在配置扫描根下，但数据真的大面积缺失
    （外推 61/61），于是整轮跳过 —— 管理员**在 API 上没有任何办法推进**，
    只能手工跑脚本。现暴露 `protect=false` 供管理员在**确认数据真缺失**后强制执行，
    并在响应里回 `forced=true` 以便审计。
    """
    from pilotstd.manager.pending_service import mark_missing_files

    stats = mark_missing_files(db, protect=protect)
    return PendingMarkMissingResponse(
        checked=int(stats.get("checked", 0)),
        missing=int(stats.get("missing", 0)),
        updated=int(stats.get("updated", 0)),
        skipped=bool(stats.get("skipped")),
        forced=not protect,
    )
