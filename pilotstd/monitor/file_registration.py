# 模块：项目/监控/统一文件登记（归档管道 v2）
"""标准索引（file_index/standards）与 doc_index 的**唯一登记入口**。

边界：一个 path 只能属于一种 kind；调用方不得直接写两张索引。
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

from pilotstd.core.status import Status
from pilotstd.core.time_utils import iso_now

from . import doc_index


class RegistrationKind(str, Enum):
    """登记类型。"""

    STANDARD = "standard"
    DOC = "doc"


class RegistrationConflict(Exception):
    """同一 path 已在另一张索引登记。"""


# 唯一入口：调用方不得绕过本类直接写 file_index/doc_index。
class FileRegistrationService:
    """标准/资料索引的统一登记器（先落盘后登记由调用方保证）。"""

    def __init__(self, db: Any, library_root: str | None = None) -> None:
        self._db = db
        self._root = str(Path(library_root).resolve()) if library_root else ""

    # 标准侧路径先查 file_index，再兼容旧 standards.local_path。
    def _is_standard_path(self, path: str) -> bool:
        if self._db.fetchone("SELECT 1 AS x FROM file_index WHERE file_path=?", (path,)):
            return True
        # standards.local_path 也可能已有登记（旧数据）
        if self._db.fetchone("SELECT 1 AS x FROM standards WHERE local_path=?", (path,)):
            return True
        return False

    # 资料侧只查 doc_index。
    def _is_doc_path(self, path: str) -> bool:
        return self._db.fetchone("SELECT 1 AS x FROM doc_index WHERE path=?", (path,)) is not None

    # 资料登记：先做跨索引互斥，再 UPSERT。
    def register_doc(
        self,
        *,
        path: str,
        sha256: str,
        size: int,
        source: str,
        reason: str,
        status: str = "active",
    ) -> dict[str, Any]:
        """登记资料；若同 path 已在标准索引则拒绝（跨索引互斥）。"""
        if self._is_standard_path(path):
            raise RegistrationConflict(f"path already registered as standard: {path}")
        return doc_index.upsert_doc(
            self._db,
            path=path,
            sha256=sha256,
            size=size,
            source=source,
            reason=reason,
            status=status,
            now=iso_now(),
        )

    # 标准登记：与资料互斥；文件索引失败由调用方补偿。
    def register_standard(
        self,
        *,
        path: str,
        sha256: str,
        size: int,
        logical_code: str = "",
        number: int = 0,
        year: int = 0,
        part: int = -1,
        name: str = "",
    ) -> None:
        """登记标准文件；若同 path 已在 doc_index 则拒绝（跨索引互斥）。"""
        if self._is_doc_path(path):
            raise RegistrationConflict(f"path already registered as doc: {path}")
        stamp = iso_now()
        self._db.execute(
            """INSERT INTO file_index
                   (file_path, logical_code, number, year, part, std_name, file_hash, status, scanned_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(file_path) DO UPDATE SET
                   logical_code=excluded.logical_code,
                   number=excluded.number,
                   year=excluded.year,
                   part=excluded.part,
                   std_name=excluded.std_name,
                   file_hash=excluded.file_hash,
                   scanned_at=excluded.scanned_at""",
            # i18n-allow: file_index.status 既有数据库值，不是 UI 文案
            (path, logical_code, int(number), int(year), int(part), name, sha256, Status.ACTIVE.value, stamp),
        )

    def register(
        self,
        kind: RegistrationKind,
        *,
        path: str,
        sha256: str,
        size: int,
        source: str = "",
        reason: str = "",
    ) -> Any:
        """按 kind 分派；禁止同 path 双登记。"""
        if kind == RegistrationKind.DOC:
            return self.register_doc(path=path, sha256=sha256, size=size, source=source, reason=reason)
        if kind == RegistrationKind.STANDARD:
            return self.register_standard(path=path, sha256=sha256, size=size)
        raise ValueError(kind)


__all__ = ["FileRegistrationService", "RegistrationConflict", "RegistrationKind"]
