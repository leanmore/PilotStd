"""合规审查 CLI（无头真实入口）：复用 P4 服务；写操作审计；不接 Win/Web。"""

# 命令约定：
# 一、review 一命令完成上传+审查；0=completed，2=incomplete，1=参数/业务/IO 错误。
# 二、report/finding/retry/annual-due/reconcile-basis/status 与 Web 共享 P4/P5 只读/写语义。
# 三、写操作补 write_audit，只记 ID/hash/动作/数量，不记制度原文/密钥。
# 四、本地 CLI 属操作员入口，不走 HTTP 鉴权；测试 monkeypatch _get_db/_load_config 用临时库。

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pilotstd.compliance.errors import ComplianceError
from pilotstd.compliance.service import ComplianceService


def _get_db() -> Any:
    """默认本机数据库；测试覆盖为临时库，避免碰生产。"""
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    return Database(get_db_path())


def _load_config() -> Any:
    """本机配置（LLM 默认 disabled；不在此处自动启用/联网）。"""
    from pilotstd.core.config import ConfigManager

    return ConfigManager()


def _service(db: Any, cfg: Any) -> ComplianceService:
    """按本机 DB/配置构建 P4 服务；存储根与 Web 一致（DB 所在目录/compliance）。"""
    from pilotstd.core.config import get_db_path

    db_dir = Path(get_db_path()).parent
    # 真实 CLI 传本机 ocr.* 配置（默认云端优先/本地回退）；测试/库调用不传则保持 P4 不触发 OCR。
    return ComplianceService(
        db, storage_root=db_dir / "compliance", llm_config=cfg, ocr_config=cfg, ocr_data_dir=str(db_dir)
    )


def _audit(db: Any, action: str, detail: dict[str, Any]) -> None:
    """本地写操作补审计；仅短 ID/状态，不能写原文/密钥。"""
    from pilotstd.core.audit import write_audit

    write_audit(action, resource="compliance_cli", detail=detail, db=db)


def _scope(args: argparse.Namespace) -> dict[str, Any]:
    """从 --scope-json 或 --scope-file 读取 scope；解析/结构错误上抛短码。"""
    raw = getattr(args, "scope_json", None)
    path = getattr(args, "scope_file", None)
    if path:
        raw = Path(path).read_text(encoding="utf-8")
    # 必须显式提供 scope，不能用空 scope 冒充适用性证据。
    if not raw:
        raise ComplianceError("scope_required", status_code=422)
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise ComplianceError("scope_json_invalid", status_code=422) from exc
    # 结构校验复用 P4 normalize_scope，避免 CLI 另写一套口径。
    from pilotstd.compliance.scope import normalize_scope

    return normalize_scope(parsed)


def _print_json(payload: Any) -> None:
    """JSON 输出不转义中文，便于证据与脚本消费。"""
    print(json.dumps(payload, ensure_ascii=False, sort_keys=False))


def _summary(report: dict[str, Any]) -> dict[str, Any]:
    """CLI 文本/摘要统一从报告取字段，不重新计算业务状态。"""
    review = report.get("review", {})
    coverage = report.get("coverage", {})
    findings = report.get("findings", [])
    return {
        "review_id": review.get("id"),
        "status": review.get("status"),
        "completed": review.get("completed"),
        "basis_outdated": review.get("basis_outdated_at"),
        "coverage": {
            k: coverage.get(k)
            for k in (
                "total_items",
                "reviewed_ok",
                "finding",
                "unverifiable",
                "invalid_output",
                "failed",
                "pending",
                "terminal",
                "incomplete",
            )
        },
        "findings": [
            {"id": f.get("finding_id"), "status": f.get("review_status"), "issue_type": f.get("issue_type")}
            for f in findings
        ],
        "quality": report.get("quality", {}),
    }


def _print_summary(report: dict[str, Any]) -> None:
    """人类可读摘要；明确 completed 只表示流程完整，不代表合规。"""
    s = _summary(report)
    print(f"review #{s['review_id']} status={s['status']} completed={s['completed']}")
    print(f"coverage={json.dumps(s['coverage'], ensure_ascii=False)} findings={len(s['findings'])}")
    print("note: completed means review flow finished; it is NOT a compliance conclusion.")


def _cmd_review(args: argparse.Namespace) -> int:
    """上传+审查一次完成；返回退出码 0/2/1。"""
    db = _get_db()
    try:
        cfg = _load_config()
        svc = _service(db, cfg)
        content = Path(args.file).read_bytes()
        up = svc.upload_policy(Path(args.file).name, content, title=getattr(args, "title", "") or "")
        _audit(
            db,
            "COMPLIANCE_POLICY_UPLOAD",
            {
                "policy_document_id": up["policy_document_id"],
                "sha256": up["file_sha256"],
                "parse_status": up["parse_status"],
            },
        )
        # 解析失败/扫描件不能开审；按业务错误退出 1，避免被脚本当完成。
        if up["parse_status"] != "parsed" or up["clause_count"] < 1:
            print(f"error: policy_not_ready_for_review ({up['parse_status']}:{up['parse_error']})", file=sys.stderr)
            return 1
        scope = _scope(args)
        rid = svc.start_review(up["policy_document_id"], scope, trigger_type="manual", run=True)
        report = svc.get_report(rid)
        _audit(
            db,
            "COMPLIANCE_REVIEW_START",
            {
                "review_id": rid,
                "policy_document_id": up["policy_document_id"],
                "status": report.get("review", {}).get("status"),
            },
        )
        if getattr(args, "format", "text") == "json":
            _print_json(report)
        else:
            _print_summary(report)
        # 2 = 未完成（如 LLM disabled/budget/provider/invalid_output），绝不伪装成功。
        return 0 if report.get("review", {}).get("completed") else 2
    # 失败只输出短码并返回 1，避免把堆栈/响应体/原文展示给操作员。
    except ComplianceError as exc:
        print(f"error: {exc.code}", file=sys.stderr)
        return 1
    # 失败只输出短码并返回 1，避免把堆栈/响应体/原文展示给操作员。
    except OSError as exc:
        print(f"error: file_error ({type(exc).__name__})", file=sys.stderr)
        return 1
    finally:
        db.close()


def _cmd_report(args: argparse.Namespace) -> int:
    """读取报告；不存在/业务错退出 1。"""
    db = _get_db()
    try:
        report = _service(db, _load_config()).get_report(int(args.review_id))
        if getattr(args, "format", "text") == "json":
            _print_json(report)
        else:
            _print_summary(report)
        return 0
    # 失败只输出短码并返回 1，避免把堆栈/响应体/原文展示给操作员。
    except ComplianceError as exc:
        print(f"error: {exc.code}", file=sys.stderr)
        return 1
    finally:
        db.close()


def _cmd_retry(args: argparse.Namespace) -> int:
    """重跑非终态 item；旧 review 依据过期/无 item 可重试时 1；仍按完成态 0/2。"""
    db = _get_db()
    try:
        report = _service(db, _load_config()).retry_review(int(args.review_id))
        _audit(
            db,
            "COMPLIANCE_REVIEW_RETRY",
            {"review_id": int(args.review_id), "status": report.get("review", {}).get("status")},
        )
        if getattr(args, "format", "text") == "json":
            _print_json(report)
        else:
            _print_summary(report)
        return 0 if report.get("review", {}).get("completed") else 2
    # 失败只输出短码并返回 1，避免把堆栈/响应体/原文展示给操作员。
    except ComplianceError as exc:
        print(f"error: {exc.code}", file=sys.stderr)
        return 1
    finally:
        db.close()


def _cmd_finding(args: argparse.Namespace) -> int:
    """人工复核 finding（仅 pending→confirmed/rejected/fixed）；写审计。"""
    db = _get_db()
    try:
        report = _service(db, _load_config()).review_finding(
            int(args.finding_id), args.action, "cli", note=getattr(args, "note", "") or ""
        )
        _audit(
            db,
            "COMPLIANCE_FINDING_REVIEW",
            {
                "finding_id": int(args.finding_id),
                "action": args.action,
                "review_id": report.get("review", {}).get("id"),
            },
        )
        if getattr(args, "format", "text") == "json":
            _print_json(report)
        else:
            _print_summary(report)
        return 0
    # 失败只输出短码并返回 1，避免把堆栈/响应体/原文展示给操作员。
    except ComplianceError as exc:
        print(f"error: {exc.code}", file=sys.stderr)
        return 1
    finally:
        db.close()


def _cmd_annual_due(args: argparse.Namespace) -> int:
    """年度到期清单（只读）；含最近 scope 建议。"""
    db = _get_db()
    try:
        due = _service(db, _load_config()).annual_due_entries()
        if getattr(args, "format", "text") == "json":
            _print_json({"due": due})
        else:
            for item in due:
                print(
                    f"policy={item['policy_document_id']} title={item['title']} reason={item['reason']} "
                    f"last_review={item['last_completed_review_id']} has_scope={item['has_scope']}"
                )
            if not due:
                print("no annual reviews due")
        return 0
    finally:
        db.close()


def _cmd_reconcile(args: argparse.Namespace) -> int:
    """按当前权威事实反查快照标 basis_outdated；不注册调度、不改快照。"""
    db = _get_db()
    try:
        result = _service(db, _load_config()).reconcile_basis_outdated()
        _audit(db, "COMPLIANCE_BASIS_RECONCILE", {"marked_count": result.get("marked_count")})
        if getattr(args, "format", "text") == "json":
            _print_json(result)
        else:
            print(f"marked_reviews={result.get('marked_count')}")
        return 0
    finally:
        db.close()


def _cmd_status(args: argparse.Namespace) -> int:
    """只读健康/就绪（schema/LLM 公开开关/存储）；不回显密钥/路径。"""
    db = _get_db()
    try:
        payload = _service(db, _load_config()).status()
        if getattr(args, "format", "text") == "json":
            _print_json(payload)
        else:
            print(
                f"schema={payload['schema_version']} llm_enabled={payload['llm_enabled']} "
                f"provider={payload['llm_provider']} storage_ready={payload['storage_ready']} "
                f"gold_set={payload['gold_set_status']} scheduler={payload['scheduler_registered']}"
            )
        return 0
    finally:
        db.close()


def register_compliance_subparsers(sub: Any) -> None:
    """注册 compliance 顶层子命令（供 commands/__init__.py 单行调用，守 G-010）。"""
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p = sub.add_parser("compliance", help="法规合规审查（上传/审查/报告/人工复核/年度）")
    csub = p.add_subparsers(dest="compliance_command", required=True)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    review = csub.add_parser("review", help="上传制度并同步审查一次")
    review.add_argument("--file", required=True)
    review.add_argument("--title", default="")
    review.add_argument("--scope-json")
    review.add_argument("--scope-file")
    review.add_argument("--format", choices=["text", "json"], default="text")
    review.set_defaults(func=_cmd_review)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    report = csub.add_parser("report", help="读取审查报告")
    report.add_argument("--review-id", type=int, required=True)
    report.add_argument("--format", choices=["text", "json"], default="text")
    report.set_defaults(func=_cmd_report)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    retry = csub.add_parser("retry", help="重试未完成审查项")
    retry.add_argument("--review-id", type=int, required=True)
    retry.add_argument("--format", choices=["text", "json"], default="text")
    retry.set_defaults(func=_cmd_retry)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    finding = csub.add_parser("finding", help="人工复核 finding（pending→confirmed/rejected/fixed）")
    finding.add_argument("--finding-id", type=int, required=True)
    finding.add_argument("--action", choices=["confirmed", "rejected", "fixed"], required=True)
    finding.add_argument("--note", default="")
    finding.add_argument("--format", choices=["text", "json"], default="text")
    finding.set_defaults(func=_cmd_finding)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    due = csub.add_parser("annual-due", help="年度复核到期清单（只读）")
    due.add_argument("--format", choices=["text", "json"], default="text")
    due.set_defaults(func=_cmd_annual_due)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    reconcile = csub.add_parser("reconcile-basis", help="反查快照并标记依据过期")
    reconcile.add_argument("--format", choices=["text", "json"], default="text")
    reconcile.set_defaults(func=_cmd_reconcile)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    status = csub.add_parser("status", help="合规审查只读健康/就绪")
    status.add_argument("--format", choices=["text", "json"], default="text")
    status.set_defaults(func=_cmd_status)


def cmd_compliance(args: argparse.Namespace) -> int:
    """统一派发：任何未捕获业务错收敛成短码 + 退出 1。"""
    try:
        return int(args.func(args))
    # 失败只输出短码并返回 1，避免把堆栈/响应体/原文展示给操作员。
    except ComplianceError as exc:
        print(f"error: {exc.code}", file=sys.stderr)
        return 1
