"""SAMR local_path 批次辅助：本地官方文件解析、凭证/哈希校验与同路径入库。"""

# 约定：
# 一、local_path 条目必须带官方 gov.cn URL（凭证）与标题；文件哈希可与 manifest 固定值校验。
# 二、读取本地官方文件写 legal_source_snapshot（method=LOCAL/http_status=0/fetch_mode=local_file）。
# 三、DOCX/PDF/HTML 复用既有条款解析；坏档/未知类型返回显式失败，不伪造正文。
# 四、落库复用 SamrAdapter._persist_collected：待确认状态、条款、detail/list 见证与 URL 批次一致。

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
from datetime import date
from pathlib import Path
from typing import Any, Mapping, cast

from bs4 import BeautifulSoup

from pilotstd.core.status import Status

from ..docx_clauses import DocxParseError, clauses_text_hash, parse_docx_clauses, parse_text_clauses
from ..flk_client import ResponseEvent
from ..models import LegalDocumentRecord, ParsedClause
from ..repository import now_iso, record_snapshot
from .base import SourceError, SourceResult

logger = logging.getLogger(__name__)

_DOC_TYPE_RULES = "部门规章"  # i18n-allow: 法规域 doc_type 规范值
_DOC_TYPE_NORMATIVE = "部门规范性文件"  # i18n-allow: 法规域 doc_type 规范值


def manifest_date(value: Any, field: str) -> str:
    """校验 manifest 日期为 YYYY-MM-DD；非法日期拒绝，不猜。"""
    text = str(value or "").strip()
    # 未给日期时保留空值（由窗口逻辑显式 skipped），不能猜日期。
    if not text:
        return ""
    # 非 ISO 日期格式必须拒绝，避免把错误日期写进事实字段。
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise SourceError(f"manifest {field} must be YYYY-MM-DD")
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise SourceError(f"manifest {field} invalid: {text}") from exc
    return text


def local_clauses(adapter: Any, path: Path, data: bytes) -> tuple[list[ParsedClause], str]:
    """解析本地官方文件（DOCX/PDF/HTML）为条款；坏档或未知类型显式失败。"""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        try:
            clauses = parse_docx_clauses(data)
        # 坏 DOCX 统一转解析失败，避免把库异常当成功正文。
        except DocxParseError as exc:
            return [], f"local docx parse failed: {exc}"
        return (clauses, "" if clauses else "no clauses parsed from local docx")
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            lines: list[str] = []
            for page in reader.pages:
                text = page.extract_text() or ""
                lines.extend(text.splitlines())
        # PDF 是外部输入，库异常类型不统一；统一转解析失败，避免伪造正文。
        except Exception as exc:  # noqa: BLE001 — 外部 PDF 异常统一转失败
            logger.warning("SAMR local pdf parse failed: %s", exc)
            return [], f"local pdf parse failed: {type(exc).__name__}"
        clauses = parse_text_clauses(lines)
        return (clauses, "" if clauses else "no clauses parsed from local pdf")
    if suffix in (".html", ".htm"):
        soup = BeautifulSoup(data.decode("utf-8", errors="replace"), "lxml")
        clauses = parse_text_clauses(adapter._content_lines(soup))  # noqa: SLF001
        return (clauses, "" if clauses else "no clauses parsed from local html")
    return [], f"unsupported local file suffix: {suffix or '(none)'}"


def local_snapshot(adapter: Any, row: Mapping[str, Any], url: str, path: Path, local_sha: str, stamp: str) -> None:
    """本地官方文件读取留痕：不占 HTTP 预算，记录本地路径/凭证/哈希。"""
    record_snapshot(
        adapter._db,  # noqa: SLF001
        ResponseEvent(
            source_site=adapter.source_site,
            request_url=url,
            method="LOCAL",
            request_params_json=json.dumps(
                {
                    "local_path": str(path),
                    "credential_url": url,
                    "batch_id": str(row.get("batch_id") or ""),
                    "operator": str(row.get("operator") or ""),
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
            response_sha256=local_sha,
            http_status=0,
            fetch_mode="local_file",
        ),
        fetched_at=stamp,
    )


def local_record(
    adapter: Any,
    row: Mapping[str, Any],
    *,
    path: Path,
    url: str,
    title: str,
    source_doc_id: str,
    local_sha: str,
    publish_date: str,
    clauses: list[ParsedClause],
) -> tuple[LegalDocumentRecord, str, str]:
    """由 manifest 元数据与本地正文构造待入库记录；不在此写库。"""
    default_doc_type = _DOC_TYPE_RULES if adapter.kind == "rules" else _DOC_TYPE_NORMATIVE
    doc_type = str(row.get("doc_type") or default_doc_type)
    # manifest 指定 doc_type 只允许法规域两个规范值，避免把本地文件误标为其它类型。
    if doc_type not in (_DOC_TYPE_RULES, _DOC_TYPE_NORMATIVE):
        raise SourceError(f"invalid manifest doc_type: {doc_type}")
    doc_no = str(row.get("doc_no") or "")
    authority = str(row.get("issuing_authority") or adapter._issuer(doc_no, adapter.kind))  # noqa: SLF001
    effective_date = manifest_date(row.get("effective_date"), "effective_date")
    content_hash = clauses_text_hash(clauses) if clauses else ""
    meta_payload = {
        "column_key": adapter.source_site,
        "column_label": adapter._label,  # noqa: SLF001
        "kind": adapter.kind,
        "doc_no_raw": doc_no,
        "pub_date_raw": str(row.get("publish_date") or ""),
        "attachments": list(row.get("attachments") or []),
        "raw_source": "local_file",
        "local_path": str(path),
        "local_file_sha256": local_sha,
        "credential_url": url,
        "batch_id": str(row.get("batch_id") or ""),
        "operator": str(row.get("operator") or ""),
        "manifest_sha256": str(row.get("manifest_sha256") or ""),
        "status_note": "local official file; SAMR status not machine-readable; pending until official evidence",
    }
    rec = LegalDocumentRecord(
        source_site=adapter.source_site,
        source_doc_id=source_doc_id,
        title=title,
        doc_type=doc_type,
        issuing_authority=authority,
        publish_date=publish_date,
        effective_date=effective_date,
        validity_status=Status.PENDING.value,
        raw_status_code="",
        source_url=url,
        flfg_code_id="",
        doc_no=doc_no,
        jurisdiction="",
        applicability_tags_json="[]",
        content_hash=content_hash,
        raw_file_sha256=local_sha,
        content_status="parsed" if clauses else "unparsed",
        evidence_level="L1",
        meta_json=json.dumps(meta_payload, ensure_ascii=False),
    )
    evidence = (
        f"local official file sha256={local_sha}; credential_url={url}; "
        f"column={adapter._label}; status not machine-readable"  # noqa: SLF001
    )
    return rec, content_hash, evidence


def collect_local(
    adapter: Any,
    row: Mapping[str, Any],
    local_path: str,
    *,
    window_start: str,
    window_end: str,
    now: str,
) -> SourceResult:
    """本地官方文件批次：校验凭证/哈希，留 snapshot，走同一解析/条款/待确认入库路径。"""
    source_doc_id = str(row.get("source_doc_id") or "")
    url = str(row.get("url") or "")
    title = str(row.get("title") or "").strip()
    # 本地批次必须有来源凭证与官方标题，不能靠文件名或目录猜文档。
    if not source_doc_id or not url or not title:
        raise SourceError("local_path entry requires source_doc_id, title and official url")
    publish_date = manifest_date(row.get("publish_date"), "publish_date")
    if window_start or window_end:
        skipped = adapter._window_skip(source_doc_id, publish_date, window_start, window_end)  # noqa: SLF001
        # 增量窗口外的本地文件也必须 skipped，不能借批次绕过日期口径。
        if skipped is not None:
            return cast(SourceResult, skipped)
    path = Path(local_path)
    # 本地文件必须真实存在；不存在时报错，不能悄悄当空正文。
    if not path.is_file():
        raise SourceError(f"local_path not found: {local_path}")
    data = path.read_bytes()
    stamp = now or now_iso()
    local_sha = hashlib.sha256(data).hexdigest()
    expected_sha = str(row.get("local_file_sha256") or row.get("sha256") or "").strip().lower()
    # manifest 若固定了文件哈希，文件被替换时必须拒绝，防止凭证与文件不一致。
    if expected_sha and expected_sha != local_sha:
        raise SourceError("local file sha256 mismatch")
    local_snapshot(adapter, row, url, path, local_sha, stamp)
    clauses, parse_error = local_clauses(adapter, path, data)
    rec, content_hash, evidence = local_record(
        adapter,
        row,
        path=path,
        url=url,
        title=title,
        source_doc_id=source_doc_id,
        local_sha=local_sha,
        publish_date=publish_date,
        clauses=clauses,
    )
    return cast(
        SourceResult,
        adapter._persist_collected(  # noqa: SLF001
            rec, clauses, content_hash, local_sha, stamp, evidence=evidence, error=parse_error
        ),
    )
