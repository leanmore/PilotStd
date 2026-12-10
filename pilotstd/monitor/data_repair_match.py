# 模块：项目/监控/数据修复匹配
"""数据修复的**候选匹配**实现（从 `data_repair.py` 拆出，守 G-010 ≤400 有效行）。

本模块只做"给定一行漂移，找唯一候选"的纯匹配逻辑（读 `file_index` / `announcement_record`，
不做计划、不写库）。计划生成与单事务应用在 `pilotstd/monitor/data_repair.py`。

匹配判据（与 v0.234 离线脚本一致，生产 2026-11-30 快照验证）：

- `favorite_done_path`：同编号（年份未知则任意年）+ 代号兼容（`GB` ↔ `GB/T`）+ 名称相等，
  或"松散前缀后缀"（索引名残留的 `6 ` 这类纯编号/标点前缀）；防止把 "第3部分" 误当同标准；
- `favorite_orphan_record`：按归一标准号（+ 发布日期）在 `announcement_record` 找存活行，
  **唯一**才改指。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from pilotstd.core.std_utils import normalize_std_code, parse_std_number
from pilotstd.monitor.reconcile_checks import _norm_code


# 周巡检的 `check_announce_missing_file` 只要求 fetchall/fetchone 形态；这里做最小适配，
# 不引入 Database 封装（离线脚本/API 都直接用裸 sqlite3 连接，避免多余连接生命周期）
class _ConnDB:
    """把裸 sqlite3 连接适配成 `fetchall/fetchone` 返回 dict 的最小接口（复用周巡检组实现）。"""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """执行查询并返回全部行 dict。"""
        return [dict(row) for row in self._conn.execute(sql, params).fetchall()]

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        """执行查询并返回单行 dict（无行返回 None）。"""
        row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None


# 名称比较键：NFKC 归一（全角括号→半角）+ 去空白。生产漂移主因就是"空白压缩/全角括号"，
# 故不能用原始字符串比较；空值返回空串由调用方判空。
def _name_key(value: Any) -> str:
    """名称比较键：NFKC（全角→半角）+ 去全部空白；空值返回空串。"""
    text = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", "", text)


def _code_compatible(left: str, right: str) -> bool:
    """代号兼容：归一后相等；`GB` ↔ `GB/T` 视为同族（索引行偶有丢 `/T` 的历史命名）。"""
    if left == right:
        return True
    return left in ("GB", "GBT") and right in ("GB", "GBT")


def _load_file_index(conn: Any) -> list[dict[str, Any]]:
    """加载仍有效的索引键与名称（死账不进候选，避免把 done 修到死路径）。"""
    from pilotstd.core.registration_validity import TABLE_FILE_INDEX, is_live_registration

    rows = conn.execute("SELECT id, file_path, logical_code, number, year, std_name FROM file_index").fetchall()
    return [dict(row) for row in rows if is_live_registration(dict(row), TABLE_FILE_INDEX)]


# 唯一候选判定：编号必须相等 + 年份已知时必须相等 + 代号同族 + 名称相等或"松散前缀后缀"。
# 只要候选数 != 1 就进 unresolved（宁可不修，也不猜）。
def _match_done_path(row: dict[str, Any], index_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """为一条 done 下载行找**唯一**索引候选：同编号（+同年/年份未知）+ 代号兼容 + 名称相等/松散后缀。"""
    parsed = parse_std_number(str(row.get("standard_no") or ""))
    if not parsed:
        return []
    number = int(parsed.get("number") or 0)
    year = int(parsed.get("year") or 0)
    code = _norm_code(str(parsed.get("raw_code") or parsed.get("code") or ""))
    name = _name_key(row.get("standard_name"))
    candidates: list[dict[str, Any]] = []
    for idx_row in index_rows:
        if int(idx_row.get("number") or 0) != number:
            continue
        idx_year = int(idx_row.get("year") or 0)
        if year and idx_year not in (0, year):
            continue
        if not _code_compatible(code, _norm_code(str(idx_row.get("logical_code") or ""))):
            continue
        idx_name = _name_key(idx_row.get("std_name"))
        suffix = idx_name.endswith(name) if name else False
        # 后缀匹配只接受"松散前缀"（纯编号/标点，如索引名残留的 `6 `），防止把 "第3部分" 误当同标准
        prefix = idx_name[: -len(name)] if suffix and name else "x"
        loose = all(ch.isdigit() or ch.isspace() or ch in ".-_()[]【】:：" for ch in prefix)
        if bool(name) and (idx_name == name or (suffix and loose)):
            candidates.append(idx_row)
    return candidates


def _orphan_rows(conn: Any) -> list[dict[str, Any]]:
    """孤儿引用：`record_id` 非空但 `announcement_record` 已无该 id 的下载行（含收藏表同引用）。"""
    rows = conn.execute(
        "SELECT fd.id AS fd_id, fd.favorite_id, fd.record_id, fd.standard_no,"
        " uf.id AS uf_id, uf.record_id AS uf_record_id, uf.standard_number AS uf_number,"
        " uf.publish_date AS uf_publish_date"
        " FROM favorite_downloads fd LEFT JOIN user_favorites uf ON uf.id = fd.favorite_id"
        " WHERE fd.record_id IS NOT NULL AND NOT EXISTS"
        " (SELECT 1 FROM announcement_record ar WHERE ar.id = fd.record_id)"
    ).fetchall()
    return [dict(row) for row in rows]


def _find_surviving_record(conn: Any, row: dict[str, Any]) -> list[dict[str, Any]]:
    """按归一标准号（+发布日期）找存活公告行；返回全部候选供"唯一性"判定。"""
    raw = row.get("uf_number") or row.get("standard_no") or ""
    target = normalize_std_code(str(raw))
    parsed = parse_std_number(target)
    if not parsed:
        return []
    like = f"%{int(parsed['number'])}%"
    candidates = conn.execute(
        "SELECT id, standard_number, publish_date FROM announcement_record WHERE standard_number LIKE ? ORDER BY id",
        (like,),
    ).fetchall()
    matched = [dict(c) for c in candidates if normalize_std_code(str(c["standard_number"])) == target]
    publish_date = str(row.get("uf_publish_date") or "").strip()
    if publish_date and len(matched) > 1:
        matched = [c for c in matched if str(c.get("publish_date") or "").strip() == publish_date]
    return matched
