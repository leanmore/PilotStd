"""归档 PDF 回填 Web 控制的摘要与运行文件读写（从 ``b_web_backfill`` 拆出以守 G-010）。

只做两件事：
- 把 state/report/运行状态/覆盖率等未知 JSON 收敛为**白名单标量摘要**（不返回路径/items/PDF 正文）；
- 原子写/容错读服务器派生的运行文件。

路径派生与运行文件命名仍由 ``b_web_backfill.paths_for`` 统一决定；本模块不接收客户端路径。
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# 运行状态文件结构版本；读取时只接受当前版本，避免旧/未来结构被当成现代摘要。
STATUS_SCHEMA_VERSION = 1
STATUS_KIND = "archive-pdf-backfill-web-status"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """原子写 JSON：同目录临时文件再 ``os.replace``，避免监控读到半截文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # 同目录 rename 是原子的：读者要么看到旧完整文件、要么看到新完整文件，不会读到半截。
    os.replace(tmp, path)


def _read_json(path: Path) -> Any:
    """读取服务器所写 JSON；缺失/损坏返回 None，由调用方按“未找到”降级。"""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    # 监控端点只读：缺失/损坏的历史文件不能让它 500；写入侧会记录真实 I/O 异常。
    except (OSError, ValueError) as exc:
        # 缺失/损坏按“未找到”降级并留 info（不刷 warning），避免轮询刷屏但仍可见。
        logger.info("回填运行文件不可读，按缺失降级: %s (%s)", path.name, type(exc).__name__)  # i18n-allow: 内部日志
        return None


def _as_dict(value: Any) -> dict[str, Any]:
    """把 JSON 读取出的未知值收敛为 dict，供白名单字段抽取使用。"""
    return value if isinstance(value, dict) else {}


def _selection_summary(selection: Any) -> dict[str, Any]:
    """只抽出候选/已选/排除计数；不返回 candidate_ids/selected_ids。"""
    data = selection if isinstance(selection, dict) else {}
    excluded_raw = _as_dict(data.get("excluded"))
    return {
        "file_index_rows": int(data.get("file_index_rows") or 0),
        "active_pdf_rows": int(data.get("active_pdf_rows") or 0),
        "candidates": int(data.get("candidates") or 0),
        "selected": int(data.get("selected") or 0),
        "resumed": int(data.get("resumed") or 0),
        "excluded": {str(key): int(value or 0) for key, value in excluded_raw.items()},
    }


def _coverage_ratio(count: int, known: int) -> dict[str, Any]:
    """覆盖口径与 ``b_backfill._overall`` 一致：分母 0 视为 1.0。"""
    return {
        "count": int(count),
        "known": int(known),
        "label": f"{count}/{known}",
        "ratio": round(count / known, 4) if known else 1.0,
    }


def _coverage_summary(coverage: Any) -> dict[str, Any] | None:
    """把覆盖率对象收敛为固定标量字段；异常/缺失返回 None（不谎报 0）。"""
    # 覆盖率不是 dict（缺失/异常）时返回 None，避免把未知误报为 0 篇。
    if not isinstance(coverage, dict):
        return None
    jobs = _as_dict(coverage.get("jobs"))
    return {
        "total_active_pdfs": int(coverage.get("total_active_pdfs") or 0),
        "indexed_active_pdfs": int(coverage.get("indexed_active_pdfs") or 0),
        "unindexed_active_pdfs": int(coverage.get("unindexed_active_pdfs") or 0),
        "indexed_pages": int(coverage.get("indexed_pages") or 0),
        "indexed_chars": int(coverage.get("indexed_chars") or 0),
        "jobs": {str(key): int(value or 0) for key, value in jobs.items()},
    }


def _overall_summary(overall: Any) -> dict[str, Any] | None:
    """从 overall/state 汇总抽出白名单字段；不返回 failed_pages 明细或 items。"""
    # overall 不是 dict 时返回 None，避免把未知结构误报为 0 覆盖。
    if not isinstance(overall, dict):
        return None
    candidate = _as_dict(overall.get("candidate_coverage"))
    indexed = _as_dict(overall.get("indexed_coverage"))
    failed_pages_count = overall.get("failed_pages_count")
    # state 摘要自带计数；完整报告只给 failed_pages 明细，两者取其一，避免把计数误算成 0。
    if failed_pages_count is None:
        failed_pages = overall.get("failed_pages")
        failed_pages_count = len(failed_pages) if isinstance(failed_pages, list) else 0
    return {
        "known_candidates": int(overall.get("known_candidates") or 0),
        "attempted": int(overall.get("attempted") or 0),
        "indexed_candidates": int(overall.get("indexed_candidates") or 0),
        "completed": int(overall.get("completed") or 0),
        "partial": int(overall.get("partial") or 0),
        "skipped": int(overall.get("skipped") or 0),
        "failed": int(overall.get("failed") or 0),
        "in_progress": int(overall.get("in_progress") or 0),
        "candidate_coverage": _coverage_ratio(
            int(candidate.get("count") or 0), int(candidate.get("known") or 0)
        ),
        "indexed_coverage": _coverage_ratio(int(indexed.get("count") or 0), int(indexed.get("known") or 0)),
        "pages_total": int(overall.get("pages_total") or 0),
        "pages_indexed": int(overall.get("pages_indexed") or 0),
        "pages_ocr": int(overall.get("pages_ocr") or 0),
        "pages_exempt": int(overall.get("pages_exempt") or 0),
        "pages_failed": int(overall.get("pages_failed") or 0),
        "text_rows": int(overall.get("text_rows") or 0),
        "index_chars": int(overall.get("index_chars") or 0),
        "failed_pages_count": int(failed_pages_count or 0),
        "first_started_at": str(overall.get("first_started_at") or ""),
        "last_finished_at": str(overall.get("last_finished_at") or ""),
    }


def _state_overall(state: dict[str, Any]) -> dict[str, Any]:
    """从 state 文件汇总与 ``b_backfill._overall`` 同口径的公开计数（不含明细）。"""
    items = _as_dict(state.get("items"))
    counts = {key: 0 for key in ("completed", "partial", "skipped", "failed", "in_progress")}
    totals = dict.fromkeys(
        ("pages_total", "pages_indexed", "pages_ocr", "pages_exempt", "pages_failed", "text_rows", "index_chars"), 0
    )
    failed_pages = 0
    indexed = 0
    for item in items.values():
        # 历史 state 的单个坏项按不可统计项处理，不能让整份状态读取失败。
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "")
        key = {
            "COMPLETED": "completed", "PARTIAL": "partial", "SKIPPED": "skipped",
            "FAILED": "failed", "PROCESSING": "in_progress",
        }.get(status, "failed")
        counts[key] += 1
        for total_key in totals:
            totals[total_key] += int(item.get(total_key) or 0)
        indexed += 1 if int(item.get("text_rows") or 0) > 0 else 0
        failed_pages += len(item.get("failed_pages") or []) if isinstance(item.get("failed_pages"), list) else 0
    known = len(state.get("known_candidate_ids") or []) if isinstance(state.get("known_candidate_ids"), list) else 0
    attempted = len(items)
    return {
        "known_candidates": known,
        "attempted": attempted,
        "indexed_candidates": indexed,
        **counts,
        "candidate_coverage": _coverage_ratio(attempted, known),
        "indexed_coverage": _coverage_ratio(indexed, known),
        **totals,
        "failed_pages_count": failed_pages,
        "first_started_at": str(state.get("started_at") or ""),
        "last_finished_at": str(state.get("updated_at") or ""),
    }


def _state_summary(state: dict[str, Any] | None) -> dict[str, Any]:
    """state 摘要；不返回 items/known_candidate_ids 明细。"""
    # 无 state 时返回 found=False 空摘要，避免把未运行误报为已处理 0 条。
    if not state:
        return {"found": False, "run_id": "", "started_at": "", "updated_at": "", "overall": None}
    return {
        "found": True,
        "run_id": str(state.get("run_id") or ""),
        "started_at": str(state.get("started_at") or ""),
        "updated_at": str(state.get("updated_at") or ""),
        "overall": _overall_summary(_state_overall(state)),
    }


def _run_summary(run: Any) -> dict[str, Any]:
    """一次运行计数摘要；只取计数/时间/中断标志。"""
    data = run if isinstance(run, dict) else {}
    return {
        "processed": int(data.get("processed") or 0),
        "completed": int(data.get("completed") or 0),
        "partial": int(data.get("partial") or 0),
        "skipped": int(data.get("skipped") or 0),
        "failed": int(data.get("failed") or 0),
        "interrupted": bool(data.get("interrupted")),
        "started_at": str(data.get("started_at") or ""),
        "finished_at": str(data.get("finished_at") or ""),
        "elapsed_s": float(data.get("elapsed_s") or 0.0),
    }


def _report_summary(report: dict[str, Any] | None) -> dict[str, Any]:
    """最近一次 Web/CLI 脱敏报告的白名单摘要；不返回 items/路径/library_root。"""
    # 无报告时返回 found=False 空摘要，避免把历史缺失误报为已运行。
    if not report:
        return {
            "found": False, "generated_at": "", "dry_run": False, "run_id": "", "selection": None,
            "run": None, "overall": None, "db_counts": {},
        }
    db_counts = _as_dict(report.get("db_counts"))
    return {
        "found": True,
        "generated_at": str(report.get("generated_at") or ""),
        "dry_run": bool(report.get("dry_run")),
        "run_id": str(report.get("run_id") or ""),
        "selection": _selection_summary(report.get("selection")),
        "run": _run_summary(report.get("run")),
        "overall": _overall_summary(report.get("overall")),
        "db_counts": {str(key): int(value or 0) for key, value in db_counts.items()},
    }


def _read_state(path: Path) -> dict[str, Any] | None:
    """读取并校验 state 文件；版本不兼容或损坏按未找到处理。"""
    data = _read_json(path)
    # 只接受当前 schema_version：旧/未来结构可能含未知字段，不能当现代摘要展示。
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        return None
    return data


def _read_report(path: Path) -> dict[str, Any] | None:
    """读取报告文件；仅接受本功能的报告结构。"""
    data = _read_json(path)
    # 非本功能/损坏报告按未找到处理，避免把任意 JSON 当回填报告摘要。
    if not isinstance(data, dict) or data.get("kind") != "archive-pdf-backfill":
        return None
    return data


def _read_status_doc(path: Path) -> dict[str, Any] | None:
    """读取 Web 运行状态文件；结构不符按无状态处理。"""
    data = _read_json(path)
    # 状态文件损坏/版本不符时退回 state/report 推导，不让监控端点误读任意 JSON。
    if (
        not isinstance(data, dict)
        or data.get("kind") != STATUS_KIND
        or data.get("schema_version") != STATUS_SCHEMA_VERSION
    ):
        return None
    return data
