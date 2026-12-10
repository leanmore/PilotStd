"""0.255.0 待确认行富化 / `/api/pending` 分页与总数 / 只读统计契约。

生产背景（2026-12-02 只读取证）：`pending_lookup` 1467 行（811 pending / 656 resolved），
其中 688/811 `source_site` 为空、434/811 在 `file_index` 已有同号文件。卡片此前的
`source_site || 'STD'` 把「来源未知」显示成 STD，且看不到「本地已有」。

本文件锁三件事：
1. **富化字段**（`in_local_index` / `source_known` / `reason_key` / `age_days`）：
   判据与 `data_reconcile` 组 4 同口径（归一化代号 + 编号），不是 `LIKE` 前缀粗匹配；
2. **只读**：富化不写库、不改 `status` / `reason`；索引键空间一次批量读取（无 N+1）；
3. **接口兼容扩展**：`?limit=N` 只裁剪 `items`，`total` 始终是全表 pending 数；
   `/api/pending/stats` admin 只读且拒绝普通用户。
"""

import hashlib
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import Request

from docker.api.pending import PendingStatsResponse, get_pending, get_pending_stats
from docker.auth import COOKIE_NAME
from pilotstd.manager.pending_service import (
    PendingService,
    derive_reason_key,
    enrich_pending_items,
    summarize_pending,
)
from tests._auth_helpers import admin_request, admin_token


def _insert_pending(
    db,
    number,
    *,
    source_site="",
    reason="pending",
    created_at="2026-11-01T00:00:00+08:00",
    status="pending",
    file_path="",
):
    """写一条 pending_lookup 行（只填本测试关心的列）。"""
    db.execute(
        "INSERT INTO pending_lookup (standard_number, std_name, found_name, found_number, "
        "match_status, effect_status, score, source_site, file_path, source_name, reason, "
        "status, created_at) VALUES (?, ?, '', '', '', '', 0, ?, ?, '', ?, ?, ?)",
        (number, f"name-{number}", source_site, file_path, reason, status, created_at),
    )


def _insert_index(db, file_path, logical_code, number, year=2020, part=-1):
    """写一条 file_index 行；把假路径落成真实临时文件（Q5 判活按路径存在性）。"""
    real = Path(tempfile.gettempdir()) / "pilotstd_q5_index" / (
        hashlib.sha1(str(file_path).encode()).hexdigest() + ".pdf"
    )
    real.parent.mkdir(parents=True, exist_ok=True)
    if not real.exists():
        real.write_bytes(b"x")
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, file_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, '')",
        (str(real), logical_code, number, year, part, f"name-{logical_code} {number}"),
    )


class TestEnrichPendingItems:
    """`PendingService.get_pending_items()` 的计算字段契约（真实临时库）。"""

    def test_in_local_index_uses_normalized_code_and_number(self, shared_db):
        """同代号同编号 → True；同前缀不同编号 → False（不做 LIKE 粗匹配）。"""
        _insert_index(shared_db, "/lib/GBT1234-2020.pdf", "GB/T", 1234)
        _insert_pending(shared_db, "GB/T 1234-2020")
        _insert_pending(shared_db, "GB/T 12340-2020")  # 前缀相同但编号不同
        _insert_pending(shared_db, "HB 1234-2020")  # 编号同、代号不同

        items = {i["standard_number"]: i for i in PendingService(shared_db, None).get_pending_items()}

        assert items["GB/T 1234-2020"]["in_local_index"] is True
        assert items["GB/T 12340-2020"]["in_local_index"] is False, "LIKE 前缀匹配会把 GB/T 12340 误判成 1234"
        assert items["HB 1234-2020"]["in_local_index"] is False, "代号不同不得算同号文件"

    def test_code_slash_variant_is_same_number(self, shared_db):
        """索引里裸代号 `GBT` 与 pending 的 `GB/T` 属同口径（matcher 双向兼容）。"""
        _insert_index(shared_db, "/lib/GBT2020-2020.pdf", "GBT", 2020)
        _insert_pending(shared_db, "GB/T 2020-2020")
        item = PendingService(shared_db, None).get_pending_items()[0]
        assert item["in_local_index"] is True

    def test_source_known_flag(self, shared_db):
        _insert_pending(shared_db, "GB/T 1-2020", source_site="")
        _insert_pending(shared_db, "GB/T 2-2020", source_site="hbba")
        items = {i["standard_number"]: i for i in PendingService(shared_db, None).get_pending_items()}
        assert items["GB/T 1-2020"]["source_known"] is False
        assert items["GB/T 2-2020"]["source_known"] is True

    def test_reason_key_keeps_explicit_reason_and_adds_already_local(self, shared_db):
        _insert_index(shared_db, "/lib/GBT999-2020.pdf", "GB/T", 999)
        _insert_pending(shared_db, "GB/T 777-2020", reason="pending")  # 无索引 → 保留阶段键
        _insert_pending(shared_db, "GB/T 778-2020", reason="file_missing")
        _insert_pending(shared_db, "GH/T 1-2020", reason="archive_conflict", source_site="std")
        _insert_pending(shared_db, "GB/T 999-2020", reason="pending")  # 有索引

        items = {i["standard_number"]: i for i in PendingService(shared_db, None).get_pending_items()}

        assert items["GB/T 777-2020"]["reason_key"] == "pending"
        assert items["GB/T 777-2020"]["in_local_index"] is False
        assert items["GB/T 778-2020"]["reason_key"] == "file_missing", "显式业务原因不得被 already_local 覆盖"
        assert items["GH/T 1-2020"]["reason_key"] == "archive_conflict"
        assert items["GB/T 999-2020"]["reason_key"] == "already_local"

    def test_derive_reason_key_pure_function(self):
        assert derive_reason_key("file_missing", True) == "file_missing"
        assert derive_reason_key("archive_conflict", True) == "archive_conflict"
        assert derive_reason_key("no_file", True) == "no_file"
        assert derive_reason_key("pending", True) == "already_local"
        assert derive_reason_key("", False) == ""
        assert derive_reason_key(None, False) == ""

    def test_age_days_and_bad_created_at(self, shared_db):
        _insert_pending(shared_db, "GB/T 1-2020", created_at="2026-01-01T00:00:00+00:00")
        _insert_pending(shared_db, "GB/T 2-2020", created_at="not-a-date")
        items = {i["standard_number"]: i for i in PendingService(shared_db, None).get_pending_items()}
        assert isinstance(items["GB/T 1-2020"]["age_days"], int)
        assert items["GB/T 1-2020"]["age_days"] > 0
        assert items["GB/T 2-2020"]["age_days"] == 0

    def test_enrich_does_not_touch_status_or_reason(self, shared_db):
        """富化是只读的：DB 里 status/reason 保持原值。"""
        _insert_pending(shared_db, "GB/T 1-2020", reason="pending")
        PendingService(shared_db, None).get_pending_items()
        row = shared_db.fetchone("SELECT status, reason FROM pending_lookup WHERE standard_number=?", ("GB/T 1-2020",))
        assert row["status"] == "pending"
        assert row["reason"] == "pending"

    def test_index_keys_read_once_not_per_row(self, shared_db):
        """N 条 pending 只产生 1 次 file_index 查询 + 1 次 pending 查询（无 N+1）。"""
        _insert_index(shared_db, "/lib/GBT1-2020.pdf", "GB/T", 1)
        for i in range(30):
            _insert_pending(shared_db, f"GB/T {i + 1}-2020")
        spy = MagicMock(wraps=shared_db)

        rows = PendingService(spy, None).get_pending_items()

        assert len(rows) == 30
        sqls = [str(call.args[0]) for call in spy.fetchall.call_args_list]
        assert sum("file_index" in sql for sql in sqls) == 1, "索引键空间必须一次批量读取"
        assert sum("pending_lookup" in sql for sql in sqls) == 1

    def test_index_read_failure_degrades_instead_of_raising(self, shared_db):
        """索引不可读时降级为 False（展示辅助不得让列表 500），但字段仍存在。"""
        _insert_pending(shared_db, "GB/T 1-2020")
        with patch(
            "pilotstd.monitor.reconcile_checks._index_match_keys",
            side_effect=RuntimeError("file_index unavailable"),
        ):
            items = PendingService(shared_db, None).get_pending_items()
        assert items[0]["in_local_index"] is False

    def test_enrich_empty_rows_makes_no_index_query(self):
        db = MagicMock()
        assert enrich_pending_items([], db) == []
        db.fetchall.assert_not_called()


class TestSummarizePending:
    def test_counts(self):
        items = [
            {"in_local_index": True, "source_known": False, "reason_key": "already_local"},
            {"in_local_index": True, "source_known": True, "reason_key": "file_missing"},
            {"in_local_index": False, "source_known": False, "reason_key": "pending"},
            {"in_local_index": False, "source_known": True, "reason": "file_missing"},
        ]
        assert summarize_pending(items) == {
            "total": 4,
            "in_local_index": 2,
            "source_unknown": 2,
            "file_missing": 2,
        }

    def test_source_known_falls_back_to_source_site_for_old_rows(self):
        items = [{"source_site": ""}, {"source_site": "hbba"}]
        assert summarize_pending(items)["source_unknown"] == 1

    def test_empty(self):
        assert summarize_pending([]) == {
            "total": 0,
            "in_local_index": 0,
            "source_unknown": 0,
            "file_missing": 0,
        }


def _pending_rows(n: int) -> list[dict]:
    return [
        {
            "id": i + 1,
            "standard_number": f"GB/T {1000 + i}-2020",
            "found_name": "",
            "std_name": f"标准 {i + 1}",
            "source_site": "" if i % 2 else "hbba",
            "status": "pending",
            "in_local_index": i < 3,
            "source_known": i % 2 == 0,
            "reason_key": "file_missing" if i == 5 else "",
        }
        for i in range(n)
    ]


class _Mgr:
    """假管理器：只实现 `get_pending_items()`。"""

    def __init__(self, items):
        self._items = items

    def get_pending_items(self):
        return self._items


def _user_request(method: str, path: str) -> Request:
    """普通用户请求（用于验证 admin 只读端点拒绝越权）。"""
    from tests._auth_helpers import user_cookies

    token = user_cookies()[COOKIE_NAME]
    return Request(
        {
            "type": "http",
            "method": method,
            "path": path,
            "headers": [(b"cookie", f"{COOKIE_NAME}={token}".encode())],
        }
    )


class TestPendingApiLimitAndTotal:
    """`GET /api/pending` 的兼容扩展：limit 裁剪 items，total 始终是全量。"""

    def test_legacy_call_without_limit_returns_all(self):
        rows = _pending_rows(9)
        with patch("docker.api.pending.fetch_resolved_names", return_value={}):
            out = get_pending(db=SimpleNamespace(), mgr=_Mgr(rows))
        assert len(out["items"]) == 9
        assert out["total"] == 9

    def test_limit_slices_items_but_total_stays_full(self):
        rows = _pending_rows(9)
        with patch("docker.api.pending.fetch_resolved_names", return_value={}) as mapped:
            out = get_pending(limit=6, db=SimpleNamespace(), mgr=_Mgr(rows))
        assert len(out["items"]) == 6
        assert out["total"] == 9, "卡片只显示 6 条，但总数必须是 9"
        # 名称回退链只对返回行批量查询（limit 生效后不再为全表取名称）
        assert sorted(mapped.call_args.args[1]) == [f"GB/T {1000 + i}-2020" for i in range(6)]

    def test_limit_zero_and_query_default_are_all(self):
        from fastapi import Query as _Query

        rows = _pending_rows(3)
        with patch("docker.api.pending.fetch_resolved_names", return_value={}):
            out_zero = get_pending(limit=0, db=SimpleNamespace(), mgr=_Mgr(rows))
            out_default = get_pending(limit=_Query(0), db=SimpleNamespace(), mgr=_Mgr(rows))
        assert out_zero["total"] == out_default["total"] == 3
        assert len(out_zero["items"]) == len(out_default["items"]) == 3

    def test_total_counts_pending_even_when_limit_smaller(self):
        rows = _pending_rows(4)
        with patch("docker.api.pending.fetch_resolved_names", return_value={}):
            out = get_pending(limit=1, db=SimpleNamespace(), mgr=_Mgr(rows))
        assert len(out["items"]) == 1 and out["total"] == 4

    def test_empty_pending(self):
        with patch("docker.api.pending.fetch_resolved_names", return_value={}):
            out = get_pending(db=SimpleNamespace(), mgr=_Mgr([]))
        assert out == {"items": [], "total": 0}


class TestPendingStatsEndpoint:
    """`GET /api/pending/stats`：admin 只读统计。"""

    def test_admin_gets_counts(self):
        rows = _pending_rows(9)
        resp = get_pending_stats(request=admin_request("GET", "/api/pending/stats"), mgr=_Mgr(rows))
        assert isinstance(resp, PendingStatsResponse)
        assert resp.total == 9
        assert resp.in_local_index == 3
        assert resp.source_unknown == 4  # 奇数下标 5 条里 4... 见 _pending_rows：i%2 为偶数才已知
        assert resp.file_missing == 1

    def test_user_is_forbidden(self):
        resp = get_pending_stats(request=_user_request("GET", "/api/pending/stats"), mgr=_Mgr([]))
        assert getattr(resp, "status_code", None) == 403

    def test_admin_token_helper_is_valid(self):
        """守卫：admin_request 的 token 可解析（避免上面的用例因 fixture 失效静默通过）。"""
        assert admin_token()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
