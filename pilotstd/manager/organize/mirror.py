# 模块：项目/管理器/归类/镜像兜底脚本
"""跳过目录/兜底镜像（归档管道 v2：收窄 + 去重 + 隔离 + 外部循环切断）。

## A 收窄（只镜像规则跳过的文件）

只有命中 scan 设置的文件才允许镜像：目录名在 `scan.skip_folders`、文件名命中
`scan.exclude_patterns`、扩展名不在 `scan.extensions`（规则一律从 settings 读，不写死）。
受支持扩展名但解析失败/归档失败的文件**不再**兜底镜像，留在 inbox。`organize_skipped_dirs`
与 `organize_fallback` 共用同一判定与落盘/登记链路，前者逐文件镜像（保留相对目录），
不再整目录 `shutil.move` 后无登记。规则/路径纯函数见 `mirror_helpers.py`（G-010 拆分）。

## B 去重/隔离

镜像前按内容指纹（`hash_file_content`，全项目统一）查标准索引 `file_index.file_hash`、
资料索引 `doc_index.sha256` 与本批次集合。命中 → 源文件移入隔离区，写审计
`QUARANTINE_DUP`（detail 含 `dup_of=<已有路径>`），不重复写库。

## D4/D8

镜像成功必须登记 `doc_index`（source=fallback，reason=命中的规则）；登记失败把文件
移回 inbox 并记 ERROR（不留半状态）。`inbox/_external` 是终态：两处扫描都跳过；
自身写入前 `mark_self_write` 加速 watcher；目标已有持久 `SENT_TO_INBOX` 审计则不再镜像回来。
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from ...core.config import get_data_dir, get_library_root
from ...core.file_utils import ensure_long_path, hash_file_content, safe_move, strip_long_path
from ...core.registration_validity import find_live_duplicate
from ...core.time_utils import iso_now, now
from ...monitor.external_writes import (
    clear_self_write,
    is_external_inbox,
    mark_self_write,
    was_sent_to_inbox,
)
from ...monitor.file_registration import FileRegistrationService
from ._utils import _resolve_industry_in_path
from .mirror_helpers import (
    REASON_SKIP_FOLDER,
    check_path_traversal,
    fallback_rel_dir,
    resolve_skipped_relative,
    rule_for,
    rules_snapshot,
    safe_rel,
    skipped_rel_dir,
    unique_dst,
)

logger = logging.getLogger(__name__)

# 资料登记契约（doc_index）：镜像来源统一 fallback（含跳过目录）；reason 为命中规则。
SOURCE_FALLBACK = "fallback"
# 重复内容隔离的审计 action（detail 里带 dup_of，供对账/人工查看）。
QUARANTINE_ACTION = "QUARANTINE_DUP"


class OrganizerMirror:
    """跳过目录镜像 + 兜底归档（组合注入到 OrganizerService）。"""

    def __init__(
        self,
        cfg: Any,
        fallback_skip_files: frozenset[str] | None = None,
        fallback_skip_prefix: str = "~$",
        *,
        db: Any = None,
        quarantine_dir: str | None = None,
    ):
        self._cfg = cfg
        self._FALLBACK_SKIP_FILES = (
            fallback_skip_files
            if fallback_skip_files is not None
            else frozenset({".DS_Store", "Thumbs.db", "sync.ffs_db"})
        )
        self._FALLBACK_SKIP_PREFIX = fallback_skip_prefix
        self._skipped_source_files: set[str] = set()
        self._db = db
        self._quarantine_dir = str(quarantine_dir) if quarantine_dir else ""
        self._library_root = ""
        self._registration: FileRegistrationService | None = None
        self._batch_hashes: dict[str, str] = {}
        self._handled_sources: set[str] = set()
        self._self_writes: list[str] = []
        self._skipped_stage_ran = False

    # ── 入口 1：跳过目录（逐文件镜像 + 登记）─────────────

    def organize_skipped_dirs(self, skipped_dirs: list[str], source_root: str | None = None) -> dict[str, Any]:
        """将扫描时跳过的目录逐文件镜像到库内并登记 doc_index（登记失败补偿回 inbox）。"""
        result = self._empty_result()
        root = get_library_root(self._cfg)
        self._begin_run(root=root, keep_handled=False)
        self._skipped_stage_ran = True
        rules = rules_snapshot(self._cfg)
        clean_root = strip_long_path(source_root) if source_root else ""
        for src_dir in skipped_dirs:
            self._mirror_skipped_dir(src_dir, clean_root, root, rules, result)
        self._log_mirror_summary("跳过目录镜像", result)
        return result

    def _mirror_skipped_dir(
        self, src_dir: str, clean_root: str, root: str, rules: dict[str, Any], result: dict
    ) -> None:
        """遍历一个跳过目录：命中的文件逐文件走统一镜像链路（reason 固定 skip_folder）。"""
        if not src_dir or not os.path.isdir(src_dir):
            return
        if is_external_inbox(src_dir):
            result["skipped_external"] += 1
            return
        for dirpath, dirnames, filenames in os.walk(src_dir):
            dirnames[:] = [d for d in dirnames if not is_external_inbox(os.path.join(dirpath, d))]
            rel_dir = skipped_rel_dir(src_dir, dirpath, clean_root)
            for fname in filenames:
                src = os.path.join(dirpath, fname)
                self._mirror_candidate(src, rel_dir, REASON_SKIP_FOLDER, root, rules, result, handled=True)

    # ── 入口 2：兜底（只镜像规则跳过的残留文件）──────────

    def organize_fallback(self, source_root: str, pending_paths: frozenset[Any] = frozenset()) -> dict[str, Any]:
        """归档收尾：只把 settings 规则跳过的残留文件镜像进库；其余（解析/归档失败）留 inbox。"""
        source_root = ensure_long_path(source_root)
        clean_root = strip_long_path(source_root)
        result = self._empty_result()
        root = get_library_root(self._cfg)
        # 仅当同轮跳过目录阶段真的跑过时才继承其 handled 集，避免上一轮残留误跳过。
        keep_handled = self._skipped_stage_ran
        self._skipped_stage_ran = False
        self._begin_run(root=root, keep_handled=keep_handled)
        if is_external_inbox(clean_root):
            result["skipped_external"] += 1
            logger.info("兜底镜像跳过 _external 终态目录: %s", clean_root)  # i18n-allow: 内部日志
            return result
        rules = rules_snapshot(self._cfg)
        try:
            for dirpath, dirnames, filenames in os.walk(source_root):
                dirnames[:] = [d for d in dirnames if not is_external_inbox(os.path.join(dirpath, d))]
                rel_dir = fallback_rel_dir(dirpath, clean_root)
                for fname in filenames:
                    self._mirror_candidate(
                        os.path.join(dirpath, fname), rel_dir, None, root, rules, result, pending_paths
                    )
        finally:
            self._handled_sources = set()
        self._log_mirror_summary("兜底镜像完成", result)
        return result

    # ── 统一候选判定 + 落盘/登记/隔离 ─────────────────────

    def _mirror_candidate(
        self,
        src: str,
        rel_dir: str,
        rule: str | None,
        root: str,
        rules: dict[str, Any],
        result: dict,
        pending_paths: frozenset[Any] = frozenset(),
        *,
        handled: bool = False,
    ) -> None:
        """单个文件的判定：系统文件/待确认/已处理/_external → 跳过；命中规则才镜像。"""
        fname = os.path.basename(src)
        if is_external_inbox(src):
            result["skipped_external"] += 1
            return
        if fname in self._FALLBACK_SKIP_FILES or fname.startswith(self._FALLBACK_SKIP_PREFIX):
            result["skipped"] += 1
            return
        clean_src = strip_long_path(src)
        if src in pending_paths or clean_src in pending_paths:
            result["skipped_pending"] += 1
            return
        if clean_src in self._skipped_source_files:
            result["skipped_by_organize"] += 1
            return
        if clean_src in self._handled_sources:
            result["skipped_handled"] += 1
            return
        if handled:
            self._handled_sources.add(clean_src)
        rel = os.path.join(rel_dir, fname) if rel_dir else fname
        effective_rule = rule or rule_for(rel, fname, rules)
        if not effective_rule:
            result["skipped_unmatched"] += 1
            return
        self._mirror_one(src, rel, effective_rule, root, result)

    def _mirror_one(self, src: str, rel: str, rule: str, root: str, result: dict) -> None:
        """哈希去重 → 隔离重复内容 → 先落盘后登记（失败补偿）。"""
        content_hash = hash_file_content(src)
        if not content_hash:
            self._fail(result, f"镜像失败(无法读取内容): {rel}")  # i18n-allow: 内部日志
            return
        dst = os.path.join(root, _resolve_industry_in_path(rel))
        if not check_path_traversal(dst, root):
            self._fail(result, f"镜像被拒绝(路径越界): {rel}")  # i18n-allow: 内部日志
            return
        duplicate = ""
        if os.path.isfile(dst) and hash_file_content(dst) == content_hash:
            duplicate = dst
        else:
            duplicate = self._find_duplicate(content_hash)
        if duplicate:
            self._quarantine_duplicate(src, rel, content_hash, duplicate, rule, result)
            return
        if self._sent_to_inbox_before(dst):
            result["skipped_sent"] += 1
            result["details"].append(f"跳过(目标曾送回inbox): {rel}")  # i18n-allow: 内部日志
            return
        self._move_and_register(src, unique_dst(dst), rel, content_hash, rule, result)

    def _move_and_register(self, src: str, dst: str, rel: str, content_hash: str, rule: str, result: dict) -> None:
        """落盘（标记自写）→ 登记 doc_index；登记失败回滚到 inbox。"""
        mark_self_write(dst)
        self._self_writes.append(str(dst))
        try:
            moved = safe_move(src, dst, on_exists="skip")
        except OSError as exc:
            logger.error("兜底镜像移动失败: %s -> %s: %s", src, dst, exc)  # i18n-allow: 内部日志
            result["failed"] += 1
            result["details"].append(f"兜底镜像失败: {os.path.basename(src)} - {exc}")  # i18n-allow
            return
        if not moved:
            result["skipped"] += 1
            result["details"].append(f"跳过(目标已存在): {rel}")  # i18n-allow: 内部日志
            return
        if not self._register_doc(dst, content_hash, rule, src, result):
            return
        self._batch_hashes[content_hash] = dst
        result["moved"] += 1
        result["registered"] += 1
        result["details"].append(f"镜像: {rel} -> {dst}")  # i18n-allow: 内部日志

    # ── 去重 / 隔离 ──────────────────────────────────────

    def _find_duplicate(self, content_hash: str) -> str:
        """同 hash 是否已在标准索引 / doc_index / 本批次（返回已有路径，空串=新内容）。"""
        if content_hash in self._batch_hashes:
            return self._batch_hashes[content_hash]
        if self._db is None:
            return ""
        row = find_live_duplicate(self._db, content_hash)
        if row:
            return str(row.get("file_path") or row.get("path") or "")
        return ""

    def _quarantine_duplicate(
        self, src: str, rel: str, content_hash: str, dup_of: str, rule: str, result: dict
    ) -> None:
        """重复内容 → 移隔离区（不在会被兜底扫到的位置）+ 审计记 dup_of。"""
        configured = self._quarantine_dir or self._cfg.get("storage.quarantine_dir", "")
        base = configured.strip() if isinstance(configured, str) and configured.strip() else ""
        qroot = base or os.path.join(get_data_dir(), "_quarantine")
        qdst = unique_dst(os.path.join(qroot, now().strftime("%Y-%m-%d"), safe_rel(rel)))
        try:
            parent = os.path.dirname(qdst)
            if parent:
                os.makedirs(parent, exist_ok=True)
            if not safe_move(src, qdst, on_exists="skip"):
                self._fail(result, f"重复内容隔离失败(目标已存在): {rel}")  # i18n-allow
                return
        except OSError as exc:
            logger.error("重复内容隔离失败: %s -> %s: %s", src, qdst, exc)  # i18n-allow: 内部日志
            self._fail(result, f"重复内容隔离失败: {os.path.basename(src)} - {exc}")  # i18n-allow
            return
        result["skipped_dup"] += 1
        result["quarantined"] += 1
        self._batch_hashes.setdefault(content_hash, dup_of)
        result["details"].append(f"重复内容隔离: {rel} dup_of={dup_of}")  # i18n-allow: 内部日志
        self._record_quarantine(src, qdst, content_hash, dup_of, rule)

    def _record_quarantine(self, src: str, qdst: str, content_hash: str, dup_of: str, rule: str) -> None:
        """把重复隔离写入审计（持久记录，重启后可核对 dup_of/隔离路径）。"""
        if self._db is None:
            return
        detail = {
            "dup_of": dup_of,
            "quarantined_path": qdst,
            "source_path": src,
            "sha256": content_hash,
            "rule": rule,
        }
        try:
            self._db.execute(
                "INSERT INTO audit_logs(action, resource, detail, timestamp) VALUES (?, ?, ?, ?)",
                (QUARANTINE_ACTION, strip_long_path(src), json.dumps(detail, ensure_ascii=False), iso_now()),
            )
        # 重复文件此时已实际移入隔离区，写隔离审计失败无法回滚文件移动，因此只告警并继续统计。
        # 代价是 audit_logs 缺这条 dup_of/隔离路径记录，重启后无法凭库核对，需要从 warning 日志人工补查。
        except Exception as exc:
            logger.warning("隔离审计写入失败: %s (%s)", src, exc)  # i18n-allow: 内部日志

    # ── D4：登记 + 失败补偿 ───────────────────────────────

    def _register_doc(self, dst: str, content_hash: str, rule: str, src: str, result: dict) -> bool:
        """登记 doc_index；失败 → 回滚文件到 inbox + 清可能写入的行 + ERROR。"""
        if self._db is None:
            self._rollback_registration(dst, src, result, RuntimeError("db not injected"))
            return False
        try:
            if self._registration is None:
                self._registration = FileRegistrationService(self._db, library_root=self._library_root)
            self._registration.register_doc(
                path=dst,
                sha256=content_hash,
                size=os.path.getsize(dst),
                source=SOURCE_FALLBACK,
                reason=rule,
            )
            return True
        except Exception as exc:
            self._rollback_registration(dst, src, result, exc)
            return False

    def _rollback_registration(self, dst: str, src: str, result: dict, exc: BaseException) -> None:
        """登记失败补偿：删半状态行 → 把文件移回 inbox → 记 ERROR（移动失败也留 ERROR）。"""
        logger.error("doc_index 登记失败，回滚镜像: %s -> %s: %s", dst, src, exc)  # i18n-allow: 内部日志
        try:
            if self._db is not None:
                self._db.execute("DELETE FROM doc_index WHERE path=?", (dst,))
        # 登记失败的回滚先删 doc_index 的 dst 行，删除失败只记 ERROR 仍继续把文件移回源处。
        # 这样库内可能残留指向已不在库内路径的幽灵登记，需后续对账清理。
        except Exception as cleanup_exc:
            logger.error("回滚清理 doc_index 失败: %s (%s)", dst, cleanup_exc)  # i18n-allow: 内部日志
        try:
            if os.path.isfile(dst):
                safe_move(dst, src, on_exists="overwrite")
        except OSError as move_exc:
            logger.error(  # i18n-allow: 内部日志
                "回滚移动失败（文件留在库内，需人工处理）: %s -> %s: %s", dst, src, move_exc
            )
        result["failed"] += 1
        result["details"].append(f"登记失败已回滚: {os.path.basename(src)}")  # i18n-allow: 内部日志

    # ── D8：持久 sent 审计 / 每轮起步 ────────────────────

    def _sent_to_inbox_before(self, dst: str) -> bool:
        """目标路径是否有持久 SENT_TO_INBOX 审计（跨重启）→ 不再镜像回来。"""
        if self._db is None:
            return False
        try:
            return bool(was_sent_to_inbox(self._db, dst))
        except Exception as exc:
            logger.warning("读取送回审计失败（本次不阻止镜像）: %s (%s)", dst, exc)  # i18n-allow
            return False

    def _begin_run(self, *, root: str, keep_handled: bool) -> None:
        """每轮镜像起步：刷新库根/批次哈希/登记器，清理上一轮自写标记（只作加速）。"""
        self._library_root = root
        self._batch_hashes = {}
        self._registration = None
        if not keep_handled:
            self._handled_sources = set()
        for path in self._self_writes:
            clear_self_write(path)
        self._self_writes = []

    # ── 结果/日志 ─────────────────────────────────────────

    @staticmethod
    def _empty_result() -> dict[str, Any]:
        """镜像结果计数骨架（收窄/去重/隔离/外部计数；details 收集可读原因）。"""
        result: dict[str, Any] = {key: 0 for key in _RESULT_KEYS}
        result["details"] = []
        return result

    @staticmethod
    def _fail(result: dict, message: str) -> None:
        """记一条失败（含 detail）。"""
        result["failed"] += 1
        result["details"].append(message)

    @staticmethod
    def _log_mirror_summary(title: str, result: dict) -> None:
        """统一镜像汇总日志（moved/dup/quarantine/failed 必须可见）。"""
        counts = ", ".join(f"{key}={result[key]}" for key in _RESULT_KEYS)
        logger.info("%s: %s", title, counts)  # i18n-allow: 内部日志

    # ── 旧接口保留（仍被外部测试引用）────────────────────

    def _resolve_skipped_relative(self, src_dir: str, root: str, source_root: str | None) -> tuple[str | None, str]:
        """旧接口：路径清理 + relpath 计算 + 行业路径替换（实现在 mirror_helpers）。"""
        return resolve_skipped_relative(src_dir, root, source_root)

    def _check_path_traversal(self, dst: str, root: str, src: str = "") -> bool:
        """旧接口：目标路径越界校验（src 参数保留旧签名；失败记 ERROR）。"""
        if not check_path_traversal(dst, root):
            logger.error("路径越界被拒绝: %s", dst)
            return False
        return True


_RESULT_KEYS = (
    "moved",
    "failed",
    "skipped",
    "skipped_by_organize",
    "skipped_pending",
    "skipped_handled",
    "skipped_unmatched",
    "skipped_external",
    "skipped_sent",
    "skipped_dup",
    "quarantined",
    "registered",
)
