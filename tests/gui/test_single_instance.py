# tests/gui/test_single_instance.py
"""单实例锁（B0.5）：data 目录 QLockFile + 第二实例激活首实例后退出 + stale 锁处理。"""

from __future__ import annotations

import os
import socket
import time

import pytest

pytest.importorskip("PyQt6")

from pilotstd.platform.single_instance import (  # noqa: E402
    LOCK_FILENAME,
    SingleInstanceGuard,
    server_name_for,
)


class TestServerName:
    """不同 data 目录必须使用不同 QLocalServer 名，避免互相唤醒。"""

    def test_unique_per_data_dir(self, tmp_path):
        assert server_name_for(str(tmp_path / "a")) != server_name_for(str(tmp_path / "b"))

    def test_stable_for_same_data_dir(self, tmp_path):
        assert server_name_for(str(tmp_path)) == server_name_for(str(tmp_path))


class TestLock:
    """首实例加锁、第二实例被拦截、释放后可重新获取。"""

    def test_second_instance_is_blocked(self, tmp_path):
        first = SingleInstanceGuard(str(tmp_path))
        assert first.acquire() is True
        second = SingleInstanceGuard(str(tmp_path))
        try:
            assert second.acquire() is False
        finally:
            first.release()

    def test_release_allows_reacquire(self, tmp_path):
        first = SingleInstanceGuard(str(tmp_path))
        assert first.acquire() is True
        first.release()
        second = SingleInstanceGuard(str(tmp_path))
        assert second.acquire() is True
        second.release()

    def test_lock_file_lives_in_data_dir(self, tmp_path):
        guard = SingleInstanceGuard(str(tmp_path))
        assert guard.acquire() is True
        try:
            assert guard.lock_path == str(tmp_path / LOCK_FILENAME)
            assert os.path.exists(guard.lock_path)
        finally:
            guard.release()

    def test_stale_lock_file_is_cleared(self, tmp_path):
        """崩溃残留（文件内容为活进程 + mtime 超阈值）按 mtime 兜底清理。"""
        lock_path = tmp_path / LOCK_FILENAME
        lock_path.write_text(
            f"{os.getpid()}\npython\n{socket.gethostname()}\n00000000-0000-0000-0000-000000000000\n\n",
            encoding="utf-8",
        )
        old = time.time() - 3600
        os.utime(lock_path, (old, old))
        guard = SingleInstanceGuard(str(tmp_path))
        assert guard.acquire() is True
        guard.release()


class TestActivation:
    """第二实例发送 activate → 首实例回调被触发。"""

    def test_activation_message_triggers_callback(self, tmp_path, qtbot):
        first = SingleInstanceGuard(str(tmp_path))
        assert first.acquire() is True
        received: list[int] = []
        try:
            assert first.start_activation_server(lambda: received.append(1)) is True
            second = SingleInstanceGuard(str(tmp_path))
            assert second.activate_existing(timeout_ms=2000) is True
            qtbot.waitUntil(lambda: len(received) == 1, timeout=3000)
        finally:
            first.release()

    def test_activate_without_server_returns_false(self, tmp_path):
        guard = SingleInstanceGuard(str(tmp_path))
        assert guard.activate_existing(timeout_ms=200) is False
