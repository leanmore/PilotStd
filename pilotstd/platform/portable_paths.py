# 模块：项目/桌面平台/便携版路径解析——StoragePathsPort 的桌面实现（V3）
"""便携版（Portable Exe）路径解析：exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd。

核心认知（用户纠正，架构矩阵 §四/§七）：Win 是**单文件便携版**，没有安装目录、不需要
UAC/管理员、不写注册表/服务；用户可把 exe 放在任意可写目录双击运行。因此路径必须
**逐级静默写探测**，全部失败才弹窗拦截并优雅退出（绝不静默半死）。

本模块属于 Desktop 宿主层（允许依赖 PyQt6），负责：
1. `PortablePathsResolver`：按三级顺序探测并返回 `PathSet`（标记来源 portable/appdata/temp）；
2. `configure_portable_paths()`：解析并注入 Core 路径端口（`main.py` 启动时调用）；
3. `describe_paths()`：设置页「数据目录诊断」面板所需只读信息（目录/来源/可写性/磁盘空间）。

开发环境（非冻结）沿用仓库内 `data/`、`logs/`，避免把开发数据写进 .venv。
"""

from __future__ import annotations

import dataclasses
import logging
import os
import shutil
import sys
import tempfile
from typing import Any

from pilotstd.core.config import host_paths
from pilotstd.core.config.host_paths import PathSet, default_path_set
from pilotstd.core.frozen import is_frozen

logger = logging.getLogger(__name__)

# 来源标记：诊断面板与文档按此区分数据目录位置
SOURCE_PORTABLE = "portable"
SOURCE_APPDATA = "appdata"
SOURCE_TEMP = "temp"
SOURCE_DEV = "dev"

# 写探测文件名：每级创建后立即删除，避免遗留垃圾文件
_WRITE_PROBE_NAME = ".write_test"


class NoWritableDataDir(RuntimeError):
    """三级路径探测全部失败：宿主应弹窗提示并优雅退出（退出码非 0）。"""


def _probe_writable(path: str) -> bool:
    """创建目录并做一次真实写入探测（os.access 在 Windows 上不可靠）。

    失败时记录候选路径（warning 级，便于用户把日志贴给支持），返回 False 继续下一级。
    """
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, _WRITE_PROBE_NAME)
        with open(probe, "w", encoding="utf-8") as f:
            f.write("")
        os.remove(probe)
        return True
    except OSError as e:
        logger.warning("path candidate not writable: %s (%s)", path, e)
        return False


def _build_level(root: str, source: str, *, split_subdirs: bool) -> PathSet:
    """按一级候选根构造 PathSet。

    `split_subdirs=True` 用于便携模式（exe 同级下分 config/data/logs 子目录）；
    回退目录（%APPDATA%/%TEMP%）沿用历史布局：config/data 同根、logs 在根下。
    """
    if split_subdirs:
        config_dir = os.path.join(root, "config")
        data_dir = os.path.join(root, "data")
        log_dir = os.path.join(root, "logs")
    else:
        config_dir = root
        data_dir = root
        log_dir = os.path.join(root, "logs")
    return PathSet(
        config_dir=config_dir,
        data_dir=data_dir,
        log_dir=log_dir,
        backup_dir=os.path.join(data_dir, "backups"),
        model_dir=os.path.join(data_dir, "models"),
        source=source,
    )


class PortablePathsResolver:
    """便携版路径解析器：三级候选逐级探测，全部失败抛 `NoWritableDataDir`。

    Parameters
    ----------
    executable: 覆盖 `sys.executable`（测试注入用），None 表示取真实值；
    appdata_root: 覆盖 `%APPDATA%/PilotStd`，None 表示按环境变量推导；
    temp_root: 覆盖 `%TEMP%/PilotStd`，None 表示按 `tempfile.gettempdir()` 推导。
    """

    def __init__(
        self,
        executable: str | None = None,
        appdata_root: str | None = None,
        temp_root: str | None = None,
    ) -> None:
        self._executable = executable
        self._appdata_root = appdata_root
        self._temp_root = temp_root

    # ── 候选路径 ──

    def _portable_root(self) -> str:
        """exe 同级目录（便携模式优先；exe 所在目录可能只读，故需探测）。"""
        exe = self._executable or sys.executable
        return os.path.dirname(os.path.abspath(exe))

    def _appdata_path(self) -> str:
        """回退 1：`%APPDATA%/PilotStd`（无 APPDATA 环境变量时退回用户主目录）。"""
        if self._appdata_root:
            return self._appdata_root
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "PilotStd")

    def _temp_path(self) -> str:
        """回退 2：`%TEMP%/PilotStd`（受限/一次性环境的最后兜底）。"""
        if self._temp_root:
            return self._temp_root
        return os.path.join(tempfile.gettempdir(), "PilotStd")

    def candidates(self) -> list[tuple[str, str, bool]]:
        """返回 [(根目录, 来源标记, 是否分 config/data/logs 子目录)]，顺序即优先级。"""
        return [
            (self._portable_root(), SOURCE_PORTABLE, True),
            (self._appdata_path(), SOURCE_APPDATA, False),
            (self._temp_path(), SOURCE_TEMP, False),
        ]

    # ── 解析 ──

    def resolve(self) -> PathSet:
        """解析可用目录：冻结环境逐级探测；非冻结（开发）直接使用仓库内目录。"""
        if not is_frozen():
            # 开发环境：与改造前的非冻结语义一致（仓库 data/、logs/），不写 .venv
            return dataclasses.replace(default_path_set(), source=SOURCE_DEV)

        attempted: list[str] = []
        for root, source, split in self.candidates():
            path_set = _build_level(root, source, split_subdirs=split)
            probe_dirs = {path_set.config_dir, path_set.data_dir, path_set.log_dir}
            # 每级必须"根 + 全部目标子目录"都可写才接受，避免半可用目录
            if all(_probe_writable(d) for d in sorted(probe_dirs)):
                logger.info("portable data dir resolved: source=%s root=%s", source, root)
                return path_set
            attempted.append(root)

        raise NoWritableDataDir(
            "no writable data directory; tried: " + ", ".join(attempted)
        )


def configure_portable_paths(
    executable: str | None = None,
    appdata_root: str | None = None,
    temp_root: str | None = None,
) -> PathSet:
    """解析并注入 Core 路径端口，返回生效的 PathSet；失败抛 `NoWritableDataDir`。

    桌面入口必须在初始化日志/配置**之前**调用；服务端不调用（保持默认卷语义）。
    """
    resolver = PortablePathsResolver(
        executable=executable,
        appdata_root=appdata_root,
        temp_root=temp_root,
    )
    path_set = resolver.resolve()
    # 直接注入已解析结果，避免 current() 再次探测（入口路径只探测一次）
    host_paths.configure_static(path_set)
    return path_set


def _writable(path: str) -> bool:
    """诊断用可写判定：与解析器同口径做真实写探测（不依赖 os.access）。"""
    return _probe_writable(path)


def describe_paths(path_set: PathSet | None = None) -> dict[str, Any]:
    """设置页「数据目录诊断」只读数据：目录/来源/可写性/磁盘空间/迁移提示键。

    只读面板不提供修改入口（架构矩阵 §七：诊断替代"安装目录/UAC"模型）；
    UI 侧按 `source` 选择 `migration_hint_key` 对应的三语文案。
    """
    ps = path_set if path_set is not None else host_paths.current()
    total = free = 0
    try:
        usage = shutil.disk_usage(ps.data_dir)
        total, free = int(usage.total), int(usage.free)
    except OSError as e:
        logger.warning("disk usage probe failed for %s: %s", ps.data_dir, e)

    return {
        "config_dir": ps.config_dir,
        "data_dir": ps.data_dir,
        "log_dir": ps.log_dir,
        "backup_dir": ps.backup_dir,
        "model_dir": ps.model_dir,
        "db_path": ps.db_path,
        "source": ps.source,
        "writable": _writable(ps.data_dir),
        "disk_total_bytes": total,
        "disk_free_bytes": free,
        "migration_hint_key": f"storage.diag.hint.{ps.source}",
    }
