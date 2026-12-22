"""标准公告刷新入口同事务 bump standard basis generation（含回滚）测试。"""

from __future__ import annotations

from pilotstd.announcement._persist import persist_batch
from pilotstd.legal.freshness import witness_fresh
from pilotstd.legal.standard_basis import STANDARD_BASIS_SOURCE, build_standard_witness
from tests.unit.legal.test_sync_p1b import NOW, _fresh_db


class _MatcherStub:
    def __init__(self, db, *, fail: bool = False) -> None:
        self._db = db
        self._fail = fail

    def _bulk_insert_records(self, log_rows, update_existing: bool = False, conn=None):
        return 0, 0

    def _bulk_upsert_cache(self, cache_rows, conn=None) -> None:
        # 模拟公告缓存写失败：用于验证 generation bump 与公告写同事务回滚。
        if self._fail:
            raise RuntimeError("simulated announcement cache failure")


def test_announcement_refresh_bumps_standard_generation_in_same_transaction(tmp_path) -> None:
    db = _fresh_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO standard_validity (standard_number,status,last_checked_at,next_check_at,last_status) "
            "VALUES ('GB 12345-2020','现行',?,?, '现行')",
            (NOW, "2027-01-17T00:00:00+08:00"),
        )
        old_witness, old_gen, _ = build_standard_witness(db, "GB 12345-2020", now=NOW)
        assert old_witness is not None and old_gen == 0
        # 公告刷新成功提交：同一事务 bump generation，旧结论 stale。
        assert persist_batch(_MatcherStub(db), [], [("dummy",)], NOW, False) == (0, 0)
        new_witness, new_gen, _ = build_standard_witness(db, "GB 12345-2020", now=NOW)
        assert new_gen == 1 and new_witness is not None and new_witness.based_on_generation == 1
        assert witness_fresh(old_witness, now=NOW, current_generation=1) is False
        assert witness_fresh(new_witness, now=NOW, current_generation=1) is True
        row = db.fetchone(
            "SELECT state_generation FROM legal_source_state WHERE source_site=?", (STANDARD_BASIS_SOURCE,)
        )
        assert row["state_generation"] == 1
        # 公告缓存写失败：公告写与 bump 一起回滚，generation 不前进。
        try:
            persist_batch(_MatcherStub(db, fail=True), [], [("dummy",)], NOW, False)
        except RuntimeError:
            pass
        row2 = db.fetchone(
            "SELECT state_generation FROM legal_source_state WHERE source_site=?", (STANDARD_BASIS_SOURCE,)
        )
        assert row2["state_generation"] == 1
    finally:
        db.close()
