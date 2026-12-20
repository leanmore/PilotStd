"""v93：Win 本地公告收藏（WG-03）。主键 standard_number；last_record_id 仅快照非外键。"""

from typing import Any

from ._constants import migration


@migration(93)
def _migrate_v93_win_favorites(db: Any) -> None:
    """新增本机收藏表：无 user_id、不引用 announcement_record.id，重解析重建记录不丢收藏。"""
    db.execute(
        "CREATE TABLE IF NOT EXISTS win_announcement_favorites ("
        "standard_number TEXT PRIMARY KEY NOT NULL,"
        "std_name TEXT NOT NULL DEFAULT '',"
        "source_site TEXT NOT NULL DEFAULT '',"
        "announcement_no TEXT NOT NULL DEFAULT '',"
        "last_record_id INTEGER,"
        "created_at TEXT NOT NULL,"
        "updated_at TEXT NOT NULL)"
    )


def downgrade_v93(db: Any) -> None:
    """受控回滚：仅删除本机收藏新表；不触碰旧公告/Web 收藏表。"""
    db.execute("DROP TABLE IF EXISTS win_announcement_favorites")
