# 模块：项目/核心//启动自检脚本
"""Win 启动后台自检（归档管道 v2，D7）——只读、非阻断、结果写本地日志目录。

与两个既有自检的职责边界：

- `pilotstd/core/selfcheck.py`：`PilotStd.exe --selfcheck` **打包产物**冒烟（Qt 初始化前返回）；
- `pilotstd/ui/core/_self_check.py`：UI Handler 组合模式自检（环境变量开启、输出 stderr）；
- **本模块**：桌面**运行期启动**自检——由 `main.py` GUI 分支在后台 daemon 线程调用，
  检查标准库根可读性；只读库/U 盘场景明确 skip；报告写日志目录 JSON。

## 硬约束

1. **不 import Qt / FastAPI**：后台线程不得拉起 GUI/Web 栈（Win 打包与后端 job 都没有这些依赖）；
2. **不阻塞启动**：`start_background_self_check()` 立即返回 daemon 线程；线程内任何异常只记 ERROR；
3. **只读探测库根**：只用卷只读标记 + `os.access` 判定，绝不在库根创建写探测文件
   （库是生产归档区，启动自检不能往里写东西）；唯一写盘 = 报告文件；
4. **不写程序目录**：报告默认落宿主端口解析出的**数据目录**下 `logs/`（便携=exe 同级
   `data/logs`、开发=仓库 `data/logs`、回退=%APPDATA%/%TEMP% 根 `logs`），绝不写
   `_MEIPASS` / exe 同级 `config`；
5. **失败不阻断**：检查失败/报告写不进去只记 ERROR 并落报告，调用方永不收到异常。

## 报告格式（`<data_dir>/logs/startup_self_check.json`）

```json
{
  "schema": 1,
  "checked_at": "2026-12-08T22:00:00+08:00",
  "library_root": "Y:\\\\standards",
  "skipped": false,
  "skip_reason": "",
  "ok": true,
  "checks": [
    {"name": "library:readable", "result": "ok", "detail": "可列举", "skip_reason": ""}
  ],
  "report_path": "C:\\\\...\\\\logs\\\\startup_self_check.json",
  "report_written": true
}
```

`result` ∈ `ok` / `failed` / `skipped`；只读库 `skipped=true` 且
`skip_reason=library_read_only`，库根缺失 `skip_reason=library_missing`。
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from pathlib import Path
from typing import Any

from .time_utils import iso_now

LOGGER_NAME = "pilotstd.startup_self_check"
logger = logging.getLogger(LOGGER_NAME)

# 报告 schema 版本（字段增删时 +1；消费方按版本兼容）
REPORT_SCHEMA_VERSION = 1
# 报告文件名：固定放 logs 目录，便于用户/支持按固定路径收集
REPORT_FILENAME = "startup_self_check.json"
# 跳过原因：只读库/U 盘（有库但不许写）与库根缺失（首次运行/未配置）
SKIP_LIBRARY_READ_ONLY = "library_read_only"
SKIP_LIBRARY_MISSING = "library_missing"
SKIP_CHECK_ERROR = "check_error"
# 后台线程名（崩溃日志/线程 excepthook 里可辨认）
THREAD_NAME = "pilotstd-startup-self-check"

# Win32 卷属性位：FILE_READ_ONLY_VOLUME（U 盘写保护），GetVolumeInformationW 输出
_FILE_READ_ONLY_VOLUME = 0x00080000

# 报告细节文案集中成常量（G-047 只需在此标记一次；报告面向日志/诊断，不进 UI 文案）
_DETAIL_LIBRARY_MISSING = "库根不存在"  # i18n-allow: 自检报告细节（面向日志/支持，不进 UI）

# 后台单飞状态：同一进程只允许一个启动自检线程（防重复报告/重复线程）
_BACKGROUND_LOCK = threading.Lock()
_BACKGROUND_STARTED = False


def _check_item(name: str, result: str, *, detail: str = "", skip_reason: str = "") -> dict[str, str]:
    """构造一条检查项（统一 名称/结果/细节/跳过原因 四字段）。"""
    return {"name": name, "result": result, "detail": detail, "skip_reason": skip_reason}


def default_report_path(data_dir: str | None = None) -> Path:
    """默认报告路径：解析后的**数据目录**下 `logs/`（数据区，不写程序目录）。"""
    if data_dir is None:
        from .config import host_paths

        data_dir = host_paths.current().data_dir
    return Path(data_dir) / "logs" / REPORT_FILENAME


def _read_configured_library_root() -> str:
    """从 `config.json` 只读取 `storage.root_dir`（不经 ConfigManager：后者首跑会写盘）。

    自检只读：用户库根通常在设置页保存到 `config.json` 的 `storage.root_dir`，这里只读该键；
    文件缺失/损坏/非字符串一律返回 `""`（由调用方退回默认库根），不创建/改写配置。
    """
    from .config.manager import default_config_path

    path = Path(default_config_path())
    try:
        text = path.read_text(encoding="utf-8")
        payload = json.loads(text)
    except FileNotFoundError:
        logger.info("配置文件不存在，库根按默认值解析: %s", path)  # i18n-allow: 内部日志
        return ""
    except (OSError, ValueError) as exc:
        logger.warning("读取配置库根失败（按默认值）: %s (%s)", path, exc)  # i18n-allow: 内部日志
        return ""
    if not isinstance(payload, dict):
        return ""
    storage = payload.get("storage")
    value = storage.get("root_dir") if isinstance(storage, dict) else None
    return value if isinstance(value, str) else ""


def resolve_library_root(config: Any | None = None) -> str:
    """只读解析标准库根：STANDARD_ROOT > 配置 `storage.root_dir` > 默认库根。

    与 `pilotstd.core.config.paths.get_library_root()` 同一解析口径，但**不创建目录、不写配置**——
    启动自检只读：`config` 为 None 时直接只读 `config.json`（不经 ConfigManager，后者首跑
    会写盘），只取 `storage.root_dir` 一个键。
    """
    root = os.environ.get("STANDARD_ROOT", "")
    if not root:
        if config is not None:
            try:
                value = config.get("storage.root_dir", "")
            except Exception as exc:  # 配置读取失败不阻断自检：退回默认库根并留痕
                logger.error("读取 storage.root_dir 失败，退回默认库根: %s", exc)  # i18n-allow: 内部日志
                value = ""
            root = value if isinstance(value, str) else ""
        else:
            root = _read_configured_library_root()
    if not root:
        # 默认值与 `config/defaults.py::FACTORY_DEFAULTS["storage.root_dir"]` 保持一致
        root = os.path.expanduser("~/标准")  # i18n-allow: 默认库根路径（与 paths.get_library_root 同口径）
    return os.path.abspath(os.path.normpath(root))


def _windows_volume_is_read_only(root: Path) -> bool:
    """查询库根所在卷是否写保护（U 盘只读）：Win32 GetVolumeInformationW，纯只读探测。"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        windll = getattr(ctypes, "windll", None)
        if windll is None:
            return False
        drive = os.path.splitdrive(str(root.resolve()))[0]
        if not drive:
            return False
        flags = ctypes.c_ulong(0)
        ok = windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(drive + "\\"),
            None,
            0,
            None,
            None,
            ctypes.byref(flags),
            None,
            0,
        )
        return bool(ok) and bool(int(flags.value) & _FILE_READ_ONLY_VOLUME)
    except Exception as exc:  # 卷查询失败按"非只读"继续，但必须留痕（不许静默吞错）
        logger.warning("读取卷只读标记失败（按可写继续）: %s", exc)  # i18n-allow: 内部日志
        return False


def _windows_directory_acl_allows_write(root: Path) -> bool:
    """Windows ACL 写权限探测：CreateFileW(GENERIC_WRITE) 打开目录，不创建/不写文件。

    为什么不能只靠 os.access：Windows 下 os.access(W_OK) 只看只读属性，不看 ACL；
    “拒写目录”（ACL deny W）会被误判为可写。CreateFileW 带 FILE_FLAG_BACKUP_SEMANTICS
    打开目录即走访问检查，权限不足返回 INVALID_HANDLE_VALUE，不产生任何文件。
    非 Windows 或 API 不可用返回 True（交给 os.access 兜底）。
    """
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        windll = getattr(ctypes, "windll", None)
        if windll is None:
            return True
        generic_write = 0x40000000
        share_all = 0x00000007
        open_existing = 3
        backup_semantics = 0x02000000
        create_file = windll.kernel32.CreateFileW
        create_file.restype = ctypes.c_void_p
        handle = create_file(
            ctypes.c_wchar_p(str(root)),
            ctypes.c_uint(generic_write),
            ctypes.c_uint(share_all),
            None,
            ctypes.c_uint(open_existing),
            ctypes.c_uint(backup_semantics),
            None,
        )
        invalid = ctypes.c_void_p(-1).value
        if handle == invalid:
            return False
        windll.kernel32.CloseHandle(handle)
        return True
    except Exception as exc:  # noqa: BLE001 - 探测失败保守按只读（不向库根写）
        logger.warning("Windows ACL 写权限探测失败（按只读跳过）: %s", exc)  # i18n-allow: 内部日志
        return False


def is_library_read_only(root: str | os.PathLike[str]) -> bool:
    """库根是否只读：卷写保护 **或** 目录不可写即判定只读（只读库/U 盘场景）。

    只用**只读探测**（卷标记 + Windows ACL + `os.access`），绝不在库根创建写探测文件。
    Windows 的 `os.access(W_OK)` 只看只读属性、不查卷写保护/ACL，故增加
    `_windows_directory_acl_allows_write` 与 `FILE_READ_ONLY_VOLUME` 兜底。
    """
    path = Path(root)
    try:
        if _windows_volume_is_read_only(path):
            return True
        if not _windows_directory_acl_allows_write(path):
            return True
        return not os.access(path, os.W_OK)
    except OSError as exc:  # 探测本身失败：保守按只读跳过（不向库根写东西）
        logger.warning("库根写权限探测失败（按只读跳过）: %s", exc)  # i18n-allow: 内部日志
        return True


def _probe_library_readable(root: Path) -> tuple[bool, str]:
    """只读探测库根可读性（scandir 列一项）；返回 `(是否可读, 失败细节)`。"""
    try:
        with os.scandir(root) as entries:
            next(entries, None)
    except OSError as exc:
        return False, str(exc)
    return True, ""


def collect_startup_report(library_root: str, *, report_path: str | Path | None = None) -> dict[str, Any]:
    """执行启动检查并返回报告字典（只读；不写文件，写盘由 `write_report` 负责）。"""
    root = Path(library_root)
    checks: list[dict[str, str]] = []
    checks.append(
        _check_item(
            "library:path",
            "ok" if root.is_absolute() else "failed",
            detail=str(root) if root.is_absolute() else f"库根必须是绝对路径: {root}",  # i18n-allow: 报告细节
        )
    )
    if not root.is_dir():
        # 首次运行/未配置库根属正常状态：skip（不算失败、不阻断启动）
        missing = _check_item(
            "library:exists",
            "skipped",
            detail=_DETAIL_LIBRARY_MISSING,
            skip_reason=SKIP_LIBRARY_MISSING,
        )
        checks.append(missing)
        checks.append(
            _check_item("library:readable", "skipped", detail=_DETAIL_LIBRARY_MISSING, skip_reason=SKIP_LIBRARY_MISSING)
        )
        checks.append(
            _check_item("library:writable", "skipped", detail=_DETAIL_LIBRARY_MISSING, skip_reason=SKIP_LIBRARY_MISSING)
        )
        return _build_report(root, checks, skipped=True, skip_reason=SKIP_LIBRARY_MISSING, report_path=report_path)

    checks.append(_check_item("library:exists", "ok", detail=str(root)))
    readable, error = _probe_library_readable(root)
    checks.append(
        _check_item(
            "library:readable",
            "ok" if readable else "failed",
            detail=error or "可列举",  # i18n-allow: 报告细节
        )
    )
    if not readable:
        checks.append(
            _check_item("library:writable", "skipped", detail="库根不可读，跳过写权限判定")  # i18n-allow: 报告细节
        )
        return _build_report(root, checks, skipped=False, skip_reason="", report_path=report_path)

    if is_library_read_only(root):
        checks.append(
            _check_item(
                "library:writable",
                "skipped",
                detail="库根只读（U 盘写保护/只读共享），跳过写操作检查",  # i18n-allow: 报告细节
                skip_reason=SKIP_LIBRARY_READ_ONLY,
            )
        )
        return _build_report(root, checks, skipped=True, skip_reason=SKIP_LIBRARY_READ_ONLY, report_path=report_path)

    checks.append(_check_item("library:writable", "ok", detail="可写"))  # i18n-allow: 报告细节
    return _build_report(root, checks, skipped=False, skip_reason="", report_path=report_path)


def _build_report(
    library_root: Path,
    checks: list[dict[str, str]],
    *,
    skipped: bool,
    skip_reason: str,
    report_path: str | Path | None,
) -> dict[str, Any]:
    """按统一 schema 组装报告（ok = 没有 failed 检查项；skip 不算失败）。"""
    failed = any(item["result"] == "failed" for item in checks)
    return {
        "schema": REPORT_SCHEMA_VERSION,
        "checked_at": iso_now(),
        "library_root": str(library_root),
        "skipped": skipped,
        "skip_reason": skip_reason,
        "ok": not failed,
        "checks": checks,
        "report_path": str(report_path) if report_path is not None else "",
        "report_written": False,
    }


def write_report(report: dict[str, Any], report_path: str | Path | None = None) -> bool:
    """写 JSON 报告（唯一写盘点）；写失败只记 ERROR 并返回 False（不抛）。

    先按「将要成功」写入 `report_written=true`（报告内容即落盘内容），失败再回写内存标记为
    `false` 并返回 False——避免出现「文件里 true / 返回值 false」的自相矛盾。
    """
    target = Path(report_path) if report_path is not None else default_report_path()
    report["report_written"] = True
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        report["report_written"] = False
        logger.error("启动自检报告写入失败: %s (%s)", target, exc)  # i18n-allow: 内部日志
        return False
    return True


def run_startup_self_check(
    *,
    config: Any | None = None,
    library_root: str | None = None,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    """同步执行启动自检：收集 → 写报告 → 汇总日志；任何异常转报告，绝不抛给调用方。"""
    target = Path(report_path) if report_path is not None else default_report_path()
    try:
        root = library_root if library_root is not None else resolve_library_root(config)
        report = collect_startup_report(root, report_path=target)
    except Exception as exc:  # 自检装配/检查异常：转 failed 检查项 + ERROR，不阻断启动
        logger.error("启动自检执行失败（启动继续）: %s", exc, exc_info=True)  # i18n-allow: 内部日志
        report = {
            "schema": REPORT_SCHEMA_VERSION,
            "checked_at": iso_now(),
            "library_root": str(library_root or ""),
            "skipped": True,
            "skip_reason": SKIP_CHECK_ERROR,
            "ok": False,
            "checks": [_check_item("self_check:run", "failed", detail=str(exc))],
            "report_path": str(target),
            "report_written": False,
        }
    report["report_written"] = write_report(report, target)
    if not report["ok"]:
        failed = [item["name"] for item in report["checks"] if item["result"] == "failed"]
        logger.error("启动自检失败（启动继续）: %s", ", ".join(failed))  # i18n-allow: 内部日志
    elif report["skipped"]:
        logger.info("启动自检跳过: reason=%s", report["skip_reason"])  # i18n-allow: 内部日志
    else:
        logger.info("启动自检通过: library_root=%s report=%s", report["library_root"], target)  # i18n-allow: 内部日志
    return report


def _background_worker(
    *,
    config: Any | None,
    library_root: str | None,
    report_path: str | Path | None,
) -> None:
    """后台线程主体：吞掉全部异常并记 ERROR（不得触发线程 excepthook / 波及启动）。"""
    try:
        run_startup_self_check(config=config, library_root=library_root, report_path=report_path)
    except Exception as exc:  # 兜底：自检任何异常都不得影响主窗口
        logger.error("启动自检后台线程异常（启动继续）: %s", exc, exc_info=True)  # i18n-allow: 内部日志


def start_background_self_check(
    *,
    config: Any | None = None,
    library_root: str | None = None,
    report_path: str | Path | None = None,
) -> threading.Thread | None:
    """Win 桌面启动入口：后台 daemon 线程跑自检，**立即返回**（不阻塞主窗口）。

    同一进程只启动一个自检线程（单飞）；线程创建失败只记 ERROR 并返回 None。
    """
    global _BACKGROUND_STARTED
    with _BACKGROUND_LOCK:
        if _BACKGROUND_STARTED:
            logger.info("启动自检已在后台运行，忽略重复启动")  # i18n-allow: 内部日志
            return None
        _BACKGROUND_STARTED = True
    thread = threading.Thread(
        target=_background_worker,
        kwargs={"config": config, "library_root": library_root, "report_path": report_path},
        name=THREAD_NAME,
        daemon=True,
    )
    try:
        thread.start()
    except RuntimeError as exc:  # 线程资源不足等极端情况：记 ERROR 并释放单飞状态
        logger.error("启动自检线程创建失败（启动继续）: %s", exc)  # i18n-allow: 内部日志
        _reset_background_state()
        return None
    return thread


def _reset_background_state() -> None:
    """重置后台单飞状态（仅测试隔离用；运行期不调用）。"""
    global _BACKGROUND_STARTED
    with _BACKGROUND_LOCK:
        _BACKGROUND_STARTED = False
