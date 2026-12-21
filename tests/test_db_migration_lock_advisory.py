"""迁移锁 OS advisory lock：同进程多线程、真实跨进程长迁移/被杀接管、权限异常不猜 mtime。"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path
from unittest.mock import patch

from pilotstd.core.db import CURRENT_SCHEMA_VERSION, Database
from pilotstd.core.db._migration_lock import MigrationFileLock

ROOT = Path(__file__).resolve().parent.parent
TARGET = CURRENT_SCHEMA_VERSION


def _fresh_migrated_db(tmp_path: Path) -> tuple[str, Database]:
    db_path = str(tmp_path / "advisory.db")
    db = Database(db_path)
    return db_path, db


def _drop_latest_version(db_path: str, db: Database) -> None:
    db.close_all()
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DELETE FROM _schema_version WHERE version=?", (TARGET,))
        conn.commit()
    finally:
        conn.close()


def _spawn(script: str, db_path: str) -> subprocess.Popen[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(script), db_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def _wait_marker(proc: subprocess.Popen[str], marker: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    assert proc.stdout is not None
    while time.monotonic() < deadline:
        line = proc.stdout.readline()
        if marker in line:
            return
        if proc.poll() is not None:
            break
    raise AssertionError(f"子进程未输出 {marker}; stderr={proc.stderr.read() if proc.stderr else ''}")


def test_same_process_threads_mutually_exclusive_and_release_keeps_file(tmp_path):
    """两个 Database 实例在两个线程争同一锁：同进程也必须互斥；释放后文件保留可复用。"""
    db_path, db = _fresh_migrated_db(tmp_path)
    db.close_all()
    first = Database.__new__(Database)
    first._db_path = db_path
    second = Database.__new__(Database)
    second._db_path = db_path
    assert first._acquire_migration_lock(timeout=1.0) is True
    try:
        result: dict[str, bool] = {}

        def contend() -> None:
            result["got"] = second._acquire_migration_lock(timeout=0.2)

        thread = threading.Thread(target=contend)
        thread.start()
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert result["got"] is False
        assert Path(db_path + ".migration_lock").exists()
    finally:
        first._release_migration_lock()
    assert Path(db_path + ".migration_lock").exists(), "OS锁释放不 unlink 锁文件"
    assert second._acquire_migration_lock(timeout=1.0) is True
    second._release_migration_lock()


def test_permission_error_does_not_fall_back_to_mtime(tmp_path, monkeypatch):
    """打不开锁文件时只能按 timeout 失败；不能把旧 mtime 当依据删锁或继续。"""
    db_path, db = _fresh_migrated_db(tmp_path)
    db.close_all()
    contender = Database.__new__(Database)
    contender._db_path = db_path
    with patch("pilotstd.core.db._migration_lock.os.open", side_effect=PermissionError("denied")):
        started = time.monotonic()
        assert contender._acquire_migration_lock(timeout=0.2) is False
        elapsed = time.monotonic() - started
    assert 0.15 <= elapsed < 2.0


def test_release_is_idempotent_and_clears_owned_fd(tmp_path):
    """G-013 对应测试：持有者 release 关闭 own fd 且可重复释放，不会误删共享锁文件。"""
    lock = MigrationFileLock(str(tmp_path / "standalone.db.migration_lock"))
    assert lock.acquire(timeout=1.0) is True
    assert lock.fd is not None
    lock.release()
    assert lock.fd is None
    lock.release()
    assert Path(lock.path).exists()


def test_real_cross_process_slow_migration_survives_over_30s_then_kill_allows_recovery(tmp_path):
    """真迁移函数睡眠35s：>30s 仍活锁、第二进程拿不到；kill 后新进程接管并完成当前版本。"""
    db_path, db = _fresh_migrated_db(tmp_path)
    _drop_latest_version(db_path, db)
    slow_script = f"""
        import sys, time
        from pilotstd.core.db import Database
        from pilotstd.core.db import database as dbm
        original = dbm.MIGRATIONS[{TARGET}]
        def slow_migration(db):
            print("MIGRATION_STARTED", flush=True)
            time.sleep(35)
            return original(db)
        dbm.MIGRATIONS[{TARGET}] = slow_migration
        db = Database(sys.argv[1])
        print("MIGRATION_DONE", db.schema_version, flush=True)
        db.close_all()
    """
    holder = _spawn(slow_script, db_path)
    try:
        _wait_marker(holder, "MIGRATION_STARTED", timeout=15)
        started = time.monotonic()
        contender = Database.__new__(Database)
        contender._db_path = db_path
        # 超过旧 STALE_LOCK_SECONDS=30 之后仍必须拿不到：活锁由内核持有，不依赖 mtime。
        time.sleep(max(0.0, 31.0 - (time.monotonic() - started)))
        assert holder.poll() is None, "持锁迁移进程不应在35s前结束"
        assert contender._acquire_migration_lock(timeout=0.3) is False
        holder.kill()
        holder.wait(timeout=10)
    finally:
        if holder.poll() is None:
            holder.kill()
            holder.wait(timeout=10)
    recover_script = f"""
        from pilotstd.core.db import Database
        import sys
        db = Database(sys.argv[1])
        print("RECOVERED", {TARGET}, db.schema_version, flush=True)
        db.close_all()
    """
    recovery = _spawn(recover_script, db_path)
    try:
        out, err = recovery.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        recovery.kill()
        recovery.wait(timeout=10)
        raise
    assert recovery.returncode == 0, err
    assert f"RECOVERED {TARGET} {TARGET}" in out
    assert Path(db_path + ".migration_lock").exists()
