# 容器//归档 PDF 本地文件读取端点
"""本地归档 PDF 打开：按 lineage_id 返回当前文件（只读、内联），供聚合搜索命中点开。

只经 DB 的 lineage 定位，不接受客户端传路径；再按实例允许根目录复核，避免借路由
读取库根之外的文件。认证/权限沿用全局鉴权中间件；本端点不写库、不写文件。
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import Depends
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRouter

from pilotstd.core.path_guard import get_allowed_roots, normalize_path

from ..manager import get_manager_dep

logger = logging.getLogger(__name__)
router = APIRouter(tags=["query"])


def _config_root(cfg) -> str:
    """取库根（与 organize/scanner 同口径，不自动建目录）。"""
    default_root = os.path.expanduser("~/标准")  # i18n-allow: 默认库根路径
    return os.path.abspath(
        os.path.normpath(os.environ.get("STANDARD_ROOT") or cfg.get("storage.root_dir", default_root))
    )


def _validated_pdf_path(path: str, cfg) -> str | None:
    """路径必须在允许根内且为存在 PDF；越界/非 PDF 返回 None（由调用方按 404/403 处理）。"""
    # 仅允许 .pdf，拒绝其它类型以免越权读取或误打开。
    if not path or not path.lower().endswith(".pdf"):
        return None
    # 用与 path_guard 相同的 realpath 归一后比较；不用异常驱动控制流，越界直接继续下一根。
    real = normalize_path(path)
    for root in get_allowed_roots(_config_root(cfg)):
        real_root = normalize_path(root)
        if real == real_root or real.startswith(real_root + os.sep):
            if os.path.isfile(real):
                return real
    return None


@router.get("/api/query/local-pdf/{lineage_id}")
def get_local_pdf(lineage_id: str, mgr=Depends(get_manager_dep)):
    """按血缘返回本地当前文档（内联显示，浏览器用页码锚点跳页）。"""
    db = getattr(mgr, "db", None)
    if db is None:
        # i18n-allow: API 错误文案
        return JSONResponse({"error": "本地归档库不可用"}, status_code=503)
    # 仅接受 26 位 ULID，非法 ID 直接拒绝以避免无谓查库。
    if len(lineage_id) != 26:
        # i18n-allow: API 错误文案
        return JSONResponse({"error": "本地归档记录不存在"}, status_code=404)
    try:
        row = db.fetchone(
            "SELECT current_path, file_status FROM archive_pdf_lineage WHERE lineage_id=?",
            (lineage_id,),
        )
    # 查询异常转 503 并留痕，避免把数据库细节暴露给前端。
    except Exception:
        logger.warning("local pdf lineage query failed", exc_info=True)
        # i18n-allow: API 错误文案
        return JSONResponse({"error": "本地归档记录读取失败"}, status_code=503)
    # 缺失或非 ACTIVE 一律按不可访问处理，避免打开已移走/失效文件。
    if row is None or str(row.get("file_status") or "") != "ACTIVE":
        # i18n-allow: API 错误文案
        return JSONResponse({"error": "本地归档记录不存在"}, status_code=404)
    path = str(row.get("current_path") or "")
    real = _validated_pdf_path(path, getattr(mgr, "cfg", None))
    if real is None:
        # 不区分越界/缺失的具体原因，避免用路由探测库根之外的路径是否存在。
        # i18n-allow: API 错误文案
        return JSONResponse({"error": "本地 PDF 不存在或不可访问"}, status_code=404)
    return FileResponse(
        real,
        media_type="application/pdf",
        filename=Path(real).name,
        content_disposition_type="inline",
        headers={"Cache-Control": "no-store"},
    )
