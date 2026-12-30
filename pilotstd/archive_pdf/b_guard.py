"""归档 PDF B 通道只读 guard：签名/加密/提取权限检测与路由。

本模块只读取字节与 PDF 结构，不写文件、不尝试破解口令。签名文件允许进入 B
（原文件不动）；加密文件仅在空用户口令可解密且权限位明确允许文本提取时进入 B，
其余情况返回跳过原因，由调用方记录 SKIPPED，不改写任何内容。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader
from pypdf.constants import UserAccessPermissions

SKIP_ENCRYPTED_PASSWORD_REQUIRED = "encrypted_password_required"
SKIP_ENCRYPTION_PERMISSIONS_UNKNOWN = "encryption_permissions_unknown"
SKIP_ENCRYPTION_PERMISSIONS_INVALID = "encryption_permissions_invalid"
SKIP_EXTRACT_PERMISSION_DENIED = "extract_permission_denied"

# 签名标记扫描原始字节：签名位于表单签名字典中，解析库不提供稳定的签名检测接口；
# 命中仅用于“标记签名并允许只读 B”，不会修改或验证签名有效性，误报代价只是多一个只读标记。
_SIGNATURE_PATTERNS = (
    re.compile(rb"/ByteRange"),
    re.compile(rb"/Type\s*/Sig\b"),
    re.compile(rb"/FT\s*/Sig\b"),
)


class PdfGuardParseError(RuntimeError):
    """PDF 结构无法解析；调用方按永久失败记录，不尝试读取页面内容。"""


@dataclass(frozen=True)
class GuardResult:
    """只读 guard 结果；skip_reason 为空表示允许进入 B。"""

    signature_detected: bool
    encryption_detected: bool
    skip_reason: str | None
    permissions: int | None = None
    # 加密 PDF 的渲染许可只用于决定能否做空白检测/OCR；None 表示口令/权限未知而无法判断。
    render_allowed: bool | None = None

    @property
    def allowed(self) -> bool:
        """是否允许进入 B 只读索引。"""
        return self.skip_reason is None


def inspect_pdf(raw: bytes) -> GuardResult:
    """检测签名、加密与提取权限；解析失败抛 PdfGuardParseError。"""
    signature_detected = any(pattern.search(raw) for pattern in _SIGNATURE_PATTERNS)
    try:
        reader = PdfReader(BytesIO(raw), strict=False)
        is_encrypted = bool(reader.is_encrypted)
    except Exception as exc:  # pypdf 对损坏/截断 PDF 会抛多种异常
        # 结构不可解析时不能假设可安全跳过或可读；按失败留痕，避免把损坏文件误当扫描件。
        # i18n-allow: 内部异常
        raise PdfGuardParseError("PDF 结构解析失败") from exc
    if not is_encrypted:
        # 未加密 PDF 没有权限位限制，正常渲染/OCR/文本抽取都允许。
        return GuardResult(signature_detected, False, None, None, True)
    return _inspect_encrypted(signature_detected, reader)


def _inspect_encrypted(signature_detected: bool, reader: PdfReader) -> GuardResult:
    """加密 PDF：只尝试空用户口令；权限不明/不允许一律跳过。"""
    try:
        decrypted = reader.decrypt("")
    except Exception as exc:  # 加密字典损坏/算法不支持时按解析失败处理
        # i18n-allow: 内部异常
        raise PdfGuardParseError("加密 PDF 解密检查失败") from exc
    if not decrypted:
        # 需要口令才能打开：不尝试常见口令/空口令外的绕过，保留原文件并跳过。
        return GuardResult(signature_detected, True, SKIP_ENCRYPTED_PASSWORD_REQUIRED, None, None)
    if reader.are_permissions_valid is False:
        # AES-256 的 /Perms 校验失败说明权限位不可信，宁可跳过也不按不可信权限提取。
        return GuardResult(signature_detected, True, SKIP_ENCRYPTION_PERMISSIONS_INVALID, None, None)
    permissions = reader.user_access_permissions
    if permissions is None:
        return GuardResult(signature_detected, True, SKIP_ENCRYPTION_PERMISSIONS_UNKNOWN, None, None)
    render_allowed = _render_allowed(permissions)
    if not (int(permissions) & int(UserAccessPermissions.EXTRACT_TEXT_AND_GRAPHICS)):
        # 用户口令可打开但显式禁止文本提取：只读跳过，不因 PDFium 仍能渲染而绕过限制。
        return GuardResult(signature_detected, True, SKIP_EXTRACT_PERMISSION_DENIED, int(permissions), render_allowed)
    return GuardResult(signature_detected, True, None, int(permissions), render_allowed)


def _render_allowed(permissions: int) -> bool:
    """从权限位判断是否允许渲染（空白检测/OCR）。

    PDF 权限位没有独立的“屏幕渲染”位；取打印/高质量打印位作为渲染许可的保守依据。
    仅允许文本提取而没有打印位时，B 只索引已有文字层，不渲染页面做空白检测/OCR。
    """
    render_bits = int(UserAccessPermissions.PRINT) | int(UserAccessPermissions.PRINT_TO_REPRESENTATION)
    return bool(int(permissions) & render_bits)
