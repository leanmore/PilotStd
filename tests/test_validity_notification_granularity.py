# 模块：测试/有效性通知颗粒度（Defect-1/3/4A 回归）
"""有效性通知颗粒度契约（2026-12-02，v0.254.0）：

- 中间进度报告删除：一轮只发 1 条终态 `validity_batch_report`（生产 id=5368/5370 聚合重复根因）；
- 级别遵循 N-02 失败语义：`failed==0 → info`、部分失败 `warning`、全部失败 `error`；
  **`changed>0` 不再触发 warning**（"有变更"是正常结果）；
- 变更明细按标准号去重且保留顺序；名称缺失时展示"（名称未获取）"，不得只给裸编号；
- 聚合后 body 只出现一份摘要、不得重复变更明细。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from pilotstd.core.notification._builders_validity import _build_validity_batch_report_message
from pilotstd.core.notification.aggregate_buffer import NotificationAggregator
from pilotstd.core.status import Status
from pilotstd.i18n import t

_NAME_MISSING = t("notification.validity.validity_batch_report.body.name_missing")


def _text(msg) -> str:
    """构建器全部 TextBlock 拼接（明细断言用）。"""
    return "\n".join(str(getattr(block, "text", "")) for block in msg.blocks)


# ════════════════════════════════════════════════════════════════════
# 1. 级别矩阵（N-02 失败语义；changed 不升级）
# ════════════════════════════════════════════════════════════════════

_LEVEL_CASES = [
    ("no_failure_with_changes", {"count": 68, "changed": 18, "failed": 0}, "info"),
    ("no_failure_no_changes", {"count": 10, "changed": 0, "failed": 0}, "info"),
    ("partial_failure", {"count": 68, "changed": 18, "failed": 2}, "warning"),
    ("all_failure", {"count": 5, "changed": 0, "failed": 5}, "error"),
    ("zero_payload_legacy", {"count": 0, "changed": 0, "failed": 0}, "info"),
]


@pytest.mark.parametrize(
    ("case_name", "payload", "expected_level"),
    _LEVEL_CASES,
    ids=[case[0] for case in _LEVEL_CASES],
)
def test_level_matrix(case_name: str, payload: dict, expected_level: str) -> None:
    """级别只由失败判定：正常变更 info / 部分失败 warning / 全部失败 error。"""
    msg = _build_validity_batch_report_message(dict(payload))
    assert msg.level == expected_level, case_name


def test_normal_changes_title_has_no_warning_feel() -> None:
    """failed==0 时标题使用无失败变体（不带"失败"字样），不再显示警告感。"""
    msg = _build_validity_batch_report_message({"count": 68, "changed": 18, "failed": 0})
    assert msg.title == t("notification.validity.validity_batch_report.title")
    assert "失败" not in msg.title


def test_failed_title_carries_count() -> None:
    """有失败时标题带数量（N-04：不展开即知）。"""
    msg = _build_validity_batch_report_message({"count": 10, "changed": 1, "failed": 3})
    assert msg.title == t("notification.validity.validity_batch_report.title.failed").format(failed=3)


def test_body_wording_is_about_current_run() -> None:
    """"本轮检查/本轮变更"口径，避免快照歧义（不再写"检查总数"）。"""
    msg = _build_validity_batch_report_message({"count": 68, "changed": 18, "failed": 0})
    text = _text(msg)
    assert t("notification.validity.validity_batch_report.body.total").format(n=68) in text
    assert "检查总数" not in text


# ════════════════════════════════════════════════════════════════════
# 2. 变更明细：去重、顺序、名称兜底
# ════════════════════════════════════════════════════════════════════


def test_change_detail_deduped_and_order_kept() -> None:
    """同一标准号重复记录只保留第一行；不同标准号保持首次出现顺序。"""
    msg = _build_validity_batch_report_message(
        {
            "count": 5,
            "changed": 3,
            "failed": 0,
            "change_detail": [
                {"standard": "GB 50517-2010", "name": "管道验收规范", "reason": "未知 → 现行"},
                {"standard": "GB 50517-2010", "name": "管道验收规范", "reason": "未知 → 现行"},
                {"standard": "TSG 07-2019", "name": "许可规则", "reason": "未知 → 现行"},
            ],
        }
    )
    text = _text(msg)
    assert text.count("GB 50517-2010") == 1, f"重复标准号应去重:\n{text}"
    assert text.index("GB 50517-2010") < text.index("TSG 07-2019"), "去重必须保留首次出现顺序"


def test_name_missing_falls_back_to_explicit_text() -> None:
    """名称为空 → 追加"（名称未获取）"，不得只给裸标准号（3 语言键）。"""
    msg = _build_validity_batch_report_message(
        {
            "count": 1,
            "changed": 1,
            "failed": 0,
            "change_detail": [
                {"standard": "GB 50517-2010", "name": "", "reason": "未知 → 现行"},
            ],
        }
    )
    text = _text(msg)
    assert "GB 50517-2010" in text
    assert "GB 50517-2010" + _NAME_MISSING in text
    assert _NAME_MISSING in text


def test_failed_detail_name_missing_also_falls_back() -> None:
    """失败明细同样不得只给裸编号。"""
    msg = _build_validity_batch_report_message(
        {
            "count": 1,
            "changed": 0,
            "failed": 1,
            "failed_detail": [{"standard": "GB 30000.19-2013", "name": "", "error": "timeout"}],
        }
    )
    assert "GB 30000.19-2013" + _NAME_MISSING in _text(msg)


# ════════════════════════════════════════════════════════════════════
# 3. 聚合后 body 不重复（复现并锁定生产 id=5368/5370 的场景）
# ════════════════════════════════════════════════════════════════════


def test_aggregated_body_has_no_duplicated_change_line() -> None:
    """两轮报告进入同一聚合窗口 → 合成 1 条，body 不得重复同一变更明细。"""
    sent = []
    aggregator = NotificationAggregator(lambda msg, channels: sent.append(msg), window_seconds=60)
    first = _build_validity_batch_report_message(
        {
            "count": 28,
            "changed": 10,
            "failed": 0,
            "change_detail": [
                {"standard": "GB 50517-2010", "name": "", "reason": "未知 → 现行"},
            ],
        }
    )
    # 生产缺陷形态：后一轮包含前一轮全部变更（此前中间报告与最终报告被聚合成这一形态）
    second = _build_validity_batch_report_message(
        {
            "count": 68,
            "changed": 18,
            "failed": 0,
            "change_detail": [
                {"standard": "GB 50517-2010", "name": "", "reason": "未知 → 现行"},
                {"standard": "GB 12514.4-2006", "name": "", "reason": "未知 → 现行"},
            ],
        }
    )
    aggregator.enqueue(first, [])
    aggregator.enqueue(second, [])
    aggregator.flush_all()

    assert len(sent) == 1, "同事件同窗口应聚合为 1 条"
    merged = sent[0]
    assert merged.aggregated_count == 2
    assert merged.body.count("GB 50517-2010") <= 1, f"聚合 body 不应重复变更明细:\n{merged.body}"
    assert merged.level == "info", "正常变更聚合后仍是 info（不得被升级为 warning）"


# ════════════════════════════════════════════════════════════════════
# 4. run_validity_check：一轮只发 1 条、payload 去重
# ════════════════════════════════════════════════════════════════════


@patch("pilotstd.core._validity_pipeline._process_validity_batch")
@patch("pilotstd.core._validity_pipeline._finalize_validity_round")
@patch("pilotstd.core._validity_pipeline._sample_due_standards")
@patch("pilotstd.core.config.ConfigManager")
def test_round_sends_single_deduped_report(mock_cm_cls, mock_sample, mock_finalize, mock_process) -> None:
    """一轮只发 1 条 validity_batch_report，change_detail 已按标准号去重。"""
    mock_cm = MagicMock()
    mock_cm.get.side_effect = lambda key, default: {
        "validity.check_ratio": 25,
        "validity.batch_size": 50,
        "validity.batch_interval": 5,
        "validity.l2_concurrency": 1,
    }.get(key, default)
    mock_cm_cls.return_value = mock_cm
    mock_sample.return_value = (["GB 1-2020", "GB 2-2020"], 2)
    duplicate = {"standard": "GB 1-2020", "name": "", "reason": "未知 → 现行"}
    mock_process.return_value = (1, ["GB 1-2020"], [], [duplicate, dict(duplicate)])
    mock_finalize.return_value = {}

    from pilotstd.core._validity_pipeline import run_validity_check

    notif_mgr = MagicMock()
    result = run_validity_check(notification_mgr=notif_mgr, db=MagicMock(), update_counters=False)

    assert result == {"ok": True, "checked": 2, "changed": 1}
    batch_calls = [c for c in notif_mgr.send_event.call_args_list if c[0][0] == "validity_batch_report"]
    assert len(batch_calls) == 1, "一轮只能发 1 条终态报告"
    payload = batch_calls[0][0][1]
    assert len(payload["change_detail"]) == 1, "最终报告变更明细必须按标准号去重"


# ════════════════════════════════════════════════════════════════════
# 5. 名称回退链（Defect-3/4A）：检查结果名 + 本地库 + 显式兜底
# ════════════════════════════════════════════════════════════════════


def test_std_name_uses_check_result_name_when_local_missing(tmp_path) -> None:
    """本地四源全空时，使用本轮 L2 检查结果名（此前被 check_standard 丢弃）。"""
    from pilotstd.core._validity_pipeline import _std_name
    from pilotstd.core.db import Database

    db = Database(str(tmp_path / "v.db"))
    try:
        name = _std_name(db, "GB 50517-2010", {"standard_name": "石油化工金属管道工程施工质量验收规范"})
        assert name == "石油化工金属管道工程施工质量验收规范"
    finally:
        db.close_all()


def test_std_name_prefers_announcement_then_file_index(tmp_path) -> None:
    """回退链顺序：announcement_record > file_index（同一标准两源都有名时取公告名）。"""
    from pilotstd.core._validity_pipeline import _std_name
    from pilotstd.core.db import Database

    db = Database(str(tmp_path / "v.db"))
    try:
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name)"
            " VALUES ('/lib/a.pdf','GB',50517,2010,-1,'文件索引名')"
        )
        assert _std_name(db, "GB 50517-2010") == "文件索引名"
        db.execute(
            "INSERT INTO announcement_record (source_site,pid,announce_no,standard_number,std_name,fetched_at)"
            " VALUES ('announcement_gb','p1','n1','GB 50517-2010','公告名','2026-01-01')"
        )
        assert _std_name(db, "GB 50517-2010") == "公告名"
    finally:
        db.close_all()


def test_check_standard_l2_returns_standard_name(tmp_path) -> None:
    """L2 实时查询命中的名称必须回传给调用方（Defect-4A 根因之一）。"""
    from pilotstd.core.db import Database
    from pilotstd.core.validity_checker import ValidityChecker

    class _Result:
        status = Status.ACTIVE.value
        standard_name = "离心泵标准"

        def is_found(self) -> bool:
            return True

    class _Engine:
        def query_standards(self, _items):
            return [_Result()]

    db = Database(str(tmp_path / "v.db"))
    try:
        result = ValidityChecker(db).check_standard("API 610-2004", query_engine=_Engine())
        assert result is not None
        assert result["standard_name"] == "离心泵标准"
    finally:
        db.close_all()


def test_update_status_persists_name_without_overwriting(tmp_path) -> None:
    """v82 名称落库：空名补写、已有非空不被覆盖。"""
    from pilotstd.core.db import Database
    from pilotstd.core.validity_checker import ValidityChecker

    db = Database(str(tmp_path / "v.db"))
    try:
        db.execute(
            "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
            " VALUES ('GB 50517-2010','未知','x','x')"
        )
        checker = ValidityChecker(db)
        checker.update_status("GB 50517-2010", Status.ACTIVE.value, standard_name="首次名称")
        row = db.fetchone("SELECT std_name FROM standard_validity WHERE standard_number='GB 50517-2010'")
        assert row is not None and row["std_name"] == "首次名称"

        checker.update_status("GB 50517-2010", Status.ACTIVE.value, standard_name="后续名称")
        row = db.fetchone("SELECT std_name FROM standard_validity WHERE standard_number='GB 50517-2010'")
        assert row is not None and row["std_name"] == "首次名称", "已有非空名称不得被覆盖"
    finally:
        db.close_all()
