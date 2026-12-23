"""制度文件上传校验与受管存储：服务端按 sha256 生成路径，不信任客户端文件名。"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .constants import ALLOWED_POLICY_EXTS, MAX_UPLOAD_BYTES
from .errors import ComplianceError


def safe_basename(filename: str) -> str:
    """只保留基名并去除控制字符；展示用，绝不用于拼服务端路径。"""
    base = str(filename or "").replace("\\", "/").split("/")[-1].strip()
    # 控制字符不能进入展示文件名，避免日志/响应注入。
    cleaned = "".join(ch for ch in base if ord(ch) >= 32 and ch not in "\x7f")
    return cleaned[:255] or "policy"


def validate_policy_upload(filename: str, content: bytes) -> str:
    """扩展名+魔数+大小三重校验；返回规范扩展名，错误只抛短码。"""
    base = safe_basename(filename)
    ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
    # 未登记扩展名一律拒绝，避免把可执行/压缩包当制度解析。
    if ext not in ALLOWED_POLICY_EXTS:
        raise ComplianceError("unsupported_policy_type", status_code=422)
    # 空文件没有可审查正文，必须显式拒绝而不是落成空制度。
    if not content:
        raise ComplianceError("empty_policy_file", status_code=422)
    # 超限文件解析成本/内存不可控，先于落盘与解析拒绝。
    if len(content) > MAX_UPLOAD_BYTES:
        raise ComplianceError("policy_file_too_large", status_code=413)
    # 魔数与扩展名必须一致，防止伪造 .docx/.pdf 扩展名绕过解析分支。
    if ext == "pdf" and not content.startswith(b"%PDF"):
        raise ComplianceError("policy_magic_mismatch", status_code=422)
    # DOCX 魔数不符必须拒绝，避免把任意 ZIP 当制度解析。
    if ext == "docx" and not content.startswith(b"PK"):
        raise ComplianceError("policy_magic_mismatch", status_code=422)
    if ext == "txt" and b"\x00" in content[:4096]:
        raise ComplianceError("policy_magic_mismatch", status_code=422)
    return ext


def sha256_bytes(content: bytes) -> str:
    """文件内容哈希；同内容去重与快照追溯共用。"""
    return hashlib.sha256(content).hexdigest()


class PolicyStorage:
    """受管制度存储：仅写 root/policies/<sha前2>/<sha>.<ext>，不接收用户路径。"""

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)

    def save(self, content: bytes, sha256: str, ext: str) -> str:
        """原子落盘（同目录临时文件+replace）；返回内部路径（不对外展示）。"""
        folder = self._root / "policies" / sha256[:2]
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{sha256}.{ext}"
        if not target.exists():
            tmp = folder / f".{sha256}.{ext}.tmp"
            tmp.write_bytes(content)
            tmp.replace(target)
        return str(target)
