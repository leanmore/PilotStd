"""validity_checker.py — 纯逻辑函数 + mockable 管线全覆盖。

跳过: get_due_standards/count_due_standards/get_due_standards_random/get_status_summary（纯 DB 查询）
跳过: _ensure_last_changed_at_column（DB 迁移 DDL）
"""

from unittest.mock import MagicMock, patch

import pytest

from pilotstd.core.status import Status
from pilotstd.core.validity_checker import ValidityChecker
from pilotstd.core.validity_checker_support import name_says_abolished


@pytest.fixture
def db():
    db = MagicMock()
    db.fetchone.return_value = None
    db.fetchall.return_value = []
    return db


@pytest.fixture
def checker(db):
    return ValidityChecker(db)


# ════════════════════════════════════════════════════════════
# _determine_status — 纯关键字匹配
# ════════════════════════════════════════════════════════════

class TestStatusHelpers:
    """L1 辅助：名称关键词只作为“废止”的正证据。

    2026-12-02 名称回退链重构后，判定实现迁到 `validity_checker_support.name_says_abolished`；
    本组测试改为直接测该唯一实现（口径不变）。
    """

    def test_abolished_keyword(self):
        assert name_says_abolished("GB 1（废止）") is True

    def test_withdrawn_keyword(self):
        assert name_says_abolished("GB 2 Withdrawn") is True

    def test_obsolete_keyword(self):
        assert name_says_abolished("GB 3 Obsolete") is True

    def test_current_standard(self):
        assert name_says_abolished("GB 4 现行标准") is False

    def test_empty_name(self):
        assert name_says_abolished("") is False

    def test_none_name(self):
        assert name_says_abolished(None) is False


# ════════════════════════════════════════════════════════════
# random_slice — 纯算法（static method）
# ════════════════════════════════════════════════════════════

class TestRandomSlice:
    def test_empty_returns_empty(self):
        assert ValidityChecker.random_slice([], 1) == []

    def test_deterministic_same_week(self):
        candidates = [str(i) for i in range(100)]
        s1 = ValidityChecker.random_slice(candidates, 42)
        s2 = ValidityChecker.random_slice(candidates, 42)
        assert s1 == s2

    def test_different_weeks_different(self):
        candidates = [str(i) for i in range(100)]
        s1 = ValidityChecker.random_slice(candidates, 1)
        s2 = ValidityChecker.random_slice(candidates, 99)
        assert s1 != s2

    def test_does_not_modify_original(self):
        candidates = ["a", "b", "c"]
        original = list(candidates)
        ValidityChecker.random_slice(candidates, 1)
        assert candidates == original


def test_l2_query_exception_marks_failed(checker):
    """L2 实时查询异常 → 明确 query_failed，不静默回落 L3。"""
    qe = MagicMock()
    qe.query_standards.side_effect = RuntimeError("network down")
    result = checker.check_standard("GB/T 1-2020", query_engine=qe)
    assert result is not None
    assert result["query_failed"] == "network down"


# ════════════════════════════════════════════════════════════
# register_new_standard — mock DB
# ════════════════════════════════════════════════════════════

class TestRegisterNewStandard:
    def test_inserts_when_not_existing(self, checker, db):
        db.fetchone.return_value = None
        db.reset_mock()
        checker.register_new_standard("GB/T 1-2020")
        insert_calls = [
            c for c in db.execute.call_args_list if "INSERT" in str(c.args[0])
        ]
        assert len(insert_calls) == 1

    def test_skips_when_existing(self, checker, db):
        db.execute.return_value.rowcount = 0
        db.reset_mock()
        db.execute.return_value.rowcount = 0
        checker.register_new_standard("GB/T 1-2020")
        # INSERT OR IGNORE 仍会执行，但 rowcount=0 表示未插入
        insert_calls = [c for c in db.execute.call_args_list if "INSERT" in str(c.args[0])]
        assert len(insert_calls) == 1
        assert db.execute.return_value.rowcount == 0

    def test_sends_event_when_notif_mgr_present(self, checker, db):
        db.fetchone.return_value = None
        notif = MagicMock()
        checker.register_new_standard("GB/T 1-2020", notification_mgr=notif)
        notif.send_event.assert_called_once()

    def test_notif_exception_caught(self, checker, db):
        db.fetchone.return_value = None
        notif = MagicMock()
        notif.send_event.side_effect = RuntimeError("boom")
        checker.register_new_standard("GB/T 1-2020", notification_mgr=notif)


# ════════════════════════════════════════════════════════════
# update_status — mock DB + ConfigManager
# ════════════════════════════════════════════════════════════

class TestUpdateStatus:
    def test_inserts_when_not_existing(self, checker, db):
        db.fetchone.return_value = None
        with patch(
            "pilotstd.core.config.ConfigManager"
        ) as mock_cfg:
            mock_cfg.return_value.get.return_value = 4
            checker.update_status("GB/T 1-2020", Status.ACTIVE.value)
        assert db.execute.call_count >= 1

    def test_updates_when_status_changed(self, checker, db):
        db.fetchone.return_value = {"status": Status.ACTIVE.value, "check_count": 0}
        with patch(
            "pilotstd.core.config.ConfigManager"
        ) as mock_cfg:
            mock_cfg.return_value.get.return_value = 4
            checker.update_status("GB/T 1-2020", Status.WITHDRAWN_NORMALIZED.value)
        assert db.execute.call_count >= 1

    def test_updates_when_status_unchanged(self, checker, db):
        db.fetchone.return_value = {"status": Status.ACTIVE.value, "check_count": 0}
        with patch(
            "pilotstd.core.config.ConfigManager"
        ) as mock_cfg:
            mock_cfg.return_value.get.return_value = 4
            checker.update_status("GB/T 1-2020", Status.ACTIVE.value)
        assert db.execute.call_count >= 1

    def test_sends_status_changed_event(self, checker, db):
        db.fetchone.return_value = {"status": Status.ACTIVE.value, "check_count": 0}
        notif = MagicMock()
        with patch(
            "pilotstd.core.config.ConfigManager"
        ) as mock_cfg:
            mock_cfg.return_value.get.return_value = 4
            checker.update_status("GB/T 1-2020", Status.WITHDRAWN_NORMALIZED.value, notification_mgr=notif)
        calls = [c.args[0] for c in notif.send_event.call_args_list]
        assert "standard_status_changed" in calls

    def test_expired_merged_into_status_changed(self, checker, db):
        """standard_expired 已合并：废止仅发 standard_status_changed（is_expired=True），不再发独立事件。"""
        db.fetchone.return_value = {"status": Status.ACTIVE.value, "check_count": 0}
        notif = MagicMock()
        with patch(
            "pilotstd.core.config.ConfigManager"
        ) as mock_cfg:
            mock_cfg.return_value.get.return_value = 4
            checker.update_status("GB/T 1-2020", Status.WITHDRAWN_NORMALIZED.value, notification_mgr=notif)
        calls = [c.args[0] for c in notif.send_event.call_args_list]
        assert calls == ["standard_status_changed"]
        sent_data = notif.send_event.call_args_list[0][0][1]
        assert sent_data["is_expired"] is True
        assert sent_data["new_status"] == Status.WITHDRAWN_NORMALIZED.value


# ════════════════════════════════════════════════════════════
# check_standard — L1/L2/L3 管线
# ════════════════════════════════════════════════════════════

class _MakeDB:
    """按 SQL 关键字分派返回值的 DB 替身（L1 现在查两张表）。"""

    def __init__(self):
        from unittest.mock import MagicMock

        self.rows: dict[str, object] = {}
        self.execute = MagicMock()
        self.fetchall = MagicMock(return_value=[])
        self.fetchone = self._fetchone

    def _fetchone(self, sql, params=None):
        for table, row in self.rows.items():
            if table in str(sql):
                return row
        return None


class TestCheckStandard:
    def test_l1_abolished_name(self):
        db = _MakeDB()
        db.rows["announcement_record"] = {"std_name": "GB 1（废止）"}
        r = ValidityChecker(db).check_standard("GB/T 1-2020")
        assert r["status"] == Status.WITHDRAWN_NORMALIZED.value
        assert r["evidence"] == "L1"

    def test_record_without_status_does_not_block_l2(self):
        db = _MakeDB()
        db.rows["announcement_record"] = {"std_name": "GB 1 现行标准"}
        qe = MagicMock()
        qe.query_standards.return_value = []
        r = ValidityChecker(db).check_standard("GB/T 1-2020", query_engine=qe)
        assert r is None
        qe.query_standards.assert_called_once()

    def test_l3_returns_history(self):
        db = _MakeDB()
        db.rows["standard_validity"] = {
            "status": Status.WITHDRAWN_NORMALIZED.value,
            "last_status": Status.ACTIVE.value,
        }
        r = ValidityChecker(db).check_standard("GB/T 1-2020")
        assert r["status"] == Status.WITHDRAWN_NORMALIZED.value

    def test_all_levels_fail_returns_none(self):
        r = ValidityChecker(_MakeDB()).check_standard("GB/T 1-2020")
        assert r is None
