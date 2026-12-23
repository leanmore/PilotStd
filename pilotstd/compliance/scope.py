"""审查范围（scope）规范化与适用性匹配；保守：无证据不猜适用。"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .errors import ComplianceError

SCOPE_LIST_FIELDS = ("industry", "region", "enterprise_type", "product", "business")
ADOPTION_BASIS_VALUES = frozenset(
    {"law_reference", "mandatory_standard_reference", "enterprise_declaration", "contract", "enterprise_document"}
)


def _str_list(value: Any) -> list[str]:
    """只接受字符串列表；去空白/去重/保持输入顺序，避免把对象当 scope。"""
    if value is None:
        return []
    # 非列表字段必须拒绝，避免把字符串拆成字符当 scope。
    if not isinstance(value, list):
        raise ComplianceError("scope_invalid", status_code=422)
    result: list[str] = []
    for item in value:
        # 非字符串元素必须拒绝，避免把对象/数字当适用范围。
        if not isinstance(item, str):
            raise ComplianceError("scope_invalid", status_code=422)
        text = item.strip()
        if text and text not in result:
            result.append(text)
    return result


def normalize_scope(raw: Any) -> dict[str, Any]:
    """规范化 scope 并校验 standard_adoptions 的取证字段；返回可 JSON 持久化结构。"""
    # 非对象 scope 必须拒绝，避免空 scope 被误当全部适用。
    if not isinstance(raw, dict):
        raise ComplianceError("scope_invalid", status_code=422)
    result: dict[str, Any] = {field: _str_list(raw.get(field)) for field in SCOPE_LIST_FIELDS}
    adoptions: list[dict[str, str]] = []
    for item in raw.get("standard_adoptions") or []:
        # adoption 项必须是对象，避免隐式采信非法结构。
        if not isinstance(item, dict):
            raise ComplianceError("scope_invalid", status_code=422)
        number = str(item.get("standard_number") or "").strip()
        basis = str(item.get("adoption_basis") or "").strip()
        evidence = str(item.get("adoption_evidence") or "").strip()
        # adoption 三要素缺一不可，避免无证据把推荐标准当强制。
        if not number or not basis or not evidence or basis not in ADOPTION_BASIS_VALUES:
            raise ComplianceError("scope_adoption_invalid", status_code=422)
        adoptions.append({"standard_number": number, "adoption_basis": basis, "adoption_evidence": evidence})
    result["standard_adoptions"] = adoptions
    return result


def scope_hash(scope: dict[str, Any]) -> str:
    """规范 JSON 的 SHA-256，用于 review 复现/幂等比较。"""
    material = json.dumps(scope, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _scope_values(scope: dict[str, Any]) -> set[str]:
    """展平 scope 字段值；空 scope 不放行任何依据。"""
    values: set[str] = set()
    for field in SCOPE_LIST_FIELDS:
        values.update(str(v).strip().lower() for v in scope.get(field, []) if str(v).strip())
    return values


def scope_match(legal_doc: Any, scope: dict[str, Any]) -> bool:
    """法规适用性：applicability_tags 与 scope 值命中，或 jurisdiction 与 region 命中。"""
    values = _scope_values(scope)
    # 无任何 scope 值时不能把“未限定”解释为“全部适用”。
    if not values:
        return False
    raw_tags = legal_doc["applicability_tags_json"] if "applicability_tags_json" in legal_doc.keys() else "[]"
    try:
        tags = json.loads(raw_tags or "[]")
    # tags JSON 损坏按空标签处理，避免坏数据放宽适用性。
    except (TypeError, ValueError):
        tags = []
    tag_set = {str(t).strip().lower() for t in tags if str(t).strip()} if isinstance(tags, list) else set()
    jurisdiction = str(legal_doc["jurisdiction"] or "").strip().lower() if "jurisdiction" in legal_doc.keys() else ""
    region_set = {str(v).strip().lower() for v in scope.get("region", [])}
    return bool((tag_set & values) or (jurisdiction and jurisdiction in region_set))


def find_adoption(scope: dict[str, Any], standard_number: str) -> tuple[str, str]:
    """取该标准号的采标/引用证据；无匹配返回空串（不得默认强制）。"""
    compact = _compact_standard(standard_number)
    for item in scope.get("standard_adoptions", []):
        if _compact_standard(item.get("standard_number", "")) == compact:
            return str(item.get("adoption_basis", "")), str(item.get("adoption_evidence", ""))
    return "", ""


def _compact_standard(value: str) -> str:
    """标准号比较去空白/大写；不改变展示号。"""
    return "".join(str(value or "").split()).upper()
