"""归档 PDF 历史文件只读文本索引全量回填 CLI（P2-06）。

命令：`archive-pdf-backfill`。退出码：0=本次运行完成（允许 PARTIAL/SKIPPED 与失败页），
1=参数/配置/执行失败或存在失败项，2=被中断（状态文件可续跑）；参数解析错误按 1 返回，避免与
中断码 2 混淆。默认单进程串行、相邻文件间隔 0.5 秒；dry-run 只读打开库、不调用 index_pdf、
不写 state；--report 仅在显式给出时写脱敏 JSON 报告。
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

from pilotstd.archive_pdf import b_backfill

logger = logging.getLogger("pilotstd.cli")

_EXIT_OK = 0
_EXIT_FAILED = 1
_EXIT_INTERRUPTED = 2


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
    if not callable(close):
        return
    try:
        close()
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


def register_archive_pdf_subparsers(sub: Any) -> None:
    """注册 archive-pdf-backfill 顶层子命令（供 commands/__init__.py 单行调用，守 G-010）。"""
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
