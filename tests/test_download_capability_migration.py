# 模块：测试/下载能力迁移脚本
"""v77 迁移契约：三表结构、seed 内容、幂等（重复执行不重复插）、映射快照与 engine 一致。

设计依据：`docs/plans/2026-11-29-download-capability-table-design.md` §3。
"""

from __future__ import annotations

import pytest

from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, Database
from pilotstd.core.db._migrate_v77_download_capability import (
    _QUERY_TO_DOWNLOAD_SITE_SNAPSHOT,
    _migrate_v77_download_capability,
)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    """模块级真实库：跑完整迁移链（含 v77），多个用例共享以省迁移时间。"""
    path = tmp_path_factory.mktemp("v77") / "cap.db"
    database = Database(str(path))
    try:
        yield database
    finally:
        database.close_all()


def _counts(database: Database) -> tuple[int, int, int]:
    """三表当前行数（幂等断言用）。"""
    return tuple(  # type: ignore[return-value]
        len(database.fetchall(f"SELECT id FROM {table}"))
        for table in ("download_site", "download_type", "site_download_capability")
    )


def test_migration_registered_and_schema_version() -> None:
    """v77 已注册，且 CURRENT_SCHEMA_VERSION 已推进到 77。"""
    assert MIGRATIONS[77] is _migrate_v77_download_capability
    assert CURRENT_SCHEMA_VERSION >= 77  # 不写死精确版本，避免每次加迁移假红


def test_tables_created(db: Database) -> None:
    """三表都以 IF NOT EXISTS 建出（表存在则跳过 = 回滚安全）。"""
    tables = {row["name"] for row in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"download_site", "download_type", "site_download_capability"} <= tables


def test_seed_site_and_types(db: Database) -> None:
    """seed：唯一可下载站点 openstd_download + 四种下载类型。"""
    site = db.fetchone("SELECT * FROM download_site WHERE site_key = 'openstd_download'")
    assert site is not None
    assert site["adapter_module"] == "pilotstd.download.adapters.openstd_download"
    assert site["enabled"] == 1
    assert site["base_url"].startswith("https://openstd.samr.gov.cn/")

    type_keys = {row["type_key"] for row in db.fetchall("SELECT type_key FROM download_type")}
    assert type_keys == {"full_text", "metadata_only", "requires_login", "unsupported"}


def test_seed_gb_full_text_requires_hcno(db: Database) -> None:
    """国标（GB/GB/T/GB/Z 归为 GB 类型）→ openstd 全文，且 requires_hcno=1。"""
    row = db.fetchone(
        "SELECT t.type_key, c.requires_hcno FROM site_download_capability c "
        "JOIN download_site s ON s.id = c.site_id "
        "JOIN download_type t ON t.id = c.download_type_id "
        "WHERE s.site_key = 'openstd_download' AND c.std_type = 'GB'"
    )
    assert row is not None
    assert row["type_key"] == "full_text"
    assert row["requires_hcno"] == 1


@pytest.mark.parametrize(
    "std_type",
    ["industry", "db", "group", "iso_iec", "foreign", "sample", "enterprise", "unknown"],
)
def test_seed_non_gb_types_are_unsupported(db: Database, std_type: str) -> None:
    """非国标标准类型（HJ/SH/ASME/NB/JJG… 归入各类）一律 unsupported、不需 hcno。"""
    row = db.fetchone(
        "SELECT t.type_key, c.requires_hcno FROM site_download_capability c "
        "JOIN download_site s ON s.id = c.site_id "
        "JOIN download_type t ON t.id = c.download_type_id "
        "WHERE s.site_key = 'openstd_download' AND c.std_type = ?",
        (std_type,),
    )
    assert row is not None, f"{std_type} 必须显式 seed 为 unsupported（而不是留空走兜底）"
    assert row["type_key"] == "unsupported"
    assert row["requires_hcno"] == 0


def test_seed_idempotent(db: Database) -> None:
    """重复执行迁移函数不重复插行、不报错（生产重入/回滚安全）。"""
    before = _counts(db)
    _migrate_v77_download_capability(db)
    _migrate_v77_download_capability(db)
    assert _counts(db) == before


def test_seed_mapping_snapshot_matches_engine() -> None:
    """迁移里的「查询站→下载站」快照必须与 engine 现值一致（防 seed 与代码漂移）。"""
    from pilotstd.download.engine import DownloadEngine

    assert _QUERY_TO_DOWNLOAD_SITE_SNAPSHOT == dict(DownloadEngine._QUERY_TO_DOWNLOAD_SITE)
