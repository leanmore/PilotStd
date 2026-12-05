# tests/test_validity_checker.py
"""标准时效性检查模块单元测试"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from pathlib import Path

import pytest

from pilotstd.core.db import Database
from pilotstd.core.status import Status
from pilotstd.core.validity_checker import ValidityChecker


class TestValidityChecker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """预创建配置文件目录，消除 xdist 并发下的 first-run 竞争。"""
        config_path = Path("data/config.json")
        config_path.parent.mkdir(parents=True, exist_ok=True)
        if not config_path.exists():
            config_path.write_text("{}", encoding="utf-8")

    @pytest.fixture(autouse=True)
    def _setup_db(self, shared_db):
        self.db: Database = shared_db
        # 创建表（模拟迁移 v16）
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS standard_validity (
    id INTEGER,
    standard_number TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '未知',
    last_checked_at TEXT,
    next_check_at TEXT,
    last_status TEXT,
    last_status_updated_at TEXT,
    std_name TEXT NOT NULL DEFAULT '',
    name_backfill_attempted_at TEXT,
    std_name_source TEXT,
    check_count INTEGER DEFAULT 0,
    created_at TEXT DEFAULT 'CURRENT_TIMESTAMP',
    updated_at TEXT DEFAULT 'CURRENT_TIMESTAMP',
    source_version TEXT DEFAULT 'initial',
    data_state TEXT DEFAULT 'fresh',
    last_accessed_at TEXT,
    last_changed_at TEXT
);""")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_validity_next_check ON standard_validity(next_check_at)")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_validity_standard ON standard_validity(standard_number)")
        self.checker = ValidityChecker(self.db)

    def tearDown(self):
        self.db.execute("DELETE FROM standard_validity")

    # ── register_new_standard ──

    def test_register_new_standard(self):
        self.checker.register_new_standard("GB 1-2020")
        row = self.db.fetchone(
            "SELECT status, next_check_at FROM standard_validity WHERE standard_number=?",
            ("GB 1-2020",),
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], Status.UNKNOWN.value)
        self.assertIsNotNone(row["next_check_at"])

    def test_register_duplicate_noop(self):
        self.checker.register_new_standard("GB 1-2020")
        self.checker.register_new_standard("GB 1-2020")
        rows = self.db.fetchall(
            "SELECT id FROM standard_validity WHERE standard_number=?",
            ("GB 1-2020",),
        )
        self.assertEqual(len(rows), 1)

    # ── update_status ──

    def test_update_status_new(self):
        self.checker.update_status("GB 2-2020", Status.ACTIVE.value)
        row = self.db.fetchone(
            "SELECT status, check_count FROM standard_validity WHERE standard_number=?",
            ("GB 2-2020",),
        )
        self.assertEqual(row["status"], Status.ACTIVE.value)
        self.assertEqual(row["check_count"], 1)

    def test_update_status_existing(self):
        self.checker.register_new_standard("GB 3-2020")
        self.checker.update_status("GB 3-2020", Status.WITHDRAWN_NORMALIZED.value)
        row = self.db.fetchone(
            "SELECT status, last_status, check_count FROM standard_validity WHERE standard_number=?",
            ("GB 3-2020",),
        )
        self.assertEqual(row["status"], Status.WITHDRAWN_NORMALIZED.value)
        self.assertEqual(row["last_status"], Status.UNKNOWN.value)
        self.assertEqual(row["check_count"], 1)

    # ── get_due_standards + random_slice ──

    def test_get_due_empty(self):
        due = self.checker.get_due_standards()
        self.assertEqual(due, [])

    def test_random_slice_deterministic(self):
        candidates = [f"GB {i}-2020" for i in range(200)]
        a = self.checker.random_slice(candidates, 0, batch_size=50)
        b = self.checker.random_slice(candidates, 0, batch_size=50)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 50)

    def test_random_slice_covers_with_weeks(self):
        candidates = [f"GB {i}-2020" for i in range(200)]
        all_w = set()
        for w in range(4):
            all_w.update(self.checker.random_slice(candidates, w, batch_size=50))
        self.assertGreaterEqual(len(all_w), 100)  # 随机切片至少覆盖 50%

    # ── update_status with 28-day scheduling ──

    def test_update_status_sets_next_check(self):
        self.checker.update_status("GB X-2020", Status.ACTIVE.value)
        row = self.db.fetchone(
            "SELECT status, next_check_at, check_count FROM standard_validity WHERE standard_number=?",
            ("GB X-2020",),
        )
        self.assertEqual(row["status"], Status.ACTIVE.value)
        self.assertIsNotNone(row["next_check_at"])
        self.assertEqual(row["check_count"], 1)

    def test_update_status_change_records_last_status(self):
        self.checker.update_status("GB Y-2020", Status.ACTIVE.value)
        self.checker.update_status("GB Y-2020", Status.WITHDRAWN_NORMALIZED.value)
        row = self.db.fetchone(
            "SELECT status, last_status, last_status_updated_at FROM standard_validity WHERE standard_number=?",
            ("GB Y-2020",),
        )
        self.assertEqual(row["status"], Status.WITHDRAWN_NORMALIZED.value)
        self.assertEqual(row["last_status"], Status.ACTIVE.value)
        self.assertIsNotNone(row["last_status_updated_at"])

    # ── check_standard ──

    def test_check_standard_l3_history(self):
        self.checker.update_status("GB 5-2020", Status.ACTIVE.value)
        result = self.checker.check_standard("GB 5-2020")
        self.assertIsNotNone(result)
        self.assertEqual(result["status"], Status.ACTIVE.value)

    # ── get_status_summary ──

    def test_status_summary(self):
        self.checker.update_status("GB A-2020", Status.ACTIVE.value)
        self.checker.update_status("GB B-2020", Status.ACTIVE.value)
        self.checker.update_status("GB C-2020", Status.WITHDRAWN_NORMALIZED.value)
        summary = self.checker.get_status_summary()
        self.assertEqual(summary.get(Status.ACTIVE.value), 2)
        self.assertEqual(summary.get(Status.WITHDRAWN_NORMALIZED.value), 1)
