# 模块：项目/下载/能力服务脚本
"""下载能力判定服务：把「标准号 + 来源站」解析成可下载性 / 下载类型 / 适配器。

数据来源（按优先级）：
1. DB 三表 `download_site` / `download_type` / `site_download_capability`（迁移 v77 seed，
   设计见 `docs/plans/2026-11-29-download-capability-table-design.md`）；
2. **安全网**：表缺失、查询失败、或矩阵未命中时，回退到 engine 既有代码分支的等价规则
   （GB 家族 → `openstd_download` 全文；其余无适配器）。回退路径与表数据独立，
   因此「迁移未跑/表被删」不会让下载链失效。

缓存：整张能力矩阵按 db 路径缓存 `_MATRIX_TTL_SECONDS` 秒（进程内、加锁）。本批没有写端点，
TTL 足够；未来 admin 写能力后调用 `invalidate_cache()` 即可立即生效。
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from ..core.std_utils import classify_std_code, is_gb_code, parse_std_number

logger = logging.getLogger(__name__)

# 当前唯一可下载出口（GB 全文）；与 engine 的 `_OPENSTD_SITE_NAME` 同值。
OPENSTD_DOWNLOAD_SITE = "openstd_download"

# 第 2 个下载出口（2026-12-07，#11）：重庆 DB50 地方标准全文 PDF（`sacinfo` 系平台只有题录）。
# 站点实现见 `pilotstd/download/adapters/cqis_download.py`；`site_name` 必须与常量一致。
CQIS_DOWNLOAD_SITE = "cqis_download"

# 查询站 → 下载站映射（唯一真相源：engine 的 `_QUERY_TO_DOWNLOAD_SITE` 再导出本表）。
# ⚠️ 不要为「覆盖所有查询站」而补全：只有 openstd 能下载，补全会把国外标准也路由过去，
# 破坏「非国标应返回清晰错误而非缺 hcno」契约（docs/reference/download-pipeline.md §7.1）。
QUERY_TO_DOWNLOAD_SITE: dict[str, str] = {"std_gov": OPENSTD_DOWNLOAD_SITE}

# 标准代号族 → 下载站（**代码兜底**，2026-12-07 #11）：非 GB 出口按标准性质路由，
# **不看查询站点**——DB50 的权威全文只在重庆平台，无论哪条查询链答出来都能下。
# ⚠️ 为什么不写进能力表 seed（迁移 v77）：迁移源码受 P-106 校验和约束不可改、本批不改 schema；
# 表命中仍然优先（`resolve` 先查 `site_download_capability`），后续能力表维护批次补齐新出口行后，
# 本映射只作表缺失/未命中时的安全网（与既有 `_fallback` 同一定位）。
CODE_TO_DOWNLOAD_SITE: dict[str, str] = {
    "DB50": CQIS_DOWNLOAD_SITE,
    "DB50/T": CQIS_DOWNLOAD_SITE,
}

# 下载类型键（与 download_type.type_key 一致）
TYPE_FULL_TEXT = "full_text"
TYPE_METADATA_ONLY = "metadata_only"
TYPE_REQUIRES_LOGIN = "requires_login"
TYPE_UNSUPPORTED = "unsupported"

# 能力矩阵里的标准类型键：GB 家族统一为 `GB`，其余取 classify_std_code 的分类名。
STD_TYPE_GB = "GB"
STD_TYPE_UNKNOWN = "unknown"

# reason 是稳定机器键（前端按 type 走 i18n，不翻译 reason）
REASON_FULL_TEXT = "full_text_available"
REASON_METADATA_ONLY = "metadata_only"
REASON_REQUIRES_LOGIN = "requires_login"
REASON_NO_ADAPTER = "no_adapter_for_std_type"

# 矩阵缓存 TTL：本批无写端点，60 秒足以吸收聚合页连发；未来写端点走 invalidate_cache()。
_MATRIX_TTL_SECONDS = 60.0

_MATRIX_SQL = (
    "SELECT s.site_key AS site_key, c.std_type AS std_type, t.type_key AS type_key, "
    " c.requires_hcno AS requires_hcno "
    "FROM site_download_capability c "
    "JOIN download_site s ON s.id = c.site_id "
    "JOIN download_type t ON t.id = c.download_type_id "
    "WHERE c.enabled = 1 AND s.enabled = 1"
)

_lock = threading.Lock()
# db 路径 → (缓存时间, 矩阵)；矩阵为 None 表示「表不可用」也已缓存，避免每次调用重试 DB。
_matrix_cache: dict[str, tuple[float, Optional[dict[str, dict[str, dict[str, Any]]]]]] = {}


@dataclass(frozen=True)
class Capability:
    """单条标准的下载能力判定结果（`to_api()` 即 `GET /api/download/capabilities` 的条目）。"""

    downloadable: bool
    download_type: str
    adapter: str = ""
    reason: str = ""
    requires_hcno: bool = False
    # 判定来源：`table`（DB 矩阵命中）/ `fallback`（表缺失/未命中的代码兜底）
    source: str = "fallback"

    def to_api(self) -> dict[str, Any]:
        """转为 API 契约字段（`type` 是外键名，`source` 不对外暴露）。"""
        return {
            "downloadable": self.downloadable,
            "type": self.download_type,
            "adapter": self.adapter,
            "reason": self.reason,
            "requires_hcno": self.requires_hcno,
        }


def invalidate_cache() -> None:
    """清空矩阵缓存（表变更后调用；本批无写端点，仅测试与运维使用）。"""
    with _lock:
        _matrix_cache.clear()


def _db_cache_key(db: Any) -> str:
    """缓存键：优先用 db 路径（同一进程多库时互不串味），取不到退化为对象 id。"""
    path = getattr(db, "path", "")
    return str(path) if path else f"db:{id(db)}"


def _load_matrix(db: Any) -> Optional[dict[str, dict[str, dict[str, Any]]]]:
    """读取并缓存 {site_key: {std_type: row}}；任何 DB 异常都返回 None（走兜底）。

    表缺失（未迁移的旧库）不是错误：启动时迁移会补表，但只读调用仍可能早于迁移完成，
    这里必须降级而不是抛，否则下载/聚合页会被一张辅助表拖垮。
    """
    key = _db_cache_key(db)
    now = time.monotonic()
    with _lock:
        cached = _matrix_cache.get(key)
    if cached is not None and now - cached[0] < _MATRIX_TTL_SECONDS:
        return cached[1]

    matrix: Optional[dict[str, dict[str, dict[str, Any]]]] = None
    try:
        rows = db.fetchall(_MATRIX_SQL)
        matrix = {}
        for row in rows:
            site_key = str(row.get("site_key") or "")
            std_type = str(row.get("std_type") or "")
            if not site_key or not std_type:
                continue
            matrix.setdefault(site_key, {})[std_type] = {
                "type_key": str(row.get("type_key") or TYPE_UNSUPPORTED),
                "requires_hcno": bool(row.get("requires_hcno")),
            }
    except Exception as exc:  # noqa: BLE001 - 表缺失/连接异常统一降级到代码兜底
        # 不静默：首次（或 TTL 到期后）留下可见日志，便于发现「迁移没跑」类问题
        logger.warning("download capability table unavailable, fallback to code rules: %s", exc)

    with _lock:
        _matrix_cache[key] = (now, matrix)
    return matrix


def _std_type(number: str) -> str:
    """标准类型键：GB 家族统一 `GB`，其余按分类名（industry/db/foreign/...），解析不出为 unknown。"""
    parsed = parse_std_number(number or "")
    code = str(parsed.get("raw_code") or "") if parsed else ""
    if is_gb_code(code):
        return STD_TYPE_GB
    if not code:
        return STD_TYPE_UNKNOWN
    return classify_std_code(code) or STD_TYPE_UNKNOWN


def _cap_from_row(row: dict[str, Any], site_key: str) -> Capability:
    """把矩阵行转成 Capability：只有 full_text / requires_login 算可下载（有出口）。"""
    type_key = str(row.get("type_key") or TYPE_UNSUPPORTED)
    requires_hcno = bool(row.get("requires_hcno"))
    if type_key == TYPE_FULL_TEXT:
        return Capability(True, type_key, site_key, REASON_FULL_TEXT, requires_hcno, "table")
    if type_key == TYPE_REQUIRES_LOGIN:
        return Capability(True, type_key, site_key, REASON_REQUIRES_LOGIN, requires_hcno, "table")
    if type_key == TYPE_METADATA_ONLY:
        # 仅元数据：站点能答元数据但拿不到文件，故不可下载、也没有下载适配器
        return Capability(False, type_key, "", REASON_METADATA_ONLY, requires_hcno, "table")
    return Capability(False, TYPE_UNSUPPORTED, "", REASON_NO_ADAPTER, requires_hcno, "table")


def _fallback(std_type: str) -> Capability:
    """engine 既有代码分支的等价规则（表缺失/未命中时的安全网）。"""
    if std_type == STD_TYPE_GB:
        # 国标全文只在 openstd，与哪个查询站点答出来的无关（见 download-pipeline.md §7.1）
        return Capability(True, TYPE_FULL_TEXT, OPENSTD_DOWNLOAD_SITE, REASON_FULL_TEXT, True, "fallback")
    return Capability(False, TYPE_UNSUPPORTED, "", REASON_NO_ADAPTER, False, "fallback")


def _raw_code(number: str) -> str:
    """取标准代号（`GB/T`、`DB50/T` 等，保留斜杠）；解析不出返回空串。"""
    parsed = parse_std_number(number or "")
    return str(parsed.get("raw_code") or "") if parsed else ""


def _resolve_site(std_type: str, source_site: str, raw_code: str) -> str:
    """决定本次判定要查哪个下载站。

    - GB 家族固定 openstd（按标准性质，不看来源站）；
    - 已接出口的非国标族（`CODE_TO_DOWNLOAD_SITE`）按代号路由（同样不看来源站）；
    - 其余非国标只看查询站映射（当前唯一一条 `std_gov→openstd`，用于"该站答出的非国标
      也不该误路由到 openstd"的既有收口：表里非国标行是 unsupported）。
    """
    if std_type == STD_TYPE_GB:
        return OPENSTD_DOWNLOAD_SITE
    code_site = CODE_TO_DOWNLOAD_SITE.get((raw_code or "").strip().upper())
    if code_site:
        return code_site
    return QUERY_TO_DOWNLOAD_SITE.get((source_site or "").strip(), "")


def resolve(number: str, source_site: str = "", db: Any = None) -> Capability:
    """解析单条标准的下载能力；`db` 为空或表不可用时按代码规则兜底。"""
    std_type = _std_type(number)
    raw_code = _raw_code(number)
    site_key = _resolve_site(std_type, source_site, raw_code)
    if site_key and db is not None:
        matrix = _load_matrix(db)
        row = (matrix or {}).get(site_key, {}).get(std_type)
        if row:
            return _cap_from_row(row, site_key)
    # 能力表未命中：非 GB 且代号已接出口 → 代码兜底为可下载（不改映射/不猜站点）
    if std_type != STD_TYPE_GB and CODE_TO_DOWNLOAD_SITE.get(raw_code.strip().upper()) == site_key:
        return Capability(True, TYPE_FULL_TEXT, site_key, REASON_FULL_TEXT, False, "fallback")
    return _fallback(std_type)


def batch_resolve(
    numbers: Sequence[str],
    source_sites: Optional[Sequence[str]] = None,
    db: Any = None,
) -> dict[str, Capability]:
    """批量解析（聚合页/收藏页一次标注）；`source_sites` 按下标与 `numbers` 对齐，缺省为空串。

    返回「标准号 → Capability」映射；空标准号与重复标准号只保留首次出现的结果。
    """
    sites = list(source_sites or [])
    result: dict[str, Capability] = {}
    for index, raw_number in enumerate(numbers):
        number = (raw_number or "").strip()
        if not number or number in result:
            continue
        source_site = sites[index] if index < len(sites) else ""
        result[number] = resolve(number, source_site, db=db)
    return result
