"""Win 本地公告管理只读查询与本地收藏（WG-01..04）；不调用 Web、不写账号表。"""

from __future__ import annotations

from typing import Any

from pilotstd.core.time_utils import iso_now


class AnnouncementNotFoundError(LookupError):
    """公告不存在或来源不确定；UI 应提示重新选择来源，不猜测同号多来源归属。"""


# 统一空白口径，保留标准号原字符，不改写业务编号。
def normalize_standard_number(value: Any) -> str:
    """与 announcement_record.standard_number 的展示值同口径：仅去首尾/折叠空白，不改写编号本体。"""
    return " ".join(str(value or "").split())


# 有效状态从记录数和失败标记推导，数据库旧值不直接当最终状态。
def resolve_parse_status(parse_status: str | None, record_count: int) -> str:
    """有效状态同 Web：有记录→completed；无记录且 failed→failed；其余等待解析。"""
    if int(record_count or 0) > 0:
        return "completed"
    return "failed" if (parse_status or "").strip().lower() == "failed" else "pending"


# 兼容传入业务服务或数据库对象，测试与界面共用同一查询逻辑。
def _db(service_or_db: Any) -> Any:
    """允许 QueryHandler/AnnounceService 传入 manager.db；也允许直接传 Database 做纯查询测试。"""
    return getattr(service_or_db, "db", service_or_db)


# 只读本地公告头，按有效状态筛选后再分页，总数不随页码漂移。
def list_local_announcements(
    db_or_service: Any,
    *,
    keyword: str = "",
    source_site: str = "",
    status: str = "",
    favorite_only: bool = False,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """分页列本地公告头；不自动抓取，不读 Web。status 使用有效状态 pending/completed/failed。"""
    db = _db(db_or_service)
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 200))
    where = ["1=1"]
    params: list[Any] = []
    q = str(keyword or "").strip()
    if q:
        where.append("(TRIM(a.announce_no) LIKE ? OR a.title LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    if source_site:
        where.append("a.source_site = ?")
        params.append(source_site)
    if favorite_only:
        where.append(
            "EXISTS (SELECT 1 FROM announcement_record fr JOIN win_announcement_favorites fav "
            "ON TRIM(fav.standard_number)=TRIM(fr.standard_number) "
            "WHERE fr.announcement_id=a.id OR ((fr.announcement_id IS NULL OR fr.announcement_id=0) "
            "AND TRIM(fr.announce_no)=TRIM(a.announce_no) AND fr.source_site=a.source_site))"
        )
    base = " FROM announcements a WHERE " + " AND ".join(where)
    rows = db.fetchall(
        "SELECT a.id,a.source_site,a.pid,a.announce_no,a.title,a.publish_date,a.source_url,"
        "a.attachment_url,a.parse_status,a.created_at,a.updated_at,"
        "(SELECT COUNT(*) FROM announcement_record r WHERE r.announcement_id=a.id OR "
        "((r.announcement_id IS NULL OR r.announcement_id=0) AND TRIM(r.announce_no)=TRIM(a.announce_no) "
        "AND r.source_site=a.source_site)) AS record_count,"
        "(SELECT COUNT(*) FROM announcement_record r JOIN win_announcement_favorites fav "
        "ON TRIM(fav.standard_number)=TRIM(r.standard_number) WHERE r.announcement_id=a.id OR "
        "((r.announcement_id IS NULL OR r.announcement_id=0) AND TRIM(r.announce_no)=TRIM(a.announce_no) "
        "AND r.source_site=a.source_site)) AS favorite_count"
        + base
        + " ORDER BY a.updated_at DESC,a.publish_date DESC,a.id DESC",
        tuple(params),
    )
    items = [dict(row) for row in rows]
    for item in items:
        item["effective_status"] = resolve_parse_status(item.get("parse_status"), item.get("record_count", 0))
    wanted = str(status or "").strip()
    if wanted:
        items = [item for item in items if item["effective_status"] == wanted]
    all_items = items
    total = len(all_items)
    return {
        "items": all_items[(page - 1) * page_size : page * page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# 详情必须同时限定来源与公告号，防止同号不同来源串明细。
def get_local_announcement(db_or_service: Any, announce_no: str, source_site: str = "") -> dict[str, Any] | None:
    """按公告号+来源查详情和全部标准明细；多来源不指定则报错，禁止任取第一条。"""
    db = _db(db_or_service)
    number = str(announce_no or "").strip()
    rows = db.fetchall(
        "SELECT id,source_site,pid,announce_no,title,publish_date,source_url,attachment_url,"
        "parse_status,raw_data,created_at,updated_at FROM announcements WHERE TRIM(announce_no)=? "
        "AND (?='' OR source_site=?) ORDER BY id",
        (number, source_site, source_site),
    )
    # 找不到本地公告头返回空，避免凭公告号从标准明细伪造详情。
    if not rows:
        return None
    if len(rows) > 1:
        raise AnnouncementNotFoundError("announcement source ambiguous")
    header = dict(rows[0])
    favs = {row["standard_number"] for row in db.fetchall("SELECT standard_number FROM win_announcement_favorites")}
    records = db.fetchall(
        "SELECT id,row_index,standard_number,std_name,publish_date,implement_date,expiry_date,"
        "superseded_by,status,confidence,parser_engine,source_type,updated_at,source_site,pid "
        "FROM announcement_record WHERE announcement_id=? OR "
        "((announcement_id IS NULL OR announcement_id=0) AND TRIM(announce_no)=TRIM(?) "
        "AND source_site=?) ORDER BY row_index,standard_number,id",
        (header["id"], header["announce_no"], header["source_site"]),
    )
    header["effective_status"] = resolve_parse_status(header.get("parse_status"), len(records))
    header["record_count"] = len(records)
    header["records"] = []
    for row in records:
        item = dict(row)
        item["favorite"] = normalize_standard_number(item.get("standard_number")) in favs
        header["records"].append(item)
    return header


# 分页读取本地失败记录，只展示已有字段，不做公告级归因。
def list_failure_records(
    db_or_service: Any,
    *,
    task_type: str = "",
    source_site: str = "",
    reason_code: str = "",
    unresolved_only: bool = True,
    page: int = 1,
    page_size: int = 100,
) -> dict[str, Any]:
    """分页读 fetch_failures；不做公告级归因，不改抓取/重试状态。"""
    db = _db(db_or_service)
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 200))
    where = ["1=1"]
    params: list[Any] = []
    if task_type:
        where.append("task_type=?")
        params.append(task_type)
    if source_site:
        where.append("source_site=?")
        params.append(source_site)
    if reason_code:
        where.append("reason_code=?")
        params.append(reason_code)
    if unresolved_only:
        where.append("COALESCE(resolved,0)=0")
    sql_where = " WHERE " + " AND ".join(where)
    count = db.fetchone("SELECT COUNT(*) AS total FROM fetch_failures" + sql_where, tuple(params))
    rows = db.fetchall(
        "SELECT id,task_type,source_site,since_date,error_message,reason_code,retry_count,"
        "last_retry_at,resolved,created_at FROM fetch_failures"
        + sql_where
        + " ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?",
        tuple(params + [page_size, (page - 1) * page_size]),
    )
    unresolved = db.fetchone("SELECT COUNT(*) AS cnt FROM fetch_failures WHERE COALESCE(resolved,0)=0")
    return {
        "items": [dict(row) for row in rows],
        "total": int(count["total"] if count else 0),
        "unresolved": int(unresolved["cnt"] if unresolved else 0),
        "page": page,
        "page_size": page_size,
    }


# 人工确认只改已解决标记，不触发重试也不删除历史。
def resolve_failure_record(db_or_service: Any, failure_id: int) -> int:
    """人工确认：只把指定行 resolved 置1，不删除、不重试、不改原因/错误消息。"""
    db = _db(db_or_service)
    cur = db.execute("UPDATE fetch_failures SET resolved=1 WHERE id=?", (int(failure_id),))
    return int(getattr(cur, "rowcount", 0) or 0)


# 收藏仅记录最近展示快照，不建立会随重解析失效的外键。
def _favorite_snapshot(db: Any, standard_number: str) -> dict[str, Any] | None:
    """读取该标准号最新一条本机记录，仅作收藏展示快照。"""
    row = db.fetchone(
        "SELECT id,standard_number,std_name,source_site,announce_no FROM announcement_record "
        "WHERE TRIM(standard_number)=? ORDER BY fetched_at DESC,id DESC LIMIT 1",
        (standard_number,),
    )
    return dict(row) if row else None


# 收藏主键是标准号，重复添加保持幂等，空号和不存在号拒绝。
def add_local_favorite(db_or_service: Any, standard_number: str) -> bool:
    """幂等收藏：主键标准号；last_record_id 写当前快照但无外键，重解析后仍收藏。空号拒绝。"""
    db = _db(db_or_service)
    number = normalize_standard_number(standard_number)
    # 空标准号拒绝收藏，避免生成假主键导致重解析后身份冲突。
    if not number:
        raise ValueError("empty standard_number")
    snap = _favorite_snapshot(db, number)
    if snap is None:
        raise ValueError("standard_number not in local announcement records")
    now = iso_now()
    existing = db.fetchone("SELECT standard_number FROM win_announcement_favorites WHERE standard_number=?", (number,))
    if existing:
        return False
    db.execute(
        "INSERT INTO win_announcement_favorites(standard_number,std_name,source_site,announcement_no,"
        "last_record_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
        (
            number,
            str(snap.get("std_name") or ""),
            str(snap.get("source_site") or ""),
            str(snap.get("announce_no") or ""),
            snap.get("id"),
            now,
            now,
        ),
    )
    return True


# 取消收藏按标准号幂等删除，不触碰公告记录和网页账号收藏。
def remove_local_favorite(db_or_service: Any, standard_number: str) -> bool:
    """幂等取消收藏；只删本机收藏表，不触碰公告/Web 收藏。"""
    db = _db(db_or_service)
    number = normalize_standard_number(standard_number)
    cur = db.execute("DELETE FROM win_announcement_favorites WHERE standard_number=?", (number,))
    return int(getattr(cur, "rowcount", 0) or 0) > 0


# 收藏列表关联当前最新记录；记录暂时不存在时仍保留原收藏。
def list_local_favorites(db_or_service: Any) -> list[dict[str, Any]]:
    """本地收藏列表，按标准号关联当前公告记录（没有当前记录的收藏也保留返回）。"""
    db = _db(db_or_service)
    rows = db.fetchall(
        "SELECT f.standard_number,f.std_name,f.source_site,f.announcement_no,f.last_record_id,"
        "f.created_at,f.updated_at,r.id AS current_record_id,r.std_name AS current_std_name,"
        "r.source_site AS current_source_site,r.announce_no AS current_announce_no "
        "FROM win_announcement_favorites f LEFT JOIN announcement_record r ON r.id="
        "(SELECT r2.id FROM announcement_record r2 WHERE TRIM(r2.standard_number)=TRIM(f.standard_number) "
        "ORDER BY r2.fetched_at DESC,r2.id DESC LIMIT 1) ORDER BY f.created_at DESC,f.standard_number"
    )
    return [dict(row) for row in rows]
