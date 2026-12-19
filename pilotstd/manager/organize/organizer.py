# 模块：项目/管理器/归类/归类脚本
# 核心归类逻辑—从归类_服务脚本拆分
# 负责便携文档按标准号分类移动、/模板镜像归档、内容去重、索引写入

import logging
import os
import time
from typing import Any, cast

from pilotstd.core.status import Status, normalize_status_for_write

from ...core.config import get_library_root
from ...core.file_utils import (
    hash_file_content,
    safe_move,
    strip_long_path,
)
from ...scan.parser import StandardParser
from ...task.item_status import REASON_FILE_MISSING
from . import persist_ops
from ._utils import _is_word_or_template, _resolve_industry_in_path
from .result_items import (
    OUTCOME_DEDUP,
    OUTCOME_FAILED,
    OUTCOME_MOVED,
    OUTCOME_NO_SOURCE,
    OUTCOME_PENDING_CONFIRM,
    OUTCOME_SKIPPED,
    OUTCOME_WORD_MIRRORED,
    build_failed_payload,
    build_item,
    classify_failure,
    item_number,
)

logger = logging.getLogger(__name__)


class OrganizerCore:
    """归类核心逻辑：PDF移动 + Word镜像 + 内容去重 + 索引写入。"""

    _FALLBACK_SKIP_FILES = frozenset({"Thumbs.db", "sync.ffs_db"})
    _FALLBACK_SKIP_PREFIX = "~$"

    def __init__(
        self,
        cfg: Any,
        file_index: Any,
        dir_builder: Any,
        file_mover: Any,
        db: Any = None,
    ) -> None:
        """初始化归类核心，注入配置、文件索引、目录构建器、文件移动器。"""
        self._cfg = cfg
        self._file_index = file_index
        self._db = db
        self._dir_builder = dir_builder
        self._file_mover = file_mover
        self._std_parser = StandardParser(self._cfg.get("scan.code_mapping", {}))
        self._skipped_source_files: set[str] = set()

    def target_path(self, parsed: Any) -> str:
        """返回单个条目的归档目标路径（不移动、无副作用）。

        与 `organize()` 使用**同一个** `FileMover.normalize_filename`，供 Win 文件监听
        判断「文件是否已在归档目标位置」（#9 环终止判据；2026-12-07）。
        """
        return cast("str", self._file_mover.normalize_filename(parsed))

    # 归类—主入口，遍历_逐条归档，每50条输出进度
    def organize(
        self: Any, parsed_list: list[Any], word_source_root: str | None = None, overwrite: bool = False
    ) -> dict[str, Any]:
        """将已处理的文件移动到分类目录。Word/模板文件按源目录镜像归档。"""
        items = parsed_list
        # 按(_,,)去重，防止同一废止标准重复归档
        seen: set[tuple[str, int, int]] = set()
        dedup_items: list[Any] = []
        for p in items:
            key = (getattr(p, "logical_code", ""), getattr(p, "number", 0), getattr(p, "year", 0))
            if key not in seen:
                seen.add(key)
                dedup_items.append(p)
        if len(dedup_items) < len(items):
            logger.info("organize 入口去重: %d → %d 条（按标准号去重）", len(items), len(dedup_items))
        items = dedup_items
        root = get_library_root(self._cfg)
        mover = self._file_mover
        on_exists = "overwrite" if overwrite else "skip"
        self._ensure_target_dir(root)
        result: dict[str, Any] = {
            "moved": 0,
            "failed": 0,
            "skipped_exists": 0,
            "word_mirrored": 0,
            "skipped_source": 0,
            "conflict_pending": 0,
            "dedup_skipped": 0,
            "details": [],
            # P1 批 B-4：逐条失败明细（archive_failed 的「对象」）。4 列口径与
            # `_builders_batch.build_failed_items_block` 一致；只采集数据，不改变归档控制流。
            "failed_items": [],
            # 颗粒度审计 D-06：结构化逐条结果（API/UI 直接消费，不再反解析 details 字符串）
            "items": [],
        }
        _content_hashes: dict[str, str] = {}
        _org_total, _org_count, _org_t0 = len(items), 0, 0.0
        import time as _time

        for p in items:
            _org_count += 1
            if _org_count == 1:
                _org_t0 = _time.monotonic()
            if _org_count % 50 == 0 or _org_count == _org_total:
                _elapsed = _time.monotonic() - _org_t0 if _org_t0 else 0
                _pct = int(_org_count / _org_total * 100) if _org_total > 0 else 0
                logger.info("归档进度: %d/%d (%d%%) 已耗时 %.0fs", _org_count, _org_total, _pct, _elapsed)
            if getattr(p, "next_action", "") == "pending":
                self._record_item(result, p, OUTCOME_PENDING_CONFIRM, reason="待确认，未归档")
                continue  # 待确认条目跳过归档
            src = getattr(p, "source_path", "")
            if not src or not os.path.isfile(src):
                result["details"].append(f"跳过（无源文件）: {p.get_full_number()}")
                self._record_item(result, p, OUTCOME_NO_SOURCE, reason_code=REASON_FILE_MISSING)
                continue
            item_started = time.monotonic()
            if _is_word_or_template(src):
                self._organize_word_item(p, root, word_source_root, result, on_exists, item_started)
            else:
                self._organize_nonword_item(p, mover, result, _content_hashes, on_exists, item_started)
        self._log_organize_summary(result)
        return result

    def _ensure_target_dir(self, target_root: str) -> None:
        """确保目标目录存在。"""
        os.makedirs(target_root, exist_ok=True)

    def _record_item(
        self,
        result: dict,
        parsed: Any,
        outcome: str,
        *,
        src: str = "",
        dst: str = "",
        reason_code: str = "",
        reason: str = "",
        duration_ms: int = 0,
    ) -> None:
        """采集结构化逐条结果（D-06）；只写 `result["items"]`，不改变控制流。"""
        result.setdefault("items", []).append(
            build_item(
                parsed,
                outcome,
                src=src,
                dst=dst,
                reason_code=reason_code,
                reason=reason,
                duration_ms=duration_ms,
            )
        )

    def _record_failed_item(
        self,
        result: dict,
        parsed: Any,
        error_message: str = "",
        *,
        exc: BaseException | None = None,
        src: str = "",
        dst: str = "",
        duration_ms: int = 0,
    ) -> str:
        """采集一条归档失败明细（D-01：错误类型按真实原因分类，不再恒 unknown）。

        只写 `result["failed_items"]` / `result["items"]`，**不改变归档控制流**；
        `failed_items` 保持 4 列口径（通知构建器契约）+ 扩展机器键（待接线）。
        返回分类后的 `reason_code`（供调用方做阶段统计）。
        """
        code = classify_failure(error_message, exc)
        payload = build_failed_payload(parsed, error_message, number=item_number(parsed), reason_code=code)
        if payload is not None:
            result.setdefault("failed_items", []).append(payload)
        self._record_item(
            result,
            parsed,
            OUTCOME_FAILED,
            src=src,
            dst=dst,
            reason_code=code,
            reason=payload.get("reason", "") if payload else "",
            duration_ms=duration_ms,
        )
        return code

    @staticmethod
    def _elapsed_ms(started: float) -> int:
        """逐条耗时（毫秒）；为 0 表示未测量（保持字段存在，API 契约稳定）。"""
        return int((time.monotonic() - started) * 1000)

    def _organize_word_item(
        self,
        p: Any,
        root: str,
        word_source_root: str | None,
        result: dict,
        on_exists: str,
        item_started: float = 0.0,
    ) -> None:
        """Word 文件归档入口：先算目标路径（分类归档 or 源目录镜像），再交给 `_word_apply`。"""
        src = getattr(p, "source_path", "")
        clean_src = strip_long_path(src)
        ext = os.path.splitext(clean_src)[1]
        parsed = self._std_parser.parse(os.path.basename(clean_src)) if self._std_parser else None
        if parsed and parsed.logical_code and parsed.number > 0 and parsed.year > 0:
            # 有标准号→走分类归档，复用便携文档路径生成，保留原扩展名
            dst = os.path.splitext(self._file_mover.normalize_filename(parsed))[0] + ext
            meta = (parsed.logical_code, parsed.number, parsed.year, parsed.std_name)
        else:
            # 无标准号 → 镜像源目录
            dst = os.path.join(root, self._word_relative(clean_src, word_source_root))
            meta = ("WORD", 0, 0, os.path.basename(clean_src))
        if not dst:
            logger.warning("Word 路径计算失败: %s", src)
            result["failed"] += 1
            result["details"].append(f"Word: 无法计算目标路径: {src}")
            self._record_failed_item(
                result, p, "无法计算目标路径", src=src, duration_ms=self._elapsed_ms(item_started)
            )
            return
        self._word_apply(p, src, dst, meta, result, on_exists, item_started)

    @staticmethod
    def _word_relative(clean_src: str, word_source_root: str | None) -> str:
        """Word 无标准号时的镜像相对路径（有源根按相对路径，否则仅文件名）。"""
        if word_source_root:
            clean_root = strip_long_path(word_source_root)
            if clean_src.startswith(clean_root):
                rel = os.path.relpath(clean_src, clean_root)
            else:
                rel = os.path.basename(clean_src)
        else:
            rel = os.path.basename(clean_src)
        return _resolve_industry_in_path(rel)

    def _word_apply(
        self, p: Any, src: str, dst: str, meta: tuple, result: dict, on_exists: str, item_started: float
    ) -> None:
        """Word 落盘：去重/冲突/移动/索引登记（拆分自入口，守单函数 ≤80 行）。"""
        logical_code, number, year, std_name = meta
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.exists(dst) and on_exists != "overwrite":
                src_hash = hash_file_content(src)
                dst_hash = hash_file_content(dst)
                if src_hash and src_hash == dst_hash:
                    result["dedup_skipped"] = result.get("dedup_skipped", 0) + 1
                    result["skipped_exists"] = result.get("skipped_exists", 0) + 1
                    self._record_item(result, p, OUTCOME_DEDUP, src=src, dst=dst, reason="同名同内容，已存在")
                    return
                self._record_archive_conflict(p, src, dst)
                result["conflict_pending"] = result.get("conflict_pending", 0) + 1
                result["skipped_exists"] = result.get("skipped_exists", 0) + 1
                result["skipped_source"] = result.get("skipped_source", 0) + 1
                self._skipped_source_files.add(strip_long_path(src))
                self._record_item(
                    result, p, OUTCOME_SKIPPED, src=src, dst=dst, reason_code="conflict",
                    reason="同名不同内容，待确认",  # i18n-allow: 归档跳过原因（沿用历史 details 口径）
                )
                return
            safe_move(src, dst, on_exists=on_exists)
            result["moved"] += 1
            result["word_mirrored"] += 1
            result["details"].append(f"Word: {os.path.basename(src)} -> {dst}")
            self._record_item(
                result, p, OUTCOME_WORD_MIRRORED, src=src, dst=dst, duration_ms=self._elapsed_ms(item_started)
            )
            if self._file_index:
                self._file_index.upsert(
                    file_path=dst,
                    logical_code=logical_code,
                    number=number,
                    year=year,
                    std_name=std_name,
                    status=Status.ACTIVE.value,
                )
        except PermissionError as e:
            logger.warning("Word 归档失败(权限不足): %s — 请关闭占用程序后重试", os.path.basename(src))
            result["failed"] += 1
            result["details"].append(f"Word 归档失败(权限不足): {os.path.basename(src)} — 请关闭占用程序后重试")
            self._record_failed_item(
                result, p, str(e), exc=e, src=src, dst=dst, duration_ms=self._elapsed_ms(item_started)
            )
        except OSError as e:
            logger.warning("Word 归档失败: %s - %s", os.path.basename(src), e)
            result["failed"] += 1
            result["details"].append(f"Word 归档失败: {os.path.basename(src)} - {e}")
            self._record_failed_item(
                result, p, str(e), exc=e, src=src, dst=dst, duration_ms=self._elapsed_ms(item_started)
            )

    # _归类__—非文件：哈希去重后移动，更新索引
    def _organize_nonword_item(
        self,
        p: Any,
        mover: Any,
        result: dict,
        content_hashes: dict,
        on_exists: str,
        item_started: float = 0.0,
    ) -> None:
        """非 Word 文件去重 + 移动 + 索引更新。"""
        src = getattr(p, "source_path", "")
        try:
            fhash = hash_file_content(src)
        # 取源文件哈希失败时按无哈希继续：跳过按内容去重，文件可能作为重复件被归档；
        # 目标同名时则落入冲突待确认而不会被去重跳过。
        # 换来一次读取/哈希失败不阻断该文件的归档，代价是去重保护失效。
        except OSError:
            fhash = None
        if fhash and fhash in content_hashes:
            logger.info("内容重复，跳过: %s (已归档为 %s)", os.path.basename(src), content_hashes[fhash])
            result["dedup_skipped"] = result.get("dedup_skipped", 0) + 1
            self._record_item(
                result, p, OUTCOME_DEDUP, src=src, dst=content_hashes[fhash],
                reason="内容重复，已归档", duration_ms=self._elapsed_ms(item_started),
            )
            return
        # 先算目标路径，区分“同名同内容”和“同名不同内容”：同内容跳过；不同内容绝不覆盖。
        dst = mover.normalize_filename(p)
        if on_exists != "overwrite" and os.path.exists(dst):
            if self._nonword_target_exists(p, src, dst, fhash, result, item_started):
                return
        self._nonword_move(p, mover, src, dst, fhash, result, content_hashes, on_exists, item_started)

    def _nonword_target_exists(
        self, p: Any, src: str, dst: str, fhash: Any, result: dict, item_started: float
    ) -> bool:
        """目标已存在：同内容算去重跳过，不同内容进待确认（返回 True = 已处理，不再移动）。"""
        target_hash = hash_file_content(dst)
        if fhash and target_hash and fhash == target_hash:
            result["dedup_skipped"] = result.get("dedup_skipped", 0) + 1
            result["skipped_exists"] = result.get("skipped_exists", 0) + 1
            if self._cfg.get("organize.auto_clean_source", False):
                try:
                    os.remove(src)
                except OSError as e:
                    # i18n-allow: 内部运维日志
                    logger.warning("归档源文件删除失败（源目录将残留重复件）: %s: %s", src, e)
            self._record_item(result, p, OUTCOME_DEDUP, src=src, dst=dst, reason="同名同内容，已存在")
            return True
        self._record_archive_conflict(p, src, dst)
        result["conflict_pending"] = result.get("conflict_pending", 0) + 1
        result["skipped_source"] = result.get("skipped_source", 0) + 1
        self._skipped_source_files.add(src)
        self._record_item(
            result, p, OUTCOME_SKIPPED, src=src, dst=dst, reason_code="conflict", reason="同名不同内容，待确认"
        )
        return True

    def _nonword_move(
        self, p: Any, mover: Any, src: str, dst: str, fhash: Any, result: dict,
        content_hashes: dict, on_exists: str, item_started: float,
    ) -> None:
        """执行移动 + 索引/standard 登记（拆分自入口，守单函数 ≤80 行）。"""
        dst = mover.move_to_code_dir(src, p, on_exists=on_exists)
        if not dst:
            result["failed"] += 1
            self._record_failed_item(
                result,
                p,
                "归档移动失败",  # i18n-allow: 归档失败原因
                src=src,
                duration_ms=self._elapsed_ms(item_started),
            )
            return
        result["moved"] += 1
        result["details"].append(f"{os.path.basename(src)} -> {dst}")
        self._record_item(
            result, p, OUTCOME_MOVED, src=src, dst=dst, duration_ms=self._elapsed_ms(item_started)
        )
        if fhash:
            content_hashes[fhash] = dst
        self._dedup_standard(p, dst)
        if self._file_index:
            # 写入端统一归一（N3，P1-5 §5.4）：`effect_status` 可能来自站点原文/历史数据
            # （如 `未生效`），必须映射为规范数据值再落库，否则批次 12 清洗后仍会再生脏值。
            self._file_index.upsert(
                file_path=dst,
                logical_code=p.logical_code,
                number=p.number,
                year=p.year,
                part=getattr(p, "part", None),
                std_name=p.std_name or "",
                status=normalize_status_for_write(
                    getattr(p, "effect_status", "") or Status.ACTIVE.value
                ),
                raw_number=p.raw_number or "",
            )
        if fhash:
            try:
                file_size = os.path.getsize(dst)
            except OSError:
                file_size = 0
            self._register_standard(p, fhash, file_size)

    # ── 落盘副作用：实现见 `persist_ops.py`（拆出守 G-010）──
    def _record_archive_conflict(self, p: Any, src: str, dst: str) -> None:
        """同名不同内容 → pending_lookup，供待确认页/SQL 统一查看；不移动源文件。"""
        persist_ops.record_archive_conflict(self, p, src, dst)

    def _register_standard(self, parsed: Any, file_hash: str, file_size: int) -> None:
        """归档成功后登记 standards 表（失败不回滚归档结果）。"""
        persist_ops.register_standard(self, parsed, file_hash, file_size)

    def _log_organize_summary(self, result: dict) -> None:
        """输出归类汇总日志 + 失败通知。"""
        persist_ops.log_organize_summary(self, result)

    def _dedup_standard(self, parsed: Any, new_path: str) -> None:
        """去重：同标准号旧路径残留（分类变化导致双份文件）。"""
        persist_ops.dedup_standard(self, parsed, new_path)
