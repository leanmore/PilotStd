# 模块：项目//页面/规则_脚本
# 网站规则配置：管理查询/下载网站的适配规则模板
# 分隔
# 提供规则列表展示和编辑功能，支持数据导入/导出。

import json
import logging
from typing import Any, Optional

from PyQt6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog
from pilotstd.ui.widgets.base_input import BaseInput, BaseSelect

from ...i18n import _

logger = logging.getLogger(__name__)

# ──：规则列表展示控件──


class RulesPage(QWidget):
    """网站规则配置控件：展示已保存的规则列表。"""

    def __init__(self, config_manager: Any = None) -> None:
        super().__init__()
        self._config = config_manager
        layout = QVBoxLayout(self)

        # 规则列表
        rule_group = QGroupBox(_("rule_group"))
        rule_layout = QHBoxLayout(rule_group)
        self.rule_tree = QTreeWidget()
        self.rule_tree.setHeaderLabels([_("header_rule_name"), _("header_task_type"), _("header_url")])
        self.rule_tree.setColumnWidth(0, 120)
        self.rule_tree.setColumnWidth(1, 60)
        header = self.rule_tree.header()
        if header is not None:
            header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.rule_tree.itemDoubleClicked.connect(self._on_edit_rule)
        btn_layout = QVBoxLayout()
        btn_add = BaseButton(_("btn_add"), kind="primary")
        btn_add.clicked.connect(self._on_add_rule)
        btn_edit = BaseButton(_("btn_edit"), kind="secondary")
        btn_edit.clicked.connect(self._on_edit_rule)
        btn_del = BaseButton(_("btn_delete"), kind="danger")
        btn_del.clicked.connect(self._on_delete_rule)
        btn_copy = BaseButton(_("btn_copy_builtin"), kind="secondary")
        btn_copy.clicked.connect(self._on_copy_builtin)
        btn_layout.addWidget(btn_add)
        btn_layout.addWidget(btn_edit)
        btn_layout.addWidget(btn_del)
        btn_layout.addWidget(btn_copy)
        btn_layout.addStretch()
        btn_import = BaseButton(_("btn_import_json"), kind="primary")
        btn_import.clicked.connect(self._on_import_json)
        btn_layout.addWidget(btn_import)
        btn_export = BaseButton(_("btn_export_json"), kind="primary")
        btn_export.clicked.connect(self._on_export_json)
        btn_layout.addWidget(btn_export)
        rule_layout.addWidget(self.rule_tree)
        rule_layout.addLayout(btn_layout)
        layout.addWidget(rule_group)

        if self._config:
            self._refresh()

    # ── 规则存取 ──

    def _get_rules(self) -> list[dict[str, Any]]:
        """从配置中读取规则列表（支持 JSON 字符串和 Python list）。"""
        raw = self._config.get("sites.rules", "[]")
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as e:
                # 静默返回 [] 会让用户以为“规则丢了”，随后一次保存就把坏串覆盖成空表
                # ⇒ 配置损坏必须留警告日志（P2-10 批 4）；日志用英文避免新增 i18n 硬编码
                logger.warning("site rules JSON parse failed, showing empty list: %s", e)
                return []
            return parsed if isinstance(parsed, list) else []
        # 可能将数据数组反序列化为程序
        if isinstance(raw, list):
            return raw
        return []

    def _save_rules(self, rules: list[dict[str, Any]]) -> None:
        """将规则列表序列化为 JSON 并保存到配置。"""
        self._config.set("sites.rules", json.dumps(rules, ensure_ascii=False))
        self._config.save()

    def _refresh(self) -> None:
        """重新加载规则列表并刷新树控件。"""
        self.rule_tree.clear()
        for r in self._get_rules():
            self._add_item(r)

    def _add_item(self, rule: dict[str, Any]) -> None:
        """向规则树添加一条规则节点。"""
        item = QTreeWidgetItem([rule.get("name", ""), rule.get("type", ""), rule.get("url", "")])
        item.setData(0, 1, rule)
        self.rule_tree.addTopLevelItem(item)

    # ── 规则操作 ──

    def _on_add_rule(self) -> None:
        """弹出规则编辑对话框并添加新规则。"""
        dlg = RuleEditDialog(self)
        if dlg.exec() == BaseDialog.DialogCode.Accepted:
            rules = self._get_rules()
            rules.append(dlg.get_rule())
            self._save_rules(rules)
            self._refresh()

    def _on_edit_rule(self, item: Any = None) -> None:
        """弹出规则编辑对话框并保存修改后的规则。"""
        if item is None:
            items = self.rule_tree.selectedItems()
            if not items:
                return
            item = items[0]
        if isinstance(item, QTreeWidgetItem):
            rule = item.data(0, 1)
            dlg = RuleEditDialog(self, rule)
            if dlg.exec() == BaseDialog.DialogCode.Accepted:
                rules = self._get_rules()
                idx = next(i for i, r in enumerate(rules) if r.get("name") == rule.get("name"))
                rules[idx] = dlg.get_rule()
                self._save_rules(rules)
                self._refresh()

    def _on_delete_rule(self) -> None:
        """删除选中的规则（弹出确认对话框）。"""
        items = self.rule_tree.selectedItems()
        if not items:
            return
        rule = items[0].data(0, 1)
        confirm = QMessageBox.question(
            self,
            _("title_confirm_delete"),
            _("confirm_delete_rule").format(name=rule.get("name")),
        )
        if confirm == QMessageBox.StandardButton.Yes:
            rules = self._get_rules()
            rules = [r for r in rules if r.get("name") != rule.get("name")]
            self._save_rules(rules)
            self._refresh()

    # ──数据导入/导出──

    def _on_import_json(self) -> None:
        """从 JSON 文件导入规则配置。"""
        path, __ = QFileDialog.getOpenFileName(self, _("dialog_import_rules"), "", _("file_filter_json"))
        if not path:
            return
        added = self._config.import_rules(path)
        if added < 0:
            QMessageBox.warning(
                self,
                _("title_import_failed"),
                _("msg_import_read_error").format(error=""),
            )
            return
        self._refresh()
        QMessageBox.information(self, _("title_import_done"), _("msg_import_success").format(count=added))

    def _on_export_json(self) -> None:
        """将当前规则导出为 JSON 文件。"""
        rules = self._get_rules()
        if not rules:
            QMessageBox.information(self, _("title_hint"), _("msg_no_rules_to_export"))
            return
        path, __ = QFileDialog.getSaveFileName(
            self, _("dialog_export_rules"), "pilotstd_rules.json", _("file_filter_json")
        )
        if not path:
            return
        if self._config.export_rules(path):
            QMessageBox.information(
                self,
                _("title_export_done"),
                _("msg_export_success").format(count=len(rules), path=path),
            )
        else:
            QMessageBox.warning(self, _("title_export_failed"), "")

    # ── 内置规则复制 ──

    def _on_copy_builtin(self) -> None:
        """将内置规则模板复制到用户规则列表（不重复添加）。"""
        builtins = [
            {
                "name": "工标网",  # i18n-allow: 站点名（业务数据）
                "type": "查询",  # i18n-allow: 规则类型（业务数据）
                "url": "https://www.csres.com/s.jsp?keyword=%s",
            },
            # i18n-allow: 站点名/规则类型（业务数据）
            {"name": "南京标准网", "type": "查询", "url": "https://www.njbz365.cn/"},
            {
                "name": "全国标准信息公共服务平台(G)",  # i18n-allow: 站点名（业务数据）
                "type": "查询",  # i18n-allow: 规则类型（业务数据）
                "url": "https://openstd.samr.gov.cn/bzgk/std/std_list?p.p1=0&p.p2=%s",
            },
            {
                "name": "openstd 下载",  # i18n-allow: 站点名（业务数据）
                "type": "下载",  # i18n-allow: 规则类型（业务数据）
                "url": "https://openstd.samr.gov.cn/bzgk/gb/showGb?type=online&hcno=%s",
            },
        ]
        rules = self._get_rules()
        for b in builtins:
            if not any(r.get("name") == b["name"] for r in rules):
                rules.append(b)
        self._save_rules(rules)
        self._refresh()


# ──：规则编辑对话框──


class RuleEditDialog(BaseDialog):
    """网站规则编辑对话框。"""

    def __init__(self, parent: Any, rule: Optional[dict[str, Any]] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("title_edit_rule"))
        self.resize(450, 350)
        self._rule = rule or {}

        layout = QVBoxLayout(self)
        form = QFormLayout()

        # 规则编辑是表单场景（对话框内逐项填写），尺寸档取 `m`（DS 表单默认档）
        self.name_edit = BaseInput(self._rule.get("name", ""), size="m")
        self.name_edit.setPlaceholderText(_("placeholder_rule_name"))
        form.addRow(_("label_rule_name"), self.name_edit)

        self.type_combo = BaseSelect(size="m")
        self.type_combo.addItems([_("rule_type_query"), _("rule_type_download")])
        if self._rule.get("type"):
            self.type_combo.setCurrentText(self._rule["type"])
        form.addRow(_("label_type"), self.type_combo)

        self.url_edit = BaseInput(self._rule.get("url", ""), size="m")
        self.url_edit.setPlaceholderText(_("placeholder_url"))
        form.addRow(_("label_url"), self.url_edit)

        self.xpath_edit = BaseInput(self._rule.get("xpath", ""), size="m")
        self.xpath_edit.setPlaceholderText(_("placeholder_xpath"))
        form.addRow("XPATH:", self.xpath_edit)

        self.regex_edit = BaseInput(self._rule.get("regex", ""), size="m")
        self.regex_edit.setPlaceholderText(_("placeholder_regex"))
        form.addRow(_("label_regex"), self.regex_edit)

        self.captcha_combo = BaseSelect(size="m")
        self.captcha_combo.addItems(
            [
                _("captcha_none"),
                _("captcha_alphanumeric"),
                _("captcha_arithmetic"),
                _("captcha_slide"),
                _("captcha_click"),
            ]
        )
        captcha_map = {"": 0, "digit": 1, "math": 2, "slide": 3, "click": 4}
        self.captcha_combo.setCurrentIndex(captcha_map.get(self._rule.get("captcha", ""), 0))
        form.addRow(_("label_captcha_type"), self.captcha_combo)

        layout.addLayout(form)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        btn_ok = BaseButton(_("btn_ok"), kind="primary")
        btn_ok.clicked.connect(self._on_accept)
        btn_layout.addWidget(btn_ok)
        btn_cancel = BaseButton(_("btn_cancel"), kind="ghost")
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)

    # ── 校验并接受 ──

    def _on_accept(self) -> None:
        """校验规则名不为空后接受对话框。"""
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, _("title_hint"), _("msg_enter_rule_name"))
            return
        self.accept()

    # ── 获取规则数据 ──

    def get_rule(self) -> dict[str, Any]:
        """从表单控件收集规则数据并返回字典。"""
        captcha_map = {0: "", 1: "digit", 2: "math", 3: "slide", 4: "click"}
        return {
            "name": self.name_edit.text().strip(),
            "type": self.type_combo.currentText(),
            "url": self.url_edit.text().strip(),
            "xpath": self.xpath_edit.text().strip(),
            "regex": self.regex_edit.text().strip(),
            "captcha": captcha_map.get(self.captcha_combo.currentIndex(), ""),
        }
