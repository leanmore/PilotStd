"""归档 PDF 本地正文索引覆盖率（只读聚合，供 Win/Web 聚合页展示）。

统计口径（2026-12-29，P2-05）：
- ``total_active_pdfs``：``file_index`` 中 ``file_status=active`` 且扩展名 ``.pdf`` 的行数；
- ``indexed_active_pdfs``：上述 PDF 中已有 ACTIVE lineage、当前身份（``current_sha256``）且
  存在文本索引的文件数（去重 lineage）；
- ``indexed_pages`` / ``indexed_chars``：与 ``indexed_active_pdfs`` 同一集合的文本索引页/字符数；
- ``jobs``：``archive_pdf_job`` 按 status 计数（PENDING/PROCESSING/COMPLETED/PARTIAL/SKIPPED/FAILED）；
- ``unindexed_active_pdfs``：``total_active_pdfs - indexed_active_pdfs``，含历史文件/失败/跳过等。

只读、不写库、不检查文件是否存在；分母来自 file_index，不代表文件系统全量 PDF 扫描。
查询失败由调用方按降级处理（不阻断本地命中/外部聚合）。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

# 作业状态全集：与 archive_pdf_job.status 小写对应；未出现的状态在快照中补 0。
_JOB_STATUSES = ("pending", "processing", "completed", "partial", "skipped", "failed")


@dataclass(frozen=True)
class LocalPdfCoverage:
    """本地正文索引覆盖率快照（只读标量，可直接序列化）。"""

    total_active_pdfs: int
    indexed_active_pdfs: int
    unindexed_active_pdfs: int
    indexed_pages: int
    indexed_chars: int
    jobs: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        """转成 API/UI 可直接使用的字典（jobs 已补齐全部状态）。"""
        return asdict(self)


def _count(db: Any, sql: str) -> int:
    """执行只读计数 SQL；异常原样上抛由调用方降级（不吞错）。"""
    row = db.fetchone(sql)
    return int((row or {}).get("n") or 0)


def local_pdf_coverage(db: Any) -> LocalPdfCoverage:
    """读取本地正文索引覆盖率；``db`` 不可用时返回全 0 快照（不抛错）。"""
    if db is None:
        return LocalPdfCoverage(0, 0, 0, 0, 0, {key: 0 for key in _JOB_STATUSES})
    active_pdf = (
        "COALESCE(lower(file_status), 'active') = 'active' AND lower(file_path) LIKE '%.pdf'"
    )
    # 分母只统计 file_index 中 active 的 PDF 行；不检查物理文件是否存在（只读 DB 口径）。
    total = _count(db, f"SELECT COUNT(*) AS n FROM file_index WHERE {active_pdf}")
    # 分子：当前身份 ACTIVE lineage 且确有当前 sha 的文本索引；旧身份索引不计入。
    indexed_row = db.fetchone(
        "SELECT COUNT(DISTINCT l.lineage_id) AS n FROM archive_pdf_lineage l "
        "JOIN file_index fi ON fi.file_path = l.current_path "
        "WHERE l.file_status = 'ACTIVE' AND COALESCE(lower(fi.file_status), 'active') = 'active' "
        "AND lower(fi.file_path) LIKE '%.pdf' AND EXISTS ("
        "SELECT 1 FROM archive_pdf_text_index ti WHERE ti.lineage_id = l.lineage_id "
        "AND ti.current_sha256 = l.current_sha256)"
    )
    indexed = int((indexed_row or {}).get("n") or 0)
    # 页/字符与已索引文件采用同一 active PDF 集合，避免“已索引 N 份但页数来自别的集合”。
    pages_row = db.fetchone(
        "SELECT COUNT(*) AS pages, COALESCE(SUM(LENGTH(ti.text)), 0) AS chars "
        "FROM archive_pdf_text_index ti JOIN archive_pdf_lineage l "
        "ON l.lineage_id = ti.lineage_id AND l.current_sha256 = ti.current_sha256 "
        "JOIN file_index fi ON fi.file_path = l.current_path "
        "WHERE l.file_status = 'ACTIVE' AND COALESCE(lower(fi.file_status), 'active') = 'active' "
        "AND lower(fi.file_path) LIKE '%.pdf'"
    )
    pages = int((pages_row or {}).get("pages") or 0)
    chars = int((pages_row or {}).get("chars") or 0)
    # 作业计数按状态聚合；缺失状态保持 0，便于 UI 固定格式展示。
    jobs = {key: 0 for key in _JOB_STATUSES}
    for row in db.fetchall("SELECT status, COUNT(*) AS n FROM archive_pdf_job GROUP BY status"):
        key = str(row.get("status") or "").lower()
        if key in jobs:
            jobs[key] = int(row.get("n") or 0)
    return LocalPdfCoverage(
        total_active_pdfs=total,
        indexed_active_pdfs=indexed,
        unindexed_active_pdfs=max(0, total - indexed),
        indexed_pages=pages,
        indexed_chars=chars,
        jobs=jobs,
    )


__all__ = ["LocalPdfCoverage", "local_pdf_coverage"]
