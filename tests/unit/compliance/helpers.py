"""P4 测试夹具：临时库、真实样件、合法法规/标准种子、动态 MockProvider。"""

from __future__ import annotations

import hashlib
import io
import json
import time

from pilotstd.compliance.service import ComplianceService
from pilotstd.core.db import Database
from pilotstd.llm.mock import MockProvider
from pilotstd.llm.service import LlmService

NOW = "2026-12-23T12:00:00+08:00"
TODAY = "2026-12-23"
SOURCE_URL = "https://www.samr.gov.cn/zw/zfxxgk/zc/xzgfxwj/art/2026/art_demo.html"
POLICY_TEXT = "第一条 公司应当依法取得生产许可，方可从事生产活动。"
POLICY_TEXT_2 = "第二条 公司应当建立安全生产制度，定期开展检查。"
LEGAL_TEXT = "第一条 禁止未取得许可从事生产活动，违反者责令改正。"


def fresh_db(tmp_path):
    """空库走完整迁移链（含 P4 v100）；绝不碰生产库。"""
    return Database(str(tmp_path / "p4-test.db"))


def llm_config(**overrides):
    """默认启用但仅 MockProvider 的测试配置；没有任何真实出站。"""
    cfg = {
        "llm.enabled": True,
        "llm.provider": "mock",
        "llm.base_url": "",
        "llm.model": "",
        "llm.api_key": "",
        "llm.temperature": 0,
        "llm.max_tokens": 64,
        "llm.max_calls_per_day": 100,
        "llm.max_tokens_per_day": 10000000,
    }
    cfg.update(overrides)
    return cfg


def seed_legal_basis(
    db,
    *,
    doc_key: str = "doc-1",
    source_doc_id: str | None = None,
    source_site: str = "flk",
    title: str = "测试法规",
    clause_text: str = LEGAL_TEXT,
    status: str = "现行",
    evidence_level: str = "L2",
    generation: int = 0,
    tags: list[str] | None = None,
    jurisdiction: str = "CN",
    detail_until: str = "2027-01-01T00:00:00+08:00",
    list_until: str = "2027-01-01T00:00:00+08:00",
    coverage_annotation: str | None = None,
    source_url: str = SOURCE_URL,
) -> dict[str, int]:
    """Seed 现行 L2 法规 + 双见证/来源 generation；返回 doc/clause id 供断言。"""
    db.execute(
        "INSERT OR IGNORE INTO legal_source_state (source_site,drift_mode,task_state,"
        "state_generation,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?)",
        (source_site, "healthy", "scheduled", generation, NOW, NOW),
    )
    doc_id = db.execute(
        "INSERT INTO legal_document (source_site,source_doc_id,title,source_url,jurisdiction,applicability_tags_json,"
        "content_status,evidence_level,validity_status,updated_at,ingested_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            source_site,
            source_doc_id or doc_key,
            title,
            source_url,
            jurisdiction,
            json.dumps(tags if tags is not None else ["manufacturing"], ensure_ascii=False),
            "parsed" if status == "现行" else "pending",
            evidence_level,
            status,
            NOW,
            NOW,
        ),
    ).lastrowid
    db.execute(
        "INSERT INTO legal_clause (legal_document_id,clause_no,text,text_hash,source_url,ordinal) VALUES (?,?,?,?,?,?)",
        (doc_id, "第一条", clause_text, hashlib.sha256(clause_text.encode("utf-8")).hexdigest(), source_url, 0),
    )
    clause_id = int(db.fetchone("SELECT id FROM legal_clause WHERE legal_document_id=?", (doc_id,))["id"])
    db.execute(
        "INSERT INTO legal_validity (legal_document_id,status,evidence,evidence_level,last_checked_at,detail_at,"
        "list_at,coverage_annotation) VALUES (?,?,?,?,?,?,?,?)",
        (
            doc_id,
            status,
            "L2 official detail" if evidence_level == "L2" else "",
            evidence_level,
            NOW,
            NOW,
            NOW,
            coverage_annotation or "",
        ),
    )
    for witness_type, until in (("list", list_until), ("detail", detail_until)):
        db.execute(
            "INSERT INTO legal_witness_conclusion (legal_document_id,witness_type,usable_until,at,coverage_annotation,"
            "based_on_generation,updated_at) VALUES (?,?,?,?,?,?,?)",
            (
                doc_id,
                witness_type,
                until,
                NOW,
                coverage_annotation if witness_type == "detail" else None,
                generation,
                NOW,
            ),
        )
    return {"doc_id": int(doc_id), "clause_id": clause_id}


def bump_source_generation(db, source_site: str = "flk") -> None:
    """模拟来源状态变化：只 bump generation，不重算 witness（旧结论立即 stale）。"""
    db.execute(
        "UPDATE legal_source_state SET state_generation=state_generation+1, updated_at=? WHERE source_site=?",
        (NOW, source_site),
    )


def seed_standard_basis(
    db,
    standard_number: str = "GB/T 9999-2026",
    *,
    status: str = "现行",
    generation: int = 0,
    last_checked_at: str = NOW,
    next_check_at: str = "",
) -> None:
    """Seed 标准时效 + standard_basis 来源态；没有标准全文/URL 时仍不会被自动引用。"""
    db.execute(
        "INSERT OR IGNORE INTO legal_source_state (source_site,drift_mode,task_state,"
        "state_generation,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?)",
        ("standard_basis", "healthy", "scheduled", generation, NOW, NOW),
    )
    db.execute(
        "INSERT INTO standard_validity (standard_number,status,last_checked_at,next_check_at,last_status,"
        "created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
        (standard_number, status, last_checked_at, next_check_at, status, NOW, NOW),
    )


def _basis_entry(snapshot: dict) -> dict:
    return {
        "snapshot_id": str(snapshot["snapshot_id"]),
        "legal_clause_id": snapshot["legal_clause_id"],
        "text": snapshot["text"],
        "source_url": snapshot["source_url"],
    }


def dynamic_payload(verdict: str = "potential_issue", *, issue_type: str = "conflict", confidence: float = 0.8):
    """按本次 request 的 policy/basis 生成合法 payload；不硬编码某个 item 的快照 ID。"""

    def build(req):
        snapshots = json.loads(req.variables["basis_snapshots"])
        policy_text = str(req.variables["policy_clause"])
        if verdict == "no_issue":
            return {"verdict": "no_issue", "findings": []}
        if verdict == "unverifiable":
            return {"verdict": "unverifiable", "findings": []}
        snap = snapshots[0]
        basis_text = str(snap["text"])
        return {
            "verdict": "potential_issue",
            "findings": [
                {
                    "policy_clause_id": req.policy_clause_id,
                    "legal_clause_id": snap["legal_clause_id"],
                    "basis_snapshot_id": snap["snapshot_id"],
                    "issue_type": issue_type,
                    "severity": "medium",
                    "quote_policy": policy_text[: max(4, min(14, len(policy_text)))],
                    "quote_legal": basis_text[: max(4, min(16, len(basis_text)))],
                    "source_url": snap["source_url"],
                    "reason": "制度与依据存在待人工复核的差异。",
                    "suggestion": "建议对照依据修订制度条款。",
                    "confidence": confidence,
                }
            ],
        }

    return build


def make_provider(verdict: str = "potential_issue", *, issue_type: str = "conflict", confidence: float = 0.8):
    """动态 MockProvider：零网络，每次按当前 item 上下文给合法 payload。"""
    return MockProvider(
        payload=dynamic_payload(verdict, issue_type=issue_type, confidence=confidence), input_tokens=5, output_tokens=5
    )


def make_service(
    db,
    tmp_path,
    provider=None,
    *,
    config=None,
    standard_provider=None,
    online_provider=None,
    max_retries=1,
    ocr_config=None,
):
    """构造 P4 服务；固定时钟/临时存储；LLM 仅注入 MockProvider（不真实联网）。"""
    cfg = config if config is not None else llm_config()
    llm = LlmService(
        db,
        cfg,
        provider=provider if provider is not None else make_provider(),
        today_provider=lambda: TODAY,
        now_provider=lambda: NOW,
        max_retries=max_retries,
    )
    return ComplianceService(
        db,
        storage_root=tmp_path / "compliance-storage",
        llm_service=llm,
        llm_config=cfg,
        standard_provider=standard_provider,
        online_provider=online_provider,
        ocr_config=ocr_config,
        ocr_data_dir=str(tmp_path / "ocr-data"),
        now_provider=lambda: NOW,
    )


class FakeOcrProvider:
    """测试用公告 OCR provider 形状；full_pdf=True 保证整份只调用一次，不启动模型。"""

    full_pdf = True
    name = "fake"

    def __init__(self, text: str = "", error: Exception | None = None, delay: float = 0.0) -> None:
        self.text = text
        self.error = error
        self.delay = delay
        self.calls = 0

    def recognize_pdf(self, pdf_bytes: bytes, page_num: int = 1):
        """返回预置 OCR 文本或抛预置异常；由 policy_ocr 收敛短码。"""
        from pilotstd.announcement.ocr._base import OcrResult

        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return OcrResult(text=self.text)


def make_docx(paragraphs: list[str]) -> bytes:
    """生成真实 DOCX 样件字节（python-docx）。"""
    from docx import Document

    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_pdf(lines: list[str]) -> bytes:
    """生成带文本层的极简 PDF（ASCII 正文；无需额外依赖）；pypdf 可抽取。"""
    escaped = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
    stream = "BT /F1 12 Tf 72 720 Td " + " ".join(f"({line}) Tj 0 -16 Td" for line in escaped) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}\nendstream",
    ]
    out = b"%PDF-1.4\n"
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1")
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode("latin-1")
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("latin-1")
    return out


def make_txt(lines: list[str]) -> bytes:
    """UTF-8 制度样件。"""
    return ("\n".join(lines) + "\n").encode("utf-8")
