"""SAMR 规章有效性目录导入：市场监管法律法规规章数据库 timeValid → 待确认/现行。"""

# Task 0 实测：
# 一、sjfg 法规库 getLawStore.do（validLevel=规章）返回精确 count 与 timeValid。
# 二、timeValid 字典：2001=现行有效，2002=尚未生效；其余值不猜。
# 三、仅按规范化标题与官方静态规章栏目做唯一匹配；多行/冲突/无匹配保持待确认并计量。
# 四、官方现行目录是有效性证据（L2），不是正文证据；正文仍来自详情页/官方文档。
# 五、只读标准/公告路径；这里不修改 standards/standard_validity，不写标准链。

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from pilotstd.core.status import Status

from ..freshness import refresh_source_conclusions
from .http import SourceHttp

SAMR_LAW_LIST_API = "https://sjfg.samr.gov.cn/law/law_search/getLawStore.do"
SAMR_LAW_REFERER = "https://sjfg.samr.gov.cn/law/pageInfo/main.main"
SAMR_RULE_SOURCES = ("samr_gz_zjh", "samr_gz_zjq", "samr_gz_lhzd")
TIME_VALID_STATUS = {2001: Status.ACTIVE.value, 2002: Status.UPCOMING.value}


def _apply_one_rule_directory_conn(
    conn: Any,
    doc: Any,
    directory: Mapping[str, Mapping[str, Any]],
    now: str,
    summary: dict[str, Any],
    changed_sources: set[str],
) -> None:
    """在目录事务内处理一条已有规章；无匹配/冲突保持待确认并只计数。"""
    entry = directory.get(normalize_title(str(doc["title"] or "")))
    # 无目录条目/标题不唯一匹配：保持待确认，不能猜现行。
    if entry is None:
        summary["unmatched"] += 1
        return
    if entry.get("conflict"):
        summary["conflict"] += 1
        return
    status = str(entry.get("status") or "")
    if status not in (Status.ACTIVE.value, Status.UPCOMING.value):
        summary["unknown_status"] += 1
        return
    evidence = (
        f"samr law DB timeValid={entry.get('time_valid')}; lawId={entry.get('law_id')}; source=official_directory"
    )
    changed = (
        str(doc["old_status"] or "") != status
        or str(doc["old_evidence"] or "") != evidence
        or str(doc["old_level"] or "") != "L2"
    )
    conn.execute(
        "UPDATE legal_validity SET status=?, last_status=?, evidence=?, evidence_level=?, last_checked_at=? "
        "WHERE legal_document_id=?",
        (status, status, evidence, "L2", now, int(doc["id"])),
    )
    conn.execute(
        "UPDATE legal_document SET validity_status=?, raw_status_code=?, updated_at=? WHERE id=?",
        (status, str(entry.get("time_valid") or ""), now, int(doc["id"])),
    )
    summary["updated"] += 1
    # 仅事实确实变化才记 changed 并触发来源 generation bump，避免例行重跑无端失效旧见证。
    if changed:
        summary["changed"] += 1
        changed_sources.add(str(doc["source_site"]))


def normalize_title(value: str) -> str:
    """仅保留中英文数字用于精确标题匹配；去空白/书名号/括号等装饰，不做模糊包含。"""
    return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(value or ""))


def parse_directory_rows(rows: Iterable[Mapping[str, Any] | list[Any]]) -> dict[str, dict[str, Any]]:
    """解析 getLawStore 行：title → 唯一条目；同标题状态不同标 conflict。"""
    result: dict[str, dict[str, Any]] = {}
    for raw in rows:
        if isinstance(raw, Mapping):
            law_id, title, level, code = raw.get("id"), raw.get("title"), raw.get("validLevel"), raw.get("timeValid")
        elif isinstance(raw, (list, tuple)) and len(raw) >= 4:
            law_id, title, level, code = raw[0], raw[1], raw[2], raw[3]
        else:
            continue
        # 只收官方“规章”行；规范性文件/法规不由本目录提供状态。
        if str(level or "") != "规章" or not title or not law_id:  # i18n-allow: 官方 validLevel 枚举值
            continue
        key = normalize_title(str(title))
        if not key:
            continue
        # 官方 timeValid 可能是数字或字符串；只有纯数字原样保留，其他码按未知处理不猜。
        time_valid = int(str(code)) if code is not None and str(code).isdigit() else 0
        entry = {
            "law_id": str(law_id),
            "title": str(title),
            "time_valid": time_valid,
            "status": TIME_VALID_STATUS.get(time_valid, ""),
            "conflict": False,
            "status_codes": {time_valid},
        }
        existing = result.get(key)
        if existing is None:
            result[key] = entry
            continue
        # 同标题多条记录：状态码一致视为重复不冲突；状态码不一致标 conflict，后续保持待确认。
        existing_codes: set[int] = set(existing["status_codes"])
        existing["status_codes"] = existing_codes | {time_valid}
        if len(existing["status_codes"]) > 1:
            existing["conflict"] = True
            existing["status"] = ""
    return result


def fetch_rule_directory(
    db: Any,
    *,
    http: Any | None = None,
    qps: float = 1.0,
    daily_cap: int = 5000,
    page_size: int = 50,
    max_pages: int = 20,
    today_provider: Any = None,
    now_provider: Any = None,
    sleep: Any = None,
    max_retries: int = 3,
    backoff_base: float = 5.0,
) -> dict[str, dict[str, Any]]:
    """分页读官方规章库（validLevel=规章），返回规范化标题目录。"""
    kwargs: dict[str, Any] = {
        "http": http,
        "qps": qps,
        "daily_cap": daily_cap,
        "max_retries": max_retries,
        "backoff_base": backoff_base,
    }
    if today_provider is not None:
        kwargs["today_provider"] = today_provider
    if now_provider is not None:
        kwargs["now_provider"] = now_provider
    if sleep is not None:
        kwargs["sleep"] = sleep
    client = SourceHttp(db, "samr_law_db", **kwargs)
    rows: list[Any] = []
    try:
        page_no = 1
        while page_no <= max_pages:
            form = {
                "pageNo": str(page_no),
                "pageSize": str(page_size),
                "searchScope": "标题",  # i18n-allow: 官方检索参数值
                "searchType": "模糊查询",  # i18n-allow: 官方检索参数值
                "timeValid": "",
                "lawType": "",
                "validLevel": "规章",  # i18n-allow: 官方检索参数值
                "departDuty": "",
                "valid": "1",
                "lawName": "",
                "startTime": "",
                "pubTime": "",
                "lawNames": "",
                "useHeight": "",
            }
            response = client.request(
                "POST",
                SAMR_LAW_LIST_API,
                data=form,
                headers={"Referer": SAMR_LAW_REFERER, "X-Requested-With": "XMLHttpRequest"},
                fetch_mode="validity_list",
            )
            data = response.json()
            page = data.get("page") if isinstance(data, dict) else None
            # 官方响应结构变化必须显式失败，避免把缺失 page 当空目录。
            if not isinstance(page, dict):
                raise ValueError("samr law directory payload missing page")
            batch = page.get("result") or []
            # result 非列表属结构异常，不能继续解析成空批次。
            if not isinstance(batch, list):
                raise ValueError("samr law directory result is not list")
            rows.extend(batch)
            count = int(page.get("count") or 0)
            if page_no * page_size >= count or not batch:
                break
            page_no += 1
    finally:
        client.close()
    return parse_directory_rows(rows)


def apply_directory_to_rules(
    db: Any,
    directory: Mapping[str, Mapping[str, Any]],
    *,
    now: str,
    rule_sources: Iterable[str] = SAMR_RULE_SOURCES,
) -> dict[str, Any]:
    """把唯一匹配的官方目录状态写回现有规章 validity；不匹配/冲突保持待确认。"""
    sources = tuple(rule_sources)
    placeholders = ",".join("?" * len(sources))
    summary: dict[str, Any] = {
        "total": 0,
        "updated": 0,
        "changed": 0,
        "unmatched": 0,
        "conflict": 0,
        "unknown_status": 0,
        "generation_bumped": [],
    }
    changed_sources: set[str] = set()
    conn = db.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        docs = conn.execute(
            "SELECT d.id, d.title, d.source_site, v.status AS old_status, v.evidence AS old_evidence, "
            "v.evidence_level AS old_level FROM legal_document d "
            f"LEFT JOIN legal_validity v ON v.legal_document_id=d.id WHERE d.source_site IN ({placeholders})",
            sources,
        ).fetchall()
        summary["total"] = len(docs)
        for doc in docs:
            _apply_one_rule_directory_conn(conn, doc, directory, now, summary, changed_sources)
        for source_site in sorted(changed_sources):
            # 目录事实变化与来源 generation bump 同事务，避免状态已变而旧见证仍按旧代放行。
            conn.execute(
                "INSERT INTO legal_source_state (source_site, state_generation, created_at, updated_at) "
                "VALUES (?, 1, ?, ?) ON CONFLICT(source_site) DO UPDATE SET "
                "state_generation=state_generation+1, updated_at=excluded.updated_at",
                (source_site, now, now),
            )
            summary["generation_bumped"].append(source_site)
        conn.commit()
    # 写回/换代任一失败必须整体回滚，避免状态只写一半却仍推进 generation。
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    # 提交后按新 generation 重算受影响来源的双见证；提交到重算之间旧见证 stale，安全。
    for source_site in sorted(changed_sources):
        refresh_source_conclusions(db, source_site, now=now)
    return summary


def run_samr_rule_validity_enrichment(
    db: Any,
    *,
    http: Any | None = None,
    config: Any | None = None,
    now: str | None = None,
    page_size: int = 50,
    **kwargs: Any,
) -> dict[str, Any]:
    """拉官方规章状态目录并回写已有规章；返回目录/匹配/更新摘要。"""
    from ..repository import now_iso

    cfg = config
    if cfg is None:
        from pilotstd.core.config import ConfigManager

        cfg = ConfigManager()
    stamp = now or now_iso()
    directory = fetch_rule_directory(
        db,
        http=http,
        qps=float(cfg.get("legal.ministry.qps", 1.0)),
        daily_cap=int(cfg.get("legal.ministry.daily_cap", 5000)),
        page_size=page_size,
        **kwargs,
    )
    applied = apply_directory_to_rules(db, directory, now=stamp)
    return {"directory_titles": len(directory), **applied}
