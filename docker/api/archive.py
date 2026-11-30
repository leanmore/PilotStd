# 容器//归档脚本—文件归档接口（移动到标准库目录结构）
import logging

from fastapi import Body, Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.core.audit import get_current_user_id, write_audit
from pilotstd.core.notification.context import NotificationContext
from pilotstd.core.path_guard import get_allowed_roots, validate_path_in_root
from pilotstd.models import ParsedStdInfo

from ..auth import require_role
from ..manager import get_manager_dep
from ._identity import resolve_user_id
from ._pipeline import safe_mark_items, safe_update_batch_status, safe_update_step

logger = logging.getLogger(__name__)

router = APIRouter(tags=["archive"])


class ArchiveResponse(BaseModel):
    """归档结果：移动/失败/跳过计数与逐条处理明细。

    `items`（D-06）是**结构化逐条结果**：`[{number,name,from,to,outcome,reason_code,
    reason,duration_ms}]`；`details` 保留旧字符串口径（向后兼容，前端迁移期可并存）。
    """

    moved: int = 0
    failed: int = 0
    skipped_exists: int = 0
    word_mirrored: int = 0
    skipped_source: int = 0
    conflict_pending: int = 0
    dedup_skipped: int = 0
    details: list[str] = []
    items: list[dict] = []


def _item_number(item: dict) -> str:
    """归档入参 → 逐条状态键（与扫描/查询/规范化同一口径：代号 + 编号 + 年）。"""
    code = str(item.get("logical_code") or "").strip()
    number = str(item.get("number") or "").strip()
    year = str(item.get("year") or "").strip()
    if code and number:
        return f"{code} {number}-{year}" if year else f"{code} {number}"
    return str(item.get("source_path") or "")


def _archive_item_states(result: dict) -> list[dict]:
    """归档结果的结构化 `items` → 逐条状态（D-06 数据落 `pipeline_items`）。"""
    from pilotstd.manager.organize.result_items import OUTCOME_STATUS

    states: list[dict] = []
    for item in result.get("items") or []:
        if not isinstance(item, dict):
            continue
        number = str(item.get("number") or "").strip()
        if not number:
            continue
        outcome = str(item.get("outcome") or "")
        states.append(
            {
                "standard_number": number,
                "standard_name": str(item.get("name") or ""),
                "status": OUTCOME_STATUS.get(outcome, "skipped"),
                "reason_code": str(item.get("reason_code") or ""),
                "reason": str(item.get("reason") or ""),
                "duration_ms": int(item.get("duration_ms") or 0),
            }
        )
    return states


def _config_root(mgr) -> str:
    """取配置的库根目录；测试替身可能返回非字符串，一律按空处理。"""
    # 测试替身返回的可能是任意对象：只接受字符串，其余一律按未配置处理
    try:
        root = mgr.cfg.get("storage.root_dir", "")
    except Exception as e:
        logger.warning("read storage.root_dir failed: %s", e)
        return ""
    return root if isinstance(root, str) else ""


def _validate_source_path(path: str, config_root: str) -> None:
    """D-22：source_path 必须落在允许的根目录内，否则拒绝归档。

    允许根与 /api/scan-and-index 同源（配置根 + STANDARD_ROOT + Docker 挂载点），
    防止客户端指定任意服务器路径（如 /etc/passwd）后被移入 library 外泄。
    """
    # get_allowed_roots 已做 realpath 规范化与去重；逐个根试配，全部越界才拒绝
    for root in get_allowed_roots(config_root):
        try:
            validate_path_in_root(path, root)
            return
        except ValueError:
            continue
    raise HTTPException(status_code=400, detail=f"source_path outside allowed roots: {path}")


def _build_parsed_list(items: list[dict], config_root: str, mgr, run_id: str) -> list[ParsedStdInfo]:
    """归档入参 → `ParsedStdInfo` 列表（含路径越界校验与 logical_code 必填校验）。

    校验失败时先把对应条目落 `failed + parse_error`（D-01 逐条可追溯），再抛出：
    保持 `/api/archive` 原有 400/异常契约不变，同时不让失败条目"从明细里消失"。
    """
    parsed_list: list[ParsedStdInfo] = []
    for item in items:
        source_path = item.get("source_path", "")
        if source_path:
            _validate_source_path(source_path, config_root)
        raw_name = source_path.split("/")[-1].split("\\")[-1]
        if not item.get("logical_code"):
            logger.warning("归档校验失败: logical_code 为空, 文件=%s", raw_name)
            safe_mark_items(
                mgr,
                run_id,
                [
                    {
                        "standard_number": _item_number(item),
                        "status": "failed",
                        "reason_code": "parse_error",
                        "reason": "logical_code 缺失",
                    }
                ],
            )
            # i18n-allow: 异常文案进 API error 字段（既有中文契约）
            raise ValueError(f"logical_code 缺失: {raw_name}")
        parsed_list.append(
            ParsedStdInfo(
                raw_filename=raw_name,
                source_path=source_path,
                logical_code=item.get("logical_code", ""),
                number=item.get("number", 0),
                year=item.get("year", 0),
                part=item.get("part"),
                std_name=item.get("std_name", ""),
                # 规范化预览名即用户看到的最终名；重名冲突由 `organizer` 进待确认列表
                final_name=item.get("new_filename", ""),
                num_prefix=item.get("num_prefix", ""),
                num_suffix=item.get("num_suffix", ""),
                language=item.get("language", ""),
                ext=item.get("ext", ".pdf"),
            )
        )
    return parsed_list


@router.post("/api/archive", response_model=ArchiveResponse)
@require_role("admin")
def archive_files(
    request: Request,
    items: list[dict] = Body(..., embed=True),
    run_id: str = Body(..., embed=True),
    word_source_root: str = Body("", embed=True),
    mgr=Depends(get_manager_dep),
):
    """将已处理的文件移动到分类目录。"""
    # 更新管道：进入归档阶段（失败只记日志，不阻断归档）
    safe_update_step(
        mgr.pipeline_store, run_id, "archive", "running", 80, step_results={"count": len(items)}
    )
    # D-01/D-06：归档前把本批条目置 archiving（长任务可见），归档后按结构化逐条结果收敛
    safe_mark_items(
        mgr,
        run_id,
        [
            {
                "standard_number": _item_number(it),
                "standard_name": str(it.get("std_name") or ""),
                "status": "archiving",
            }
            for it in items
            if _item_number(it)
        ],
    )

    try:
        parsed_list = _build_parsed_list(items, _config_root(mgr), mgr, run_id)
        # 多用户 P1：admin 手动归档的事件归属触发人，不能落 system(0)
        context = NotificationContext(scope="admin", user_id=resolve_user_id(request))
        result = mgr.archive_standards(
            parsed_list, word_source_root=word_source_root, context=context
        )
        written = safe_mark_items(mgr, run_id, _archive_item_states(result))
        # D-05：归档是管道最后阶段 ⇒ 按逐条汇总写运行终态（completed/partial/failed）。
        # `partial` = 有成功且有失败；不改单条状态语义，只补批级派生状态。
        safe_update_batch_status(
            mgr,
            run_id,
            "archive",
            100,
            count=len(parsed_list),
            items_written=written,
            results=result,
        )
    except Exception as exc:
        mgr.pipeline_store.update_step(
            run_id,
            "archive",
            "failed",
            80,
            error=str(exc),
        )
        raise

    write_audit(
        action="ARCHIVE_MOVE",
        resource="POST /api/archive",
        detail={"count": len(parsed_list), "run_id": run_id},
        user_id=get_current_user_id(),
    )
    return result
