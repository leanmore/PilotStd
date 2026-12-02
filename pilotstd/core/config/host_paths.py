# 模块：项目/核心/配置/宿主路径端口——StoragePathsPort（V3）
"""宿主路径端口：Core 只接收宿主解析好的 PathSet，不再内置 frozen/APPDATA 策略。

架构依据（docs/plans/2026-12-02-architecture-layer-matrix.md §二 / §六 V3）：

- **Core 只管五类目录名**（config/data/logs/backups/models），不感知 exe、APPDATA、
  容器卷等宿主细节；路径策略由宿主实现并在入口注入（桌面=便携探测，服务端=卷/env）。
- **未注入解析器时使用默认语义**：与改造前的非冻结分支一致——`data`/`config` 指向仓库
  根下的 `data/`，日志指向仓库根下的 `logs/`。容器内 `pilotstd` 位于 `/app`，因此默认
  语义天然等于 `/app/data`，卷挂载行为不变（Server 无需注入）。
- **桌面入口必须先 `configure()`**：`main.py` 在初始化日志前注入便携解析器；否则冻结
  环境会落到默认路径（不可写风险由宿主契约转移由入口保证）。
- 解析结果按进程缓存（目录探测有 I/O），`configure()` 会清空缓存；测试用 `reset()`。
"""

from __future__ import annotations

import dataclasses
import logging
import os
from typing import Any, Protocol, runtime_checkable

logger = logging.getLogger(__name__)

# 仓库根：本文件位于 pilotstd/core/config/，向上三级即仓库根
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


@dataclasses.dataclass(frozen=True)
class PathSet:
    """宿主解析出的目录集合（不可变值对象）。

    字段语义（宿主负责保证可用性/可写性，Core 不再二次探测）：
    - `config_dir`：配置文件（config.json、.fernet_key）所在目录；
    - `data_dir`：数据库、缓存、业务数据所在目录；
    - `log_dir`：日志与崩溃日志所在目录；
    - `backup_dir`：数据库备份目录；
    - `model_dir`：本地模型（如 OCR 模型）目录；
    - `source`：来源标记（portable/appdata/temp/dev/default），用于诊断展示。
    """

    config_dir: str
    data_dir: str
    log_dir: str
    backup_dir: str
    model_dir: str
    source: str = "default"

    @property
    def db_path(self) -> str:
        """SQLite 数据库完整路径（唯一口径：data_dir/pilotstd.db）。"""
        return os.path.join(self.data_dir, "pilotstd.db")

    def as_dict(self) -> dict[str, str]:
        """转为可序列化字典（设置页诊断/日志用，不含敏感信息）。"""
        return dataclasses.asdict(self)


@runtime_checkable
class StoragePathsResolver(Protocol):
    """路径解析器端口：宿主实现，Core 只调用 `resolve()`。"""

    def resolve(self) -> PathSet:
        """解析并返回目录集合；全部候选不可写时应抛宿主自定义异常。"""
        ...  # pragma: no cover - 协议声明


def default_path_set() -> PathSet:
    """默认（服务端/开发）目录集合：保持改造前非冻结分支的路径语义。

    容器内代码位于 `/app/pilotstd/...`，故该相对路径解析为 `/app/data`、`/app/logs`，
    与 docker-compose 的卷挂载一致；不需要读取 `DATA_DIR` 等宿主环境变量。
    """
    data_dir = os.path.abspath(os.path.join(_REPO_ROOT, "data"))
    return PathSet(
        config_dir=data_dir,
        data_dir=data_dir,
        log_dir=os.path.abspath(os.path.join(_REPO_ROOT, "logs")),
        backup_dir=os.path.join(data_dir, "backups"),
        model_dir=os.path.join(data_dir, "models"),
        source="default",
    )


# 进程级状态：解析器与已缓存结果（模块级单例，入口配置一次）
_resolver: StoragePathsResolver | None = None
_current: PathSet | None = None


def configure(resolver: StoragePathsResolver) -> None:
    """注入宿主解析器并清空缓存；应在应用启动早期（初始化日志/配置前）调用。"""
    global _resolver, _current
    _resolver = resolver
    _current = None


def configure_static(path_set: PathSet) -> None:
    """注入一个静态 PathSet（测试/嵌入式调用用），等价于固定结果解析器。"""

    class _StaticResolver:
        """返回预先构造 PathSet 的极简解析器。"""

        def resolve(self) -> PathSet:
            """直接返回注入的目录集合。"""
            return path_set

    configure(_StaticResolver())


def reset() -> None:
    """清空解析器与缓存，回到默认语义（测试隔离用）。"""
    global _resolver, _current
    _resolver = None
    _current = None


def is_configured() -> bool:
    """是否已注入宿主解析器。"""
    return _resolver is not None


def current() -> PathSet:
    """返回当前生效的目录集合：优先解析器结果，否则默认语义；结果缓存。"""
    global _current
    if _current is None:
        if _resolver is not None:
            _current = _resolver.resolve()
        else:
            _current = default_path_set()
    return _current


def as_dict() -> dict[str, Any]:
    """当前目录集合的字典形式（诊断入口，避免 UI 直接依赖 dataclass 序列化细节）。"""
    return current().as_dict()
