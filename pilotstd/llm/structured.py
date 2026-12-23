"""P3 结构化硬校验：只信校验通过的完整 JSON；任一错误整条 invalid_output。"""

# 约定：
# 一、总则：payload 必须对象；verdict/findings 必填且枚举/相容；findings 每条字段必填；
#    未知字段、错型、空值、ID 不存在/不属于本次请求、引文非逐字子串，均整条拒绝。
# 二、终局词只扫 verdict：quote_*、reason、suggestion 等字段里的“违法”等原文/建议不误杀。
# 三、legal_clause_id=null 仍必须给 basis_snapshot_id 与逐字 quote_legal；不得以 null 绕过快照/引文。
# 四、obligation_missing/procedure_gap 保留枚举，但 P4 未验证前不启用；P3 不据此产出 finding。

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pilotstd.core.status import Status
from pilotstd.legal.normalization import normalize_quote_text

from .models import LlmRequest, ValidationContext, ValidationIssue

REVIEW_SCHEMA = "review_finding_v1"
VERDICTS = frozenset({"no_issue", "potential_issue", "unverifiable"})
ISSUE_TYPES = frozenset({"conflict", "obligation_missing", "outdated_reference", "procedure_gap", "unverifiable"})
P4_DISABLED_ISSUE_TYPES = frozenset({"obligation_missing", "procedure_gap"})
SEVERITIES = frozenset({"low", "medium", "high"})
_TOP_FIELDS = frozenset({"verdict", "findings"})
_FINDING_FIELDS = frozenset(
    {
        "policy_clause_id",
        "legal_clause_id",
        "basis_snapshot_id",
        "issue_type",
        "severity",
        "quote_policy",
        "quote_legal",
        "source_url",
        "reason",
        "suggestion",
        "confidence",
    }
)
_STRING_FIELDS = (
    "policy_clause_id",
    "basis_snapshot_id",
    "quote_policy",
    "quote_legal",
    "source_url",
    "reason",
    "suggestion",
)


def _load_terminal_words() -> frozenset[str]:
    """从资源 JSON 读取终局词表；词表是法律文本匹配数据，不是界面文案。"""
    path = Path(__file__).with_name("prompts") / "terminal_words.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return frozenset(str(word) for word in data.get("words", []))


TERMINAL_WORDS = _load_terminal_words()


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """结构化校验结果；ok=False 时调用方必须整条丢弃并标 invalid_output。"""

    ok: bool
    issues: tuple[ValidationIssue, ...] = ()

    @property
    def error_codes(self) -> tuple[str, ...]:
        """仅错误短码元组（不含字段路径/模型原文），供日志和 P4 错误码。"""
        return tuple(issue.code for issue in self.issues)

    @property
    def first_error(self) -> str:
        """第一个错误码；无错误返回空串（不能拿它当成功标志）。"""
        return self.issues[0].code if self.issues else ""


def _add(issues: list[ValidationIssue], code: str, path: str = "") -> None:
    """追加一个错误；路径只到字段名/索引，不携带模型原文。"""
    issues.append(ValidationIssue(code=code, path=path))


def _nonempty_str(value: Any) -> bool:
    """必填文本：必须是 str 且去空白后非空。"""
    return isinstance(value, str) and bool(value.strip())


def _check_top_level(payload: dict[str, Any], issues: list[ValidationIssue]) -> None:
    """顶层只允许 verdict/findings，缺失必填或多余字段都整条拒绝。"""
    for key in sorted(_TOP_FIELDS):
        # 缺字段不补默认值，让错误显式暴露而不是把缺省当空/无问题。
        if key not in payload:
            _add(issues, "missing_required_field", key)
    for key in sorted(payload):
        # 未授权/未知字段必须拒绝，避免模型夹带绕过硬校验的额外结论。
        if key not in _TOP_FIELDS:
            _add(issues, "unexpected_field", str(key))


def _check_verdict(payload: dict[str, Any], issues: list[ValidationIssue]) -> str:
    """校验 verdict：终局词只在此字段扫描；返回可用的枚举值或空串。"""
    verdict = payload.get("verdict")
    # 非字符串/空值不能当任何合法结论。
    if not _nonempty_str(verdict):
        _add(issues, "invalid_verdict", "verdict")
        return ""
    text = str(verdict)
    # 终局词只扫 verdict；命中后就不再把它当枚举值放行，也不扫描其它字段/原文。
    if any(word in text for word in TERMINAL_WORDS):
        _add(issues, "terminal_word_in_verdict", "verdict")
        return ""
    # verdict 只能是 no_issue/potential_issue/unverifiable；自由文本不是合法结论。
    if text not in VERDICTS:
        _add(issues, "invalid_verdict", "verdict")
        return ""
    return text


def _check_types(finding: dict[str, Any], index: int, issues: list[ValidationIssue]) -> None:
    """逐字段检查必填/类型/空值/枚举/数值范围；缺字段先报 missing，避免重复报类型。"""
    base = f"findings[{index}]"
    for key in sorted(_FINDING_FIELDS):
        # 必填键缺失直接拒绝；legal_clause_id 可 null，但仍必须有该键。
        if key not in finding:
            _add(issues, "missing_required_field", f"{base}.{key}")
    for key in sorted(finding):
        # 未知字段拒绝：不允许模型附带未经 schema 约束的字段。
        if key not in _FINDING_FIELDS:
            _add(issues, "unexpected_field", f"{base}.{key}")
    for key in _STRING_FIELDS:
        if key in finding and not _nonempty_str(finding.get(key)):
            _add(issues, "invalid_field_type", f"{base}.{key}")
    legal_id = finding.get("legal_clause_id")
    # legal_clause_id 可为 null 或非空字符串；其它类型（数字/空串）拒绝。
    if "legal_clause_id" in finding and legal_id is not None and not _nonempty_str(legal_id):
        _add(issues, "invalid_field_type", f"{base}.legal_clause_id")
    if "issue_type" in finding and finding.get("issue_type") not in ISSUE_TYPES:
        _add(issues, "invalid_issue_type", f"{base}.issue_type")
    if "severity" in finding and finding.get("severity") not in SEVERITIES:
        _add(issues, "invalid_severity", f"{base}.severity")
    if "confidence" in finding:
        confidence = finding.get("confidence")
        # bool 是 int 子类，必须单独排除；confidence 只接受 [0,1] 数值。
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            _add(issues, "invalid_field_type", f"{base}.confidence")
        elif not 0.0 <= float(confidence) <= 1.0:
            _add(issues, "confidence_out_of_range", f"{base}.confidence")


def _check_ids_and_quotes(
    finding: dict[str, Any], index: int, req: LlmRequest, context: ValidationContext, issues: list[ValidationIssue]
) -> None:
    """校验 ID 真实/属于本次请求/状态现行/source_url 一致/引文逐字子串。"""
    base = f"findings[{index}]"
    policy_id = finding.get("policy_clause_id")
    # policy_clause_id 必须等于本次真实制度条款 ID，不能引用别的条款或编造。
    if _nonempty_str(policy_id) and policy_id != context.policy_clause.clause_id:
        _add(issues, "policy_clause_not_found", f"{base}.policy_clause_id")
    snapshot_id = finding.get("basis_snapshot_id")
    snapshot = context.basis_snapshots.get(str(snapshot_id)) if isinstance(snapshot_id, str) else None
    # 依据快照必须在本次允许集合内；不在则不再继续拿外部快照校验引文。
    if snapshot is None:
        if "basis_snapshot_id" in finding:
            _add(issues, "basis_snapshot_not_in_request", f"{base}.basis_snapshot_id")
        return
    # 状态必须为现行；P4 依据闸门先过滤，P3 再 fail-closed 一次。
    if snapshot.status_at_review != Status.ACTIVE.value:
        _add(issues, "basis_status_not_current", f"{base}.basis_snapshot_id")
    legal_id = finding.get("legal_clause_id")
    if legal_id is not None:
        # 非 null 的法条 ID 必须真实存在且与快照记录一致；null 也不免除快照/引文义务。
        if isinstance(legal_id, str) and legal_id not in context.known_legal_clause_ids:
            _add(issues, "legal_clause_not_found", f"{base}.legal_clause_id")
        if snapshot.legal_clause_id != legal_id:
            _add(issues, "legal_clause_mismatch", f"{base}.legal_clause_id")
    source_url = finding.get("source_url")
    # 来源 URL 必须与冻结快照一致，不能由模型另给外部链接。
    if _nonempty_str(source_url) and source_url != snapshot.source_url:
        _add(issues, "source_url_mismatch", f"{base}.source_url")
    quote_policy = normalize_quote_text(finding.get("quote_policy"))
    policy_text = normalize_quote_text(context.policy_clause.text)
    # 制度引文必须非空且为制度条款文本的逐字连续子串（只折叠空白，不模糊/不改字）。
    if not quote_policy or quote_policy not in policy_text:
        _add(issues, "quote_policy_not_substring", f"{base}.quote_policy")
    quote_legal = normalize_quote_text(finding.get("quote_legal"))
    legal_text = normalize_quote_text(snapshot.text)
    # 依据引文必须非空且为冻结快照全文的逐字连续子串；legal_clause_id=null 也同样要求。
    if not quote_legal or quote_legal not in legal_text:
        _add(issues, "quote_legal_not_substring", f"{base}.quote_legal")


def _check_finding(
    finding: Any, index: int, req: LlmRequest, context: ValidationContext, issues: list[ValidationIssue]
) -> None:
    """单条 finding 全量校验；类型错误仅报告，不让异常冒泡成成功。"""
    # finding 必须是 JSON 对象，不能是字符串/数组/空值。
    if not isinstance(finding, dict):
        _add(issues, "finding_not_object", f"findings[{index}]")
        return
    _check_types(finding, index, issues)
    _check_ids_and_quotes(finding, index, req, context, issues)


def _check_verdict_compatibility(verdict: str, findings: Any, issues: list[ValidationIssue]) -> None:
    """钉死 verdict 与 findings 的相容性；不满足即整条 invalid_output。"""
    # findings 不是列表时无法判断相容性，类型错误已单独报出，避免再误判为相容。
    if not isinstance(findings, list):
        return
    # no_issue 必须无 finding，避免“通过却带问题”的矛盾结果。
    if verdict == "no_issue" and findings:
        _add(issues, "no_issue_with_findings", "findings")
    # potential_issue 至少一条 finding，零 finding 不能冒充发现问题。
    if verdict == "potential_issue" and not findings:
        _add(issues, "potential_issue_without_findings", "findings")
    # unverifiable 只允许空或全部为 unverifiable 类；不得夹带其它 issue_type。
    if verdict == "unverifiable" and findings:
        for index, finding in enumerate(findings):
            # 非对象 finding 已由逐条校验报错，这里不重复判断 issue_type。
            if isinstance(finding, dict) and finding.get("issue_type") != "unverifiable":
                _add(issues, "unverifiable_finding_type", f"findings[{index}].issue_type")


def validate_structured_output(req: LlmRequest, payload: Any, context: ValidationContext) -> ValidationResult:
    """硬校验入口：任一错误整条丢弃；返回所有错误码/字段路径，不返回部分 findings。"""
    issues: list[ValidationIssue] = []
    # 顶层必须是 JSON 对象；数组/字符串/None 直接非法输出，避免非对象混入校验。
    if not isinstance(payload, dict):
        _add(issues, "response_not_object", "$")
        return ValidationResult(ok=False, issues=tuple(issues))
    # 只支持已登记的 schema；未知 schema 不能被当宽松校验放行。
    if req.response_schema != REVIEW_SCHEMA:
        _add(issues, "unsupported_response_schema", "response_schema")
    _check_top_level(payload, issues)
    verdict = _check_verdict(payload, issues)
    findings = payload.get("findings")
    # findings 必须是列表；不是列表则无法逐条校验，避免把对象/字符串当空 findings 放行。
    if not isinstance(findings, list):
        if "findings" in payload:
            _add(issues, "findings_not_list", "findings")
        return ValidationResult(ok=False, issues=tuple(issues))
    for index, finding in enumerate(findings):
        _check_finding(finding, index, req, context, issues)
    if verdict:
        _check_verdict_compatibility(verdict, findings, issues)
    return ValidationResult(ok=not issues, issues=tuple(issues))
