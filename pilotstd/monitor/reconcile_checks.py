# 模块：项目/监控//对账检查组脚本
"""数据对账的**检查组**实现（从 `data_reconcile.py` 拆出，守 G-010 ≤400 行）。

本模块只做"读数据 + 判漂移"，**不发通知、不落报告、不做修复**：
- 每组函数返回统一形状 `{group, relation, checked, drift, samples[], skipped, reason, truncated}`；
- 全部只读（SELECT + 文件系统探测）；单组异常由 `run_all_checks` 降级为 `skipped`
  条目并留 warning 日志（不静默）；
- 组名同时是 i18n 文案键后缀（`notification.system.data_reconcile_alert.group.<组名>`）。

四组关系与判据见 `data_reconcile.py` 的模块文档；配置读取也在那里（本模块只收已解析的
`settings` 字典，便于测试直接注入）。
"""

from __future__ import annotations

import logging
import os
from typing import Any, Callable

from pilotstd.core.file_index import _find_missing_rows, _is_mass_delete_anomaly
from pilotstd.core.std_utils import parse_std_number
from pilotstd.monitor.db_health import coerce_int

logger = logging.getLogger("pilotstd.monitor.data_reconcile")

# 组名（i18n 键后缀）：`notification.system.data_reconcile_alert.group.<组名>`
GROUP_FILE_INDEX_MISSING = "file_index_missing_on_disk"
GROUP_PENDING_NOT_CLOSED = "pending_not_closed"
GROUP_PENDING_MISSING_UNMARKED = "pending_missing_unmarked"
GROUP_FAVORITE_DONE_INVALID = "favorite_done_path_invalid"
GROUP_FAVORITE_ORPHAN = "favorite_orphan_record"
GROUP_FAVORITE_STALE = "favorite_stale_non_terminal"
GROUP_ANNOUNCE_MISSING_FILE = "announcement_matched_without_file"
GROUP_ANNOUNCE_UNPARSABLE = "announcement_unparsable"
# 归档管道 v2（对账三查询）：重复 / 资料缺件 / 磁盘孤儿
GROUP_DUPLICATE_SHA256 = "duplicate_sha256"
GROUP_DOC_INDEX_MISSING = "doc_index_missing_on_disk"
GROUP_DISK_ORPHAN = "disk_orphan_unregistered"

# 孤儿扫描跳过的目录：`.recycle`（回收站）与 `_external`（外部送回终态，单向终点）
_ORPHAN_SKIP_DIRS = {".recycle", "_external"}

# 文件系统探测一律用 `os.path.exists`（只读）；不做递归扫描——
# 周巡检只核对"库里有记录的文件是否还在"，不负责发现"磁盘有、库里没有"的孤儿文件
# （后者由启动期 `pilotstd/core/archive_reconcile.py` 处理，两者职责不重叠）。


def build_group(
    key: str,
    relation: str,
    checked: int,
    drift: int,
    samples: list[str] | None = None,
    skipped: bool = False,
    reason: str = "",
    truncated: bool = False,
) -> dict[str, Any]:
    """构造单个对账组结果（统一形状，便于 API/告警复用）。"""
    return {
        "group": key,
        "relation": relation,
        "checked": int(checked),
        "drift": int(drift),
        "samples": list(samples or []),
        "skipped": bool(skipped),
        "reason": reason,
        "truncated": bool(truncated),
    }


def _norm_path(path: str) -> str:
    """路径比较归一（Windows 大小写不敏感，与 `archive_reconcile` 同口径）。"""
    return os.path.normcase(os.path.abspath(path))


def _norm_code(code: str) -> str:
    """标准代号归一键（去空格/斜杠、统一大写），用于跨表键比对。"""
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())


def _index_path_set(db: Any) -> set[str]:
    """`file_index` 中全部文件路径的归一集合。"""
    rows = db.fetchall("SELECT file_path FROM file_index")
    return {_norm_path(str(row["file_path"])) for row in rows if row.get("file_path")}


def _count(db: Any, sql: str, params: tuple[Any, ...] = ()) -> int:
    """执行 `SELECT COUNT(*) AS c` 并返回整数。"""
    row = db.fetchone(sql, params)
    return int(row["c"]) if row and row.get("c") is not None else 0


# ── 组 1：file_index ↔ 磁盘文件 ─────────────────────────────────
# 复用 `pilotstd/core/file_index.py` 的 `_find_missing_rows`（按父目录 `scandir`，万级索引不逐条 `stat`）
# 与 `_is_mass_delete_anomaly`（挂载异常保护）：判定口径与启动校验完全一致，不另造一套。
def check_file_index(db: Any, limit: int) -> dict[str, Any]:
    """组 1：索引行指向的文件是否仍存在（挂载异常按既有保护跳过，不误报全表缺失）。

    归档管道 v2：已用 `file_status='missing'` 软删的行不再重复计漂移（D1 生命周期，
    由 30 天清理任务收尾）；只有**未标记**的新缺件才进本组与告警。
    """
    rows = db.fetchall("SELECT id, file_path, file_status FROM file_index")
    missing = _find_missing_rows(rows)
    unmarked = [row for row in missing if str(row.get("file_status") or "active") != "missing"]
    if unmarked and _is_mass_delete_anomaly(len(rows), len(unmarked)):
        return build_group(
            GROUP_FILE_INDEX_MISSING,
            "file_index",
            len(rows),
            0,
            skipped=True,
            reason="mount_guard",
        )
    samples = [str(row.get("file_path") or "") for row in unmarked[:limit]]
    return build_group(GROUP_FILE_INDEX_MISSING, "file_index", len(rows), len(unmarked), samples)


# ── 组 2：pending_lookup ↔ file_index ───────────────────────────
# 两个方向分开报告：`2a`=已有索引文件（可闭环），`2b`=文件已丢失（需标记/人工处理）。
# `2b` 是 `--fix-safe` 的唯一修复对象（只改 `reason`，不删行、不改 `status`）。
def check_pending_not_closed(db: Any, limit: int) -> dict[str, Any]:
    """组 2a：待确认行已有索引文件却仍 `pending`（闭环未完成，只报告）。"""
    index_paths = _index_path_set(db)
    rows = db.fetchall("SELECT standard_number, file_path FROM pending_lookup WHERE status='pending'")
    hits = [
        str(row.get("standard_number") or row.get("file_path") or "")
        for row in rows
        if str(row.get("file_path") or "").strip() and _norm_path(str(row["file_path"])) in index_paths
    ]
    return build_group(GROUP_PENDING_NOT_CLOSED, "pending_lookup", len(rows), len(hits), hits[:limit])


def check_pending_missing_unmarked(db: Any, limit: int) -> dict[str, Any]:
    """组 2b：待确认行文件已丢失却未标 `file_missing`（`--fix-safe` 的修复对象）。"""
    rows = db.fetchall("SELECT standard_number, file_path, reason FROM pending_lookup WHERE status='pending'")
    hits: list[str] = []
    for row in rows:
        path = str(row.get("file_path") or "").strip()
        if not path or str(row.get("reason") or "") == "file_missing":
            continue
        if not os.path.exists(path):
            hits.append(str(row.get("standard_number") or path))
    return build_group(GROUP_PENDING_MISSING_UNMARKED, "pending_lookup", len(rows), len(hits), hits[:limit])


# ── 组 3：favorite_downloads ↔ 终态 ─────────────────────────────
# 终态语义：done 必须带可用 local_path；failed/abandoned 不应再被自动重试（abandoned 由链自行发汇总）。
# 非终态停滞用 `stale_days`（默认 30）判"长期未推进"，避免把刚入队/刚重试的行误报。
def check_favorite_done(db: Any, limit: int) -> dict[str, Any]:
    """组 3a：终态 `done` 必须带可用 `local_path`（空值或文件丢失都算漂移）。"""
    rows = db.fetchall("SELECT id, local_path FROM favorite_downloads WHERE status='done'")
    hits = [
        f"id={row.get('id')}:{row.get('local_path') or '<empty>'}"
        for row in rows
        if not str(row.get("local_path") or "").strip() or not os.path.exists(str(row["local_path"]))
    ]
    return build_group(GROUP_FAVORITE_DONE_INVALID, "favorite_downloads", len(rows), len(hits), hits[:limit])


def check_favorite_orphan(db: Any, limit: int) -> dict[str, Any]:
    """组 3b：下载行引用的公告记录不存在（`record_id` 孤儿）。"""
    where = (
        "FROM favorite_downloads fd WHERE fd.record_id IS NOT NULL AND NOT EXISTS "
        "(SELECT 1 FROM announcement_record ar WHERE ar.id = fd.record_id)"
    )
    total = _count(db, f"SELECT COUNT(*) AS c {where}")  # noqa: S608 - where 为常量
    rows = db.fetchall(f"SELECT fd.id {where} LIMIT ?", (limit,))  # noqa: S608
    samples = [f"id={row.get('id')}" for row in rows]
    return build_group(GROUP_FAVORITE_ORPHAN, "favorite_downloads", total, total, samples)


def check_favorite_stale(db: Any, limit: int, stale_days: int) -> dict[str, Any]:
    """组 3c：非终态行长期未推进（`pending/failed` 超过 `stale_days` 天）。"""
    where = (
        "FROM favorite_downloads WHERE status IN ('pending','failed') "
        "AND datetime(updated_at) < datetime('now', ?)"
    )
    bound = f"-{stale_days} days"
    total = _count(db, f"SELECT COUNT(*) AS c {where}", (bound,))  # noqa: S608
    rows = db.fetchall(f"SELECT id {where} LIMIT ?", (bound, limit))  # noqa: S608
    samples = [f"id={row.get('id')}" for row in rows]
    return build_group(GROUP_FAVORITE_STALE, "favorite_downloads", total, total, samples)


# ── 组 4：announcement_record ↔ file_index（近期窗口）───────────
# 全表 `matched` 行可达 20 万+，周巡检只取最近 `lookback_days` 天、最多 `announce_scan_limit` 行
# 做窗口扫描；`truncated` 标记"窗口内仍有未扫描行"，避免把抽样结论误读成全量结论。
# 键比对口径与 `pilotstd/announcement/matcher.py` 一致：代号去空格/斜杠、只比编号（见
# `_announce_match_key` 的注释——`matched=1` 不承诺"公告那一版已在索引"）。
def _announce_window(settings: dict[str, Any]) -> tuple[str, tuple[Any, ...]]:
    """近期公告窗口：`matched=1` 且 `fetched_at` 在 lookback 天内。"""
    bound = f"-{settings['lookback_days']} days"
    where = "FROM announcement_record WHERE matched = 1 AND datetime(fetched_at) >= datetime('now', ?)"
    return where, (bound,)


def _scan_announce(db: Any, settings: dict[str, Any]) -> tuple[int, list[dict[str, Any]]]:
    """取近期 `matched=1` 公告窗口（总行数 + 受限扫描行），返回 `(total, rows)`。"""
    where, params = _announce_window(settings)
    total = _count(db, f"SELECT COUNT(*) AS c {where}", params)  # noqa: S608 - where 为常量
    rows = db.fetchall(
        f"SELECT standard_number, superseded_by {where} LIMIT ?",
        (*params, int(settings["announce_scan_limit"])),
    )  # noqa: S608
    return total, rows


def _announce_match_key(parsed: dict[str, Any]) -> tuple[str, int] | None:
    """公告/索引共用的匹配键 `(归一化代号, 编号)`；代号/编号非法返回 None。

    **为什么只比代号+编号**（2026-11-30 生产取证后的口径修正）：
    `matched=1` 由 `matcher._find_in_file_index` 写入，它查索引时 `WHERE logical_code IN (...)
    AND number=?`——**不比对 `part`，且同年代号不存在时回退到同编号任意年份**（"发现新版"路径）；
    `replaces_code` 命中也会让 `matched=1`。因此 `matched=1` 只承诺"同代号同编号的标准在索引里有"，
    不承诺"公告那一版/那个分部已入库"。旧口径要求 `(代号, 编号, 分部, 年份)` 精确相等，把
    「分部号命名差异」（公告 `GB 4053.3-2025` vs 索引 `GB 4053-2025`）、「新版未下载」
    （公告 `GB/T 7607-2026` vs 索引 `GB/T 7607-2010`）和「被代替号命中」统统误报成索引丢失。
    """
    code = _norm_code(str(parsed.get("raw_code") or parsed.get("code") or ""))
    number = coerce_int(parsed.get("number"), 0)
    if not code or number <= 0:
        return None
    return (code, number)


def check_announce_unparsable(db: Any, settings: dict[str, Any], limit: int) -> dict[str, Any]:
    """组 4a：近期 `matched=1` 的公告标准号是否可解析（不可解析 ⇒ 与索引键空间脱节）。"""
    total, rows = _scan_announce(db, settings)
    hits: list[str] = []
    for row in rows:
        number = str(row.get("standard_number") or "")
        if parse_std_number(number) is None:
            hits.append(number)
    return build_group(
        GROUP_ANNOUNCE_UNPARSABLE,
        "announcement_record",
        total,
        len(hits),
        hits[:limit],
        truncated=total > len(rows),
    )


def _index_year_parts(db: Any) -> dict[tuple[str, int], list[tuple[int, int]]]:
    """索引匹配键 → 该键在 `file_index` 的 `(year, part)` 列表（`part=-1` 表示无分部）。

    与 `_index_match_keys` **同源同口径**：键仍由 `_norm_code` + `coerce_int` 构造
    （即 matcher `_find_in_file_index` 写入 `matched` 的「归一化代号 + 编号」判据），
    只是额外带回行级年份/分部——供待确认核销 op 判「同年/分部/新旧」。
    **不改变组 4 的键空间语义**：`check_announce_missing_file` 仍只看键是否存在。
    """
    rows = db.fetchall("SELECT logical_code, number, year, part FROM file_index")
    grouped: dict[tuple[str, int], list[tuple[int, int]]] = {}
    for row in rows:
        code = _norm_code(str(row.get("logical_code") or ""))
        number = coerce_int(row.get("number"), 0)
        if not code or number <= 0:
            continue
        year = coerce_int(row.get("year"), 0)
        part = coerce_int(row.get("part"), -1)
        grouped.setdefault((code, number), []).append((year, part))
    return grouped


def _index_match_keys(db: Any) -> set[tuple[str, int]]:
    """索引匹配键空间：`{(归一化代号, 编号)}`（与 matcher 的 `_find_in_file_index` 同口径）。"""
    return set(_index_year_parts(db))


def check_announce_missing_file(db: Any, settings: dict[str, Any], limit: int) -> dict[str, Any]:
    """组 4b：近期 `matched=1` 的标准在 `file_index` 中是否仍有同口径对应。

    判据与写入 `matched` 的 `matcher._find_in_file_index` 完全对齐：
    直接键（代号归一 + 编号）命中，或 `superseded_by`（被代替号）回退键命中，即算"仍有对应"。
    只有**连同编号标准都找不到**才判漂移——那才可能是索引行真的丢了（`file_index` 被删/改名）；
    分部号/年代号差异属于命名口径与"新版未下载"，不是数据不一致（2026-11-30 生产 450 处实测）。
    """
    total, rows = _scan_announce(db, settings)
    keys = _index_match_keys(db)
    hits: list[str] = []
    for row in rows:
        number = str(row.get("standard_number") or "")
        parsed = parse_std_number(number)
        key = _announce_match_key(parsed) if parsed else None
        if key is None:
            continue  # 不可解析归 4a，避免同一行被两组重复计数
        if key in keys:
            continue
        replaced = parse_std_number(str(row.get("superseded_by") or ""))
        replaced_key = _announce_match_key(replaced) if replaced else None
        if replaced_key is not None and replaced_key in keys:
            continue
        hits.append(number)
    return build_group(
        GROUP_ANNOUNCE_MISSING_FILE,
        "announcement_record",
        total,
        len(hits),
        hits[:limit],
        truncated=total > len(rows),
    )


# ── 归档管道 v2：对账三查询（重复 / 缺件 / 孤儿）─────────────────
# 只读 SELECT + 文件系统探测，与周巡检既有组同一形状；外部送回/D1 软删等**写动作**
# 在 `data_reconcile.py`（本模块不发通知、不落报告、不修复）——职责边界与既有八组一致。
def collect_duplicate_groups(db: Any) -> list[dict[str, Any]]:
    """同 sha256 多行的重复组（标准侧/资料侧**各自库内**；不做跨索引双写合并）。"""
    groups: list[dict[str, Any]] = []
    sqls = (
        (
            "file_index",
            "SELECT file_hash AS sha256, COUNT(*) AS c FROM file_index "
            "WHERE file_hash<>'' AND file_status<>'missing' GROUP BY file_hash HAVING c>1",
        ),
        (
            "doc_index",
            "SELECT sha256, COUNT(*) AS c FROM doc_index "
            "WHERE sha256<>'' AND status<>'missing' GROUP BY sha256 HAVING c>1",
        ),
    )
    for source, sql in sqls:
        for row in db.fetchall(sql):
            groups.append({"source": source, "sha256": str(row["sha256"]), "count": int(row["c"])})
    return groups


def check_duplicates(db: Any, limit: int) -> dict[str, Any]:
    """组 5：同 sha256 多行（重复组；标准侧与资料侧分别统计）。"""
    groups = collect_duplicate_groups(db)
    checked = _count(
        db, "SELECT COUNT(*) AS c FROM file_index WHERE file_hash<>'' AND file_status<>'missing'"
    ) + _count(db, "SELECT COUNT(*) AS c FROM doc_index WHERE sha256<>'' AND status<>'missing'")
    samples = [f"{g['source']}:sha={g['sha256'][:16]} count={g['count']}" for g in groups[:limit]]
    return build_group(GROUP_DUPLICATE_SHA256, "file_index+doc_index", checked, len(groups), samples)


def check_doc_index_missing(db: Any, limit: int) -> dict[str, Any]:
    """组 6：资料登记有、盘上无（`doc_index.status='active'`；已 missing 的不重复计）。"""
    rows = db.fetchall("SELECT id, path FROM doc_index WHERE status='active'")
    missing = _find_missing_rows([{"id": row["id"], "file_path": row["path"]} for row in rows])
    samples = [str(row.get("file_path") or "") for row in missing[:limit]]
    return build_group(GROUP_DOC_INDEX_MISSING, "doc_index", len(rows), len(missing), samples)


def collect_missing_registrations(db: Any) -> list[dict[str, Any]]:
    """登记有、盘上无（未软删）的标准/资料登记，供 D1 核实与软删。

    标准侧 size 取自 `standards` 同 hash 行（`file_index` 无 size 列），用于缺件核实时
    只在同大小候选上算哈希；取不到时 size=0（核实时退化为逐文件哈希）。
    """
    std_rows = db.fetchall(
        "SELECT fi.id, fi.file_path, fi.file_hash AS sha256, "
        "(SELECT s.size FROM standards s WHERE s.sha256 = fi.file_hash LIMIT 1) AS size "
        "FROM file_index fi WHERE fi.file_status<>'missing'"
    )
    missing_std = _find_missing_rows(
        [{"id": r["id"], "file_path": r["file_path"], "sha256": r["sha256"], "size": r["size"]} for r in std_rows]
    )
    entries: list[dict[str, Any]] = [
        {
            "source": "file_index",
            "id": int(r["id"]),
            "path": str(r["file_path"]),
            "sha256": str(r.get("sha256") or ""),
            "size": int(r.get("size") or 0),
        }
        for r in missing_std
    ]
    for row in db.fetchall("SELECT id, path, sha256, size FROM doc_index WHERE status='active'"):
        path = str(row.get("path") or "")
        if path and not os.path.exists(path):
            entries.append({"source": "doc_index", "id": int(row["id"]), "path": path,
                            "sha256": str(row.get("sha256") or ""), "size": int(row.get("size") or 0)})
    return entries


def _registered_path_set(db: Any) -> set[str]:
    """两索引的全部登记路径（归一集合），用于孤儿判定。"""
    paths = {_norm_path(str(row["file_path"])) for row in db.fetchall("SELECT file_path FROM file_index")}
    paths |= {_norm_path(str(row["path"])) for row in db.fetchall("SELECT path FROM doc_index")}
    return {path for path in paths if path}


def collect_orphans(db: Any, settings: dict[str, Any]) -> tuple[int, list[dict[str, Any]]]:
    """扫描库根/分类目录：盘上有、两索引均无的文件（跳过 `.recycle`/`_external`）。

    返回 `(checked, orphans)`，`orphans` 项含 `path` 与 `at_root`（是否库根散件）：
    只有**库根散件**允许外部送回（分类目录里的 891 存量先定性，不自动搬）。
    未配置库根时返回 `(0, [])`，由组函数降级为 skipped。
    """
    root = str(settings.get("library_root") or "")
    if not root or not os.path.isdir(root):
        return 0, []
    registered = _registered_path_set(db)
    root_norm = _norm_path(root)
    checked = 0
    orphans: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name for name in dirnames if name not in _ORPHAN_SKIP_DIRS and not name.startswith(".")
        ]
        for name in filenames:
            if name.startswith(".") or name.endswith((".tmp", ".partial")):
                continue
            path = os.path.join(dirpath, name)
            checked += 1
            if _norm_path(path) in registered:
                continue
            orphans.append({"path": path, "at_root": _norm_path(dirpath) == root_norm})
    return checked, orphans


def check_orphans(db: Any, settings: dict[str, Any], limit: int) -> dict[str, Any]:
    """组 7：盘上有、两索引均无的孤儿（只读；外部送回动作在 data_reconcile）。"""
    root = str(settings.get("library_root") or "")
    if not root or not os.path.isdir(root):
        return build_group(GROUP_DISK_ORPHAN, "disk", 0, 0, skipped=True, reason="no_library_root")
    checked, orphans = collect_orphans(db, settings)
    samples = [str(item["path"]) for item in orphans[:limit]]
    return build_group(GROUP_DISK_ORPHAN, "disk", checked, len(orphans), samples)


def safe_check(key: str, relation: str, func: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """执行单个检查组；单组异常降级为 `skipped` 条目（有 warning 日志，不静默）。

    周巡检是"一次跑八项检查"的长任务：单组 SQL/文件系统异常（如某表缺失）不应让整份
    报告丢失；但也不允许静默——`skipped` 条目带异常类型进报告，管理端可见。
    """
    try:
        return func()
    except Exception as exc:  # noqa: BLE001 - 单组失败不拖垮整份周巡检报告
        logger.warning("data reconcile check failed (%s): %s", key, exc)
        return build_group(key, relation, 0, 0, skipped=True, reason=type(exc).__name__)


def run_all_checks(db: Any, settings: dict[str, Any]) -> list[dict[str, Any]]:
    """依次跑四组八项检查，返回结果列表（顺序固定，便于报告对照）。"""
    sample_limit = int(settings["sample_limit"])
    checks: tuple[tuple[str, str, Callable[[], dict[str, Any]]], ...] = (
        (GROUP_FILE_INDEX_MISSING, "file_index", lambda: check_file_index(db, sample_limit)),
        (GROUP_PENDING_NOT_CLOSED, "pending_lookup", lambda: check_pending_not_closed(db, sample_limit)),
        (
            GROUP_PENDING_MISSING_UNMARKED,
            "pending_lookup",
            lambda: check_pending_missing_unmarked(db, sample_limit),
        ),
        (GROUP_FAVORITE_DONE_INVALID, "favorite_downloads", lambda: check_favorite_done(db, sample_limit)),
        (GROUP_FAVORITE_ORPHAN, "favorite_downloads", lambda: check_favorite_orphan(db, sample_limit)),
        (
            GROUP_FAVORITE_STALE,
            "favorite_downloads",
            lambda: check_favorite_stale(db, sample_limit, int(settings["stale_days"])),
        ),
        (
            GROUP_ANNOUNCE_UNPARSABLE,
            "announcement_record",
            lambda: check_announce_unparsable(db, settings, sample_limit),
        ),
        (
            GROUP_ANNOUNCE_MISSING_FILE,
            "announcement_record",
            lambda: check_announce_missing_file(db, settings, sample_limit),
        ),
        (GROUP_DUPLICATE_SHA256, "file_index+doc_index", lambda: check_duplicates(db, sample_limit)),
        (GROUP_DOC_INDEX_MISSING, "doc_index", lambda: check_doc_index_missing(db, sample_limit)),
        (GROUP_DISK_ORPHAN, "disk", lambda: check_orphans(db, settings, sample_limit)),
    )
    return [safe_check(key, relation, func) for key, relation, func in checks]


__all__ = [
    "GROUP_ANNOUNCE_MISSING_FILE",
    "GROUP_ANNOUNCE_UNPARSABLE",
    "GROUP_DISK_ORPHAN",
    "GROUP_DOC_INDEX_MISSING",
    "GROUP_DUPLICATE_SHA256",
    "GROUP_FAVORITE_DONE_INVALID",
    "GROUP_FAVORITE_ORPHAN",
    "GROUP_FAVORITE_STALE",
    "GROUP_FILE_INDEX_MISSING",
    "GROUP_PENDING_MISSING_UNMARKED",
    "GROUP_PENDING_NOT_CLOSED",
    "build_group",
    "check_doc_index_missing",
    "check_duplicates",
    "check_orphans",
    "collect_duplicate_groups",
    "collect_missing_registrations",
    "collect_orphans",
    "run_all_checks",
    "safe_check",
]
