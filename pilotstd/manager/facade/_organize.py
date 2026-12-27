# 模块：项目/管理器/门面/_归类脚本
"""OrganizeHandler：归档、规范化、过期处理、兜底镜像，替代原 OrganizeMixin。"""
# 边界条件：同名文件追加序号而非覆盖（-256先比对）；废止标准走_自动追加过期作废子目录；
# /模板文件按源目录镜像归档（无标准号无法按代号归类，镜像保留原始结构便于追溯）

from __future__ import annotations

import json
import logging
import os
import time
import warnings
from typing import TYPE_CHECKING, Any, Optional, cast

from pilotstd.core import status as status_dict
from pilotstd.core.status import Status

from ...core.notification.batch import ensure_batch_key
from ...core.notification.context import NotificationContext
from ...models import ParsedStdInfo
from ._organize_keys import standard_number_for_item
from ._organize_notify import notify_archive_complete, register_moved_standards
from ._organize_payloads import build_failed_item
from ._receipts import ARCHIVE_FAILED, ARCHIVE_MOVED, ARCHIVE_SKIPPED

if TYPE_CHECKING:
    from ._core import ManagerCore

logger = logging.getLogger(__name__)
# 归档处理器，封装所有归档方法，替代原

#: `organizer.organize()` 逐条 `outcome`（`manager/organize/result_items.py`）→ 回执状态。
#: 未列出的 `outcome`（skipped_exists / dedup_skipped / conflict_pending / skipped_no_source /
#: skipped_pending）一律回执「跳过」——它们都不是失败。
_OUTCOME_TO_RECEIPT: dict[str, str] = {
    "moved": ARCHIVE_MOVED,
    "word_mirrored": ARCHIVE_MOVED,
    "failed": ARCHIVE_FAILED,
}


def _pop_archive_entry(remaining: list[dict[str, Any]], parsed: ParsedStdInfo) -> dict[str, Any] | None:
    """从待回放条目里按源路径（首选）/标准号（次选）取一条，取不到返回 None。"""
    src = str(getattr(parsed, "source_path", "") or "")
    if src:
        for i, cand in enumerate(remaining):
            if cand.get("from") == src:
                return remaining.pop(i)
    number = standard_number_for_item(parsed)
    if number:
        for i, cand in enumerate(remaining):
            if cand.get("number") == number:
                return remaining.pop(i)
    return None


class OrganizeHandler:
    """归档处理器 — 封装所有归档方法，替代原 OrganizeMixin。"""

    def __init__(self, core: "ManagerCore"):
        """初始化归档处理器，持有 ManagerCore 引用。"""
        self._core = core

    _FALLBACK_SKIP_FILES = frozenset({"Thumbs.db", "sync.ffs_db"})
    _FALLBACK_SKIP_PREFIX = "~$"

    def organize(
        self,
        parsed_list: list[ParsedStdInfo] | None = None,
        word_source_root: Optional[str] = None,
    ) -> dict[str, Any]:
        """[已废弃] 使用 archive_standards() 替代。"""
        warnings.warn("organize() 已废弃，请使用 archive_standards()", DeprecationWarning, stacklevel=2)
        return self._core.organizer_svc.organize(  # type: ignore[no-any-return]
            parsed_list or self._core.parsed_results, word_source_root
        )

    def _dedup_standard(self, parsed: ParsedStdInfo, new_path: str) -> None:
        """去重：同标准号旧路径残留。"""
        self._core.organizer_svc._dedup_standard(parsed, new_path)

    def organize_stream(
        self,
        parsed_list: Optional[list[ParsedStdInfo]] = None,
        word_source_root: Optional[str] = None,
        on_progress: Any = None,
        on_result: Any = None,
    ) -> dict[str, Any]:
        """[已废弃] 流式归档。"""
        warnings.warn("organize_stream() 已废弃，请使用 archive_standards()", DeprecationWarning, stacklevel=2)
        items = parsed_list or self._core.parsed_results
        total = len(items)
        result: dict[str, Any] = {
            "moved": 0,
            "failed": 0,
            "skipped_exists": 0,
            "word_mirrored": 0,
            "skipped_source": 0,
            "dedup_skipped": 0,
            "details": [],
        }
        for i, p in enumerate(items):
            try:
                single = self._core.organizer_svc.organize([p], word_source_root)
                status = (
                    ARCHIVE_MOVED
                    if single.get("moved", 0) > 0
                    else ARCHIVE_SKIPPED
                    if single.get("skipped_exists", 0) > 0
                    else ARCHIVE_FAILED
                )
                result["moved"] += single.get("moved", 0)
                result["skipped_exists"] += single.get("skipped_exists", 0)
                result["failed"] += single.get("failed", 0)
                if on_result:
                    on_result(i, status)
            except Exception as exc:
                # 通知聚合 B1-1：失败时**同时**采集逐条明细（需求①：失败要说明"标准号 + 标准名"）。
                # 2026-11-30 D-01：错误类型按异常/文案真实分类（不再恒 unknown）。
                failed_item = build_failed_item(p, str(exc))
                if failed_item is not None:
                    result.setdefault("failed_items", []).append(failed_item)
                if on_result:
                    on_result(i, ARCHIVE_FAILED)
                result["failed"] += 1
            if on_progress:
                on_progress(i + 1, total)
        return result

    # ___—回填单个的_，优先查本地缓存
    def _backfill_std_name(self, parsed: ParsedStdInfo) -> ParsedStdInfo:
        """回填单个 ParsedStdInfo 的 std_name。"""
        if parsed.std_name:
            return parsed

        # 30:_存在且非空时直接回填，避免遗漏查询结果中的名称
        if parsed.found_name and parsed.found_name.strip():
            parsed.std_name = parsed.found_name.strip()
            return parsed

        std_no = f"{parsed.logical_code} {parsed.number}"
        if parsed.year:
            std_no += f"-{parsed.year}"
        try:
            row = self._core.db.fetchone(
                "SELECT result_json FROM standard_info_cache WHERE standard_number = ? LIMIT 1",
                (std_no,),
            )
            if row:
                try:
                    raw = row["result_json"]
                    data = json.loads(raw) if isinstance(raw, str) else raw
                    name = data.get("standard_name", "") if isinstance(data, dict) else ""
                    if name:
                        parsed.std_name = name
                        logger.info("[CACHE] std_name 命中: %s -> %s", std_no, name)
                        return parsed
                except (json.JSONDecodeError, TypeError) as e:
                    logger.debug("result_json parse failed for %s: %s", std_no, e)
        except Exception as e:
            logger.debug("standard_info_cache lookup failed for %s: %s", std_no, e)
        return parsed

    # 归档_—统一归档入口，所有端（命令行//用户界面）均通过此方法归档

    def _resolve_archived_pending(self, items: Any) -> None:
        """归档成功（moved>0）后按同一规范键核销 pending_lookup，避免“已归档仍待确认”。"""
        svc = getattr(self._core, "pending_svc", None)
        if svc is None:
            return
        keys: list[str] = []
        for p in items:
            src = getattr(p, "source_path", "") or ""
            if not src or os.path.exists(src):
                continue  # 源文件仍在 = 未真正归档
            base = standard_number_for_item(p, include_prefix=False)
            prefixed = standard_number_for_item(p)
            for key in (base, prefixed):
                if key and key not in keys:
                    keys.append(key)
        if keys:
            svc.resolve_pending_by_numbers(keys, "resolved")

    def _replay_archive_results(
        self,
        items: list[ParsedStdInfo],
        result: dict[str, Any],
        on_result: Any,
    ) -> int:
        """把 `organizer.organize()` 的逐条结果按**输入下标**回放给 `on_result`。

        2026-12-01 Win B0 / BUG-1：`archive_standards()` 此前只接收 `on_result` 却从未调用，
        UI 工作表格状态与汇总因此恒为 0/0（文件实际已移动）。回放契约与已废弃的
        `organize_stream()` 一致：`on_result(输入列表下标, 回执文案)`。

        为什么按源路径/标准号匹配而不是直接按下标：`organizer.organize()` 入口会按
        (代号, 序号, 年份) 去重，`items` 数量可能少于输入，下标不能一一对应。匹配不到的
        输入（多为被去重的重复项）回执「跳过」，保证「每条输入一个回执」——
        UI 侧 `已归档 + 失败 + 跳过 == 输入总数` 才成立。

        返回回放条数；`result` 无逐条结果时返回 0（旧替身/降级路径不虚构回执）。
        """
        entries = [entry for entry in (result.get("items") or []) if isinstance(entry, dict)]
        if not entries:
            return 0
        remaining = list(entries)
        for index, parsed in enumerate(items):
            entry = _pop_archive_entry(remaining, parsed)
            outcome = str((entry or {}).get("outcome", ""))
            on_result(index, _OUTCOME_TO_RECEIPT.get(outcome, ARCHIVE_SKIPPED))
        return len(items)

    def archive_standards(
        self,
        parsed_list: list[ParsedStdInfo] | None = None,
        word_source_root: str | None = None,
        progress_callback: Any = None,
        on_result: Any = None,
        overwrite: bool = False,
        context: NotificationContext | None = None,
        notify: bool = True,
    ) -> dict[str, Any]:
        """统一归档入口：所有端（CLI/Web/WinUI）均通过此方法归档。

        `notify=False`：**抑制本批**的 `archive_complete` 与 `standard_first_registered`
        ——供批量链路（收藏下载 cron 的逐条 `[parsed]` 归档）按运行汇总 1 条通知，
        避免"一标准一条"刷屏（2026-11-29 通知颗粒度 P0，审计 §P0-2）。
        单条/手动路径保持默认 `True`（真正的单事件仍然发）。
        """
        ctx = context or NotificationContext(scope="system")
        items = parsed_list if parsed_list is not None else self._core.parsed_results
        total = len(items)
        # 通知聚合 B1 · E1：**一次归档 = 一个批次**。批次键驱动聚合器走①批次键
        # （`correlation_id × notify_event`）⇒ 本次归档的完成通知收敛为一条（失败明细在载荷）。
        # 若外层有导入上下文（`notification.batch.batch_scope`），则**共用**该次导入的键 ⇒ 与其它阶段合成一条。
        archive_batch_key = ensure_batch_key("arch")
        backfilled = 0
        for i, p in enumerate(items):
            orig = p.std_name
            self._backfill_std_name(p)
            if not orig and p.std_name:
                backfilled += 1
            if progress_callback:
                progress_callback(i + 1, total)
        if backfilled:
            logger.info("archive_standards: 回填 std_name %d/%d 条", backfilled, total)
        started = time.monotonic()
        result = self._core.organizer_svc.organize(items, word_source_root, overwrite=overwrite)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        moved = result.get("moved", 0)
        # BUG-1：逐条回执必须在归档结束后按结构化结果回放（此前 on_result 从未被调用）。
        if on_result:
            replayed = self._replay_archive_results(items, result, on_result)
            logger.debug("archive_standards: 逐条回执 %d/%d 条", replayed, total)
        _EXPIRE_STATUSES = status_dict.ABOLISHED_STATUSES_WITH_EXPIRED
        if moved > 0:
            # 批级汇总：本批新登记标准只发 1 条 `standard_first_registered`（notify=False 时由运行汇总承载）
            register_moved_standards(self._core, items, ctx, _EXPIRE_STATUSES, notify=notify, result=result)
            self._resolve_archived_pending(items)
        if notify:
            # 批级汇总：1 条 `archive_complete`（total/success/failed/失败明细 top3/耗时）
            notify_archive_complete(self._core, items, result, ctx, archive_batch_key, elapsed_ms)
        # B2（HM-01/归档 core Q3）：Web/Win 的入口层已写 ARCHIVE_MOVE 审计；CLI/auto/watch/
        # 收藏链直接调核心时没有 context，此前整条路径无审计。仅在**调用方未提供 context**
        # 时补写一行，避免 Web/Win 重复审计。
        if context is None:
            try:
                from pilotstd.core.audit import write_audit

                write_audit(
                    action="ARCHIVE_MOVE",
                    resource="core://archive",
                    detail={
                        "count": total,
                        "moved": int(result.get("moved", 0) or 0),
                        "failed": int(result.get("failed", 0) or 0),
                        "trigger": "core",
                    },
                )
            # 只有无请求上下文（context is None）的 core 归档路径写这条审计；文件此时已实际移动，写审计失败无法回滚。
            # 因此只告警并照常返回归档统计，缺失的审计记录需从日志人工补查。
            except Exception:
                logger.warning("core archive audit failed", exc_info=True)  # i18n-allow: 内部运维日志
        # 收藏链路逐条归档完成事件由收藏下载任务中的下载完成事件覆盖
        # （收藏链为"下载即归档"一体链路，完成状态处已发送下载完成事件，
        #  本函数为手动/批量归档入口，无用户与记录标识上下文，无法逐条定位用户）
        return cast("dict[str, Any]", result)

    @staticmethod
    def _is_word_or_template(src_path: str) -> bool:
        from ..organizer_service import OrganizerService

        return OrganizerService._is_word_or_template(src_path)

    def target_path(self, parsed: ParsedStdInfo) -> str:
        """归档目标路径（与 organizer 同一 `FileMover` 实现；#9 环终止判据用）。"""
        return self._core.organizer_svc.target_path(parsed)  # type: ignore[no-any-return]

    def archive_watched_file(self, path: str) -> dict[str, Any]:
        """文件监听落盘后的单文件自动归档（#9）。

        主体逻辑在 `_watch_archive`（守 G-010），此处只做委托与依赖注入。
        """
        from ._watch_archive import archive_watched_file

        return archive_watched_file(self, path)

    def organize_skipped_dirs(self, skipped_dirs: list[str], source_root: Optional[str] = None) -> dict[str, Any]:
        """将扫描时跳过的目录原封不动镜像到新库（委托 OrganizerService）。"""
        return self._core.organizer_svc.organize_skipped_dirs(skipped_dirs, source_root)  # type: ignore[no-any-return]

    @staticmethod
    def _resolve_industry_in_path(rel_path: str) -> str:
        from ..organizer_service import OrganizerService

        return OrganizerService._resolve_industry_in_path(rel_path)

    # 归类_回退—归档收尾：将源目录中所有残留文件按目录结构镜像到输出目录
    def organize_fallback(self, source_root: str) -> dict[str, Any]:
        """归档收尾：将源目录中所有残留文件按目录结构镜像到输出目录。"""
        pending_paths = frozenset(p.source_path for p in self._core.pending_list if getattr(p, "source_path", ""))
        return self._core.organizer_svc.organize_fallback(source_root, pending_paths)  # type: ignore[no-any-return]

    def merge_expire_from_source(self, root_dir: str, parsed_list: list[ParsedStdInfo]) -> int:
        """从源目录合并过期标准到「过期作废」目录（委托 OrganizerService）。"""
        return self._core.organizer_svc.merge_expire_from_source(root_dir, parsed_list)  # type: ignore[no-any-return]

    # 归类_—接受文件路径列表，解析后走完整归类_服务归档
    def organize_files(self, file_paths: list[str]) -> dict[str, Any]:
        """接受文件路径列表，解析后走完整 organizer_service 归档。"""
        parsed: list[ParsedStdInfo] = []
        unparsed: list[str] = []
        for path in file_paths:
            if not os.path.isfile(path):
                continue
            info = self._core.parser.parse(os.path.basename(path))
            if info:
                info.source_path = path
                parsed.append(info)
            else:
                unparsed.append(path)
        # 无法解析的文件不会被归档也不会进索引，必须计数告警（D1-1），
        # 否则用户只看到“无有效文件”却不知道是哪个命名不被支持。
        if unparsed:
            logger.warning(
                "归档跳过无法解析的文件 %d 个: %s",
                len(unparsed),
                [os.path.basename(p) for p in unparsed[:10]],
            )  # i18n-allow: 内部运维日志
        if not parsed:
            return {
                "moved": 0,
                "failed": 0,
                "skipped_exists": 0,
                "unparsed": len(unparsed),
                "details": ["无有效文件"],
            }
        result = self.archive_standards(parsed)  # type: ignore[no-any-return]
        result["unparsed"] = len(unparsed)
        return result

    # _—接受文件路径列表，解析后标记废止并走主线归档
    def expire_files(self, file_paths: list[str]) -> dict[str, Any]:
        """接受文件路径列表，解析后标记废止并走主线 organize() 归档。"""
        parsed: list[ParsedStdInfo] = []
        for path in file_paths:
            if not os.path.isfile(path):
                continue
            info = self._core.parser.parse(os.path.basename(path))
            if info:
                info.source_path = path
                info.effect_status = Status.WITHDRAWN.value
                parsed.append(info)
        if not parsed:
            return {"moved": 0, "failed": 0, "details": ["无有效文件"]}
        return self._core.organizer_svc.organize(parsed)  # type: ignore[no-any-return]

    # _—返回文件规范化名称列表
    def normalize_files(self, file_paths: list[str]) -> list[dict[str, Any]]:
        """返回文件规范化名称列表。"""
        from ...core.file_utils import make_standard_filename
        from ...organizer.industry_lookup import get_folder_name

        results: list[dict[str, Any]] = []
        for path in file_paths:
            if not os.path.isfile(path):
                continue
            info = self._core.parser.parse(os.path.basename(path))
            if not info:
                continue
            results.append(
                {
                    "source": path,
                    "logical_code": info.logical_code,
                    "number": info.raw_number or str(info.number),
                    "year": info.year,
                    "normalized": make_standard_filename(
                        logical_code=info.logical_code,
                        number=info.number,
                        year=info.year,
                        std_name=info.std_name,
                        part=info.part,
                        language=info.language,
                        num_prefix=info.num_prefix,
                        num_suffix=info.num_suffix,
                        ext=info.ext,
                        raw_number=info.raw_number or None,
                    ),
                    "folder": get_folder_name(info.logical_code),
                }
            )
        return results

    @staticmethod
    def _make_archive_filename(parsed: ParsedStdInfo) -> str:
        """根据解析后的标准信息生成归档文件名。"""
        from ...core.file_utils import make_standard_filename

        return make_standard_filename(
            logical_code=parsed.logical_code,
            number=parsed.number,
            year=parsed.year,
            std_name=parsed.std_name,
            part=getattr(parsed, "part", None),
            language=getattr(parsed, "language", ""),
            num_prefix=getattr(parsed, "num_prefix", ""),
            num_suffix=getattr(parsed, "num_suffix", ""),
            ext=getattr(parsed, "ext", ".pdf"),
            raw_number=parsed.raw_number or None,
        )

    def normalize_files_stream(
        self,
        parsed_list: list[ParsedStdInfo],
        on_progress: Any = None,
        on_batch: Any = None,
    ) -> list[dict[str, Any]]:
        """流式规范化（线程安全）。"""
        from ...organizer.industry_lookup import get_folder_name

        # 通知聚合 B1 · E1：**一次规范化 = 一个批次**（与归档同款；键随载荷透传，
        # 使本批的完成通知走①批次键收敛成一条，失败明细在 payload.failed_items）。
        # 外层若有导入上下文则共用其键（一次导入的查询/下载/规范化/存档合成一条）。
        normalize_batch_key = ensure_batch_key("norm")
        results: list[dict[str, Any]] = []
        total = len(parsed_list)
        batch: list[tuple[int, ParsedStdInfo, str]] = []
        # P1 批 B-4：异常时把"正在处理的那条"作为失败明细对象（标准号/名称），
        # 否则用户只看到"N 条标准规范化失败"却不知道是哪条。
        current_item: ParsedStdInfo | None = None
        try:
            for i, parsed in enumerate(parsed_list):
                current_item = parsed
                src_path = getattr(parsed, "source_path", "") or ""
                name = self._make_archive_filename(parsed)
                folder = get_folder_name(parsed.logical_code)
                results.append(
                    {
                        "source": src_path,
                        "logical_code": parsed.logical_code,
                        "number": parsed.raw_number or str(parsed.number),
                        "year": parsed.year,
                        "normalized": name,
                        "folder": folder,
                    }
                )
                batch.append((i, parsed, name))
                if on_batch and len(batch) >= 50:
                    on_batch(batch)
                    batch = []
                if on_progress:
                    on_progress(i + 1, total)
        except Exception as e:
            failed_item = build_failed_item(current_item, str(e))
            try:
                if self._core.notification_mgr:
                    self._core.notification_mgr.send_event(
                        "normalize_failed",
                        {"total": total, "error": str(e), "failed_items": [failed_item] if failed_item else []},
                    )
            except Exception as e2:
                logger.warning("规范化失败通知发送失败: %s", e2)
            raise
        if on_batch and batch:
            on_batch(batch)

        try:
            if self._core.notification_mgr:
                self._core.notification_mgr.send_event(
                    "normalize_complete",
                    # 通知聚合 B1-1：失败明细键（4 列口径）。本路径（规范化）当前按"整批一条"发送，
                    # 逐条失败采集见 organize_stream 的 `except` 分支；此处先以空列表满足
                    # G-045 契约（声明的 key 必须由生产者提供），后续细化时改为该分支的真实清单。
                    {
                        "total": total,
                        "success": len(results),
                        "failed": 0,
                        "failed_items": [],
                        "correlation_id": normalize_batch_key,
                    },
                )
        # results 已生成并即将返回，normalize_complete 只是整批规范化完成后的汇总通知；发送异常只告警，不影响结果。
        # 代价是用户漏收整批汇总提醒。
        except Exception as e:
            logger.warning("规范化完成通知发送失败: %s", e)  # i18n-allow: 内部日志

        return results
