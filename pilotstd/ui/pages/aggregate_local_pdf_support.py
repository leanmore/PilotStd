# 模块：项目/界面/页面/聚合搜索本地命中支持
"""本地命中数据规整与本地 PDF 打开校验（从面板拆出，控制 G-010 单文件规模）。

- 命中规整/标题/页码/文件名列：只做展示语义，不返回路径/整页正文；
- ``resolve_local_pdf_path``：按 lineage_id 查 DB + ACTIVE + 允许根 + `.pdf` + 存在；
- ``open_local_pdf``：校验后交系统默认 PDF 查看器（``opener`` 仅测试注入）。
"""

from __future__ import annotations

import logging
import os
from typing import Any

from pilotstd.core._self_check import resolve_library_root
from pilotstd.core.path_guard import get_allowed_roots, normalize_path
from pilotstd.i18n import _ as tr

logger = logging.getLogger(__name__)

_HIT_KEYS = ("lineage_id", "standard_number", "standard_name", "status", "page_no", "snippet", "file_name")
# 页码缺失/非法时的展示兜底（仅展示；打开动作不依赖页码）。
_PAGE_FALLBACK = 1
# 文件状态字段的 ACTIVE 字面量（与 archive_pdf_lineage.file_status/Web 路由同口径）。
_ACTIVE_FILE_STATUS = "ACTIVE"


def _hit_mapping(hit: Any) -> dict[str, Any]:
    """把命中统一成 dict：支持 LocalPdfHit/to_dict/属性对象；缺字段补空串。"""
    if isinstance(hit, dict):
        raw: dict[str, Any] = hit
    else:
        to_dict = getattr(hit, "to_dict", None)
        if callable(to_dict):
            raw = dict(to_dict() or {})
        else:
            raw = {key: getattr(hit, key, "") for key in _HIT_KEYS}
    mapped = {key: raw.get(key, "") for key in _HIT_KEYS}
    page: int | None = None
    try:
        page = int(mapped["page_no"] or 0)
    # page_no 非数字回退占位值，避免展示层因脏数据崩溃。
    except (TypeError, ValueError):
        page = None
    mapped["page_no"] = page if page and page > 0 else _PAGE_FALLBACK
    for key in ("lineage_id", "standard_number", "standard_name", "status", "snippet", "file_name"):
        mapped[key] = str(mapped.get(key) or "")
    return mapped


def _hit_title(hit: dict[str, Any]) -> str:
    """命中标题：标准号优先；无标准号回退文件名，再回退标准名称。"""
    return str(hit.get("standard_number") or hit.get("file_name") or hit.get("standard_name") or "")


def _hit_page_text(hit: dict[str, Any]) -> str:
    """页码展示文案（三语）；仅为展示，不参与打开动作。"""
    return tr("aggregate_search.local.page").format(n=int(hit.get("page_no") or _PAGE_FALLBACK))


def _hit_file_text(hit: dict[str, Any]) -> str:
    """文件名列：标题已是文件名时不重复展示（与 Web 同口径）。"""
    file_name = str(hit.get("file_name") or "")
    return "" if file_name == _hit_title(hit) else file_name


def resolve_local_pdf_path(db: Any, lineage_id: str, config: Any = None) -> str | None:
    """按 lineage_id 解析可打开的本地 PDF 真实路径；不满足校验返回 None。

    校验顺序：DB 可读 → 记录存在且 ``file_status=ACTIVE`` → 当前路径为 ``.pdf`` →
    归一路径落在允许根内 → 文件真实存在。不向调用方返回/记录路径之外的诊断信息，
    避免把库根结构暴露给 UI 或日志。
    """
    # 无 DB 或 lineage_id 为空直接判不可打开，避免无意义查询/误开文件。
    if db is None or not str(lineage_id or ""):
        return None
    try:
        row = db.fetchone(
            "SELECT current_path, file_status FROM archive_pdf_lineage WHERE lineage_id=?",
            (str(lineage_id),),
        )
    except Exception:
        # 单条记录查询失败按不可打开处理并留痕；不把 DB 异常暴露到界面。
        logger.warning("local pdf lineage query failed", exc_info=True)
        return None
    # 记录缺失/非 ACTIVE 按不可打开处理，避免打开已移走或失效文件。
    if row is None or str(row.get("file_status") or "") != _ACTIVE_FILE_STATUS:
        return None
    path = str(row.get("current_path") or "")
    # 仅打开 .pdf，拒绝其它扩展名以免越权读取。
    if not path or not path.lower().endswith(".pdf"):
        return None
    real = normalize_path(path)
    for root in get_allowed_roots(resolve_library_root(config)):
        real_root = normalize_path(root)
        if real == real_root or real.startswith(real_root + os.sep):
            if os.path.isfile(real):
                return real
    return None


def _open_with_desktop(path: str) -> bool:
    """交给系统默认 PDF 查看器；返回是否成功发起打开（不保证查看器内部渲染成功）。"""
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices

    return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(path)))


def open_local_pdf(db: Any, lineage_id: str, config: Any = None, *, opener: Any = None) -> bool:
    """校验并打开本地 PDF；``opener`` 仅供测试注入（默认系统默认查看器）。"""
    real = resolve_local_pdf_path(db, lineage_id, config)
    if real is None:
        return False
    open_fn = opener if opener is not None else _open_with_desktop
    try:
        return bool(open_fn(real))
    except Exception:
        # 系统查看器/ShellExecute 失败只留痕并返回 False，由面板显示可见失败提示。
        logger.warning("local pdf open action failed: lineage=%s", lineage_id, exc_info=True)
        return False


__all__ = [
    "open_local_pdf",
    "resolve_local_pdf_path",
]
