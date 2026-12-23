"""P4 合规审查服务：上传→冻结依据→P3 审查→finding→人工复核→报告/事件。"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from pilotstd.legal.repository import now_iso
from pilotstd.llm.service import LlmService

from . import events, p5_read
from . import report as report_mod
from . import repository as repo
from .basis import BasisRetriever
from .constants import (
    FINDING_REVIEW_ACTIONS,
    ITEM_FAILED,
    ITEM_FINDING,
    ITEM_INVALID_OUTPUT,
    ITEM_PENDING,
    ITEM_REVIEWED_OK,
    ITEM_STATES,
    ITEM_UNVERIFIABLE,
    TERMINAL_ITEM_STATES,
)
from .errors import ComplianceError
from .policy_parser import parse_policy
from .reviewer import PROMPT_KEY, PROMPT_VERSION, build_context, build_request, recheck_findings
from .scope import normalize_scope, scope_hash
from .snapshot import freeze_basis, snapshot_set_hash
from .storage import PolicyStorage, safe_basename, sha256_bytes, validate_policy_upload

logger = logging.getLogger(__name__)


class ComplianceService:
    """P4 业务入口；API 仅做鉴权/审计/错误映射，不承载状态机/依据/LLM 逻辑。"""

    def __init__(
        self,
        db: Any,
        *,
        storage_root: str | Path,
        llm_config: dict[str, Any] | None = None,
        llm_service: LlmService | None = None,
        standard_provider: Any = None,
        online_provider: Any = None,
        ocr_config: Any = None,
        ocr_data_dir: str = "",
        now_provider: Any = now_iso,
    ) -> None:
        self._db = db
        self._storage = PolicyStorage(storage_root)
        # 兼容 ConfigManager（真实 API/CLI 默认注入）与普通 dict（测试）；ConfigManager 不可 dict() 展开。
        self._llm_config = dict(llm_config) if isinstance(llm_config, dict) else (llm_config or {})
        self._llm = llm_service or LlmService(db, self._llm_config)
        self._standard_provider = standard_provider
        self._online_provider = online_provider
        # OCR 默认不注入（保持 P4 扫描件 unverifiable）；真实 API/CLI 显式传本机 ocr.* 配置才尝试。
        self._ocr_config = ocr_config
        self._ocr_data_dir = ocr_data_dir
        self._now = now_provider

    def upload_policy(self, filename: str, content: bytes, *, title: str = "") -> dict[str, Any]:
        """校验/去重/解析/落盘/落库；失败也保留文档状态，不造条款。"""
        ext = validate_policy_upload(filename, content)
        sha = sha256_bytes(content)
        existing = repo.get_policy_by_sha(self._db, sha)
        # 同内容重复上传直接复用既有文档，避免重复条款树/审查对象。
        if existing is not None:
            return {**self._policy_summary(existing), "deduplicated": True}
        parsed = parse_policy(filename, content, ocr_config=self._ocr_config, ocr_data_dir=self._ocr_data_dir)
        stored_path = self._storage.save(content, sha, ext)
        now = self._now()
        clauses = [
            {
                "clause_no": c.clause_no,
                "text": c.text,
                "ordinal": c.ordinal,
                "parent_ordinal": c.parent_ordinal,
                "level": c.level,
                "path": c.path or c.clause_no,
                "page_no": c.page_no,
                "text_hash": hashlib.sha256(c.text.encode("utf-8")).hexdigest(),
            }
            for c in parsed.clauses
        ]
        policy_id = repo.create_policy(
            self._db,
            title=(title.strip() or safe_basename(filename)),
            original_filename=safe_basename(filename),
            ext=ext,
            sha256=sha,
            size_bytes=len(content),
            stored_path=stored_path,
            parse_status=parsed.parse_status,
            parse_error=parsed.error_code,
            clauses=clauses,
            now=now,
        )
        return {**self._policy_summary(repo.get_policy(self._db, policy_id)), "deduplicated": False}

    def start_review(
        self,
        policy_document_id: int,
        raw_scope: Any,
        *,
        trigger_type: str = "manual",
        supersedes_review_id: int | None = None,
        run: bool = True,
    ) -> int:
        """为已解析制度创建 review + 每条款 pending item；未解析/0 条款拒绝。"""
        policy = repo.get_policy(self._db, policy_document_id)
        # 缺失制度不能建 review；显式 404 语义。
        if policy is None:
            raise ComplianceError("policy_not_found", status_code=404)
        clauses = repo.list_policy_clauses(self._db, policy_document_id)
        # 解析失败/扫描件/0 条款不允许开审，更不允许后续被标 completed。
        if str(policy["parse_status"]) != "parsed" or not clauses or int(policy["clause_count"] or 0) != len(clauses):
            raise ComplianceError("policy_not_ready_for_review", status_code=409)
        scope = normalize_scope(raw_scope)
        # trigger 只能是三类；手动 API 不能伪造未知触发来源。
        if trigger_type not in ("manual", "basis_outdated", "annual"):
            raise ComplianceError("invalid_trigger_type", status_code=422)
        # supersedes 必须指向同制度旧 review，避免跨制度错挂重审。
        if supersedes_review_id is not None:
            prior = repo.get_review(self._db, supersedes_review_id)
            # 旧 review 必须存在且属于同一制度，避免跨制度错误挂接重审。
            if prior is None or int(prior["policy_document_id"]) != policy_document_id:
                raise ComplianceError("supersedes_review_not_found", status_code=422)
        now = self._now()
        review_id = repo.create_review(
            self._db,
            policy_document_id=policy_document_id,
            scope=scope,
            scope_hash=scope_hash(scope),
            prompt_set_version=f"{PROMPT_KEY}@{PROMPT_VERSION}",
            model_config=self._public_llm_config(),
            trigger_type=trigger_type,
            supersedes_review_id=supersedes_review_id,
            clause_ids=[int(c["id"]) for c in clauses],
            now=now,
        )
        if run:
            self.run_review(review_id)
        return review_id

    def run_review(self, review_id: int, *, now: str | None = None) -> dict[str, Any]:
        """逐条处理非终态 item；任何失败保留非终态，只有全部终态才 completed。"""
        review = repo.get_review(self._db, review_id)
        # 不存在的 review 显式 404，不静默返回空报告。
        if review is None:
            raise ComplianceError("review_not_found", status_code=404)
        # 已标依据过期的旧 review 禁止原地重试；必须新建重审，历史报告不被改写。
        if str(review["basis_outdated_at"] or "") or int(review["needs_rereview"] or 0):
            raise ComplianceError("basis_outdated_review", status_code=409)
        stamp = now or self._now()
        repo.update_review(
            self._db,
            review_id,
            status="running",
            started_at=str(review["started_at"] or stamp),
            updated_at=stamp,
        )
        scope = json.loads(str(review["scope_json"] or "{}"))
        items = repo.list_items(self._db, review_id)
        for item in items:
            # 终态 item 不重跑；避免覆盖既有 finding/人工复核/结论。
            if str(item["state"]) in TERMINAL_ITEM_STATES:
                continue
            attempt = int(item["attempt_count"] or 0) + 1
            repo.update_item(
                self._db,
                int(item["id"]),
                state=ITEM_PENDING,
                verdict="",
                error_code="",
                attempt_count=attempt,
                terminal_at="",
                updated_at=self._now(),
            )
            try:
                self._process_item(review, item, scope, attempt, stamp)
            # 业务短码错误：item=failed 并保留短码，不把异常正文写报告/日志。
            except ComplianceError as exc:
                self._fail_item(int(item["id"]), exc.code, self._now())
            # 单个 item 异常收敛 failed，避免整份 review 崩掉/误标完成。
            except Exception as exc:
                logger.warning(
                    "compliance item failed: review=%s item=%s type=%s", review_id, item["id"], type(exc).__name__
                )
                self._fail_item(int(item["id"]), "p4_internal_error", self._now())
        self._finalize_review(review_id, self._now())
        return report_mod.build_report(self._db, review_id)

    def _process_item(self, review: Any, item: Any, scope: dict[str, Any], attempt: int, now: str) -> None:
        """冻结/复用快照→构建 P3 上下文/请求→调用 LlmService→按 outcome 落 item。"""
        item_id = int(item["id"])
        policy_clause = self._db.fetchone("SELECT * FROM policy_clause WHERE id=?", (int(item["policy_clause_id"]),))
        # 条款必须真实存在；缺条款不能拿空文本去审。
        if policy_clause is None:
            raise ComplianceError("policy_clause_missing", status_code=409)
        snapshots = repo.list_item_snapshots(self._db, item_id)
        # 首次无快照才检索冻结；重试/失败恢复复用同一批快照，保持 basis hash 稳定。
        if not snapshots:
            retriever = BasisRetriever(
                self._db,
                scope=scope,
                now=now,
                standard_provider=self._standard_provider,
                online_provider=self._online_provider,
            )
            candidates = retriever.retrieve(str(policy_clause["text"]))
            snapshots = (
                freeze_basis(
                    self._db,
                    review_id=int(review["id"]),
                    item_id=item_id,
                    policy_clause_id=int(policy_clause["id"]),
                    candidates=candidates,
                    now=now,
                )
                if candidates
                else []
            )
        # 依据不足不能审成 no_issue；只标 unverifiable，不调用模型、不造 finding。
        if not snapshots:
            self._set_item(
                int(item["id"]),
                state=ITEM_UNVERIFIABLE,
                verdict="unverifiable",
                error_code="no_usable_basis",
                terminal_at=now,
            )
            return
        context, _item_hash = build_context(policy_clause, snapshots)
        request = build_request(review, {**item, "id": item_id}, policy_clause, snapshots)
        outcome = self._llm.complete(request, context)
        self._apply_outcome(review, {**item, "id": item_id}, policy_clause, snapshots, outcome, attempt, now)

    def _apply_outcome(
        self,
        review: Any,
        item: Any,
        policy_clause: Any,
        snapshots: list[dict[str, Any]],
        outcome: Any,
        attempt: int,
        now: str,
    ) -> None:
        """P3 outcome 映射：ok/cache_hit 必须看 verdict；失败/非法保留非终态；不存部分 finding。"""
        item_id = int(item["id"])
        review_id = int(review["id"])
        status = str(outcome.status)
        # 只有 ok/cache_hit 且 payload 为对象才进入 verdict 映射；ok 不等于 reviewed_ok。
        if status in ("ok", "cache_hit"):
            payload = outcome.payload
            # payload 非对象不得映射 verdict，避免把坏输出当通过。
            if not isinstance(payload, dict):
                self._set_item(item_id, state=ITEM_INVALID_OUTPUT, verdict="", error_code="p4_payload_missing")
                return
            verdict = str(payload.get("verdict") or "")
            # 三种以外 verdict 一律 invalid_output，不能默认为通过或发现问题。
            if verdict not in ("no_issue", "potential_issue", "unverifiable"):
                self._set_item(item_id, state=ITEM_INVALID_OUTPUT, verdict="", error_code="p4_unsupported_verdict")
                return
            log_id = repo.last_ok_log_id(self._db, review_id, item_id)
            try:
                findings = recheck_findings(
                    payload,
                    review=review,
                    item={**item, "id": item_id},
                    policy_clause=policy_clause,
                    snapshots=snapshots,
                    llm_call_log_id=log_id,
                    now=now,
                )
            # P4 二次核对任一不符：整条 invalid_output，不落部分 findings。
            # 二次核对失败整条 invalid_output，避免落部分/伪造 finding。
            except ComplianceError as exc:
                self._set_item(item_id, state=ITEM_INVALID_OUTPUT, verdict="", error_code=exc.code)
                return
            for finding in findings:
                repo.insert_finding(self._db, finding)
            target = {"no_issue": ITEM_REVIEWED_OK, "potential_issue": ITEM_FINDING, "unverifiable": ITEM_UNVERIFIABLE}[
                verdict
            ]
            self._set_item(item_id, state=target, verdict=verdict, error_code="", terminal_at=now)
            return
        if status == "invalid_output":
            self._set_item(
                item_id, state=ITEM_INVALID_OUTPUT, verdict="", error_code=str(outcome.error_code or "invalid_output")
            )
            return
        # budget/provider/disabled/config_error 等：failed 非终态，可重试；不得变 reviewed_ok。
        self._set_item(item_id, state=ITEM_FAILED, verdict="", error_code=str(outcome.error_code or status))

    def _set_item(self, item_id: int, *, state: str, verdict: str, error_code: str, terminal_at: str = "") -> None:
        """item 状态落库：终态写 terminal_at，非终态清空；状态必须合法。"""
        # 状态必须属于已登记状态机，禁止写入未知值造成报告计数漂移。
        if state not in ITEM_STATES:
            raise ComplianceError("invalid_item_state", status_code=500)
        repo.update_item(
            self._db,
            item_id,
            state=state,
            verdict=verdict,
            error_code=error_code,
            terminal_at=terminal_at if state in TERMINAL_ITEM_STATES else "",
            updated_at=self._now(),
        )

    def _fail_item(self, item_id: int, code: str, now: str) -> None:
        """内部/意外失败统一落 failed（非终态）；只记短码，不吞掉状态。"""
        self._set_item(item_id, state=ITEM_FAILED, verdict="", error_code=code, terminal_at=now)

    def _finalize_review(self, review_id: int, now: str) -> None:
        """汇总 review basis hash/coverage/状态；完成闸门由 report 统一判定。"""
        snaps = self._db.fetchall("SELECT * FROM compliance_basis_snapshot WHERE review_id=? ORDER BY id", (review_id,))
        aggregate = snapshot_set_hash(snaps) if snaps else ""
        repo.update_review(self._db, review_id, basis_snapshot_hash=aggregate, updated_at=now)
        report_mod.refresh_review_status(self._db, review_id, now=now)

    def retry_review(self, review_id: int, *, now: str | None = None) -> dict[str, Any]:
        """仅重跑非终态 item；依据过期旧 review 拒绝，终态不改写；可重试才继续。"""
        review = repo.get_review(self._db, review_id)
        # 不存在显式 404。
        if review is None:
            raise ComplianceError("review_not_found", status_code=404)
        # 旧 review 已 basis_outdated：必须新 review，不能原地把旧 basis 再审成新结论。
        if str(review["basis_outdated_at"] or "") or int(review["needs_rereview"] or 0):
            raise ComplianceError("basis_outdated_review", status_code=409)
        items = repo.list_items(self._db, review_id)
        retryable = [i for i in items if str(i["state"]) in (ITEM_PENDING, ITEM_INVALID_OUTPUT, ITEM_FAILED)]
        # 没有可重试 item 不重复出站，显式 409。
        if not retryable:
            raise ComplianceError("nothing_to_retry", status_code=409)
        for item in retryable:
            repo.update_item(
                self._db,
                int(item["id"]),
                state=ITEM_PENDING,
                verdict="",
                error_code="",
                terminal_at="",
                updated_at=(now or self._now()),
            )
        return self.run_review(review_id, now=now)

    def review_finding(
        self, finding_id: int, action: str, reviewer: str, *, note: str = "", now: str | None = None
    ) -> dict[str, Any]:
        """人工复核：仅 pending→confirmed/rejected/fixed；不改 item 历史状态/引文。"""
        # 动作白名单；拒绝未知动作或自动确认入口。
        if action not in FINDING_REVIEW_ACTIONS:
            raise ComplianceError("invalid_finding_action", status_code=422)
        finding = repo.get_finding(self._db, finding_id)
        # 不存在的 finding 显式 404。
        if finding is None:
            raise ComplianceError("finding_not_found", status_code=404)
        # 只有 pending 可复核；confirmed/rejected/fixed 是终态，不回写/不重复动作。
        if str(finding["review_status"]) != "pending":
            raise ComplianceError("invalid_finding_transition", status_code=409)
        stamp = now or self._now()
        repo.update_finding_review(self._db, finding_id, action=action, reviewer=reviewer, note=note[:2000], now=stamp)
        return report_mod.build_report(self._db, int(finding["review_id"]))

    def get_report(self, review_id: int, *, gold_set: dict[str, Any] | None = None) -> dict[str, Any]:
        """读取报告；无金集质量一律 unverified；不修改状态。"""
        return report_mod.build_report(self._db, review_id, gold_set=gold_set)

    def list_reviews(self, *, limit: int = 50) -> list[dict[str, Any]]:
        """P5 只读历史列表（p5_read 实现）；不改任何状态。"""
        return p5_read.list_reviews(self._db, limit=limit)

    def annual_due_entries(self, *, now: str | None = None) -> list[dict[str, Any]]:
        """P5 年度清单 + 最近 scope 建议；无历史 scope 时 has_scope=false。"""
        return p5_read.annual_due_entries(self._db, now=now or self._now())

    def status(self) -> dict[str, Any]:
        """P5 只读健康（p5_read 实现）；不回显 key/base_url/内部路径。"""
        root = getattr(self._storage, "_root", "")
        return p5_read.build_status(self._llm, self._llm_config, root)

    def reconcile_basis_outdated(self, *, now: str | None = None) -> dict[str, Any]:
        """事件入口：反查快照并标 basis_outdated；不注册调度、不改快照/抓取表。"""
        return events.reconcile_basis_outdated(self._db, now=now or self._now())

    def annual_due(self, *, now: str | None = None) -> list[dict[str, Any]]:
        """年度到期清单；只读，不自动创建/运行。"""
        return events.annual_review_due(self._db, now=now or self._now())

    def create_annual_reviews(self, *, now: str | None = None, run: bool = False) -> dict[str, Any]:
        """为年度到期制度建 pending 新 review（默认不跑 LLM）；不注册调度。"""
        stamp = now or self._now()
        due = events.annual_review_due(self._db, now=stamp)
        created: list[dict[str, Any]] = []
        for entry in due:
            policy = repo.get_policy(self._db, int(entry["policy_document_id"]))
            # 制度已有 parse 成功保证；缺 scope 时用空 scope → 后续依据 scope 匹配会 unverifiable，不假装适用。
            if policy is None:
                continue
            rid = self.start_review(int(policy["id"]), {}, trigger_type="annual", run=run)
            created.append({"policy_document_id": int(policy["id"]), "review_id": rid})
        return {"now": stamp, "due_count": len(due), "created": created}

    def _policy_summary(self, policy: Any) -> dict[str, Any]:
        """上传响应摘要：不含 stored_path/内部 meta。"""
        return {
            "policy_document_id": int(policy["id"]),
            "title": str(policy["title"] or ""),
            "original_filename": str(policy["original_filename"] or ""),
            "file_ext": str(policy["file_ext"] or ""),
            "file_sha256": str(policy["file_sha256"] or ""),
            "parse_status": str(policy["parse_status"] or ""),
            "parse_error": str(policy["parse_error"] or ""),
            "clause_count": int(policy["clause_count"] or 0),
        }

    def _public_llm_config(self) -> dict[str, Any]:
        """仅冻存 P3 公开模型配置，绝不含 llm.api_key 或任何加密/环境值。"""
        cfg = getattr(self._llm, "_cfg", None)
        source = cfg if isinstance(cfg, dict) else self._llm_config
        keys = ("llm.provider", "llm.base_url", "llm.model", "llm.temperature", "llm.max_tokens")
        # ConfigManager 不支持 `in`/迭代；用 get 的 None 判断缺键，避免只读配置时崩。
        if not hasattr(source, "get"):
            return {}
        values = {key: source.get(key) for key in keys if source.get(key) is not None}
        return values
