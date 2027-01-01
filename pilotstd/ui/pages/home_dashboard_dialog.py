"""WG-09 Win本机只读仪表盘：五卡区消费既定本地统计，异常显式报错、仅打开时/手动刷新。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QGridLayout, QGroupBox, QLabel, QVBoxLayout

from pilotstd.i18n import _
from pilotstd.i18n.datetime_format import format_datetime
from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog

# 快捷入口只调用主窗口既有本地页面打开方法，不在这里执行任何业务动作。
_QUICK_LINKS = [
    ("announcement", "dashboard.quick_announcement", "_on_announcement_center"),
    ("queue", "dashboard.quick_queue", "_on_download_queue"),
    ("history", "dashboard.quick_history", "_on_query_history"),
    ("notifications", "dashboard.quick_notifications", "_on_notification_log"),
    ("status", "dashboard.quick_status", "_on_standard_status"),
    ("backup", "dashboard.quick_backup", "_on_backup_manager"),
]


class HomeDashboardDialog(BaseDialog):
    """固定栅格总览，不拖拽/不持久化布局/不替换主工作区；刷新读取失败不显示假0。"""

    def __init__(self, mgr: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self.setWindowTitle(_("dashboard.title"))
        self.resize(1120, 760)
        layout = QVBoxLayout(self)
        grid = QGridLayout()
        layout.addLayout(grid)

        # 只读分组统一生成标题与可选择文本标签，避免各卡重复样式和交互逻辑。
        def group(title_key: str) -> tuple[QGroupBox, QLabel]:
            """生成一个带标题的只读分组框与可选择文本标签。"""
            box = QGroupBox(_(title_key))
            inner = QVBoxLayout(box)
            label = QLabel("")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            inner.addWidget(label)
            return box, label

        self.standard_box, self.standards_label = group("dashboard.card_standards")
        self.announcement_box, self.announcements_label = group("dashboard.card_announcements")
        self.download_box, self.downloads_label = group("dashboard.card_downloads")
        self.activity_box, self.activity_label = group("dashboard.card_activity")
        grid.addWidget(self.standard_box, 0, 0)
        grid.addWidget(self.announcement_box, 0, 1)
        grid.addWidget(self.download_box, 1, 0)
        grid.addWidget(self.activity_box, 1, 1)
        self.quick_box = QGroupBox(_("dashboard.card_quick"))
        quick_layout = QVBoxLayout(self.quick_box)
        self.buttons: dict[str, BaseButton] = {}
        for key, text_key, _method in _QUICK_LINKS:
            button = BaseButton(_(text_key), kind="ghost")
            button.clicked.connect(lambda checked=False, name=key: self._open_section(name))
            self.buttons[key] = button
            quick_layout.addWidget(button)
        grid.addWidget(self.quick_box, 2, 0, 1, 2)
        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)
        self.generated_label = QLabel("")
        self.generated_label.setWordWrap(True)
        layout.addWidget(self.generated_label)
        self.btn_refresh = BaseButton(_("dashboard.refresh"), kind="ghost")
        self.btn_close = BaseButton(_("btn_close"), kind="ghost")
        layout.addWidget(self.btn_refresh)
        layout.addWidget(self.btn_close)
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_close.clicked.connect(self.reject)
        self.refresh()

    # 打开与手动刷新读完整本机快照；任一读取失败显示错误并将数字置为破折号。
    def refresh(self) -> None:
        """只读取完整快照；任一查询失败显示错误且清空数字，绝不将异常渲染成0。"""
        try:
            snap = self._mgr.get_local_dashboard_snapshot()
        except Exception as exc:
            # 读取异常必须让用户看见，并将统计值置为破折号而非误导性的0。
            for label in (self.standards_label, self.announcements_label, self.downloads_label, self.activity_label):
                label.setText("—")
            self.error_label.setVisible(True)
            self.error_label.setText(_("dashboard.read_error").format(error=str(exc)))
            self.generated_label.setText("")
            return
        self.error_label.setVisible(False)
        self.error_label.clear()
        std = snap["standards"]
        self.standards_label.setText(_("dashboard.standards").format(**std))
        ann = snap["announcements"]
        self.announcements_label.setText(
            _("dashboard.announcements").format(
                total_announcements=ann["total_announcements"],
                total_records=ann["total_records"],
                matched_records=ann["matched_records"],
                today_new_records=ann["today_new_records"],
                pending=ann["by_parse_status"].get("pending", 0),
                failed=ann["by_parse_status"].get("failed", 0),
                mismatch_total=ann["mismatch_total"],
                checked_groups=ann["checked_groups"],
                unchecked_groups=ann["unchecked_groups"],
                updated=format_datetime(ann["latest_updated_at"]) or "-",
            )
        )
        down = snap["downloads"]
        st = down["by_status"]
        self.downloads_label.setText(
            _("dashboard.downloads").format(
                total=down["total"],
                running=st.get("running", 0),
                pending=st.get("pending", 0),
                retrying=st.get("retrying", 0),
                failed=st.get("failed", 0),
                skipped=st.get("skipped", 0),
                success=st.get("success", 0),
                failed_retryable=down["failed_retryable"],
                bad_payload=down["bad_payload"],
            )
        )
        act = snap["activity"]
        self.activity_label.setText(
            _("dashboard.activity").format(
                query_history_total=act["query_history_total"],
                last_query_at=format_datetime(act["last_query_at"]) or "-",
                favorites_count=act["favorites_count"],
            )
        )
        self.generated_label.setText(
            _("dashboard.generated").format(generated_at=format_datetime(snap["generated_at"]))
        )

    # 快捷入口只调用主窗口既有本地页面打开方法，缺失时不伪装成功。
    def _open_section(self, key: str) -> None:
        """快捷按钮仅调用既有主窗口opener；缺失时不伪报成功，也不做替代动作。"""
        method = next((name for item_key, _text, name in _QUICK_LINKS if item_key == key), "")
        parent = self.parent()
        opener = getattr(parent, method, None) if method else None
        if callable(opener):
            opener()
