# 模块：迁移 v77 — 可下载站点 / 下载类型 / 站点能力矩阵
"""v77：建立下载能力三表并 seed 现有硬编码规则（设计见
`docs/plans/2026-11-29-download-capability-table-design.md`）。

背景（2026-11-29）：聚合搜索页需要在结果行上回答「这条标准能不能下载、用什么适配器、
下载类型是什么」，而当前这些判断散落在 `pilotstd/download/engine.py` 的
`_QUERY_TO_DOWNLOAD_SITE` 映射与「GB 类→openstd」分支里（代码硬编码、无法运营）。

三条约束：
- **幂等**：全部 `CREATE TABLE/INDEX IF NOT EXISTS` + `INSERT OR IGNORE`，重复执行零副作用
  （生产回滚/重入安全）；
- **seed 是初始快照**：值取自 v0.227.0 的 engine 映射与 GB 分类规则；迁移源码受 P-106 校验和
  约束不可再改，后续能力演进走表维护（本批不提供写端点）；
- **展示名用 i18n key**：`display_name` 存 `download.site.*` / `download.type.*` 键，
  不在 DB 里固化中文（后续 i18n 直接消费）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ._constants import migration

# 下载站点：一个下载出口一行。当前唯一可下载出口是 openstd（GB 全文）。
_SEED_SITES: tuple[dict[str, Any], ...] = (
    {
        "site_key": "openstd_download",
        "display_name": "download.site.openstd_download",
        "adapter_module": "pilotstd.download.adapters.openstd_download",
        "base_url": "https://openstd.samr.gov.cn/bzgk/std",
        "rate_limit_per_min": 20,
        "notes": "Only download outlet: GB full text, requires hcno; see docs/reference/download-pipeline.md",
    },
)

# 下载类型：细粒度能力口径（design §3 的四个取值）。
_SEED_TYPES: tuple[dict[str, str], ...] = (
    {"type_key": "full_text", "display_name": "download.type.full_text", "description": "full text downloadable"},
    {"type_key": "metadata_only", "display_name": "download.type.metadata_only", "description": "metadata only"},
    {"type_key": "requires_login", "display_name": "download.type.requires_login", "description": "login required"},
    {"type_key": "unsupported", "display_name": "download.type.unsupported", "description": "no adapter"},
)

# 站点 × 标准类型矩阵：GB 全文可下（需 hcno），其余标准类型明确 unsupported。
_GB_STD_TYPE = "GB"
_UNSUPPORTED_STD_TYPES: tuple[str, ...] = (
    "industry",
    "db",
    "group",
    "iso_iec",
    "foreign",
    "sample",
    "enterprise",
    "unknown",
)
_SEED_CAPABILITIES: tuple[tuple[str, str, str, int], ...] = (
    ("openstd_download", _GB_STD_TYPE, "full_text", 1),
) + tuple(("openstd_download", std_type, "unsupported", 0) for std_type in _UNSUPPORTED_STD_TYPES)

# v0.227.0 的查询站→下载站映射快照（来源：`engine.DownloadEngine._QUERY_TO_DOWNLOAD_SITE`，
# 现由 `pilotstd/download/capability_service.py` 单点维护；本快照用于 seed 校验，防映射漂移）。
_QUERY_TO_DOWNLOAD_SITE_SNAPSHOT: dict[str, str] = {"std_gov": "openstd_download"}

_TABLE_DDL: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS download_site (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        site_key TEXT UNIQUE NOT NULL,
        display_name TEXT NOT NULL,
        adapter_module TEXT NOT NULL DEFAULT '',
        enabled INTEGER NOT NULL DEFAULT 1,
        base_url TEXT NOT NULL DEFAULT '',
        proxy_url TEXT NOT NULL DEFAULT '',
        rate_limit_per_min INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS download_type (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type_key TEXT UNIQUE NOT NULL,
        display_name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS site_download_capability (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        site_id INTEGER NOT NULL REFERENCES download_site(id),
        std_type TEXT NOT NULL,
        download_type_id INTEGER NOT NULL REFERENCES download_type(id),
        requires_hcno INTEGER NOT NULL DEFAULT 0,
        enabled INTEGER NOT NULL DEFAULT 1,
        last_verified_at TEXT,
        failure_count INTEGER NOT NULL DEFAULT 0,
        UNIQUE(site_id, std_type)
    )
    """,
)

_INDEX_DDL: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_site_cap_std ON site_download_capability(std_type, enabled)",
    "CREATE INDEX IF NOT EXISTS idx_site_cap_site ON site_download_capability(site_id, enabled)",
)


@migration(77)
def _migrate_v77_download_capability(db: Any) -> None:
    """幂等建三表 + seed 现有能力规则；表已存在/行已存在时跳过。"""
    for ddl in _TABLE_DDL:
        db.execute(ddl)
    for index_ddl in _INDEX_DDL:
        db.execute(index_ddl)

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for site in _SEED_SITES:
        db.execute(
            "INSERT OR IGNORE INTO download_site "
            "(site_key, display_name, adapter_module, enabled, base_url, proxy_url, "
            " rate_limit_per_min, notes, updated_at) "
            "VALUES (?, ?, ?, 1, ?, '', ?, ?, ?)",
            (
                site["site_key"],
                site["display_name"],
                site["adapter_module"],
                site["base_url"],
                site["rate_limit_per_min"],
                site["notes"],
                now,
            ),
        )
    for dl_type in _SEED_TYPES:
        db.execute(
            "INSERT OR IGNORE INTO download_type (type_key, display_name, description) VALUES (?, ?, ?)",
            (dl_type["type_key"], dl_type["display_name"], dl_type["description"]),
        )
    for site_key, std_type, type_key, requires_hcno in _SEED_CAPABILITIES:
        db.execute(
            "INSERT OR IGNORE INTO site_download_capability "
            "(site_id, std_type, download_type_id, requires_hcno, enabled) "
            "SELECT s.id, ?, t.id, ?, 1 FROM download_site s, download_type t "
            "WHERE s.site_key = ? AND t.type_key = ?",
            (std_type, requires_hcno, site_key, type_key),
        )
