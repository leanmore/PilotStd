"""归档 PDF CLI：历史文件只读文本索引全量回填（P2-06）与本地检索指标/阈值判定。

命令：`archive-pdf-backfill`。退出码：0=本次运行完成（允许 PARTIAL/SKIPPED 与失败页），
1=参数/配置/执行失败或存在失败项，2=被中断（状态文件可续跑）；参数解析错误按 1 返回，避免与
中断码 2 混淆。默认单进程串行、相邻文件间隔 0.5 秒；dry-run 只读打开库、不调用 index_pdf、
不写 state；--report 仅在显式给出时写脱敏 JSON 报告。

命令：`archive-pdf-search-metrics`。读取本地检索运行期 JSONL（默认宿主 data_dir/metrics），
按当前/上一窗口汇总频率、时延与命中规模，只读 ACTIVE 索引规模并判定 FTS/索引优化启动阈值；
退出码 0=报告生成（含未触发、DB 规模不可读而仅做频率/时延判定），1=参数/读取/执行失败。
只读操作：不建库、不写业务表、不自动切换 FTS。
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import threading
from pathlib import Path
from typing import Any

from pilotstd.archive_pdf import b_backfill, b_search_thresholds
from pilotstd.archive_pdf import b_search_metrics as search_metrics
from pilotstd.core.time_utils import iso_now

logger = logging.getLogger("pilotstd.cli")

# 退出码约定：成功 0；与中断/失败码区分，便于脚本判断。
_EXIT_OK = 0
# 退出码约定：失败 1；参数/读取/执行错误统一返回，便于调用方识别。
_EXIT_FAILED = 1
# 退出码约定：被中断 2（可续跑），避免与失败 1 混淆。
_EXIT_INTERRUPTED = 2
_INDEX_SCALE_SQL = (
    "SELECT COUNT(*) AS text_rows, COALESCE(SUM(LENGTH(ti.text)), 0) AS indexed_chars "
    "FROM archive_pdf_text_index ti "
    "JOIN archive_pdf_lineage l ON l.lineage_id = ti.lineage_id "
    "AND l.current_sha256 = ti.current_sha256 "
    "WHERE l.file_status = 'ACTIVE'"
)


def _load_config() -> Any:
    """按应用默认配置路径读取配置（测试用 host_paths.configure_static 指向临时目录）。"""
    from pilotstd.core.config import ConfigManager

    return ConfigManager()


def _resolve_library_root(explicit: str | None, config: Any) -> Path:
    """解析库根：--library-root 优先，否则 STANDARD_ROOT/storage.root_dir；只解析不 mkdir。"""
    from pilotstd.core.config.defaults import FACTORY_DEFAULTS

    raw = explicit or os.environ.get("STANDARD_ROOT") or config.get("storage.root_dir")
    raw = raw or FACTORY_DEFAULTS["storage.root_dir"]
    return Path(os.path.abspath(os.path.normpath(os.path.expanduser(str(raw))))).resolve()


def _install_stop_handler() -> tuple[threading.Event, Any]:
    """把 Ctrl-C 转为停止事件：当前文件完成后停止并保留断点；返回 (event, 旧处理器)。"""
    stop_event = threading.Event()
    try:
        previous = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, lambda _signum, _frame: stop_event.set())
    except (ValueError, OSError):
        # 非主线程或平台不支持优雅停止时退回默认 KeyboardInterrupt；记录告警，不静默吞错。
        logger.warning("无法安装 Ctrl-C 优雅停止处理器，回退默认中断行为", exc_info=True)  # i18n-allow: 内部日志
        return stop_event, None
    return stop_event, previous


def _restore_stop_handler(previous: Any) -> None:
    """恢复原 SIGINT 处理器；previous 为 None 表示未安装成功。"""
    if previous is None:
        return
    try:
        signal.signal(signal.SIGINT, previous)
    except (ValueError, OSError):
        # 仅发生在退出收尾；记录告警，不影响已写好的 state/报告。
        logger.warning("恢复 SIGINT 处理器失败", exc_info=True)  # i18n-allow: 内部日志


def _exit_code(report: dict[str, Any]) -> int:
    """退出码：dry-run/完成 0；存在失败项 1；中断 2（中断优先，便于续跑脚本识别）。"""
    if report.get("dry_run"):
        return _EXIT_OK
    run = report.get("run") or {}
    if run.get("interrupted"):
        return _EXIT_INTERRUPTED
    if int(run.get("failed") or 0) > 0:
        return _EXIT_FAILED
    return _EXIT_OK


def _render_text(report: dict[str, Any]) -> str:
    """渲染文本摘要（只含计数/状态/错误码，不含正文与路径）。"""
    sel, run = report["selection"], report["run"]
    excluded = ", ".join(f"{key}={value}" for key, value in sel["excluded"].items() if value) or "-"
    lines = [
        f"archive-pdf-backfill dry_run={report['dry_run']} run_id={report.get('run_id')} elapsed_s={run['elapsed_s']}",
        f"candidates: file_index={sel['file_index_rows']} active_pdf={sel['active_pdf_rows']} "
        f"candidates={sel['candidates']} selected={sel['selected']} resumed={sel['resumed']}",
        f"excluded: {excluded}",
        f"run: processed={run['processed']} completed={run['completed']} partial={run['partial']} "
        f"skipped={run['skipped']} failed={run['failed']} interrupted={run['interrupted']}",
    ]
    overall = report.get("overall")
    if overall is not None:
        lines.append(
            f"overall: candidate_coverage={overall['candidate_coverage']['label']} "
            f"indexed_coverage={overall['indexed_coverage']['label']} pages={overall['pages_total']} "
            f"indexed_pages={overall['pages_indexed']} failed_pages={overall['pages_failed']} "
            f"text_rows={overall['text_rows']} chars={overall['index_chars']}"
        )
        for page in overall["failed_pages"]:
            lines.append(
                f"failed_page: file_index_id={page['file_index_id']} batch_id={page['batch_id']} "
                f"page={page['page_no']} kind={page['page_kind']} error={page['error_code']} indexed={page['indexed']}"
            )
    for item in report.get("items") or []:
        lines.append(
            f"item: file_index_id={item['file_index_id']} status={item['status']} "
            f"pages={item.get('pages_total', 0)} indexed={item.get('pages_indexed', 0)} "
            f"text_rows={item.get('text_rows', 0)} chars={item.get('index_chars', 0)} "
            f"failure={item.get('failure_code') or item.get('error_type') or '-'}"
        )
    return "\n".join(lines)


def _close_db(db: Any) -> None:
    """关闭真实库或只读库连接；关闭失败只告警（结果/状态已先落盘）。"""
    close = getattr(db, "close_all", None) or getattr(db, "close", None)
    # 替身/只读库可能无 close 方法，直接返回以避免误报关闭错误。
    if not callable(close):
        return
    try:
        close()
    # 关闭失败只告警，避免收尾错误覆盖已完成的结果或中断。
    except Exception:
        # 收尾关闭失败不应覆盖已完成的结果；记录告警便于排查句柄泄漏。
        logger.warning("关闭回填数据库连接失败", exc_info=True)  # i18n-allow: 内部日志


def cmd_archive_pdf_backfill(args: argparse.Namespace) -> int:
    """执行 archive-pdf-backfill：解析库/配置、调用服务、写报告并映射退出码。"""
    from pilotstd.archive_pdf.b_settings import config_from_settings
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    db: Any = None
    previous: Any = None
    try:
        instance_config = _load_config()
        config = config_from_settings(instance_config)
        db_path = str(Path(args.db).resolve()) if args.db else get_db_path()
        library_root = _resolve_library_root(args.library_root, instance_config)
        state_path = args.state_file or f"{db_path}.backfill-state.json"
        if args.dry_run:
            db = b_backfill.ReadOnlyDatabase(db_path)
            stop_event = None
        else:
            # 库不存在时显式失败，避免在错误路径上创建空库/状态文件。
            if not Path(db_path).is_file():
                # i18n-allow: 内部异常
                raise b_backfill.BackfillError(f"数据库不存在: {db_path}")
            db = Database(db_path)
            stop_event, previous = _install_stop_handler()
        report = b_backfill.run_backfill(
            db, config, library_root=library_root, state_path=state_path, batch_size=args.batch_size,
            limit=args.limit, min_interval_seconds=args.min_interval_seconds, dry_run=args.dry_run,
            fresh=args.fresh, stop_event=stop_event,
        )
        if args.report:
            report_path = Path(args.report)
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:
        # `CLI` 边界把业务/`IO`/参数错误收敛为失败码；保留完整栈供日志排查，`stdout` 不输出半截 `JSON`。
        logger.error("archive-pdf-backfill failed: %s", exc, exc_info=True)
        print(f"archive-pdf-backfill failed: {exc}", file=sys.stderr)
        return _EXIT_FAILED
    finally:
        _restore_stop_handler(previous)
        if db is not None:
            _close_db(db)
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(_render_text(report))
    return _exit_code(report)


def _fmt_metric(value: Any) -> str:
    """文本摘要中的数值格式：缺失显示 n/a，避免打印 None。"""
    return "n/a" if value is None else str(value)


def _render_metrics_text(report: dict[str, Any]) -> str:
    """渲染本地检索指标摘要（只含计数/耗时/阈值码，不含查询原文或文件路径）。"""
    metrics_info, summary, assessment = report["metrics"], report["summary"], report["assessment"]
    lines = [
        f"archive-pdf-search-metrics window_days={report['window_days']} "
        f"records_valid={metrics_info['records_valid']} records_invalid={metrics_info['records_invalid']} "
        f"file_present={metrics_info['file_present']}",
    ]
    for key in ("current", "previous"):
        window = summary["windows"][key]
        stats = window["stats"]
        single = stats["single_char"]
        outcomes = ",".join(f"{name}={stats['outcomes'][name]}" for name in search_metrics.OUTCOMES)
        lines.append(
            f"{key}_window: start={window['start']} end={window['end']} total={stats['total']} "
            f"outcomes=({outcomes}) single_char={single['count']} share={single['share']} "
            f"single_char_p95_ms={_fmt_metric(single['duration_ms']['p95'])} "
            f"single_char_matched_pages_p95={_fmt_metric(single['matched_pages']['p95'])}"
        )
    sources = []
    for source in search_metrics.SOURCES:
        current = summary["by_source"][source]["current"]
        single = current["single_char"]
        sources.append(
            f"{source}:total={current['total']} single_char={single['count']} "
            f"p95_ms={_fmt_metric(single['duration_ms']['p95'])}"
        )
    lines.append("by_source: " + "; ".join(sources))
    scale = assessment["scale"]
    lines.append(
        f"index_scale: available={scale['available']} text_rows={_fmt_metric(scale['text_rows'])} "
        f"indexed_chars={_fmt_metric(scale['indexed_chars'])} "
        f"reason={scale['unavailable_reason'] or '-'}"
    )
    lines.append(
        "thresholds: text_rows>=25000 chars>=20000000 single_char_p95>1000ms(two_windows) "
        "single_char_max>1500ms frequency(share>=0.10|per_day>=50) matched_pages_p95>=1000"
    )
    lines.append(
        f"assessment: triggered={assessment['triggered']} recommendation={assessment['recommendation']} "
        f"reasons={','.join(assessment['reasons']) or '-'}"
    )
    lines.append(f"notes: {','.join(assessment['notes']) or '-'}")
    return "\n".join(lines)


def _read_index_scale(db_path: str) -> tuple[int | None, int | None, str]:
    """只读计算 ACTIVE 当前版本索引规模；库缺失/不可读返回 None 与可报告原因。"""
    # 规模查询前先确认库存在，避免只读打开时创建空库；缺失时标注原因。
    if not Path(db_path).is_file():
        return None, None, "db_not_found"
    db: Any = None
    try:
        db = b_backfill.ReadOnlyDatabase(db_path)
        row = db.fetchone(_INDEX_SCALE_SQL) or {}
        return int(row.get("text_rows") or 0), int(row.get("indexed_chars") or 0), "ok"
    except Exception as exc:  # noqa: BLE001 - 规模不可读不阻断频率/时延判定
        logger.warning("archive-pdf-search-metrics index scale unavailable: %s", type(exc).__name__)
        return None, None, "db_unavailable"
    finally:
        _close_db(db)


def cmd_archive_pdf_search_metrics(args: argparse.Namespace) -> int:
    """读取运行期指标、只读索引规模并输出阈值判定报告（不自动切换 FTS）。"""
    from pilotstd.core.config import get_db_path

    try:
        window_days = int(args.window_days)
        if window_days < 1:
            raise ValueError("window-days must be >= 1")
        log = search_metrics.load_metrics(args.metrics_file)
        summary = b_search_thresholds.summarize_metrics(log.records, window_days=window_days)
        db_path = str(Path(args.db).resolve()) if args.db else get_db_path()
        text_rows, indexed_chars, scale_reason = _read_index_scale(db_path)
        assessment = b_search_thresholds.evaluate_thresholds(
            summary,
            text_rows=text_rows,
            indexed_chars=indexed_chars,
            scale_unavailable_reason=scale_reason,
        )
        report = {
            "schema_version": 1,
            "kind": "archive-pdf-search-metrics",
            "generated_at": iso_now(),
            "window_days": window_days,
            "metrics": {
                "file_present": log.file_present,
                "records_valid": len(log.records),
                "records_invalid": log.invalid_lines,
            },
            "summary": summary,
            "assessment": assessment,
        }
    # CLI 边界统一转失败码并保留完整栈，避免 stdout 输出半截报告。
    except Exception as exc:  # noqa: BLE001 - CLI 边界统一转失败码，stdout 不输出半截报告
        logger.error("archive-pdf-search-metrics failed: %s", exc, exc_info=True)
        print(f"archive-pdf-search-metrics failed: {exc}", file=sys.stderr)
        return _EXIT_FAILED
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(_render_metrics_text(report))
    return _EXIT_OK


def register_archive_pdf_subparsers(sub: Any) -> None:
    """注册归档 PDF 顶层子命令（供 commands/__init__.py 单行调用，守 G-010）。"""
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p = sub.add_parser("archive-pdf-backfill", help="历史归档 PDF 只读文本索引全量回填（B 通道；支持 dry-run/续跑）")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument("--db", help="目标 SQLite 库路径（默认应用数据目录 pilotstd.db）")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument("--library-root", help="库根目录；只处理其内 PDF（默认 storage.root_dir / STANDARD_ROOT）")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument("--dry-run", action="store_true", help="只读预览候选：不索引、不写 state（显式 --report 仍写报告）")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument("--batch-size", type=int, default=b_backfill.DEFAULT_BATCH_SIZE, help="每批文件数（默认 10）")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument("--limit", type=int, help="本次最多处理的候选数（分批/试跑；未处理候选仍计入覆盖率分母）")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument(
        "--min-interval-seconds", type=float, default=b_backfill.DEFAULT_MIN_INTERVAL_SECONDS,
        # i18n-allow: CLI 帮助文案沿用既有中文命令约定
        help="相邻文件最小间隔秒数（默认 0.5；单进程串行限速）",
    )
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument("--state-file", help="断点/续跑状态文件（默认 <db>.backfill-state.json）")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument("--fresh", action="store_true", help="忽略已有状态文件并开始新运行")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument("--report", help="写入脱敏 JSON 报告路径")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    p.add_argument("--format", choices=["text", "json"], default="text", help="stdout 输出格式（默认 text）")
    p.set_defaults(func=cmd_archive_pdf_backfill)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    metrics = sub.add_parser(
        # i18n-allow: CLI 帮助文案沿用既有中文命令约定
        "archive-pdf-search-metrics", help="本地 PDF 检索频率/时延汇总与 FTS 启动阈值判定（只读）"
    )
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    metrics.add_argument("--metrics-file", help="运行期指标 JSONL（默认宿主 data_dir/metrics；可用环境变量覆盖）")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    metrics.add_argument(
        # i18n-allow: CLI 帮助文案沿用既有中文命令约定
        "--window-days", type=int, default=search_metrics.DEFAULT_WINDOW_DAYS, help="滚动窗口天数（默认 7）"
    )
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    metrics.add_argument("--db", help="用于只读计算 ACTIVE 索引规模的 SQLite 库路径（默认应用数据库）")
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    metrics.add_argument("--format", choices=["text", "json"], default="text", help="stdout 输出格式（默认 text）")
    metrics.set_defaults(func=cmd_archive_pdf_search_metrics)
