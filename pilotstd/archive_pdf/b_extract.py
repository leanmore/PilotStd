"""归档 PDF B 通道只读文本抽取与逐页判定。

已有文字层：用 PDFium 文本页的文本行矩形做去页码/重复行/页眉页脚清理，并按
`body_text_line_union_v2` 思路计算正文行并集覆盖率；低文字页才渲染做空白检测。
无有效文字层的非空白页才做本地 OCR；非空白页 OCR 返回 0 行记为失败，不自动豁免。
本模块只读原始字节，不写 PDF、不访问网络。
"""

from __future__ import annotations

import logging
import math
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from io import BytesIO
from typing import Callable, Sequence

logger = logging.getLogger(__name__)

# 逐页判定与阈值原型 v2 对齐：低文字页先做空白像素检测，再按正文覆盖率/字符数判 HAS_TEXT，
# 首页低文字按封面豁免，其余非空白低文字页进入 OCR；空白豁免与非空白 OCR 空结果严格区分。
DECISION_HAS_TEXT = "HAS_TEXT"
DECISION_OCR_REQUIRED = "OCR_REQUIRED"
DECISION_EXEMPT = "EXEMPT"

PAGE_KIND_TEXT = "TEXT"
PAGE_KIND_SCAN = "SCAN"
PAGE_KIND_MIXED = "MIXED"
PAGE_KIND_COVER = "COVER"
# 数据库页型约束尚无空白页型；生产落库前过渡用“其他/豁免/空白页”。
PAGE_KIND_OTHER = "OTHER"

# OCR 结果状态：NOT_NEEDED=有文字/豁免页；NOT_ATTEMPTED=超页数上限；OK/FAILED 对应实际尝试。
OCR_NOT_ATTEMPTED = "NOT_ATTEMPTED"
OCR_OK = "OK"
OCR_FAILED = "FAILED"
OCR_NOT_NEEDED = "NOT_NEEDED"

# 页级错误码是诊断/重试分类依据；非空白页 OCR 0 行记 OCR_EMPTY_UNEXPECTED，不能按空白豁免。
ERROR_OCR_EMPTY_UNEXPECTED = "OCR_EMPTY_UNEXPECTED"
ERROR_OCR_ENGINE_ERROR = "OCR_ENGINE_ERROR"
ERROR_OCR_DEPENDENCY_MISSING = "OCR_DEPENDENCY_MISSING"
ERROR_OCR_PAGE_LIMIT_EXCEEDED = "OCR_PAGE_LIMIT_EXCEEDED"
ERROR_PDFIUM_DEPENDENCY_MISSING = "PDFIUM_DEPENDENCY_MISSING"
ERROR_PDF_PARSE_ERROR = "PDF_PARSE_ERROR"
ERROR_RENDER_PERMISSION_DENIED = "RENDER_PERMISSION_DENIED"

# 空白检测预筛：与阈值 v2 一致，仅对清洗后有效字符和原始字符都 <10 的页渲染；
# 阈值 10 是 PoC 口径，不是空白判定本身，真正判定用非白像素比例阈值。
_BLANK_PREFILTER_CHARS = 10
# i18n-allow: 页码匹配模式
_PAGE_NUMBER_RE = re.compile(r"^(第\s*)?\d+(\s*页)?$|^[-—–]\s*\d+\s*[-—–]$")
_OCR_ENGINE_LOCK = threading.Lock()
_OCR_ENGINE: object | None = None


class ExtractionError(RuntimeError):
    """文档级抽取失败（如缺 PDFium 依赖/PDF 结构损坏），由通道记录为失败。"""

    def __init__(self, code: str, kind: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.kind = kind


class OcrDependencyError(RuntimeError):
    """本地 OCR 运行库缺失；属于环境问题，不能按临时 OCR 失败无限重试。"""


@dataclass(frozen=True)
class TextLine:
    """页面上的一行文字及左上原点坐标（单位 pt）。"""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class PageText:
    """一页的尺寸与原始文本行。"""

    page_no: int
    width: float
    height: float
    lines: tuple[TextLine, ...]


@dataclass(frozen=True)
class CleanedPage:
    """清理后的页面统计：正文行、有效字符、覆盖率。"""

    page: PageText
    kept: tuple[TextLine, ...]
    effective_chars: int
    raw_chars: int
    coverage_ratio: float


@dataclass(frozen=True)
class OcrLine:
    """OCR 适配器返回的一行文字与置信度。"""

    text: str
    score: float


@dataclass
class PageOutcome:
    """逐页处理结果，直接映射 archive_pdf_page_result 的列。"""

    page_no: int
    page_kind: str
    decision: str
    exempt_reason: str | None = None
    effective_chars: int = 0
    coverage_ratio: float = 0.0
    ocr_attempted: bool = False
    ocr_status: str = OCR_NOT_NEEDED
    indexed: bool = False
    error_code: str | None = None
    index_text: str | None = field(default=None, repr=False)

    @property
    def ocr_attempted_int(self) -> int:
        """DB 列 ocr_attempted 是 0/1 整数。"""
        return 1 if self.ocr_attempted else 0


OcrAdapter = Callable[[bytes, int], Sequence[OcrLine]]


def normalize_whitespace(text: str) -> str:
    """折叠所有空白为单空格并去掉首尾空白。"""
    return re.sub(r"\s+", " ", text or "").strip()


def _count_chars(lines: Sequence[TextLine]) -> int:
    """统计去空白后的字符数（中文/英文/数字均按字符计）。"""
    return len(re.sub(r"\s+", "", "".join(line.text for line in lines)))


def union_area(rects: Sequence[tuple[float, float, float, float]]) -> float:
    """计算矩形并集面积（扫描线扣重叠），输入为 (x0,y0,x1,y1)。"""
    # 空矩形集面积为 0，避免空页覆盖率除零/误算；调用方仍会除以页面面积。
    if not rects:
        return 0.0
    xs = sorted({round(x, 3) for rect in rects for x in (rect[0], rect[2])})
    area = 0.0
    for index in range(len(xs) - 1):
        x0, x1 = xs[index], xs[index + 1]
        if x1 <= x0:
            continue
        intervals = sorted((rect[1], rect[3]) for rect in rects if rect[0] < x1 and rect[2] > x0)
        covered = 0.0
        cur0: float | None = None
        cur1 = 0.0
        for low, high in intervals:
            if cur0 is None:
                cur0, cur1 = low, high
            elif low <= cur1:
                cur1 = max(cur1, high)
            else:
                covered += cur1 - cur0
                cur0, cur1 = low, high
        if cur0 is not None:
            covered += cur1 - cur0
        area += covered * (x1 - x0)
    return area


def _pdfium():
    """延迟导入 PDFium；缺失时按永久失败记录，不静默跳过 OCR/文本抽取。"""
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        # i18n-allow: 内部异常
        raise ExtractionError(ERROR_PDFIUM_DEPENDENCY_MISSING, "PERMANENT", "缺少 pypdfium2") from exc
    return pdfium


def read_document_lines(raw: bytes) -> list[PageText]:
    """只读提取全部页面的文本行矩形；PDFium 依赖缺失或文档损坏时抛 ExtractionError。"""
    pdfium = _pdfium()
    try:
        doc = pdfium.PdfDocument(BytesIO(raw))
    except Exception as exc:
        # i18n-allow: 内部异常
        raise ExtractionError(ERROR_PDF_PARSE_ERROR, "PERMANENT", "PDF 无法打开") from exc
    try:
        pages: list[PageText] = []
        for index in range(len(doc)):
            page = doc[index]
            width, height = page.get_size()
            textpage = page.get_textpage()
            try:
                lines = _page_lines(textpage, width, height)
            finally:
                textpage.close()
            pages.append(PageText(index + 1, float(width), float(height), tuple(lines)))
        return pages
    finally:
        doc.close()


def _page_lines(textpage, width: float, height: float) -> list[TextLine]:
    """把 PDFium 文本矩形（左下原点）转成左上原点文本行。"""
    lines: list[TextLine] = []
    for index in range(textpage.count_rects()):
        left, bottom, right, top = textpage.get_rect(index)
        text = normalize_whitespace(textpage.get_text_bounded(left, bottom, right, top))
        if not text:
            continue
        x0 = max(0.0, float(left))
        x1 = min(float(width), float(right))
        y0 = max(0.0, float(height) - float(top))
        y1 = min(float(height), float(height) - float(bottom))
        if x1 <= x0 or y1 <= y0:
            continue
        lines.append(TextLine(text, x0, y0, x1, y1))
    return lines


def _repeated_lines(pages: Sequence[PageText], config) -> set[str]:
    """样本内出现达到页数阈值的短行视为重复模板行（排除页码形态）。"""
    # 无页可统计时直接返回空集合，避免 ceil(0) 阈值把任意行误判为重复。
    if not pages:
        return set()
    threshold = max(config.repeated_line_min_pages, math.ceil(len(pages) * config.repeated_line_page_ratio))
    counts: Counter[str] = Counter()
    for page in pages:
        for text in {normalize_whitespace(line.text) for line in page.lines}:
            counts[text] += 1
    return {
        text
        for text, count in counts.items()
        if count >= threshold and 2 <= len(text) <= config.repeated_line_max_chars and not _PAGE_NUMBER_RE.match(text)
    }


def clean_pages(pages: Sequence[PageText], config) -> list[CleanedPage]:
    """按页码/重复行/页眉页脚带清理，输出有效字符与正文行并集覆盖率。"""
    # 重复行阈值按“页面集合”统计（同一页重复出现只算一次），避免单页重复模板行拉高计数。
    repeated = _repeated_lines(pages, config)
    cleaned: list[CleanedPage] = []
    for page in pages:
        kept: list[TextLine] = []
        for line in page.lines:
            text = normalize_whitespace(line.text)
            # 页码/重复模板行不计入正文；页眉页脚带按左上原点坐标剔除，防止把版面装饰当正文覆盖率。
            if _PAGE_NUMBER_RE.match(text) or text in repeated:
                continue
            # 页眉带内文本不计入正文覆盖率；只在清理统计时剔除，索引仍保留原始行供搜索。
            if line.y1 <= config.header_band_ratio * page.height:
                continue
            # 页脚带同理；保留边界判断是为了避免页脚模板把低文字页误抬成高覆盖率。
            if line.y0 >= page.height - config.footer_band_ratio * page.height:
                continue
            kept.append(line)
        coverage = min(
            1.0,
            union_area([(line.x0, line.y0, line.x1, line.y1) for line in kept]) / max(1.0, page.width * page.height),
        )
        cleaned.append(CleanedPage(page, tuple(kept), _count_chars(kept), _count_chars(page.lines), coverage))
    return cleaned


def blank_ratios(raw: bytes, page_nos: Sequence[int], config) -> dict[int, float | None]:
    """只读渲染指定页并返回非白像素比例；单页渲染失败返回 None，不误判为空白。"""
    pdfium = _pdfium()
    try:
        doc = pdfium.PdfDocument(BytesIO(raw))
    except Exception as exc:
        # i18n-allow: 内部异常
        raise ExtractionError(ERROR_PDF_PARSE_ERROR, "PERMANENT", "PDF 无法打开") from exc
    ratios: dict[int, float | None] = {}
    try:
        for page_no in page_nos:
            try:
                page = doc[page_no - 1]
                bitmap = page.render(scale=config.blank_render_dpi / 72.0)
                image = bitmap.to_pil().convert("L")
                histogram = image.histogram()
                total = sum(histogram)
                dark = sum(histogram[: config.blank_pixel_threshold])
                ratios[page_no] = (dark / total) if total else 1.0
            except Exception as exc:  # 单页渲染失败不能当空白页豁免，继续走其他判定
                # 返回 None 而不是 0.0：0.0 会被误当空白页豁免，掩盖渲染/文件问题。
                # i18n-allow: 内部日志
                logger.warning("B 空白检测渲染失败: page=%s error=%s", page_no, type(exc).__name__)
                ratios[page_no] = None
        return ratios
    finally:
        doc.close()


def _preliminary_outcomes(
    raw: bytes, cleaned: Sequence[CleanedPage], config, *, allow_render: bool
) -> list[PageOutcome]:
    """判定 HAS_TEXT / EXEMPT_BLANK / OCR_REQUIRED（含封面/扫描/混合页）。"""
    # 只有清洗前后字符数都低于预筛值的页才渲染；正文页/长篇页不付额外渲染成本。
    low_text = [
        c for c in cleaned if c.effective_chars < _BLANK_PREFILTER_CHARS and c.raw_chars < _BLANK_PREFILTER_CHARS
    ]
    # 仅允许提取、不允许渲染的加密文档不能做空白检测；未渲染的页不能被误判/豁免为空白页。
    ratios = blank_ratios(raw, [c.page.page_no for c in low_text], config) if low_text and allow_render else {}
    outcomes: list[PageOutcome] = []
    for page in cleaned:
        page_no = page.page.page_no
        ratio = ratios.get(page_no)
        # 只有渲染成功且非白像素比例低于阈值才豁免为空白；渲染失败（None）不能当空白。
        if ratio is not None and ratio <= config.blank_nonwhite_max:
            # 数据库页型约束暂无空白页型；过渡映射为“其他/豁免/空白页”，语义仍为空白豁免。
            outcomes.append(
                PageOutcome(
                    page_no,
                    PAGE_KIND_OTHER,
                    DECISION_EXEMPT,
                    exempt_reason="blank_page",
                    effective_chars=page.effective_chars,
                    coverage_ratio=round(page.coverage_ratio, 6),
                    ocr_status=OCR_NOT_NEEDED,
                )
            )
            continue
        # 正文行覆盖率达到阈值说明有真实版面文字；即便有效字符少也不当作空白/扫描页。
        if page.effective_chars >= config.effective_chars_min or page.coverage_ratio >= config.coverage_min:
            page_kind = PAGE_KIND_TEXT if page.effective_chars >= config.effective_chars_min else PAGE_KIND_OTHER
            # 索引保留原始文本行的全部内容（含页眉页脚），避免把反复出现的标准名称/标题从搜索中清掉；
            # 清理值只用于判定与 page_result 统计，不用来决定“可搜索文本”。
            text = "\n".join(
                normalize_whitespace(line.text) for line in page.page.lines if normalize_whitespace(line.text)
            )
            outcomes.append(
                PageOutcome(
                    page_no,
                    page_kind,
                    DECISION_HAS_TEXT,
                    effective_chars=page.effective_chars,
                    coverage_ratio=round(page.coverage_ratio, 6),
                    ocr_status=OCR_NOT_NEEDED,
                    indexed=bool(text),
                    index_text=text or None,
                )
            )
            continue
        # 非空白且无有效文字层：首页低文字仍按封面（COVER）标记，但 B 的使命是搜索索引，
        # 封面常承载标准名称/编号，故不沿用 A 目标页的封面豁免；与 SCAN/MIXED 一样进入 OCR。
        if page_no == 1:
            page_kind = PAGE_KIND_COVER
        else:
            page_kind = PAGE_KIND_SCAN if page.raw_chars == 0 else PAGE_KIND_MIXED
        outcome = PageOutcome(
            page_no,
            page_kind,
            DECISION_OCR_REQUIRED,
            effective_chars=page.effective_chars,
            coverage_ratio=round(page.coverage_ratio, 6),
            ocr_attempted=False,
            ocr_status=OCR_NOT_ATTEMPTED,
        )
        if not allow_render:
            # 权限不允许渲染时只跳过该页 OCR/空白检测，不绕过限制；已有文字页仍可建索引。
            outcome.error_code = ERROR_RENDER_PERMISSION_DENIED
        outcomes.append(outcome)
    return outcomes


def _run_ocr(raw: bytes, outcomes: Sequence[PageOutcome], adapter: OcrAdapter, config) -> list[PageOutcome]:
    """对 OCR_REQUIRED 页做 OCR（受页数上限约束），逐页记录成功/失败原因。"""
    targets = [o.page_no for o in outcomes if o.decision == DECISION_OCR_REQUIRED]
    # 上限按页号顺序截取，超限页显式记 OCR_PAGE_LIMIT_EXCEEDED 且不尝试，便于与引擎失败区分。
    eligible = set(targets[: config.ocr_max_pages])
    result: list[PageOutcome] = []
    for outcome in outcomes:
        if outcome.decision != DECISION_OCR_REQUIRED:
            result.append(outcome)
            continue
        if outcome.error_code:
            # 进入 OCR 前已有页级错误（如权限不允许渲染）：保留失败原因，不再尝试调用引擎。
            result.append(outcome)
            continue
        if outcome.page_no not in eligible:
            outcome.error_code = ERROR_OCR_PAGE_LIMIT_EXCEEDED
            outcome.ocr_attempted = False
            outcome.ocr_status = OCR_NOT_ATTEMPTED
            result.append(outcome)
            continue
        outcome.ocr_attempted = True
        try:
            # 适配器异常不能带出原文；只把异常类型写入日志，页面状态按错误码收口。
            lines = adapter(raw, outcome.page_no)
            accepted = [normalize_whitespace(line.text) for line in lines if line.score >= config.min_ocr_score]
            accepted = [text for text in accepted if text]
        # 依赖缺失必须与临时引擎错误区分：补装后可重试，不能在队列里被永久标死。
        except OcrDependencyError:
            outcome.ocr_status = OCR_FAILED
            outcome.error_code = ERROR_OCR_DEPENDENCY_MISSING
            result.append(outcome)
            continue
        except Exception as exc:  # OCR 引擎异常不能吞掉页面状态，也不能把异常文本写进索引
            # i18n-allow: 内部日志
            logger.warning("B OCR 失败: page=%s error=%s", outcome.page_no, type(exc).__name__)
            outcome.ocr_status = OCR_FAILED
            outcome.error_code = ERROR_OCR_ENGINE_ERROR
            result.append(outcome)
            continue
        if not accepted:
            # 非空白页 OCR 0 行是待复核失败；空白页已在前面按像素判为 EXEMPT_BLANK，不在此处放宽。
            outcome.ocr_status = OCR_FAILED
            outcome.error_code = ERROR_OCR_EMPTY_UNEXPECTED
            result.append(outcome)
            continue
        outcome.ocr_status = OCR_OK
        outcome.indexed = True
        outcome.index_text = "\n".join(accepted)
        result.append(outcome)
    return result


def _default_ocr_adapter(config) -> OcrAdapter:
    """构造默认本地 OCR 适配器（RapidOCR/ONNX）；测试可注入替代实现。"""

    def _adapter(raw: bytes, page_no: int) -> Sequence[OcrLine]:
        return ocr_page_rapidocr(raw, page_no, config)

    return _adapter


def _get_ocr_engine():
    """惰性加载 RapidOCR 引擎并串行化初始化，避免每页重复加载模型。"""
    global _OCR_ENGINE
    with _OCR_ENGINE_LOCK:
        if _OCR_ENGINE is None:
            import os

            # onnxruntime/BLAS 在导入前读取线程数；限制为 1，避免 OCR 抢占宿主机。
            os.environ.setdefault("OMP_NUM_THREADS", "1")
            os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
            os.environ.setdefault("MKL_NUM_THREADS", "1")
            from rapidocr_onnxruntime import RapidOCR

            _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def ocr_page_rapidocr(raw: bytes, page_no: int, config) -> Sequence[OcrLine]:
    """默认 OCR：PDFium 渲染单页 + RapidOCR 本地识别，返回文本/置信度行。"""
    try:
        import numpy as np
        import pypdfium2 as pdfium

        engine = _get_ocr_engine()
    except ImportError as exc:
        # i18n-allow: 内部异常
        raise OcrDependencyError("缺少本地 OCR 依赖") from exc
    try:
        doc = pdfium.PdfDocument(BytesIO(raw))
        try:
            page = doc[page_no - 1]
            image = page.render(scale=config.ocr_dpi / 72.0).to_pil().convert("RGB")
            # 限制渲染图最大边长，避免超大图纸/高 DPI 把 OCR 内存和耗时推到不可控。
            if max(image.size) > config.ocr_max_side:
                image.thumbnail((config.ocr_max_side, config.ocr_max_side))
            result, _ = engine(np.array(image))
        finally:
            doc.close()
    except OcrDependencyError:
        raise
    except Exception as exc:
        # i18n-allow: 内部异常
        raise RuntimeError("本地 OCR 渲染/识别失败") from exc
    lines: list[OcrLine] = []
    # 识别引擎每行返回“框、文本、置信度”；只取文本与置信度，页面级空白/清理由上层负责。
    for row in result or []:
        if len(row) < 3:
            continue
        lines.append(OcrLine(str(row[1] or ""), float(row[2] or 0.0)))
    return lines


def extract_document(
    raw: bytes, config, ocr: OcrAdapter | None = None, *, allow_render: bool = True
) -> list[PageOutcome]:
    """只读抽取并判定一份 PDF 的所有页面；不落库、不改文件。

    `allow_render=False` 用于加密文档仅允许文本提取、不允许渲染的情形：不渲染做空白检测/OCR，
    已有文字页照常索引，低文字页记 RENDER_PERMISSION_DENIED。
    """
    pages = read_document_lines(raw)
    cleaned = clean_pages(pages, config)
    outcomes = _preliminary_outcomes(raw, cleaned, config, allow_render=allow_render)
    if any(o.decision == DECISION_OCR_REQUIRED for o in outcomes):
        outcomes = _run_ocr(raw, outcomes, ocr or _default_ocr_adapter(config), config)
    return outcomes
