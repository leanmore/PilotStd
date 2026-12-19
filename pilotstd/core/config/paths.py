# 模块：项目/核心/配置/脚本
# 目录/路径相关函数—从配置脚本拆分；路径策略已迁出为宿主端口（StoragePathsPort）
"""路径访问入口：只从宿主端口读取解析结果，不再内置 frozen/APPDATA 分支。

改造依据（docs/plans/2026-12-02-architecture-layer-matrix.md §六 V3）：
Core 不再判断 `sys.frozen`/`sys.executable`/`APPDATA`；这些宿主策略由
`pilotstd/platform/portable_paths.py`（桌面便携）或默认解析器（服务端/开发）提供，
`main.py` 启动时通过 `host_paths.configure()` 注入。对外函数名与返回类型保持不变，
避免破坏既有调用点与测试的 patch 目标。
"""

import logging
import os
from typing import Any

from .host_paths import current

logger = logging.getLogger(__name__)


def _get_config_dir() -> str:
    """返回配置文件目录（宿主端口解析结果）。"""
    return current().config_dir


def get_data_dir() -> str:
    """返回可写数据目录（数据库、缓存、下载文件等；宿主端口解析结果）。"""
    return current().data_dir


def get_db_path() -> str:
    """返回 SQLite 数据库完整路径（data_dir/pilotstd.db）。"""
    return os.path.join(current().data_dir, "pilotstd.db")


def get_network_timeout(config: Any) -> int:
    """返回网络请求超时秒数（从配置读取，默认30）。"""
    return config.get("network.timeout", 30)  # type: ignore[no-any-return]


def get_library_root(config: Any) -> str:
    """返回标准库根目录路径。路径不存在时自动创建。"""
    import logging

    _log = logging.getLogger("pilotstd.config")
    root = os.environ.get("STANDARD_ROOT") or config.get("storage.root_dir", os.path.expanduser("~/标准"))
    # 类型守卫：只接受 str。注意不能写 isinstance(root, os.PathLike)——
    # MagicMock 动态带有 __fspath__，会被 os.PathLike 的 __subclasshook__ 判为 PathLike，
    # 于是 os.path.normpath(mock) 会得到 "MagicMock\mock.cfg.get()\<id>" 这种路径，
    # 在 CWD 建出垃圾目录（A-16）。config 契约是字符串，故直接要求 str。
    if not isinstance(root, str):
        raise TypeError(f"storage.root_dir must be a str path, got {type(root).__name__}")
    root = os.path.abspath(os.path.normpath(root))
    if not os.path.exists(root):
        try:
            os.makedirs(root, exist_ok=True)
            _log.info("已创建库根目录: %s", root)
        except OSError as e:  # 建库根失败仍返回规范路径，由自检标缺失、后续读写再报错；避免仅因建目录失败阻断启动
            _log.error("无法创建库根目录 %s: %s", root, e)
    elif not os.access(root, os.W_OK):
        _log.error("库根目录不可写: %s", root)
    return root
