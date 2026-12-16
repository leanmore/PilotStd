# 模块：项目_核心/_迁移脚本
# v92（公告本地搜索 FTS5）：解决 PF-01 全表 4 列前导 LIKE。
"""v92：公告本地搜索 FTS5。

`announcement_search_fts` 以 `announcement_record.id` 为 rowid，索引标准号、名称、
公告号、公告标题；trigram 分词支持与旧 `LIKE '%q%'` 等价的中文/编号子串检索。
触发器只跟随 `announcement_record` 的增删改；标题为空时在写入时回退到
`announcements.title`（与旧查询取公告标题的语义一致）。
"""

from typing import Any

from ._constants import migration

_FTS_TABLE = """
CREATE VIRTUAL TABLE IF NOT EXISTS announcement_search_fts USING fts5(
    standard_number,
    std_name,
    announce_no,
    announcement_title,
    tokenize='trigram'
)
"""

_TITLE_FALLBACK = (
    "COALESCE(NULLIF({title}, ''), ("
    "SELECT a.title FROM announcements a "
    "WHERE a.source_site = {source_site} AND a.announce_no = {announce_no} "
    "ORDER BY a.id DESC LIMIT 1"
    "), '')"
)
_NEW_TITLE = _TITLE_FALLBACK.format(
    title="new.announcement_title", source_site="new.source_site", announce_no="new.announce_no"
)

_TRIGGER_INSERT = f"""
CREATE TRIGGER IF NOT EXISTS announcement_search_fts_ai
AFTER INSERT ON announcement_record
BEGIN
    INSERT INTO announcement_search_fts(
        rowid, standard_number, std_name, announce_no, announcement_title
    ) VALUES (
        new.id,
        COALESCE(new.standard_number, ''),
        COALESCE(new.std_name, ''),
        COALESCE(new.announce_no, ''),
        {_NEW_TITLE}
    );
END
"""

_TRIGGER_UPDATE = f"""
CREATE TRIGGER IF NOT EXISTS announcement_search_fts_au
AFTER UPDATE OF standard_number, std_name, announce_no, announcement_title, source_site
ON announcement_record
BEGIN
    DELETE FROM announcement_search_fts WHERE rowid = old.id;
    INSERT INTO announcement_search_fts(
        rowid, standard_number, std_name, announce_no, announcement_title
    ) VALUES (
        new.id,
        COALESCE(new.standard_number, ''),
        COALESCE(new.std_name, ''),
        COALESCE(new.announce_no, ''),
        {_NEW_TITLE}
    );
END
"""

_TRIGGER_DELETE = """
CREATE TRIGGER IF NOT EXISTS announcement_search_fts_ad
AFTER DELETE ON announcement_record
BEGIN
    DELETE FROM announcement_search_fts WHERE rowid = old.id;
END
"""

_BACKFILL = """
INSERT INTO announcement_search_fts(
    rowid, standard_number, std_name, announce_no, announcement_title
)
SELECT
    id,
    COALESCE(standard_number, ''),
    COALESCE(std_name, ''),
    COALESCE(announce_no, ''),
    COALESCE(announcement_title, '')
FROM announcement_record
WHERE id NOT IN (SELECT rowid FROM announcement_search_fts)
"""

_REQUIRED_RECORD_COLUMNS = {
    "id", "source_site", "standard_number", "std_name", "announce_no", "announcement_title",
}


def _has_record_table(db: Any) -> bool:
    """稀疏/跳跃升级库可能没有公告表；只有所需列齐全时才建立同步触发器。"""
    if db.fetchone(
        "SELECT 1 AS x FROM sqlite_master WHERE type='table' AND name='announcement_record'"
    ) is None:
        return False
    return _REQUIRED_RECORD_COLUMNS <= {
        str(row["name"]) for row in db.fetchall("PRAGMA table_info(announcement_record)")
    }


@migration(92)
def _migrate_v92_announcement_search(db: Any) -> None:
    db.execute(_FTS_TABLE)
    if _has_record_table(db):
        db.execute(_BACKFILL)
        db.execute(_TRIGGER_INSERT)
        db.execute(_TRIGGER_UPDATE)
        db.execute(_TRIGGER_DELETE)
