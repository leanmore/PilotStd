"""N-02/N-04：批量完成事件的**级别矩阵**与**标题对象/批次标识**（2026-12-01）。

N-02：`archive_complete` / `normalize_complete` / `announcement_fetch_complete`
（及同语义的 `batch_query_summary`）此前恒发 info，失败被"完成"吞掉。统一口径：
无失败 ⇒ info；部分失败 ⇒ warning；全失败 ⇒ error（与批次1 `batch_query_summary` 对齐）。

**0.242.0 合并口径**：并入 0.241 主线后，`batch_query_summary` 的级别采用查询四分类语义
——站点失败（`failed`/`failed_items`）⇒ **error**（故障才红色），未收录/未识别 ⇒ warning；
故矩阵中该事件的部分失败期望为 error（main 语义优先于本分支旧 warning 断言）。

N-04：标题必须能区分对象/批次——带标准数、站点数或单个标准号，兜底事件带事件名。

表驱动：每个事件 ×（无失败/部分失败/全失败）三行；另测标题与正文明细。
"""

from __future__ import annotations

import pytest

from pilotstd.core.notification._builders_batch import (
    _build_announcement_fetch_complete_message,
    _build_batch_query_summary_message,
    _build_normalize_complete_message,
)
from pilotstd.core.notification._builders_system import (
    _build_archive_complete_message,
    _build_fallback_message,
)

# (事件名, builder, 无失败载荷, 部分失败载荷, 全失败载荷, 部分失败期望级别)
_CASES = [
    (
        "archive_complete",
        _build_archive_complete_message,
        {"total": 4, "success": 4, "failed": 0, "count": 4},
        {
            "total": 4,
            "success": 3,
            "failed": 1,
            "count": 4,
            "failed_items": [
                {"standard_number": "GB/T 100-2020", "standard_name": "甲", "error_type": "network"}
            ],
        },
        {"total": 3, "success": 0, "failed": 3, "count": 3},
        "warning",
    ),
    (
        "normalize_complete",
        _build_normalize_complete_message,
        {"total": 4, "success": 4, "failed": 0},
        {
            "total": 4,
            "success": 3,
            "failed": 1,
            "failed_items": [
                {"standard_number": "GB/T 200-2020", "standard_name": "乙", "error_type": "parse"}
            ],
        },
        {"total": 3, "success": 0, "failed": 3},
        "warning",
    ),
    (
        "announcement_fetch_complete",
        _build_announcement_fetch_complete_message,
        {"count": 3, "source": "定时"},
        {"count": 2, "failed_sites": ["samr_hb"], "failed_count": 1, "source": "定时"},
        {"count": 0, "failed_sites": ["samr_hb", "std_gov"], "failed_count": 2, "source": "定时"},
        "warning",
    ),
    (
        "batch_query_summary",
        _build_batch_query_summary_message,
        {"total": 10, "found": 10, "results": [{"number": "GB/T 1-2020"}]},
        {"total": 10, "found": 9, "failed": 1, "failed_items": [{"standard_number": "GB/T 2-2020"}]},
        {"total": 10, "found": 0},
        # 0.241 四分类口径：站点失败 ⇒ error（故障才红色），不是部分失败 warning
        "error",
    ),
]


@pytest.mark.parametrize(
    ("event", "builder", "ok", "partial", "allfail", "partial_level"), _CASES
)
def test_level_matrix(event, builder, ok, partial, allfail, partial_level) -> None:  # noqa: ANN001
    """无失败 info / 部分失败 warning / 全失败 error（N-02 验收矩阵）。

    `batch_query_summary` 例外：站点失败 ⇒ error（main 0.241 四分类语义）。
    """
    assert builder(ok).level == "info", f"{event} 无失败应为 info"
    assert builder(partial).level == partial_level, f"{event} 部分失败期望 {partial_level}"
    assert builder(allfail).level == "error", f"{event} 全失败应为 error"


@pytest.mark.parametrize(
    ("event", "builder", "ok", "partial", "allfail", "partial_level"), _CASES
)
def test_titles_carry_batch_identity(event, builder, ok, partial, allfail, partial_level) -> None:  # noqa: ANN001
    """N-04：同类事件的不同批次标题可区分（带数量/站点/失败数）。"""
    n_ok, n_partial = builder(ok).title, builder(partial).title
    assert n_ok != n_partial, f"{event} 的无失败/部分失败标题应可区分"
    assert builder(ok).title != builder(allfail).title, f"{event} 的失败标题应带失败信息"


def test_archive_title_single_object() -> None:
    """单对象归档标题带标准号（不再只有一个'归档完成'）。"""
    msg = _build_archive_complete_message(
        {"standard_number": "GB/T 1-2020", "total": 1, "success": 1, "count": 1}
    )
    assert "GB/T 1-2020" in msg.title


def test_archive_title_has_count_and_failures() -> None:
    msg = _build_archive_complete_message({"total": 5, "success": 3, "failed": 2, "count": 5})
    assert "5" in msg.title
    assert "2" in msg.title


def test_normalize_title_has_count() -> None:
    assert "4" in _build_normalize_complete_message({"total": 4, "success": 4, "failed": 0}).title


def test_announcement_title_has_new_count_and_failed_sites() -> None:
    partial = _build_announcement_fetch_complete_message(
        {"count": 2, "failed_sites": ["a", "b"], "failed_count": 2}
    )
    assert "2" in partial.title
    only_failed = _build_announcement_fetch_complete_message(
        {"count": 0, "failed_sites": ["a"], "failed_count": 1}
    )
    assert "1" in only_failed.title


def test_query_title_has_result_count() -> None:
    msg = _build_batch_query_summary_message({"total": 12, "found": 12})
    assert "12" in msg.title


def test_fallback_title_keeps_event_readable() -> None:
    """N-04 fallback：标题保留"未分类通知"且带事件名，可区分不同未知事件。"""
    msg = _build_fallback_message("scan_finished_v2", {})
    assert "未分类通知" in msg.title
    assert "scan_finished_v2" in msg.title


# ── 正文明细（失败对象 topN / 计数）──────────────────────────────────────────


def test_archive_failed_numbers_in_body() -> None:
    msg = _build_archive_complete_message(
        {
            "total": 4,
            "success": 3,
            "failed": 1,
            "count": 4,
            "failed_items": [{"standard_number": "GB/T 100-2020", "error_type": "network"}],
        }
    )
    assert "GB/T 100-2020" in msg.body


def test_normalize_failed_numbers_in_body() -> None:
    msg = _build_normalize_complete_message(
        {
            "total": 4,
            "success": 3,
            "failed": 1,
            "failed_items": [{"standard_number": "GB/T 200-2020", "error_type": "parse"}],
        }
    )
    assert "GB/T 200-2020" in msg.body
    assert "1" in msg.body


def test_announcement_failed_sites_in_body_and_capped() -> None:
    sites = [f"site{i}" for i in range(8)]
    msg = _build_announcement_fetch_complete_message(
        {"count": 0, "failed_sites": sites, "failed_count": 8}
    )
    assert "site0" in msg.body
    assert "site7" not in msg.body, "正文只列 top5，完整列表由 blocks 承载"
    assert msg.body.count("\n") < 6


# ── 事件规格：多级别事件必须声明完整闭集（E2E 契约派生依赖它）──────────────


@pytest.mark.parametrize(
    "event_key", ["archive_complete", "normalize_complete", "announcement_fetch_complete"]
)
def test_event_spec_declares_all_levels(event_key: str) -> None:
    from pilotstd.core.notification.event_spec import spec_for

    assert set(spec_for(event_key).levels) == {"info", "warning", "error"}


def test_auto_backup_declares_three_levels_and_payload() -> None:
    """0.246.0：`auto_backup` 成功/告警/失败三态 ⇒ 规格必须声明完整级别闭集。

    此前声明 `("info", "error")`，构建器也没有 warning 分支；告警态无法落库。
    """
    from pilotstd.core.notification.event_spec import spec_for

    spec = spec_for("auto_backup")
    assert set(spec.levels) == {"info", "warning", "error"}
    assert "elapsed_ms" in spec.payload_keys
