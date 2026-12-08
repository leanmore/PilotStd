# 标准文件管理工具
# 入口脚本：默认启动图形界面，命令行参数进入命令行模式

import argparse
import datetime
import faulthandler
import os
import sys
import tempfile
import threading
import traceback

from dotenv import load_dotenv

# 已废弃：防御性安全流包装类（详见历史）

# 打包模式：替换缺失的标准流（详见历史）

# 故障处理器仅开发时启用，打包交付后禁用（避免无控制台报错）
if not getattr(sys, "frozen", False):
    try:
        faulthandler.enable(file=sys.stderr, all_threads=True)
    except Exception as e:
        # NEW-14：`faulthandler` 是开发期诊断特性，失败不致命，但要留痕
        print(f"[warn] faulthandler 启用失败: {e}", file=sys.stderr)

# 环境配置文件由 `_bootstrap_paths_and_env()` 在路径解析之后加载：
# 便携版从**解析后的 config 目录**读 `.env`（exe 同级/config/.env 或 data/config/.env），
# onefile 下 `__file__` 位于 `_MEIPASS`，不能再从那里读；系统环境变量优先级始终最高。

# 仓库根（开发环境 legacy `.env` 回退用；打包后无意义）
_REPO_ROOT = os.path.dirname(os.path.abspath(__file__)) or "."
_ENV_FILE_NAME = ".env"


def _load_env_file(config_dir: str) -> bool:
    """从给定目录加载 `.env`（不存在静默跳过；读取失败 WARNING 后继续）。

    优先级契约：`load_dotenv(override=False)` ⇒ **已存在的系统环境变量 > .env**，
    与改造前模块级 `load_dotenv` 的优先级一致（只换目录来源，不换覆盖语义）。
    """
    env_path = os.path.join(config_dir, _ENV_FILE_NAME)
    if not os.path.isfile(env_path):
        return False
    try:
        load_dotenv(env_path, override=False)
        return True
    except Exception as e:  # noqa: BLE001 - 配置加载失败不得阻断启动（缺键在读取侧有默认）
        print(f"[warn] load env file failed: {env_path}: {e}", file=sys.stderr)
        return False


def _bootstrap_paths_and_env():
    """解析便携路径（`StoragePathsPort`）后从解析出的 config 目录加载 `.env`。

    顺序不可交换：`.env` 的目录取决于路径解析结果（exe 同级/config 或回退的
    %APPDATA%/%TEMP%）；先解析再读环境文件，才能让便携配置在 SUPERUSER/日志/
    配置初始化之前生效。

    开发环境（`source == "dev"`）额外回退到仓库根 `.env`：改造前模块级
    `load_dotenv(dirname(__file__)/.env)` 读的就是仓库根，保留该行为避免开发者
    本机环境变量来源突变；**打包态不做任何回退**（onefile 的 `_MEIPASS` 绝不读取）。
    """
    from pilotstd.platform.portable_paths import SOURCE_DEV, configure_portable_paths

    path_set = configure_portable_paths()
    if not _load_env_file(path_set.config_dir) and path_set.source == SOURCE_DEV:
        _load_env_file(_REPO_ROOT)
    return path_set


def _crash_log_path() -> str:
    """返回崩溃日志路径：实际解析出的 `logs` 目录（便携回退后 `exe` 只读也能写）。

    路径解析前（导入期）异常也会走到这里：`host_paths.current()` 未注入时返回默认目录，
    若仍不可建则退到系统临时目录，保证崩溃现场一定能落盘。
    """
    try:
        from pilotstd.core.config.host_paths import current

        log_dir = current().log_dir
    except Exception as e:
        print(f"[warn] 解析崩溃日志目录失败: {e}", file=sys.stderr)
        log_dir = tempfile.gettempdir()
    try:
        os.makedirs(log_dir, exist_ok=True)
    except OSError as e:
        print(f"[warn] 创建崩溃日志目录失败，改用临时目录: {e}", file=sys.stderr)
        log_dir = tempfile.gettempdir()
    return os.path.join(log_dir, "crash_log.txt")


def _global_excepthook(exc_type, exc_value, exc_tb):
    """将所有未捕获的异常写入崩溃日志文件后调用默认处理器。"""
    tb_lines = traceback.format_exception(exc_type, exc_value, exc_tb)
    msg = "".join(tb_lines)
    try:
        with open(_crash_log_path(), "a", encoding="utf-8") as f:
            f.write(f"\n{'=' * 60}\n")
            f.write(f"CRASH [{datetime.datetime.now().isoformat()}]\n")
            f.write(msg)
    except Exception as e:
        # NEW-14：崩溃日志本身写不进去时必须留痕（此时 `logging` 可能也不可用）
        print(f"[warn] 崩溃日志写入失败: {e}", file=sys.stderr)
    sys.__excepthook__(exc_type, exc_value, exc_tb)


def _thread_excepthook(args: threading.ExceptHookArgs) -> None:
    """捕获后台线程中未处理的异常。"""
    exc_type = args.exc_type or type(args.exc_value) if args.exc_value else Exception
    exc_value = args.exc_value or Exception("unknown thread error")
    exc_tb = args.exc_traceback
    thread_name = args.thread.name if args.thread else "unknown"
    tb_lines = traceback.format_exception(exc_type, exc_value, exc_tb)
    msg = "".join(tb_lines)
    try:
        with open(_crash_log_path(), "a", encoding="utf-8") as f:
            f.write(f"\n{'=' * 60}\n")
            f.write(f"THREAD CRASH [{datetime.datetime.now().isoformat()}] thread={thread_name}\n")
            f.write(msg)
    except Exception as e:
        # NEW-14：同上，线程崩溃日志写盘失败必须留痕
        print(f"[warn] 线程崩溃日志写入失败: {e}", file=sys.stderr)
    sys.__excepthook__(exc_type, exc_value, exc_tb)


sys.excepthook = _global_excepthook
threading.excepthook = _thread_excepthook  # type: ignore[assignment]


def _show_no_writable_dialog(technical: str) -> None:
    """三级路径探测全失败：弹窗明确提示后优雅退出（退出码非 0），绝不静默半死。

    `technical` 含尝试过的目录列表（英文，便于用户贴给支持）；面向用户的说明走 i18n。
    """
    from pilotstd.i18n import _ as _i18n

    title = _i18n("storage.no_writable.title")
    body = _i18n("storage.no_writable.body")
    try:
        from PyQt6.QtWidgets import QApplication, QMessageBox

        app = QApplication.instance()
        if app is None:
            app = QApplication(sys.argv)
        _ = app  # 保持 QApplication 存活直到弹窗返回
        QMessageBox.critical(None, title, f"{body}\n\n{technical}")
    except Exception as e:
        # 打包环境 Qt 不可用属极端情况：至少把原因写到 stderr（不吞掉）
        print(f"{title}: {body} ({technical}) [{e}]", file=sys.stderr)


def _show_capability_book_fatal_dialog(technical: str) -> None:
    """#7 唯一 fail-fast：用户能力书缺失且包内能力书也不可用 → 弹窗提示后退出。"""
    from pilotstd.i18n import _ as _i18n

    title = _i18n("capability_book.fatal.title")
    body = _i18n("capability_book.fatal.body")
    try:
        from PyQt6.QtWidgets import QApplication, QMessageBox

        app = QApplication.instance()
        if app is None:
            app = QApplication(sys.argv)
        _ = app  # 保持 QApplication 存活直到弹窗返回
        QMessageBox.critical(None, title, f"{body}\n\n{technical}")
    except Exception as e:
        # 打包环境 Qt 不可用属极端情况：至少把原因写到 stderr（不吞掉）
        print(f"{title}: {body} ({technical}) [{e}]", file=sys.stderr)


def _bootstrap_capability_book(logger) -> bool:
    """#7：能力书启动比对（exe 同级用户书 vs 包内 `_MEIPASS` 书，规则同 Docker）。

    返回 False 表示唯一 fail-fast 条件成立（调用方以退出码 1 退出）；其它 IO 失败只
    ERROR 日志并继续启动（只读 U 盘场景）。开发态不执行（保持源码树 `config/` 语义）。
    比对成功且用户书可用时，把查询路由的读侧 override 到用户书（Docker「卷优先」语义）。
    """
    from pilotstd.platform.capability_book_bootstrap import (
        CapabilityBookBootstrapFatalError,
        bootstrap_win_capability_book,
    )

    try:
        report = bootstrap_win_capability_book()
    except CapabilityBookBootstrapFatalError as e:
        logger.critical("能力书启动校验失败（唯一拒绝启动条件）: %s", e)
        _show_capability_book_fatal_dialog(str(e))
        return False
    action = str(report.get("action", ""))
    if action != "skipped":
        logger.info(
            "能力书启动比对: action=%s image=%s user=%s user_valid=%s",
            action,
            report.get("image_version", ""),
            report.get("user_version", ""),
            report.get("user_valid", False),
        )
    # 读侧：用户书存在且版本合法 → 查询路由读用户书（包内/源码树路径为回退）
    if report.get("user_valid") and report.get("user_path"):
        from pilotstd.query.routing.service_cache import set_capabilities_path_override

        set_capabilities_path_override(str(report["user_path"]))
    return True


def _start_startup_self_check(logger) -> None:
    """Win 桌面启动接线：后台启动启动自检（归档管道 v2，D7）。

    只读、非阻断：自检在 daemon 线程跑（含只读库/U 盘 skip 与本地报告），主窗口初始化
    不等它；装配/启动失败只记 ERROR，绝不阻断启动。放在 `main.py`（而非 Qt 入口）是为了
    保持自检模块无 Qt 依赖，后端 job（未装 PyQt6）也能测接线。
    """
    try:
        from pilotstd.core._self_check import start_background_self_check

        start_background_self_check()
    except Exception as e:  # 自检装配失败不得阻断启动（只留 ERROR 痕迹）
        logger.error("启动自检装配失败（启动继续）: %s", e)


def _build_arg_parser() -> argparse.ArgumentParser:
    """构造命令行参数解析器（GUI / CLI / 打包自检共用）。"""
    parser = argparse.ArgumentParser(prog="pilotstd", description="PilotStd 标准文件管理工具")
    parser.add_argument("--cli", action="store_true", help="命令行模式")
    # v0.260.0：打包产物级冒烟（不启动 GUI，必须在 Qt 初始化与路径配置之前返回）
    parser.add_argument("--selfcheck", action="store_true", help="打包产物自检（不启动 GUI）")
    parser.add_argument("--report", default="", help="--selfcheck 的 JSON 报告输出路径")
    return parser


def main():
    # ── 参数解析必须先于任何路径/日志/Qt 初始化 ──
    # `--selfcheck` 必须在 Qt 初始化之前返回（不得 import/构造 QApplication），
    # 也不得创建便携数据目录（只允许写 --report 指定文件）。
    parser = _build_arg_parser()
    args, remaining = parser.parse_known_args()
    if args.selfcheck:
        from pilotstd.core.selfcheck import run_selfcheck

        return run_selfcheck(args.report or None)

    from pilotstd.platform.portable_paths import NoWritableDataDir

    # ── 宿主机路径解析（`StoragePathsPort`，V3）──
    # 必须在日志/配置初始化之前：便携 `exe` 的目录探测结果决定 `config`/`data`/`logs` 位置；
    # `.env` 紧随其后从解析出的 config 目录加载（系统环境变量优先级更高）。
    try:
        path_set = _bootstrap_paths_and_env()
    except NoWritableDataDir as e:
        _show_no_writable_dialog(str(e))
        return 1

    from pilotstd.core.logger import LoggerManager

    logger = LoggerManager.get_logger("PilotStd")

    # ── #7：能力书启动比对（exe 同级用户书 vs 包内书；规则同 Docker）──
    # 必须在 GUI/CLI 分支之前：查询路由与聚合搜索都要读比对后的用户书。
    if not _bootstrap_capability_book(logger):
        return 1

    # ── 本地操作者身份注入（`AuditPort`，V4）：Win=`Windows` 账户，无 Cookie/RBAC ──
    from pilotstd.platform.desktop_operator import install_actor_provider

    install_actor_provider()

    # ── 超级用户环境变量处理 ──
    is_packaged = getattr(sys, "frozen", False)

    if is_packaged:
        _su = os.getenv("SUPERUSER", "superadmin")
        if _su.lower() == "admin":
            logger.warning("SUPERUSER cannot be 'admin', falling back to 'superadmin'")
            _su = "superadmin"
        os.environ["SUPERUSER"] = _su
    else:
        _su = os.getenv("SUPERUSER")
        if not _su:
            logger.critical("FATAL: SUPERUSER environment variable is not set")
            sys.exit(1)
        if _su.lower() == "admin":
            logger.critical("FATAL: SUPERUSER cannot be 'admin', please use a different username")
            sys.exit(1)

    if args.cli:
        # 将命令行参数传给子解析器，避免参数无法识别
        import sys as _sys

        _sys.argv = [_sys.argv[0], *remaining]
        from pilotstd.cli.commands import main as cli_main

        return cli_main()

    # ── 单实例锁（`data` 目录；便携回退后 `exe` 目录只读也能建锁）──
    from pilotstd.platform.single_instance import SingleInstanceGuard

    guard = SingleInstanceGuard(path_set.data_dir)
    if not guard.acquire():
        logger.info("another PilotStd instance owns the data dir, activating it and exiting")
        if not guard.activate_existing():
            logger.warning("existing instance did not answer activation request (may be starting)")
        return 0

    # ── Win 启动后台自检（归档管道 v2，D7）：只读、非阻断；只读库/U 盘 skip ──
    # 必须在单实例锁之后：第二实例直接退出，不重复跑自检/重复写报告。
    _start_startup_self_check(logger)

    from pilotstd.ui.main_window import run

    try:
        run(guard=guard)
    finally:
        guard.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
