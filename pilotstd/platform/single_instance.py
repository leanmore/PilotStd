# 模块：项目/桌面平台/单实例锁
"""单实例锁：锁文件放在**实际解析出的 data 目录**，第二个实例激活已有窗口后退出。

架构依据（架构矩阵 §四 / 权限评估 PERM-4）：

- 便携 exe 的 exe 同级目录可能只读，故锁文件绝不放在 exe 目录，而放在 StoragePathsPort
  解析后的 `data_dir`（可写性已由路径探测保证）；
- `QLockFile` 自带 pid/host 校验与 30 秒 stale 阈值；本模块额外提供**按文件 mtime 的
  兜底清理**，覆盖"跨机器/网络盘导致 pid 校验不可用"的残留锁；
- 第二个实例通过 `QLocalSocket` 向首实例的 `QLocalServer` 发送 `activate`，首实例收到后
  还原/唤醒已有窗口，随后第二个实例正常退出（退出码 0），避免同库并发写。

模块导入不依赖 PyQt6（Qt 全部在方法内惰性导入），便于无 GUI 的后端测试与 CLI 复用。
"""

from __future__ import annotations

import hashlib
import logging
import os
import time

logger = logging.getLogger(__name__)

# 锁文件名（放在 data 目录）
LOCK_FILENAME = "pilotstd.lock"
# 超过该秒数的锁文件视为崩溃残留，允许兜底清理；正常启动远小于该值
STALE_LOCK_SECONDS = 60
# QLocalSocket 激活消息（ASCII 常量，避免编码差异）
ACTIVATE_MESSAGE = b"activate\n"


def server_name_for(lock_dir: str) -> str:
    """由 data 目录哈希派生 QLocalServer 名，隔离不同数据目录的多个便携实例。"""
    digest = hashlib.sha256(os.path.abspath(lock_dir).encode("utf-8")).hexdigest()[:12]
    return f"PilotStd-{digest}"


class SingleInstanceGuard:
    """单实例守卫：`acquire()` 判定首实例；首实例可 `start_activation_server()`。

    Parameters
    ----------
    lock_dir: 实际解析出的 data 目录（StoragePathsPort.data_dir）。
    """

    def __init__(self, lock_dir: str) -> None:
        self._lock_dir = os.path.abspath(lock_dir)
        self._lock_path = os.path.join(self._lock_dir, LOCK_FILENAME)
        self._server_name = server_name_for(lock_dir)
        self._lock: object | None = None
        self._server: object | None = None

    # ── 只读属性 ──

    @property
    def lock_path(self) -> str:
        """锁文件完整路径（诊断/日志用）。"""
        return self._lock_path

    @property
    def server_name(self) -> str:
        """本实例的 QLocalServer 名（测试/诊断用）。"""
        return self._server_name

    # ── 获取锁 ──

    def acquire(self) -> bool:
        """尝试获取单实例锁；True=首实例，False=已有实例在运行。"""
        try:
            os.makedirs(self._lock_dir, exist_ok=True)
        except OSError as e:
            # 数据目录不可建锁：不阻断启动（单实例是防并发增强，不是启动前置条件）
            logger.warning("single-instance lock dir unavailable, skip lock: %s (%s)", self._lock_dir, e)
            return True
        try:
            from PyQt6.QtCore import QLockFile
        except ImportError as e:
            logger.info("PyQt6 unavailable, single-instance lock disabled: %s", e)  # i18n-allow: 内部诊断日志
            return True

        lock = QLockFile(self._lock_path)
        # 30 秒 stale 阈值：崩溃残留锁最多半分钟后可被下一实例接管（Qt 默认值，显式写出便于审查）
        lock.setStaleLockTime(30_000)
        if lock.tryLock(0):
            self._lock = lock
            logger.info("single-instance lock acquired: %s", self._lock_path)
            return True
        if self._clear_stale_lock_file() and lock.tryLock(0):
            self._lock = lock
            logger.info("stale lock file cleared, lock reacquired: %s", self._lock_path)
            return True
        return False

    def _clear_stale_lock_file(self) -> bool:
        """按 mtime 兜底清理崩溃残留锁；不存在/未超阈值/删除失败均返回 False。"""
        try:
            age = time.time() - os.path.getmtime(self._lock_path)
        except OSError as e:
            logger.info("stale lock probe skipped: %s", e)  # i18n-allow: 内部诊断日志
            return False
        if age < STALE_LOCK_SECONDS:
            return False
        try:
            os.remove(self._lock_path)
            logger.warning("removed stale lock file (age=%.0fs): %s", age, self._lock_path)
            return True
        except OSError as e:
            logger.warning("stale lock removal failed: %s (%s)", self._lock_path, e)
            return False

    def release(self) -> None:
        """释放锁并移除本地 server（进程退出/测试清理用）。"""
        lock = self._lock
        self._lock = None
        if lock is not None:
            try:
                unlock = getattr(lock, "unlock", None)
                if unlock is not None:
                    unlock()
            except Exception as e:
                logger.warning("single-instance lock release failed: %s", e)
        self.stop_activation_server()

    # ── 激活已有实例 ──

    def activate_existing(self, timeout_ms: int = 1000) -> bool:
        """向首实例发送激活消息；返回是否送达（失败说明首实例已退出/未就绪）。"""
        try:
            from PyQt6.QtNetwork import QLocalSocket
        except ImportError as e:
            logger.info("PyQt6 unavailable, cannot activate existing instance: %s", e)  # i18n-allow: 内部诊断日志
            return False
        sock = QLocalSocket()
        sock.connectToServer(self._server_name)
        if not sock.waitForConnected(timeout_ms):
            logger.info("activate existing instance failed: %s", sock.errorString())  # i18n-allow: 内部诊断日志
            return False
        sock.write(ACTIVATE_MESSAGE)
        sock.flush()
        sock.waitForBytesWritten(timeout_ms)
        sock.disconnectFromServer()
        return True

    # ── 首实例：监听激活消息 ──

    def start_activation_server(self, on_activate: object) -> bool:
        """首实例启动 QLocalServer；`on_activate()` 在收到第二实例消息时被调用。"""
        try:
            from PyQt6.QtNetwork import QLocalServer
        except ImportError as e:
            logger.info("PyQt6 unavailable, activation server skipped: %s", e)  # i18n-allow: 内部诊断日志
            return False
        # 清理同名的崩溃残留命名管道/套接字（QLocalServer 无法 listen 到已存在的名字）
        QLocalServer.removeServer(self._server_name)
        server = QLocalServer()
        if not server.listen(self._server_name):
            logger.warning("activation server listen failed: %s (%s)", self._server_name, server.errorString())
            return False

        def _on_new_connection() -> None:
            """处理第二实例的连接：读掉消息、断开，然后唤起已有窗口。"""
            while server.hasPendingConnections():
                conn = server.nextPendingConnection()
                if conn is not None:
                    conn.readAll()
                    conn.disconnectFromServer()
                    conn.deleteLater()
            try:
                on_activate()  # type: ignore[operator]
            # 第二实例连接已读掉，回调 on_activate 抛异常只 warning：不让 UI 回调错误冒到 Qt 事件循环，
            # 保住首实例与后续激活监听。
            # 代价是这次窗口没被唤起，用户再启动像没反应，只能看 warning；未做重试或通知的补偿待作者确认。
            except Exception as e:
                logger.warning("activate callback failed: %s", e)

        server.newConnection.connect(_on_new_connection)
        self._server = server
        return True

    def stop_activation_server(self) -> None:
        """关闭 QLocalServer 并清理命名（进程退出/测试清理用）。"""
        server = self._server
        self._server = None
        if server is None:
            return
        try:
            close = getattr(server, "close", None)
            if close is not None:
                close()
            from PyQt6.QtNetwork import QLocalServer

            QLocalServer.removeServer(self._server_name)
        except Exception as e:
            logger.warning("activation server stop failed: %s", e)
