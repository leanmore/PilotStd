"""制度解析：docx/pdf/txt → 条款树；无文本层 PDF 仅在显式 OCR 配置下复用公告 OCR，质量不够不造条款。"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass

from pilotstd.legal.docx_clauses import DocxParseError, parse_docx_clauses, parse_text_clauses

from .policy_ocr import OCR_TIMEOUT_SECONDS, has_clause_structure, run_policy_ocr
from .storage import safe_basename

logger = logging.getLogger(__name__)

_NUMBERED_RE = re.compile(r"^(\d+(?:\.\d+)+)[\s、.．]\s*(.+)$")


@dataclass(frozen=True, slots=True)
class PolicyClauseData:
    """解析后的条款（尚未落库；parent_ordinal 指向同批 ordinal）。"""

    clause_no: str
    text: str
    ordinal: int
    parent_ordinal: int | None = None
    level: int = 0
    path: str = ""
    page_no: int | None = None


@dataclass(frozen=True, slots=True)
class PolicyParseResult:
    """解析结果：status=parsed 才能建 review；失败/扫描件 clauses 为空。"""

    clauses: tuple[PolicyClauseData, ...]
    parse_status: str
    error_code: str = ""


def _decode_txt(content: bytes) -> str:
    """TXT 依次尝试 UTF-8（含 BOM）/GB18030；均失败则显式解析失败。"""
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return content.decode(encoding)
        # 编码不匹配继续下一候选；全部失败由调用方显式标 failed。
        except UnicodeDecodeError as exc:
            logger.info("txt decode candidate failed: %s", type(exc).__name__)
            continue
    raise ValueError("txt_decode_failed")


def _lines(text: str) -> list[str]:
    """去空行/首尾空白；保留行内正文，不做模糊改字。"""
    return [
        line.strip() for line in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n") if line.strip()
    ]


def _numbered_clauses(lines: list[str]) -> list[PolicyClauseData]:
    """处理 1.1/1.1.2 编号制度；无编号块返回空列表交回既有条号解析器。"""
    blocks: list[tuple[str, list[str]]] = []
    for line in lines:
        match = _NUMBERED_RE.match(line)
        if match:
            blocks.append((match.group(1), [line]))
        elif blocks:
            blocks[-1][1].append(line)
    # 没有编号块时不能用“全文一条”冒充结构化条款。
    if not blocks:
        return []
    return [PolicyClauseData(clause_no=no, text="\n".join(parts), ordinal=i) for i, (no, parts) in enumerate(blocks)]


def _from_legal_parser(lines: list[str], *, page_no: int | None = None) -> list[PolicyClauseData]:
    """复用法规侧条款解析（第 X 条/大写序号/全文兜底），再转 P4 数据。"""
    parsed = parse_text_clauses(lines)
    return [PolicyClauseData(clause_no=c.clause_no, text=c.text, ordinal=c.ordinal, page_no=page_no) for c in parsed]


def _from_docx(content: bytes) -> list[PolicyClauseData]:
    """DOCX 复用法规官方解析器；异常/空正文由上层转失败/不可解析。"""
    parsed = parse_docx_clauses(content)
    return [PolicyClauseData(clause_no=c.clause_no, text=c.text, ordinal=c.ordinal) for c in parsed]


def _from_pdf(
    content: bytes, *, ocr_config: object = None, ocr_data_dir: str = "", ocr_timeout: float = OCR_TIMEOUT_SECONDS
) -> tuple[list[PolicyClauseData], str]:
    """PDF 逐页抽文本；无文本层时仅在 ocr_config 非 None 时尝试 OCR；返回条款与错误短码。"""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    chunks: list[str] = []
    for page in reader.pages:
        chunks.extend(_lines(page.extract_text() or ""))
    # 无文本层说明是扫描件/图像 PDF；未注入 OCR 配置时保持 P4 的 unverifiable 语义，不造条款。
    if not chunks:
        # None 表示未注入 OCR 配置（P4 默认），保持 unverifiable/no_text_or_clauses，不触发 OCR。
        if ocr_config is None:
            return [], "no_text_or_clauses"
        attempt = run_policy_ocr(content, ocr_config=ocr_config, data_dir=ocr_data_dir, timeout=ocr_timeout)
        # OCR 不可用/失败/超时/空文本统一保留 unverifiable 短码，不把猜测当条款。
        if attempt.error_code:
            return [], attempt.error_code
        ocr_lines = _lines(attempt.text)
        # 质量闸：没有条款结构（第X条/点分编号）的 OCR 文本绝不能兜底成“全文一条”。
        if not has_clause_structure(ocr_lines):
            return [], "ocr_quality_insufficient"
        ocr_clauses = _numbered_clauses(ocr_lines) or _from_legal_parser(ocr_lines)
        # 结构闸后仍解析不出条款时维持质量不足短码，不把 OCR 文本兜底成单条条款。
        if not ocr_clauses:
            return [], "ocr_quality_insufficient"
        return ocr_clauses, ""
    numbered = _numbered_clauses(chunks)
    return (numbered or _from_legal_parser(chunks)), ""


def _build_tree(clauses: list[PolicyClauseData]) -> list[PolicyClauseData]:
    """按点分编号补 parent/level/path；第 X 条等保持根节点，不猜测不存在的层级。"""
    by_no: dict[str, int] = {}
    result: list[PolicyClauseData] = []
    for clause in clauses:
        parent: int | None = None
        level = 0
        path = clause.clause_no
        parts = clause.clause_no.split(".")
        # 仅纯点分编号才推父子关系，避免把“第1条之一”误挂到别的条款。
        if len(parts) > 1 and all(part.isdigit() for part in parts):
            for cut in range(len(parts) - 1, 0, -1):
                prefix = ".".join(parts[:cut])
                if prefix in by_no:
                    parent = by_no[prefix]
                    parent_clause = result[parent]
                    level = parent_clause.level + 1
                    path = f"{parent_clause.path}/{clause.clause_no}"
                    break
        by_no[clause.clause_no] = len(result)
        result.append(
            PolicyClauseData(
                clause_no=clause.clause_no,
                text=clause.text,
                ordinal=clause.ordinal,
                parent_ordinal=parent,
                level=level,
                path=path,
                page_no=clause.page_no,
            )
        )
    return result


def parse_policy(
    filename: str,
    content: bytes,
    *,
    ocr_config: object = None,
    ocr_data_dir: str = "",
    ocr_timeout: float = OCR_TIMEOUT_SECONDS,
) -> PolicyParseResult:
    """按扩展名解析；任何异常都转短码，不把底层异常文本/堆栈带进响应。"""
    base = safe_basename(filename)
    ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
    pdf_error = ""
    try:
        # 按已验证扩展名走确定性解析器；未知格式由上传校验先拒。
        if ext == "docx":
            clauses = _from_docx(content)
        elif ext == "pdf":
            clauses, pdf_error = _from_pdf(
                content, ocr_config=ocr_config, ocr_data_dir=ocr_data_dir, ocr_timeout=ocr_timeout
            )
        elif ext == "txt":
            lines = _lines(_decode_txt(content))
            clauses = _numbered_clauses(lines) or _from_legal_parser(lines)
        else:
            return PolicyParseResult(clauses=(), parse_status="failed", error_code="unsupported_policy_type")
    # DOCX 损坏/加密等外部输入异常：显式 failed，不把库异常/原文带出。
    # 损坏 DOCX 显式 failed，避免把乱码当条款。
    except DocxParseError:
        return PolicyParseResult(clauses=(), parse_status="failed", error_code="docx_parse_failed")
    except Exception as exc:  # noqa: BLE001
        # 解析库/解码异常统一收敛成短码，调用方只看到失败/未验证状态。
        return PolicyParseResult(
            clauses=(), parse_status="failed", error_code=f"policy_parse_failed:{type(exc).__name__}"
        )
    if pdf_error:
        # PDF 无文本层/OCR 不可用/失败/质量不足都标 unverifiable；不创建任何条款。
        return PolicyParseResult(clauses=(), parse_status="unverifiable", error_code=pdf_error)
    if not clauses:
        # 无可抽取正文（扫描 PDF/空文档）只标 unverifiable，不能造全文条款。
        return PolicyParseResult(clauses=(), parse_status="unverifiable", error_code="no_text_or_clauses")
    tree = _build_tree(clauses)
    return PolicyParseResult(clauses=tuple(tree), parse_status="parsed", error_code="")
