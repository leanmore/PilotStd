"""迁移锁权限异常必须在超时内返回 False，不能回退 mtime 或死循环（NEW-02 + OBS-04）。"""

import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pilotstd.core.db.database import Database  # noqa: E402


def test_lock_unreadable_returns_false_within_timeout(tmp_path):
    """打开锁文件持续 PermissionError ⇒ 不猜 mtime、不删除，按超时返回 False。"""
    db_path = str(tmp_path / "test.db")
    db = Database(db_path)
    lock_path = db_path + ".migration_lock"
    Path(lock_path).write_text("12345", encoding="utf-8")

    with patch("pilotstd.core.db._migration_lock.os.open", side_effect=PermissionError("denied")):
        started = time.time()
        got = db._acquire_migration_lock(timeout=2.0)
        elapsed = time.time() - started

    assert got is False, "锁不可读时必须返回 False（拿不到锁），不能死循环"
    assert elapsed < 5.0, f"耗时 {elapsed:.1f}s，疑似仍在循环（预期 ≤ 2.5s 量级）"
    assert Path(lock_path).exists(), "权限异常不得删除锁文件"


def test_lock_acquired_when_absent(tmp_path):
    """正常路径：首次创建锁文件后拿到锁，释放不 unlink。"""
    db_path = str(tmp_path / "test2.db")
    db = Database(db_path)
    assert db._acquire_migration_lock(timeout=2.0) is True
    assert Path(db_path + ".migration_lock").exists()
    db._release_migration_lock()
    assert Path(db_path + ".migration_lock").exists()


def test_stale_lock_is_cleaned_and_acquired(tmp_path):
    """旧版遗留的陈旧 mtime 文件没有活锁：直接复用文件加锁，不依赖清理。"""
    db_path = str(tmp_path / "test3.db")
    db = Database(db_path)
    lock_path = db_path + ".migration_lock"
    Path(lock_path).write_text("99999", encoding="utf-8")

    old = time.time() - 3600
    import os

    os.utime(lock_path, (old, old))

    assert db._acquire_migration_lock(timeout=2.0) is True
    db._release_migration_lock()
    assert Path(lock_path).exists()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
