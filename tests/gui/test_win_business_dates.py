"""Win 业务日期显示/导出边界（GOV-10）。

- 工作台/查询结果/公告列表：可解析 ISO 日期按当前语言显示，解析失败原文回退；
- 单元格 UserRole 存 raw，导出（CSV/TXT）、项目保存、语言切换重绘都使用 raw；
- 日期列下标 6/7 与公告列表日期列 1 为约定。
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt

from pilotstd import i18n
from pilotstd.core.status import Status
from pilotstd.ui.date_cells import (
    business_date_raw,
    create_business_date_item,
    refresh_business_date_cells,
    set_business_date_cell,
)
from pilotstd.ui.table_constants import COL_IMPLEMENT_DATE, COL_PUBLISH_DATE
from pilotstd.ui.workers._common import RowUpdate


@pytest.fixture(autouse=True)
def _fixed_local_tz(monkeypatch):
    """固定本地时区，避免时区差异影响日期显示。"""
    monkeypatch.setenv("TZ", "Asia/Shanghai")


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        ("zh_CN", "2020/03/06"),
        ("zh_TW", "2020/03/06"),
        ("en", "03/06/2020"),
    ],
)
def test_business_date_cell_follows_language_and_keeps_raw(qapp, locale: str, expected: str) -> None:
    """同一 ISO 日期按当前语言显示，UserRole 始终保留原始 ISO。"""
    item = create_business_date_item("")
    with i18n.language(locale):
        set_business_date_cell(item, "2020-03-06")
        assert item.text() == expected
    assert item.data(Qt.ItemDataRole.UserRole) == "2020-03-06"


@pytest.mark.parametrize("raw", ["2020", "2020-03", "2020年3月", "待定", "2020-13-40"])
def test_business_date_non_iso_keeps_raw_text(qapp, raw: str) -> None:
    """仅年份/中文/非法日历日期无法解析时保留原文，不编造日期。"""
    item = create_business_date_item(raw)
    assert item.text() == raw
    assert item.data(Qt.ItemDataRole.UserRole) == raw


def test_refresh_business_date_cells_rerenders_from_raw(qapp) -> None:
    """语言切换后按 UserRole 的 raw 重排；未标记的业务列保持不动。"""
    from PyQt6.QtWidgets import QTableWidget, QTableWidgetItem

    table = QTableWidget(1, 8)
    pub = create_business_date_item("2020-03-06")
    impl = create_business_date_item("2020-06-01")
    table.setItem(0, COL_PUBLISH_DATE, pub)
    table.setItem(0, COL_IMPLEMENT_DATE, impl)
    table.setItem(0, 5, QTableWidgetItem("raw text"))
    with i18n.language("en"):
        refresh_business_date_cells(table)
    assert pub.text() == "03/06/2020"
    assert impl.text() == "06/01/2020"
    assert pub.data(Qt.ItemDataRole.UserRole) == "2020-03-06"
    assert table.item(0, 5).text() == "raw text"


def _add_scan_row(window, publish: str = "", implement: str = "") -> None:
    """向工作台加一行扫描结果（parsed 用最小 mock 满足 _add_table_row）。"""
    parsed = MagicMock()
    parsed.std_name = "业务日期测试标准"
    parsed.get_full_number.return_value = "GB/T 1-2020"
    parsed.found_replaces = ""
    window._add_table_row(
        RowUpdate(
            seq=1,
            parsed=parsed,
            work_status="扫描完成",
            total=1,
            publish_date=publish,
            implement_date=implement,
        )
    )


def test_workbench_row_localizes_and_export_keeps_raw(window, qtbot, tmp_path) -> None:
    """工作台显示本地化日期并存 raw；导出 CSV/TXT、项目状态与切语言重排都读 raw。"""
    window._clear_table()
    _add_scan_row(window, publish="2020-03-06", implement="2020-06-01")
    table = window.work_table
    assert table.item(0, COL_PUBLISH_DATE).text() == "2020/03/06"
    assert table.item(0, COL_IMPLEMENT_DATE).text() == "2020/06/01"
    assert business_date_raw(table.item(0, COL_PUBLISH_DATE)) == "2020-03-06"
    assert business_date_raw(table.item(0, COL_IMPLEMENT_DATE)) == "2020-06-01"

    # 切语言后旧行按 raw 重排，不残留旧语言格式（真实入口 _run_main 会置位 _ui_translatable）
    i18n.set_language("en")
    window._ui_translatable = True
    window._retranslate_ui()
    assert table.item(0, COL_PUBLISH_DATE).text() == "03/06/2020"
    assert table.item(0, COL_IMPLEMENT_DATE).text() == "06/01/2020"
    assert business_date_raw(table.item(0, COL_PUBLISH_DATE)) == "2020-03-06"

    # 项目保存 / 导出都拿 raw，不写本地化显示文本
    rows = window._table_to_list()
    assert rows[0]["发布日期"] == "2020-03-06"
    assert rows[0]["实施日期"] == "2020-06-01"
    csv_path = tmp_path / "export.csv"
    window._save_csv(str(csv_path), rows)
    csv_text = csv_path.read_text(encoding="utf-8-sig")
    assert "2020-03-06" in csv_text and "2020/03/06" not in csv_text
    txt_path = tmp_path / "export.txt"
    window._save_txt(str(txt_path), rows)
    txt_text = txt_path.read_text(encoding="utf-8")
    assert "2020-03-06" in txt_text and "2020/03/06" not in txt_text


def test_workbench_row_non_iso_date_keeps_original_text(window, qtbot) -> None:
    """工作台源日期为中文/仅年份时显示原文；导出仍为原文。"""
    window._clear_table()
    _add_scan_row(window, publish="2020年3月", implement="2021")
    table = window.work_table
    assert table.item(0, COL_PUBLISH_DATE).text() == "2020年3月"
    assert table.item(0, COL_IMPLEMENT_DATE).text() == "2021"
    rows = window._table_to_list()
    assert rows[0]["发布日期"] == "2020年3月"
    assert rows[0]["实施日期"] == "2021"


def test_project_restore_relocalizes_raw_dates(window, qtbot) -> None:
    """项目恢复：raw ISO 按当前语言显示并存回 raw；再次保存仍为 raw。"""
    window._clear_table()
    row = {
        "序号": "01",
        "工作状态": "已扫描",
        "标准编号": "GB/T 3-2020",
        "标准名称": "恢复测试",
        "发布日期": "2020-03-06",
        "实施日期": "2020-06-01",
    }
    with i18n.language("en"):
        window._add_row_from_dict(row)
        table = window.work_table
        assert table.item(0, COL_PUBLISH_DATE).text() == "03/06/2020"
        assert table.item(0, COL_IMPLEMENT_DATE).text() == "06/01/2020"
        assert business_date_raw(table.item(0, COL_PUBLISH_DATE)) == "2020-03-06"
        rows = window._table_to_list()
        assert rows[0]["发布日期"] == "2020-03-06"
        assert rows[0]["实施日期"] == "2020-06-01"


def test_query_result_ready_localizes_dates_and_stores_raw(window, qtbot) -> None:
    """查询结果写入：日期列按当前语言显示并存 raw；非 ISO 源日期回退原文。"""
    window._clear_table()
    parsed = MagicMock()
    parsed.std_name = "查询测试标准"
    parsed.get_full_number.return_value = "GB/T 2-2020"
    window._parsed_results = [parsed]
    _add_scan_row(window)

    result = MagicMock()
    result.standard_name = "网站返回名称"
    result.source_site = "test_site"
    result.status = Status.ACTIVE.value
    result.replaces = "GB/T 2-1990"
    result.publish_date = "2020-03-06"
    result.implementation_date = "2020-06-01"
    result.responsible_dept = "发布部门"
    result.is_adopted = False
    result.is_downloadable = True
    result.result_kind = "matched"
    result.input_kind = ""
    result.raw_input = ""
    result.error_message = ""
    result.guidance = ""

    with i18n.language("en"):
        window._on_query_result_ready(0, result)
        table = window.work_table
        assert table.item(0, COL_PUBLISH_DATE).text() == "03/06/2020"
        assert table.item(0, COL_IMPLEMENT_DATE).text() == "06/01/2020"
    assert business_date_raw(table.item(0, COL_PUBLISH_DATE)) == "2020-03-06"
    assert business_date_raw(table.item(0, COL_IMPLEMENT_DATE)) == "2020-06-01"
    assert window._table_to_list()[0]["发布日期"] == "2020-03-06"

    result.publish_date = "2020年3月"
    result.implementation_date = "2021"
    window._on_query_result_ready(0, result)
    assert table.item(0, COL_PUBLISH_DATE).text() == "2020年3月"
    assert table.item(0, COL_IMPLEMENT_DATE).text() == "2021"
    assert business_date_raw(table.item(0, COL_PUBLISH_DATE)) == "2020年3月"


def test_announcement_list_localizes_publish_date(window, qtbot, qapp) -> None:
    """公告列表发布日期：ISO 按当前语言显示并存 raw；非 ISO 原文回退。"""
    from pilotstd.ui.pages.announcement_center import AnnouncementCenterDialog

    db = window._mgr.db
    db.execute("DELETE FROM announcements WHERE id IN (741, 742)")
    db.execute(
        "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,"
        "updated_at,created_at) VALUES"
        "(741,'announcement_gb','gov10a','GOV10-ISO','ISO 日期','2020-03-06','completed','2020-03-07','2020-03-06'),"
        "(742,'announcement_gb','gov10b','GOV10-TEXT','文本日期','2020年3月','completed','2020-03-07','2020-03-06')"
    )
    dialog = AnnouncementCenterDialog(window._mgr, window)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.list_table.rowCount() >= 2, timeout=3000)

    def _row_of(no: str) -> int:
        for r in range(dialog.list_table.rowCount()):
            if dialog.list_table.item(r, 2).text() == no:
                return r
        raise AssertionError(f"未找到公告行: {no}")

    with i18n.language("en"):
        dialog.refresh_list()
        iso_item = dialog.list_table.item(_row_of("GOV10-ISO"), 1)
        assert iso_item.text() == "03/06/2020"
        assert iso_item.data(Qt.ItemDataRole.UserRole) == "2020-03-06"
        assert dialog.list_table.item(_row_of("GOV10-TEXT"), 1).text() == "2020年3月"
    dialog.close()
