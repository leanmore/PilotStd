# 模块：项目//命令/____脚本
# 命令行子命令入口—组装参数解析器并派发到各子命令模块

import argparse
import logging
import os
import sys

from ...core.logger import LoggerManager
from .announce import cmd_announce, cmd_validity
from .archive_pdf import cmd_archive_pdf_backfill, cmd_archive_pdf_search_metrics, register_archive_pdf_subparsers
from .auto import cmd_auto
from .download import cmd_download
from .expire import cmd_expire
from .legal import cmd_legal
from .move import cmd_move
from .normalize import cmd_normalize
from .organize import cmd_organize
from .pending import cmd_pending
from .query import cmd_query
from .scan import cmd_scan
from .task import cmd_task

logger = logging.getLogger("pilotstd.cli")

# 公开导出（供外部直接引用子命令函数）
__all__ = [
    "cmd_announce",
    "cmd_archive_pdf_backfill",
    "cmd_archive_pdf_search_metrics",
    "cmd_auto",
    "cmd_download",
    "cmd_expire",
    "cmd_legal",
    "cmd_move",
    "cmd_normalize",
    "cmd_organize",
    "cmd_pending",
    "cmd_query",
    "cmd_scan",
    "cmd_task",
    "cmd_validity",
    "build_parser",
    "main",
]


def _add_core_subparsers(sub: argparse._SubParsersAction) -> None:
    """核心流程：扫描/查询/下载/归档。"""
    p = sub.add_parser("scan", help="扫描目录")
    p.add_argument("paths", nargs="+", help="要扫描的目录路径（支持多个）")
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("query", help="查询标准有效性并分类")
    p.add_argument("--file", "-f", help="标准号列表文件")
    p.add_argument("--no-cache", action="store_true", help="跳过缓存")
    p.set_defaults(func=cmd_query)

    p = sub.add_parser("download", help="下载分类结果中的标准")
    p.add_argument("--file", "-f", help="标准号列表文件（每行一个），直接从文件读取下载，跳过查询队列")
    p.set_defaults(func=cmd_download)

    p = sub.add_parser("organize", help="规范化并归档到标准库")
    p.add_argument("--source", "-s", help="要归档的源目录（扫描后归档）")
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.set_defaults(func=cmd_organize)


def _add_pipeline_subparsers(sub: argparse._SubParsersAction) -> None:
    """管线类：一键处理/待确认/规范化/公告/任务。"""
    p = sub.add_parser("auto", help="一键处理：扫描→查询→下载→归档")
    p.add_argument("path", help="要处理的目录路径")
    p.add_argument("--no-cache", action="store_true", help="跳过缓存")
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.set_defaults(func=cmd_auto)

    p = sub.add_parser("pending", help="查看/导出待确认清单")
    p.add_argument("--output", "-o", help="导出 CSV 路径")
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.set_defaults(func=cmd_pending)

    p = sub.add_parser("normalize", help="解析文件名并输出规范化格式（不移动）")
    p.add_argument("files", nargs="+", help="文件路径")
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.set_defaults(func=cmd_normalize)

    p = sub.add_parser("announce", help="检查公告更新")
    p.add_argument("--since", help="起始日期 YYYY-MM-DD")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.add_argument("--type", choices=["gb", "hb", "db"])
    p.set_defaults(func=cmd_announce)

    p = sub.add_parser("task", help="查看任务队列")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.set_defaults(func=cmd_task)


def _add_file_ops_subparsers(sub: argparse._SubParsersAction) -> None:
    """文件操作：移动/过期/时效性检查。"""
    p = sub.add_parser("move", help="移动文件到分类目录")
    p.add_argument("files", nargs="+", help="文件路径")
    p.add_argument("--root", "-r", help="标准库存放根目录")
    p.add_argument("--dry-run", action="store_true", help="预览模式")
    p.set_defaults(func=cmd_move)

    p = sub.add_parser("expire", help="移入过期作废目录")
    p.add_argument("files", nargs="+", help="文件路径")
    p.add_argument("--root", "-r", help="标准库存放根目录")
    p.set_defaults(func=cmd_expire)

    p = sub.add_parser("validity", help="执行时效性检查")
    p.add_argument("--force", "-f", action="store_true", help="强制执行（无视分片限制）")
    p.add_argument("--root", "-r", help="标准库存放根目录")
    p.set_defaults(func=cmd_validity)


def _add_legal_subparsers(sub: argparse._SubParsersAction) -> None:
    """法规数据域：同步运行与查看运行台账（P1-B）。"""
    from pilotstd.legal.sources.registry import available_sources

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定（基线见 31 条）
    p = sub.add_parser("legal", help="法规数据域")
    legal_sub = p.add_subparsers(dest="legal_command", required=True)
    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    sync = legal_sub.add_parser("sync", help="运行法规同步（full/incremental；或 --resume）")
    sync.add_argument("--source", choices=available_sources(), default="flk")
    sync.add_argument("--mode", choices=["full", "incremental", "batch"], default="full")
    sync.add_argument("--resume", type=int, metavar="RUN_ID")
    sync.add_argument("--retry-failed", action="store_true")
    sync.add_argument("--window-start", metavar="YYYY-MM-DD")
    sync.add_argument("--window-end", metavar="YYYY-MM-DD")
    sync.add_argument("--max-jobs", type=int)
    sync.add_argument("--manifest", metavar="PATH")
    sync.add_argument("--format", choices=["text", "json"], default="text")
    sync.set_defaults(func=cmd_legal)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    runs = legal_sub.add_parser("runs", help="查看法规同步运行台账")
    runs.add_argument("--source", default="flk")
    runs.add_argument("--limit", type=int, default=20)
    runs.add_argument("--format", choices=["text", "json"], default="text")
    runs.set_defaults(func=cmd_legal)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    sources = legal_sub.add_parser("sources", help="列出已登记的法规来源")
    sources.add_argument("--format", choices=["text", "json"], default="text")
    sources.set_defaults(func=cmd_legal)

    # i18n-allow: CLI 帮助文案沿用既有中文命令约定
    enrich = legal_sub.add_parser("validity-enrich", help="用 SAMR 官方规章目录回写有效性证据")
    enrich.add_argument("--format", choices=["text", "json"], default="text")
    enrich.set_defaults(func=cmd_legal)


def _is_legal_invocation(argv: list[str]) -> bool:
    """判断 argv 的第一个非选项命令是否 legal（跳过全局 --storage-root 的值）。"""
    it = iter(argv)
    for token in it:
        if token in ("--storage-root", "-r"):
            next(it, None)
            continue
        if token.startswith("-"):
            continue
        return token == "legal"
    return False


def _is_compliance_invocation(argv: list[str]) -> bool:
    """判断 argv 的第一个非选项命令是否 compliance（参数错返回 1，避免与 incomplete 的 2 混淆）。"""
    it = iter(argv)
    for token in it:
        if token in ("--storage-root", "-r"):
            next(it, None)
            continue
        if token.startswith("-"):
            continue
        return token == "compliance"
    return False


def _is_archive_pdf_backfill_invocation(argv: list[str]) -> bool:
    """判断 argv 的第一个非选项命令是否 archive-pdf-backfill（参数错返回 1，避免与中断的 2 混淆）。"""
    it = iter(argv)
    for token in it:
        if token in ("--storage-root", "-r"):
            next(it, None)
            continue
        if token.startswith("-"):
            continue
        return token == "archive-pdf-backfill"
    return False


def build_parser() -> argparse.ArgumentParser:
    """构建 CLI 参数解析器，注册所有子命令。"""
    parser = argparse.ArgumentParser(prog="pilotstd", description="PilotStd CLI")
    parser.add_argument("--storage-root", "-r", help="标准库存放根目录")
    sub = parser.add_subparsers(dest="command")

    _add_core_subparsers(sub)
    _add_pipeline_subparsers(sub)
    _add_file_ops_subparsers(sub)
    _add_legal_subparsers(sub)
    from pilotstd.cli.commands.compliance import register_compliance_subparsers

    register_compliance_subparsers(sub)
    register_archive_pdf_subparsers(sub)

    return parser


def main() -> int:
    """CLI 统一入口：初始化日志 → 解析参数 → 派发到对应子命令函数。"""
    LoggerManager(level=logging.INFO)
    logger.info(
        "[CLI] 会话开始 PID=%d 命令=%s",
        os.getpid(),
        sys.argv[1] if len(sys.argv) > 1 else "?",
    )
    parser = build_parser()
    try:
        args = parser.parse_args()
    except SystemExit as exc:
        # argparse 参数错误默认 exit 2；legal/compliance/archive-pdf-backfill 的 2 分别保留给暂停/未完成/中断续跑。
        if exc.code == 2 and (
            _is_legal_invocation(sys.argv[1:])
            or _is_compliance_invocation(sys.argv[1:])
            or _is_archive_pdf_backfill_invocation(sys.argv[1:])
        ):
            return 1
        raise
    if not args.command:
        parser.print_help()
        return 0
    return args.func(args)  # type: ignore[no-any-return]


class CLI:
    """命令行入口适配类（向后兼容——包化前 CLI 类包含静态命令方法）。
    所有命令逻辑已提取到独立子模块，此处仅做静态方法转发。"""

    cmd_announce = staticmethod(cmd_announce)
    cmd_archive_pdf_backfill = staticmethod(cmd_archive_pdf_backfill)
    cmd_archive_pdf_search_metrics = staticmethod(cmd_archive_pdf_search_metrics)
    cmd_auto = staticmethod(cmd_auto)
    cmd_download = staticmethod(cmd_download)
    cmd_expire = staticmethod(cmd_expire)
    cmd_legal = staticmethod(cmd_legal)
    cmd_move = staticmethod(cmd_move)
    cmd_normalize = staticmethod(cmd_normalize)
    cmd_organize = staticmethod(cmd_organize)
    cmd_pending = staticmethod(cmd_pending)
    cmd_query = staticmethod(cmd_query)
    cmd_scan = staticmethod(cmd_scan)
    cmd_task = staticmethod(cmd_task)
    cmd_validity = staticmethod(cmd_validity)
