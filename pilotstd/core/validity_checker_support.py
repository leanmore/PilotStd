# 模块：项目/核心/有效性检查辅助（名称回退链 + L2 查询入参 + 旧库列兼容）
"""有效性检查辅助：标准名称回退链、L2 查询条目构造（唯一实现）与 `standard_validity` 列兼容探测。

## 为什么单独成模块
`validity_checker.py` 已顶到 G-010 的 500 有效行硬上限；名称解析（四源回退链）与
列探测都是**纯 DB 辅助**，与状态机判定无关，拆出后 `_validity_pipeline` 与
`validity_checker` 复用**同一实现**（避免"通知链路一条链、检查器另一条链"的口径漂移）。

## 名称回退链（2026-12-02 名称缺口修复，单一实现）
`announcement_record.std_name` → `file_index.std_name`（按逻辑代号/编号/年份/分册匹配）
→ `download_queue.standard_name` → `standards.name`（按逻辑代号唯一匹配）。
本轮 L2 查询结果名由调用方在链尾自行追加（它不在 DB 里）。

## L2 查询条目（2026-12-04 名称回填 found=0 根因修复，单一实现）
`build_l2_query_item()` 是 `query_engine.query_standards()` 入参的唯一构造点：
`logical_code` 必须用 `raw_code`（`GB/T`、`DB35/T`）而不是去斜杠的 `code`（`GBT`），
且必须传 7 元组 `(code, number, year, "", part, num_prefix, num_suffix)`。
详见该函数 docstring 与 `tests/unit/core/test_l2_query_item.py`。
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Callable

from .status import Status
from .std_utils import parse_std_number

logger = logging.getLogger(__name__)

_TABLE = "standard_validity"

# 名称回退链的查询上限：每个标准最多 4 次（公告/文件索引/下载队列/标准表）。
# 只在"确有变更"的少量条目上调用，因此不构成全量查询放大。


def row_get(row: Any, key: str, default: Any = None) -> Any:
    """兼容取列：`Database` 返回 dict、旧测试替身可能返回 sqlite3.Row/元组。"""
    if row is None:
        return default
    if hasattr(row, "get"):
        return row.get(key, default)
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


# L2 查询引擎条目契约（7 元组）：
# `(logical_code, number, year, std_name, part, num_prefix, num_suffix)`。
# 2026-12-04（v0.262.0）名称回填 found=0 根因：`_check_l2` 与 `_query_standard_name` 都传了
# 归一化去斜杠的 `code`（`GBT`/`NBT`）且只传 6 元组，适配器按站点写法拼出的检索词
# `GBT 5293-1999` 匹配不到 `GB/T 5293-1999`；`TSG Z 001-2020` 这类还会丢 `num_prefix`。
# 生产正常查询路径 `manager/scheduled_service.query_by_numbers` 的注释/实现明确必须用
# `parsed.get("raw_code") or parsed["code"]` + 7 元组——本函数是该口径的唯一实现。

def build_l2_query_item(parsed: dict[str, Any]) -> tuple[str, int, int, str, int | None, str, str]:
    """把 `parse_std_number` 结果构造为 `query_engine.query_standards` 条目（唯一实现）。

    契约：`(logical_code, number, year, "", part, num_prefix, num_suffix)`。

    - `logical_code` 取**归一后**的 `canonical_code`（v0.265.0）：`ANSI/API`→`API`、
      `NBSHT`→`NB/SH/T` 等别名先归一再交给引擎，站点写法才能真正命中；
      原始写法保留在 `build_l2_query_candidates()` 的候选序列里（DB 键不改写）。
    - 归一前必须先用 `raw_code`（`GB/T`、`DB35/T`），**不得**用去斜杠的 `code`
      （`GBT`）——适配器按站点写法拼检索词，`GBT 5293-1999` 匹配不到 `GB/T 5293-1999`；
      `raw_code` 缺失/为空时回退 `code`（兼容旧解析结果/测试替身）。
    - `part` 只透传真 int（缺失/非 int → `None`，对齐引擎 `Optional[int]`）。
    - `num_prefix` / `num_suffix` 原样透传：`TSG Z 001-2020` 的 `Z`、API 类型词等靠它拼检索词。
    """
    raw_code = str(parsed.get("raw_code") or parsed.get("code") or "").strip()
    from .std_code_alias import canonical_code

    code = canonical_code(raw_code) or raw_code
    return _query_item_for_code(parsed, code)


def _query_item_for_code(
    parsed: dict[str, Any], code: str
) -> tuple[str, int, int, str, int | None, str, str]:
    """按给定代号构造 7 元组条目（字段口径只在 `build_l2_query_item` 说明一次）。"""
    return (
        code,
        int(parsed.get("number") or 0),
        int(parsed.get("year") or 0),
        "",
        _as_part(parsed.get("part")),
        str(parsed.get("num_prefix") or ""),
        str(parsed.get("num_suffix") or ""),
    )


def build_l2_query_candidates(
    parsed: dict[str, Any], limit: int = 3
) -> list[tuple[str, int, int, str, int | None, str, str]]:
    """L2 查询候选序列：**原始写法优先** → canonical → 家族变体（保序、去重、最多 3 个）。

    名称回填/L2 校验按此顺序查询、查到即止：DB 里已有名称的映射关系不变（原始
    `standard_number` 仍是 DB 键），只是同一标准多给了几条站点可检索的等价写法。
    """
    from .std_code_alias import code_variants

    raw_code = str(parsed.get("raw_code") or parsed.get("code") or "").strip()
    codes = code_variants(raw_code)
    if not codes:
        return [_query_item_for_code(parsed, raw_code)]
    if limit > 0:
        codes = codes[:limit]
    return [_query_item_for_code(parsed, code) for code in codes]


def query_l2_candidates(query_engine: Any, parsed: dict[str, Any], limit: int = 3) -> list[Any]:
    """按候选顺序调用引擎，**查到即止**；全部未命中返回空列表。

    单次 `query_standards([item])` 本身已走单条查询的有界别名/分部重试（`_single_retry`），
    这里多一层候选是给「原始写法与站点写法不同」的兜底，总量仍有界（≤3 次）。
    """
    for item in build_l2_query_candidates(parsed, limit=limit):
        results = query_engine.query_standards([item])
        if results and _result_found(results[0]):
            return list(results)
    return []


def _result_found(result: Any) -> bool:
    """结果是否命中：优先 `is_found()`；测试替身/dict 按名称字段降级判定。"""
    checker = getattr(result, "is_found", None)
    if callable(checker):
        return bool(checker())
    if isinstance(result, dict):
        return any(str(result.get(key) or "").strip() for key in ("standard_name", "found_name", "name"))
    return any(str(getattr(result, key, "") or "").strip() for key in ("standard_name", "found_name", "name"))


def make_part_lookup(db: Any, max_parts: int = 2) -> Callable[[str, int], list[int]]:
    """构造「DB 已知分部」查询器，供 `QueryEngine(part_lookup=...)` 注入。

    来源：`file_index`（逻辑代号+编号+part）与 `standard_validity.standard_number`
    （`CODE NUMBER.<part>-YEAR` 形态）。**只返回真实存在的分部**——回退逻辑不得盲拼
    `.1`（用户边界：受限回退，避免对任意基号制造无效请求）。
    """

    def _lookup(code: str, number: int) -> list[int]:
        from .std_code_alias import canonical_code, code_variants

        if not code or not number:
            return []
        parts: list[int] = []
        codes = list(code_variants(code))[:3] or [code]
        if canonical_code(code) not in codes:
            codes.append(canonical_code(code))
        placeholders = ",".join("?" for _ in codes)
        try:
            rows = db.fetchall(
                "SELECT DISTINCT part FROM file_index"
                f" WHERE logical_code IN ({placeholders}) AND number=? AND part>=0",
                (*codes, int(number)),
            )
        except Exception as exc:  # noqa: BLE001 — 旧库/测试替身缺表时只降级为"无已知分部"
            # G-050：except 内不得只用 debug；缺表/DB 异常按 warning 留痕后降级。
            logger.warning("part lookup file_index failed (code=%s number=%s): %s", code, number, exc)
            rows = []
        for row in rows or []:
            _append_int_part(parts, row_get(row, "part"))
        for variant in codes:
            try:
                prefix = f"{variant} {int(number)}."
                rows = db.fetchall(
                    "SELECT standard_number FROM standard_validity"
                    " WHERE standard_number LIKE ? LIMIT 200",
                    (prefix + "%",),
                )
            except Exception as exc:  # noqa: BLE001 — 同上：只影响分部回退，不影响主查询
                logger.warning("part lookup standard_validity failed (prefix=%s): %s", prefix, exc)
                rows = []
            for row in rows or []:
                _append_int_part(parts, _validity_part(row_get(row, "standard_number"), prefix))
        return _order_parts(parts, max_parts)

    return _lookup


def _append_int_part(parts: list[int], value: Any) -> None:
    """把合法的正 int 分部号追加到列表（去重；bool/非 int/≤0 忽略）。"""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return
    if value not in parts:
        parts.append(value)


def _validity_part(standard_number: Any, prefix: str) -> int | None:
    """从 `CODE NUMBER.<part>-YEAR` 里取分部号；不是该形态返回 None。"""
    text = str(standard_number or "")
    if not text.startswith(prefix):
        return None
    match = re.match(r"\.(\d+)(?:-|$)", text[len(prefix) - 1 :])
    return int(match.group(1)) if match else None


def _order_parts(parts: list[int], max_parts: int) -> list[int]:
    """受限排序：优先 `.1`，其余升序；最多返回 `max_parts` 个。"""
    from .std_code_alias import part_fallback_candidates

    return list(part_fallback_candidates(parts))[: max(0, int(max_parts))]


def _as_part(part: Any) -> int | None:
    """分册号归一：只有真正的 int 才透传（`bool` 是 int 子类，需排除）。"""
    if isinstance(part, bool) or not isinstance(part, int):
        return None
    return part


def _fetch_name(
    db: Any,
    sql: str,
    params: tuple[Any, ...],
    standard_number: str,
    log: logging.Logger,
) -> str:
    """执行单源名称查询；缺失/异常返回空串（任何一步失败都继续下一来源）。"""
    try:
        row = db.fetchone(sql, params)
    except Exception as exc:  # noqa: BLE001 — 单源查询失败降级为空（继续下一来源）
        log.debug("std_name lookup failed for %s: %s", standard_number, exc)
        return ""
    if not row:
        return ""
    value = row_get(row, "name")
    return str(value).strip() if isinstance(value, str) else ""


def lookup_announcement_name(
    db: Any, standard_number: str, log: logging.Logger | None = None
) -> str:
    """公告记录名称（历史主来源）；查不到/异常返回空串。"""
    return _fetch_name(
        db,
        "SELECT std_name AS name FROM announcement_record"
        " WHERE standard_number=? AND COALESCE(std_name,'')<>'' LIMIT 1",
        (standard_number,),
        standard_number,
        log or logger,
    )


def lookup_local_std_name(
    db: Any, standard_number: str, log: logging.Logger | None = None
) -> str:
    """本地四源名称回退链（不含本轮 L2 结果）；全空返回空串。"""
    if not standard_number:
        return ""
    active_log = log or logger
    # ① 公告记录：历史主来源；命中即返回，避免多余查询。
    name = lookup_announcement_name(db, standard_number, active_log)
    if name:
        return name
    parsed: dict[str, Any] | None = None
    try:
        parsed = parse_std_number(standard_number)
    except Exception as exc:  # noqa: BLE001 — 解析失败只影响按编号匹配的来源
        active_log.info("std_name parse failed for %s: %s", standard_number, exc)
    # ② 本地文件索引：按逻辑代号/编号/年份/分册匹配，同标准多文件取最早一条。
    if parsed:
        sql = (
            "SELECT std_name AS name FROM file_index"
            " WHERE logical_code=? AND number=? AND year=? AND COALESCE(std_name,'')<>''"
        )
        params: list[Any] = [parsed["code"], parsed["number"], parsed.get("year", 0)]
        part = parsed.get("part")
        if isinstance(part, int) and part >= 0:
            sql += " AND part=?"
            params.append(part)
        name = _fetch_name(db, sql + " ORDER BY id LIMIT 1", tuple(params), standard_number, active_log)
        if name:
            return name
    # ③ 下载队列：待下载标准通常带网站名称。
    name = _fetch_name(
        db,
        "SELECT standard_name AS name FROM download_queue"
        " WHERE standard_number=? AND COALESCE(standard_name,'')<>'' LIMIT 1",
        (standard_number,),
        standard_number,
        active_log,
    )
    if name:
        return name
    # ④ 标准表：只有逻辑代号没有编号，按代号取首条非空名称。
    if parsed:
        return _fetch_name(
            db,
            "SELECT name FROM standards WHERE code=? AND COALESCE(name,'')<>'' ORDER BY id LIMIT 1",
            (parsed["code"],),
            standard_number,
            active_log,
        )
    return ""


def ensure_standard_validity_columns(db: Any) -> None:
    """幂等补 `last_changed_at`（历史）与 `std_name`（v82）列；旧库/测试替身兜底。

    迁移链正常情况下已建列；本函数只防"库版本落后于代码"时状态写入失败。
    """
    # 先读现有列，只补缺列（幂等；重复执行无副作用）。
    cols = [str(row_get(row, "name") or "") for row in db.fetchall(f"PRAGMA table_info({_TABLE})")]
    if "last_changed_at" not in cols:
        db.execute(f"ALTER TABLE {_TABLE} ADD COLUMN last_changed_at TEXT")
        db.execute(f"UPDATE {_TABLE} SET last_changed_at = updated_at")
        logger.info("standard_validity 表已添加 last_changed_at 字段并回填")  # i18n-allow: 内部日志
    if "std_name" not in cols:
        db.execute(f"ALTER TABLE {_TABLE} ADD COLUMN std_name TEXT NOT NULL DEFAULT ''")
        logger.info("standard_validity 表已添加 std_name 字段（v82 兜底）")  # i18n-allow: 内部日志


def write_std_name(db: Any, standard_number: str, standard_name: str, *, source: str = "") -> None:
    """空名补写（**不覆盖已有非空**）；名称是展示元信息，写入失败只记警告日志。

    `source`（v0.267.0 / 迁移 v84）：名称来源标记，写入 `std_name_source` 列；缺省空串时
    走**与改造前逐字一致**的 SQL（不新增列依赖，兼容旧库/测试替身）。分部族名回填传
    `sub_part_inferred`，用于追溯与一键回滚（见 `validity_part_family` 模块 docstring）。
    """
    # 只填空：已有非空名称可能是人工修正，优先级高于自动解析。
    if not standard_name:
        return
    try:
        if source:
            db.execute(
                f"UPDATE {_TABLE} SET std_name=?, std_name_source=?"
                " WHERE standard_number=? AND COALESCE(std_name,'')=''",
                (standard_name, str(source), standard_number),
            )
        else:
            db.execute(
                f"UPDATE {_TABLE} SET std_name=? WHERE standard_number=? AND COALESCE(std_name,'')=''",
                (standard_name, standard_number),
            )
    except Exception as exc:  # noqa: BLE001 — 名称写入失败不得阻断状态写入
        # i18n-allow: 内部日志
        logger.warning("standard_validity std_name 写入失败: %s, error=%s", standard_number, exc)


def read_cached_announcement_status(
    db: Any, standard_number: str, log: logging.Logger | None = None
) -> str:
    """读 `announcement_match.result_json.status`（matcher 计算的结构化状态）。

    这是公告侧唯一的权威状态来源；`announcement_record` 没有公告类型/状态列，
    只靠名称关键词无法判断"废止"（2026-11-04 审计结论）。
    """
    active_log = log or logger
    row = None
    try:
        row = db.fetchone(
            "SELECT result_json FROM announcement_match"
            " WHERE standard_number=? ORDER BY cached_at DESC LIMIT 1",
            (standard_number,),
        )
    except Exception as exc:  # noqa: BLE001 — 读缓存失败按"无状态"处理，但必须留痕
        active_log.warning("read announcement_match status failed: %s (%s)", standard_number, exc)
    if not row or not row_get(row, "result_json"):
        return ""
    try:
        loaded = json.loads(row_get(row, "result_json"))
    except (TypeError, ValueError) as exc:
        active_log.warning("invalid announcement_match json: %s (%s)", standard_number, exc)
        return ""
    if not isinstance(loaded, dict):
        return ""
    return str(loaded.get("status") or "")


def name_says_abolished(std_name: str) -> bool:
    """名称里出现废止类词才算"废止"的正证据（保守判定，避免误杀）。"""
    name_lower = (std_name or "").lower()
    return any(
        keyword in name_lower
        for keyword in (
            Status.WITHDRAWN.value,
            Status.VOIDED.value,
            Status.SUPERSEDED.value,
            "abolished",
            "withdrawn",
            "obsolete",
        )
    )


def parallel_period_active(
    new_standard: str, implementation_date: str, log: logging.Logger | None = None
) -> bool:
    """新标准实施日前视为并行期；缺日期/解析失败时不阻塞搬移。"""
    if not new_standard or not implementation_date:
        return False
    try:
        impl = datetime.fromisoformat(str(implementation_date)[:10]).date()
    except (ValueError, TypeError) as exc:
        (log or logger).warning("parallel period date invalid: %s (%s)", implementation_date, exc)
        return False
    return impl > datetime.now(timezone.utc).date()
