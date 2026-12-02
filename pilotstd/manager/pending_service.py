# 模块：项目/管理器/_服务脚本
# 待确认清单管理+下载等待队列+本地缓存查询

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from pilotstd.core.file_index import _is_mass_delete_anomaly
from pilotstd.core.time_utils import iso_now

from ..models import ParsedStdInfo
from ..query.models import QueryResult
from ..query.search_strategy import MATCH_SCORE

logger = logging.getLogger(__name__)


def resolve_reason(record: dict[str, Any], exists: bool) -> str:
    """判定一条 pending 记录的 reason（纯函数，便于用临时目录测试）。

    - `file_path` 为空 → `no_file`（从未有过文件，与“有路径但文件没了”区分）；
    - 有路径但文件不存在 → `file_missing`；
    - 文件存在 → 保留原 reason（不覆盖业务语义）。
    """
    path = str(record.get("file_path") or "").strip()
    if not path:
        return "no_file"
    if not exists:
        return "file_missing"
    return str(record.get("reason") or "")


def mark_missing_files(db: Any, limit: int = 0, protect: bool = True) -> dict[str, Any]:
    """把“有路径但文件已不存在”的 pending 行标成 `file_missing`（幂等，只改 reason）。

    返回统计：`checked` / `missing` / `updated` / `skipped`。不删除任何行、不移动文件。
    `protect=True` 时命中**挂载异常**判据就整轮跳过（`skipped=True`）——避免根目录没挂上时
    把整表 pending 误标成文件缺失（复用 `file_index._is_mass_delete_anomaly` 的同一条判据）。
    """
    sql = "SELECT id, file_path, reason FROM pending_lookup WHERE status = 'pending'"
    if limit:
        sql += f" LIMIT {int(limit)}"
    rows = db.fetchall(sql)
    stats: dict[str, Any] = {"checked": len(rows), "missing": 0, "updated": 0, "skipped": False}
    paths = [(r, str(r["file_path"] or "").strip()) for r in rows]
    missing_rows = [(r, p) for r, p in paths if p and not os.path.exists(p)]
    stats["missing"] = len(missing_rows)
    if protect and missing_rows and _is_mass_delete_anomaly(len(rows), len(missing_rows)):
        # 挂载/根目录异常：整轮跳过，只留可观测告警，绝不批量改标记
        logger.warning(
            "pending 缺失判定跳过：%d/%d 条路径不存在（疑似挂载/根目录未就绪），本轮不标记",
            len(missing_rows),
            len(rows),
        )
        stats["skipped"] = True
        return stats
    for r, _path in missing_rows:
        if str(r["reason"] or "") != "file_missing":
            db.execute("UPDATE pending_lookup SET reason = 'file_missing' WHERE id = ?", (r["id"],))
            stats["updated"] += 1
    return stats


# ── 待确认行富化（只读计算字段，不落库、不改任何业务数据）───────────────
#
# 背景（2026-12-02 生产 1467 行取证）：`pending_lookup` 只存写入时刻的过程字段，
# 卡片无法回答两件事——「来源站点未知」与「本地索引其实已有同号文件」。这里在**读侧**
# 补机器可判定的计算字段（不新增表/列、不自动 resolve），供 Web 卡片与运维统计共用：
#   - `in_local_index`：该标准号在 `file_index` 是否已有文件；
#   - `source_known`：`source_site` 非空即来源已知；空串表示「未知来源」（文案由各端本地化）；
#   - `reason_key`：既有 `reason` 的机器键归一；`already_local` 只在 `in_local_index=True`
#     且无显式业务原因（`file_missing` / `archive_conflict` / `no_file`）时补充；
#   - `age_days`：距 `created_at` 的天数（解析失败按 0 处理，不抛错）。
#
# 判据复用：`in_local_index` 的键空间与 `data_reconcile` 组 4 完全同口径——直接调用
# `monitor.reconcile_checks._index_match_keys()` 与 `_announce_match_key()`（即
# `matcher._find_in_file_index` 写入 `matched` 时的「代号归一 + 编号」判据），
# **不另造第二套归一化规则**，也避免 `LIKE 'GB/T 1234%'` 这类前缀粗匹配把
# `GB/T 12340`、`GB/T 1234.1` 误判成同号文件。
# 批次化：索引键空间**一次**读出后全内存比对（每行不再回查 DB，无 N+1）。

# 显式业务原因键：有它们时优先保留，不被 `already_local` 覆盖（不破坏原有语义）
_EXPLICIT_REASON_KEYS = frozenset({"file_missing", "no_file", "archive_conflict"})


def _index_standard_keys(db: Any) -> set[tuple[str, int]]:
    """`file_index` 的标准号键空间（复用 `data_reconcile` 的既有构造）。

    只读；索引不可读时降级为空集合并留 warning——富化字段是展示辅助，
    不应让待确认列表整体 500。
    """
    from pilotstd.monitor.reconcile_checks import _index_match_keys

    try:
        return _index_match_keys(db)
    except Exception as exc:  # noqa: BLE001 - 只读展示辅助，失败降级
        logger.warning(
            "pending 富化：file_index 判据读取失败，in_local_index 降级为 False: %s",  # i18n-allow: 内部运维日志
            exc,
        )
        return set()


def derive_reason_key(reason: Any, in_local_index: bool) -> str:
    """把 `pending_lookup.reason` 归一成机器键（纯函数，不改原 `reason` 列）。"""
    base = str(reason or "").strip()
    if base in _EXPLICIT_REASON_KEYS:
        return base
    if in_local_index:
        return "already_local"
    return base


def _age_days(created_at: Any, now: datetime | None = None) -> int:
    """`created_at`（ISO 8601，可带偏移）距今天数；空值/坏值返回 0。"""
    text = str(created_at or "").strip()
    if not text:
        return 0
    try:
        created = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        # 坏时间戳按 0 处理（不抛错），但必须留痕——否则数据质量问题会被吞掉
        logger.warning(
            "pending 富化：created_at 解析失败，age_days 记 0: %r (%s)",  # i18n-allow: 内部运维日志
            text,
            exc,
        )
        return 0
    ref = now or datetime.now(timezone.utc)
    if created.tzinfo is None:
        created = created.replace(tzinfo=ref.tzinfo)
    return max(0, (ref - created).days)


def enrich_pending_items(rows: list[dict[str, Any]], db: Any) -> list[dict[str, Any]]:
    """就地补充待确认行的只读计算字段（不落库、不改 `status` / `reason`）。"""
    if not rows:
        return rows
    from pilotstd.core.std_utils import parse_std_number
    from pilotstd.monitor.reconcile_checks import _announce_match_key

    index_keys = _index_standard_keys(db)
    now = datetime.now(timezone.utc)
    for row in rows:
        parsed = parse_std_number(str(row.get("standard_number") or ""))
        key = _announce_match_key(parsed) if parsed else None
        in_local = key is not None and key in index_keys
        source_site = str(row.get("source_site") or "").strip()
        row["in_local_index"] = in_local
        row["source_known"] = bool(source_site)
        row["reason_key"] = derive_reason_key(row.get("reason"), in_local)
        row["age_days"] = _age_days(row.get("created_at"), now)
    return rows


def summarize_pending(items: list[dict[str, Any]]) -> dict[str, int]:
    """待确认清单只读统计（`GET /api/pending/stats`；不落库、不改数据）。"""
    total = len(items)
    in_local_index = 0
    source_unknown = 0
    file_missing = 0
    for item in items:
        if item.get("in_local_index"):
            in_local_index += 1
        known = item.get("source_known")
        if known is None:
            known = bool(str(item.get("source_site") or "").strip())
        if not known:
            source_unknown += 1
        if str(item.get("reason_key") or item.get("reason") or "") == "file_missing":
            file_missing += 1
    return {
        "total": total,
        "in_local_index": in_local_index,
        "source_unknown": source_unknown,
        "file_missing": file_missing,
    }


class PendingService:
    """待确认清单与下载等待队列管理服务。

    负责：
      - 待确认项的增删改查（pending_lookup 表）
      - 下载等待队列管理（download_queue 表，未到公开期的标准）
      - 本地缓存查询（standard_info_cache + announcement_match），供 GUI 离线查询
    """

    def __init__(self, db: Any, file_index: Any):
        """注入依赖。

        Args:
            db: Database 实例
            file_index: FileIndexRepository 实例（提供 _db 访问）
        """
        self._db = db
        self._file_index = file_index

    # ── 待确认清单 ─────────────────────────────────────────────

    # SQLite 单语句变量上限是 999；按 500 一批做 IN 查询，留足余量给其它占位符
    _EXISTING_BATCH = 500

    def _existing_pending_numbers(self, numbers: list[str]) -> set[str]:
        """一次查出这些标准号里**已处于 pending** 的集合（替代逐条 SELECT）。

        原实现对每条 item 单独 `SELECT id ...`（NEW-04 的 N+1）：
        批量 500 条 = 500 次 SELECT + 最多 500 次 INSERT。
        改为分批 IN 查询后，500 条只需 1 次 SELECT。

        ── 兼容性 ──
        若注入的 db 没有 `fetchall`（部分测试替身只实现了 fetchone），
        回退到逐条 `fetchone` —— 正确性一致，只是失去批量优化的收益。
        这样既不破坏既有测试替身，也不让生产路径退回 N+1。
        """
        if not numbers:
            return set()
        fetchall = getattr(self._db, "fetchall", None)
        if fetchall is None:
            # 退化路径：替身没有批量接口
            found_legacy: set[str] = set()
            for num in numbers:
                row = self._db.fetchone(
                    "SELECT standard_number FROM pending_lookup "
                    "WHERE status='pending' AND standard_number=?",
                    (num,),
                )
                if row:
                    found_legacy.add(str(row["standard_number"] if isinstance(row, dict) else row[0]))
            return found_legacy

        found: set[str] = set()
        for i in range(0, len(numbers), self._EXISTING_BATCH):
            batch = numbers[i : i + self._EXISTING_BATCH]
            placeholders = ",".join("?" * len(batch))
            rows = fetchall(
                f"SELECT standard_number FROM pending_lookup "
                f"WHERE status='pending' AND standard_number IN ({placeholders})",
                tuple(batch),
            )
            for row in rows:
                # `row` 可能是 sqlite3.Row / `tuple` / `dict`，统一取第一列
                if isinstance(row, dict):
                    found.add(str(row["standard_number"]))
                else:
                    found.add(str(row[0]))
        return found

    def record_pending(self, pending_items: list[Any]) -> None:
        """将待确认项写入 pending_lookup 表（已存在则跳过）。"""
        now = iso_now()
        # 先一次性拿到"已存在"集合，避免逐条 SELECT（NEW-04）
        all_numbers = [p.get_full_number() for p in pending_items]
        existing_numbers = self._existing_pending_numbers(all_numbers)
        for parsed in pending_items:
            std_num = parsed.get_full_number()
            if std_num in existing_numbers:
                continue
            self._db.execute(
                # v67-a 解耦：**不再写入** final_name——③ 决策名的权威落点是
                # announcement_record.final_name（批次二写入点负责落库），本表只保留
                # ①std_name / ②found_name 等过程字段；旧列仅为历史兼容保留，运行时不再读写。
                "INSERT INTO pending_lookup (standard_number, std_name, found_name, "
                "found_number, match_status, effect_status, score, source_site, "
                "file_path, source_name, reason, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
                (
                    std_num,
                    parsed.std_name,
                    parsed.found_name,
                    getattr(parsed, "found_number", ""),
                    parsed.match_status,
                    parsed.effect_status,
                    MATCH_SCORE.get(parsed.match_status, 0),
                    getattr(parsed, "found_source_site", ""),
                    parsed.source_path or "",
                    getattr(parsed, "source_name", "") or "",
                    getattr(parsed, "stage_status", "") or "",
                    now,
                ),
            )

    def resolve_pending(self, pending_items: list[Any], resolution: str) -> None:
        """标记待确认项为已处理。resolution: 'discarded' | 'confirmed'"""
        now = iso_now()
        for parsed in pending_items:
            std_num = parsed.get_full_number()
            self._db.execute(
                "UPDATE pending_lookup SET status=?, resolved_at=? WHERE standard_number=? AND status='pending'",
                (resolution, now, std_num),
            )

    def resolve_pending_by_numbers(self, numbers: list[str], resolution: str) -> None:
        """Q31: 按标准号字符串列表标记待确认项为已处理。供 Web API 等仅有字符串的调用方使用。"""
        now = iso_now()
        for num in numbers:
            self._db.execute(
                "UPDATE pending_lookup SET status=?, resolved_at=? WHERE standard_number=? AND status='pending'",
                (resolution, now, num),
            )

    def get_pending_items(self) -> list[dict[str, Any]]:
        """获取所有待确认项，并补充只读计算字段（见 `enrich_pending_items`）。

        计算字段**不落库**：`in_local_index` / `source_known` / `reason_key` / `age_days`；
        索引键空间一次批量读取（无 N+1）。
        """
        rows: list[dict[str, Any]] = self._db.fetchall(
            "SELECT * FROM pending_lookup WHERE status='pending' ORDER BY created_at"
        )
        return enrich_pending_items(rows, self._db)

    # ── 下载等待队列 ───────────────────────────────────────────

    def enqueue_download_wait(self, parsed: ParsedStdInfo) -> bool:
        """写入下载等待队列（未到公开期的标准）。

        Returns:
            True: 已在队列中（幂等命中）或本次插入成功；
            False: 没有发布日期、发布日期格式非法 —— **没有入队**，调用方不应把它当成已安排。
        """
        num = getattr(parsed, "found_number", "") or parsed.get_full_number()
        name = parsed.found_name or parsed.std_name or ""
        pub_str = getattr(parsed, "found_publish_date", "")
        if not pub_str:
            return False
        try:
            pub_dt = datetime.strptime(pub_str, "%Y-%m-%d")
        except ValueError as e:
            # 解析失败会让该标准静默不进等待队列（用户以为已排队），必须留痕。
            # i18n-allow: 内部运维日志
            logger.warning("标准 %s 发布日期解析失败（%r），跳过等待队列: %s", num, pub_str, e)
            return False
        available_dt = pub_dt + timedelta(days=28)
        existing = self._db.fetchone(
            "SELECT id FROM download_queue WHERE standard_number=? AND status='waiting'",
            (num,),
        )
        if existing:
            # 幂等：已经在队列里，对调用方而言等价于「已安排」，返回 True。
            return True
        self._db.execute(
            "INSERT INTO download_queue (standard_number, standard_name, "
            "publish_date, expected_available, created_at, status) "
            "VALUES (?, ?, ?, ?, ?, 'waiting')",
            (num, name, pub_str, available_dt.isoformat(), iso_now()),
        )
        return True

    def get_due_downloads(self) -> list[dict[str, Any]]:
        """获取公开期已到的下载等待项。"""
        return self._db.fetchall(  # type: ignore[no-any-return]
            "SELECT * FROM download_queue WHERE status='waiting' AND expected_available <= ?",
            (iso_now(),),
        )

    def remove_download_queue(self, standard_number: str) -> None:
        """从下载等待队列中移除指定项。"""
        self._db.execute(
            "UPDATE download_queue SET status='done' WHERE standard_number=?",
            (standard_number,),
        )

    # ── 重试限制 ────────────────────────────────────────────

    def increment_requery_count(self, standard_number: str) -> int:
        """重新查询次数 +1，返回当前次数。无行时自动插入。"""
        cur = self._db.fetchone(
            "SELECT requery_count FROM pending_lookup WHERE standard_number=?",
            (standard_number,),
        )
        if cur is None:
            # 自动插入新行，初始查询_=1
            self._db.execute(
                "INSERT INTO pending_lookup (standard_number, requery_count) VALUES (?, 1)",
                (standard_number,),
            )
            return 1
        new_count = (cur.get("requery_count", 0) or 0) + 1
        self._db.execute(
            "UPDATE pending_lookup SET requery_count=? WHERE standard_number=?",
            (new_count, standard_number),
        )
        return new_count

    def get_requery_count(self, standard_number: str) -> int:
        """返回当前重试次数。"""
        cur = self._db.fetchone(
            "SELECT requery_count FROM pending_lookup WHERE standard_number=?",
            (standard_number,),
        )
        return (cur.get("requery_count", 0) or 0) if cur else 0

    def is_requery_exhausted(self, standard_number: str) -> bool:
        """重试次数 >= 3 → 不允许再自动查询。"""
        return self.get_requery_count(standard_number) >= 3

    def mark_manual_required(self, standard_number: str) -> None:
        """标记为'建议手动查询'，从 pending 循环中移除。"""
        self._db.execute(
            "UPDATE pending_lookup SET status='manual_required', resolved_at=? WHERE standard_number=?",
            (iso_now(), standard_number),
        )

    # ── 本地缓存查询 ─────────────────────────────────────────

    def _fetch_result_json_map(self, table: str, numbers: list[str], batch: int = 500) -> dict[str, str]:
        """按批 `IN (...)` 预取 `standard_number → result_json`（替代逐条点查）。"""
        out: dict[str, str] = {}
        for start in range(0, len(numbers), batch):
            chunk = numbers[start : start + batch]
            placeholders = ",".join("?" for _ in chunk)
            rows = self._db.fetchall(
                f"SELECT standard_number, result_json FROM {table} "  # noqa: S608 - 表名是内部常量
                f"WHERE standard_number IN ({placeholders})",
                tuple(chunk),
            )
            for row in rows or []:
                std_no = row["standard_number"]
                if std_no not in out:
                    out[std_no] = row.get("result_json") or ""
        return out

    def query_local_cache(self, parsed_list: list[Any]) -> list[Any]:
        """从本地缓存（standard_info_cache + announcement_match）查询标准信息。
        返回 [(idx, QueryResult), ...]，供 GUI 离线查询模式使用。
        """
        results = []
        # 性能：原实现逐个标准点查 1~2 次 DB（真 N+1）。改为按批 `IN (...)` 预取到字典，
        # 之后全内存查找；批大小 500 远低于 SQLite 变量上限（999）。
        numbers = [str(parsed.get_full_number()) for parsed in parsed_list]
        cache_map = self._fetch_result_json_map("standard_info_cache", numbers)
        announce_map = self._fetch_result_json_map("announcement_match", numbers)
        for i, parsed in enumerate(parsed_list):
            std_num = str(parsed.get_full_number())
            # 先查网络缓存
            result_json = cache_map.get(std_num)
            source = "local_db"
            if not result_json:
                # 回退到公告缓存
                result_json = announce_map.get(std_num)
                source = "local_db(公告)"
            if result_json:
                try:
                    cached = json.loads(result_json)
                    result = QueryResult(
                        standard_number=std_num,
                        standard_name=cached.get("standard_name", ""),
                        status=cached.get("status", ""),
                        match_status=cached.get("match_status", ""),
                        is_adopted=cached.get("is_adopted", False),
                        source_site=source,
                        hcno=cached.get("hcno", ""),
                        replaces=cached.get("replaces", ""),
                        publish_date=cached.get("publish_date", ""),
                        implementation_date=cached.get("implementation_date", ""),
                    )
                except (json.JSONDecodeError, TypeError):
                    result = QueryResult(
                        standard_number=std_num,
                        error_message="缓存解析失败",
                        source_site=source,
                    )
            else:
                result = QueryResult(
                    standard_number=std_num,
                    error_message="本地数据库未找到",  # i18n-allow: 既有用户可见文案，本批未改
                    source_site="local_db",
                )
            results.append((i, result))
        return results
