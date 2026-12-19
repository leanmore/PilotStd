"""跨进程迁移锁：由操作系统持有文件锁，进程死亡时自动释放。

锁文件只作稳定 inode/句柄载体，不再靠 mtime 或 PID 判活，也不会 unlink；活迁移无论
耗时多久都不会被抢锁，持锁进程崩溃后内核释放锁，下一个进程即可接管。
"""

from __future__ import annotations

import errno
import logging
import os
import time

LOGGER = logging.getLogger("pilotstd.db")
# 轮询间隔只影响等锁响应，不是锁存活判据；持有期间不靠 mtime/心跳续期。
POLL_SECONDS = 0.05


class MigrationFileLock:
    """持有迁移锁文件的打开句柄，并在释放前一直保持操作系统独占锁。"""

    def __init__(self, path: str) -> None:
        """记录锁文件路径；实际句柄只在成功获得独占锁后保存。"""
        self.path = path
        self.fd: int | None = None

    @staticmethod
    def _ensure_lock_byte(fd: int) -> None:
        """Windows 字节锁需要文件至少有一个字节；空文件先写占位，随后会被 PID 覆盖。"""
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
        os.lseek(fd, 0, os.SEEK_SET)

    @staticmethod
    def _try_lock(fd: int) -> bool:
        """非阻塞申请独占锁；仅把明确“被占用”返回 False，其余 OSError 交给上层记录/超时。"""
        if os.name == "nt":
            import msvcrt

            try:
                getattr(msvcrt, "locking")(fd, getattr(msvcrt, "LK_NBLCK"), 1)
                return True
            except OSError as exc:  # 打开/加锁异常只记下并按 timeout 返回 False，禁止回退 mtime 清理。
                # Windows 的并发争锁表现为 OSError；只有可重试争锁当 False，其余异常继续上抛记录。
                if exc.errno is not None or getattr(exc, "winerror", None):
                    return False
                raise
        import fcntl

        try:
            getattr(fcntl, "flock")(fd, getattr(fcntl, "LOCK_EX") | getattr(fcntl, "LOCK_NB"))
            return True
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                return False
            raise

    def _write_owner_pid(self, fd: int) -> None:
        """在已持锁的句柄写入当前 PID 供诊断；不把 PID/mtime 用作锁所有权依据。"""
        data = str(os.getpid()).encode("ascii")
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, data)
        os.ftruncate(fd, len(data))

    def acquire(self, timeout: float) -> bool:
        """在 timeout 秒内轮询申请锁；超时或路径权限持续异常返回 False，绝不删除锁文件。"""
        deadline = time.monotonic() + max(0.0, float(timeout))
        last_error: OSError | None = None
        while True:
            fd: int | None = None
            try:
                fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
                if os.name == "nt":
                    # 字节范围锁至少覆盖 1 字节；空文件先补占位，随后覆盖成 PID。
                    self._ensure_lock_byte(fd)
                if self._try_lock(fd):
                    self.fd = fd
                    try:
                        self._write_owner_pid(fd)
                    except OSError as exc:  # 已拿到内核锁，诊断写入失败不改变所有权，只留痕。
                        LOGGER.warning("migration lock owner marker write failed (%s): %s", self.path, exc)
                    return True
                os.close(fd)
            except OSError as exc:  # 打开/加锁异常只记下并按 timeout 返回 False，避免回退 mtime 清理。
                last_error = exc
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError as close_exc:  # 关闭失败只记录；下面仍按 timeout 返回，不自杀式重试。
                        LOGGER.warning("migration lock close failed (%s): %s", self.path, close_exc)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if last_error is not None:
                    LOGGER.warning("migration lock acquire failed (%s): %s", self.path, last_error)
                return False
            time.sleep(min(POLL_SECONDS, remaining))

    def release(self) -> None:
        """解锁并关闭持有句柄；不 unlink 锁文件，避免等待者锁住旧 inode 时被新文件绕过。"""
        fd = self.fd
        self.fd = None
        if fd is None:
            return
        try:
            # 先解锁仍保留文件；绝不删除路径，避免别人等旧句柄时新进程在新 inode 上拿到第二把锁。
            if os.name == "nt":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                getattr(msvcrt, "locking")(fd, getattr(msvcrt, "LK_UNLCK"), 1)
            else:
                import fcntl

                getattr(fcntl, "flock")(fd, getattr(fcntl, "LOCK_UN"))
        finally:
            os.close(fd)
