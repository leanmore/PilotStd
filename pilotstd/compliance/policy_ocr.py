"""制度扫描 PDF 的 OCR 适配：复用公告域 provider 工厂/回退；只做清理与质量闸。"""

# 约定：仅调用公告域 create_ocr_provider/_ocr_pdf；不另写 OCR 引擎/不联网取模型。
# 约定：OCR 文本只来源于 PDF 图像识别；清理只去页眉/页脚/附件（附表）干扰，不做模糊改字。
# 约定：超时/异常/空文本/无条款结构都收敛为短码，绝不把 OCR 猜测当原文或造条款。
from __future__ import annotations

import logging
import re
import threading
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

# 公告域 OCR 可能在远端/本地库卡住；上传同步最多等 120s，超时返回短码避免请求无限挂起。
OCR_TIMEOUT_SECONDS = 120.0
# 制度扫描件正文较小，300dpi 比公告默认 150dpi 更能保住句末标点；不新增设置键，沿用 provider 渲染参数。
POLICY_LOCAL_SCALE = 300 / 72
# 最长边 4000px：避免小字句末标点被裁掉，也避免过大拖慢 CPU OCR（可由 provider 渲染参数覆盖）。
POLICY_LOCAL_MAX_SIDE = 4000
_FOOTER_RE = re.compile(r"^第\d+页(共\d+页)?$")  # i18n-allow: OCR 页码结构，不是界面文案
_CLAUSE_LINE_RE = re.compile(r"^(第[一二三四五六七八九十百千零〇两0-9]+条|\d+(?:\.\d+)+)")  # i18n-allow: 条款标记
_ATTACHMENT_RE = re.compile(r"^(附表|附件|附录)([：:、\s]|$)")  # i18n-allow: 扫描附件边界标记
_BRACKETS_RE = re.compile(r"[【】〔〕［］（）()\[\]]")
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class OcrCleanResult:
    """清理后的 OCR 文本与干扰计数；只暴露计数，不把原文写入日志/错误。"""

    lines: tuple[str, ...]
    removed_furniture: int
    attachment_lines_dropped: int
    truncated_attachment: bool


@dataclass(frozen=True, slots=True)
class OcrAttempt:
    """OCR 尝试结果：error_code 为空才带清理后文本；error 短码不包含底层异常原文。"""

    text: str = ""
    error_code: str = ""
    provider: str = ""
    elapsed_ms: int = 0
    removed_furniture: int = 0
    attachment_lines_dropped: int = 0


def ocr_config_from_settings(source: Any) -> dict[str, Any] | None:
    """从 ConfigManager/dict 取既有 ocr.* 键；None 表示未启用（保持 P4 不触发 OCR）。"""
    get = getattr(source, "get", None)
    # 非 ConfigManager/dict（如 None/坏对象）按“未配置 OCR”处理，避免属性错误扩散到上传。
    if not callable(get):
        return None
    cfg: dict[str, Any] = {
        "provider": get("ocr.provider", "") or "",
        "baidu_api_key": get("ocr.baidu_api_key", "") or "",
        "baidu_secret_key": get("ocr.baidu_secret_key", "") or "",
        "tencent_secret_id": get("ocr.tencent_secret_id", "") or "",
        "tencent_secret_key": get("ocr.tencent_secret_key", "") or "",
        "aliyun_access_key_id": get("ocr.aliyun_access_key_id", "") or "",
        "aliyun_access_key_secret": get("ocr.aliyun_access_key_secret", "") or "",
        "api_key": get("ocr.api_key", "") or "",
        "secret_key": get("ocr.secret_key", "") or "",
        "secret_id": get("ocr.secret_id", "") or "",
        "access_key_id": get("ocr.access_key_id", "") or "",
        "access_key_secret": get("ocr.access_key_secret", "") or "",
        "local_scale": float(get("ocr.local_scale", POLICY_LOCAL_SCALE) or POLICY_LOCAL_SCALE),
        "local_max_side": int(get("ocr.local_max_side", POLICY_LOCAL_MAX_SIDE) or POLICY_LOCAL_MAX_SIDE),
    }
    model_dir = get("ocr.local_model_dir", "")
    # 只在显式配置模型目录时透传，避免把空字符串当路径。
    if model_dir:
        cfg["local_model_dir"] = model_dir
    return cfg


def _normalize_config(ocr_config: Any) -> dict[str, Any] | None:
    """把 Mapping/ConfigManager 归一为 provider dict；None 保持未启用。"""
    # 显式 None 表示调用方未启用 OCR，必须保持 P4 原 unverifiable 语义而不是尝试连云端。
    if ocr_config is None:
        return None
    # 直接传 dict 的调用方（测试/CLI）补默认本地渲染参数，避免缺键导致 provider 用错分辨率。
    if isinstance(ocr_config, Mapping):
        cfg = dict(ocr_config)
        cfg.setdefault("local_scale", POLICY_LOCAL_SCALE)
        cfg.setdefault("local_max_side", POLICY_LOCAL_MAX_SIDE)
        return cfg
    return ocr_config_from_settings(ocr_config)


def _furniture_key(line: str) -> str:
    """页眉/页脚/附件判断键：去空白/括号并去“续”后缀，仅用于清理，不改写正文。"""
    key = _WS_RE.sub("", line)
    key = _BRACKETS_RE.sub("", key)
    return re.sub(r"续$", "", key)  # i18n-allow: 页眉“（续）”后缀识别，不是界面文案


def _is_clause_line(line: str) -> bool:
    """条款起始行（第X条/点分编号）不参与重复行清理，避免误删正文。"""
    return bool(_CLAUSE_LINE_RE.match(_furniture_key(line)))


def clean_ocr_text(text: str) -> OcrCleanResult:
    """清理 OCR 页眉/页脚/重复行，并在“附表/附件/附录”边界截断；不改正文用字。"""
    raw_lines = [line.strip() for line in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    lines = [line for line in raw_lines if line]
    counts = Counter(
        # 40 字符短行阈值：避免把重复长正文误当页眉删除；仅短的非条款行参与重复计数。
        _furniture_key(line) for line in lines if len(_furniture_key(line)) <= 40 and not _is_clause_line(line)
    )
    cleaned: list[str] = []
    removed = 0
    dropped_attachment = 0
    truncated = False
    for index, line in enumerate(lines):
        key = _furniture_key(line)
        if _FOOTER_RE.match(key):
            removed += 1
            continue
        # 重复短行视为页眉/骑缝信息；仅在跨页重复时移除，单页正文不会命中。
        if not _is_clause_line(line) and len(key) <= 40 and counts[key] >= 2:
            removed += 1
            continue
        if _ATTACHMENT_RE.match(key):
            # 附表/附件是独立材料，不并入正文最后一条；主文条款到此结束。
            truncated = True
            dropped_attachment = len(lines) - index
            break
        cleaned.append(line)
    return OcrCleanResult(tuple(cleaned), removed, dropped_attachment, truncated)


def has_clause_structure(lines: list[str] | tuple[str, ...]) -> bool:
    """质量闸的结构底线：至少一个条款起头；否则不把整段 OCR 文本兜底成一条条款。"""
    return any(_is_clause_line(line) for line in lines)


def _ocr_worker(pdf_bytes: bytes, provider: Any, box: dict[str, Any]) -> None:
    """线程内调用公告域整份 PDF OCR；结果/异常只写 box，异常类型不带原文。"""
    try:
        from pilotstd.announcement.parser import _ocr_pdf

        box["text"] = _ocr_pdf(pdf_bytes, provider)
    # 避免异常消息（可能含端点/密钥片段）带出；统一收类型名短码，不中断整份解析。
    except Exception as exc:  # noqa: BLE001
        box["error_type"] = type(exc).__name__
        logger.warning("policy OCR provider failed: %s", type(exc).__name__)


def run_policy_ocr(
    pdf_bytes: bytes, *, ocr_config: Any = None, data_dir: str = "", timeout: float = OCR_TIMEOUT_SECONDS
) -> OcrAttempt:
    """按既有 ocr.* 配置跑 OCR；返回清理文本或明确短码（不抛底层异常）。"""
    cfg = _normalize_config(ocr_config)
    if cfg is None:
        return OcrAttempt(error_code="ocr_unavailable")
    try:
        from pilotstd.announcement.ocr import create_ocr_provider

        provider = create_ocr_provider(cfg, data_dir)
    # 工厂/配置解析失败按不可用处理，避免把 OCR 初始化异常扩散为解析失败崩溃。
    except Exception as exc:  # noqa: BLE001
        logger.warning("policy OCR factory failed: %s", type(exc).__name__)
        return OcrAttempt(error_code="ocr_failed")
    if provider is None:
        return OcrAttempt(error_code="ocr_unavailable")
    started = time.perf_counter()
    box: dict[str, Any] = {}
    worker = threading.Thread(target=_ocr_worker, args=(pdf_bytes, provider, box), name="policy-ocr", daemon=True)
    worker.start()
    worker.join(timeout)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    # 公告域 provider 的调用可能被远端/本地库卡住；到点返回超时短码，避免上传请求无限挂起。
    if worker.is_alive():
        logger.warning("policy OCR timeout: provider=%s timeout=%.1fs", getattr(provider, "name", "?"), timeout)
        return OcrAttempt(error_code="ocr_timeout", provider=str(getattr(provider, "name", "")), elapsed_ms=elapsed_ms)
    if "error_type" in box:
        return OcrAttempt(error_code="ocr_failed", provider=str(getattr(provider, "name", "")), elapsed_ms=elapsed_ms)
    raw_text = str(box.get("text") or "")
    cleaned = clean_ocr_text(raw_text)
    # OCR 返回空/清理后无正文按 ocr_empty 处理，绝不能把空文本送进条款结构闸或造条款。
    if not cleaned.lines:
        return OcrAttempt(
            error_code="ocr_empty",
            provider=str(getattr(provider, "name", "")),
            elapsed_ms=elapsed_ms,
            removed_furniture=cleaned.removed_furniture,
            attachment_lines_dropped=cleaned.attachment_lines_dropped,
        )
    # 仅记录计数/耗时，不记录 OCR 原文或用户制度内容。
    logger.info(
        "policy OCR done: provider=%s chars=%d clauses_lines=%d elapsed_ms=%d furniture=%d attachment_dropped=%d",
        getattr(provider, "name", "?"),
        len(raw_text),
        len(cleaned.lines),
        elapsed_ms,
        cleaned.removed_furniture,
        cleaned.attachment_lines_dropped,
    )
    return OcrAttempt(
        text="\n".join(cleaned.lines),
        error_code="",
        provider=str(getattr(provider, "name", "")),
        elapsed_ms=elapsed_ms,
        removed_furniture=cleaned.removed_furniture,
        attachment_lines_dropped=cleaned.attachment_lines_dropped,
    )
