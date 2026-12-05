"""i18n 键完整性守卫（2026-11-25，方向 C 第四轮深扫）。

背景：`pilotstd.i18n.t()` 缺键时**返回键名本身**（fail-loud），
所以「生产代码用了某键但词典没有」= 用户界面/通知里出现原始 key。
本轮实测发现 `notification.channel.wechat.token_failed` 三语全缺（用户可见 bug），
并为 zh_TW 补齐 83 个 GUI 文案。本测试锁死这一类问题：
生产代码里所有字面量 `t("...")` 键，必须在 **三个词典** 中都存在。
"""

from __future__ import annotations

import ast
import json
import os

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
I18N_DIR = os.path.join(REPO_ROOT, "pilotstd", "i18n")
LANGS = ("zh_CN.json", "zh_TW.json", "en.json")


def _load(lang: str) -> set[str]:
    with open(os.path.join(I18N_DIR, lang), encoding="utf-8") as f:
        return set(json.load(f).keys())


def _used_keys() -> dict[str, set[str]]:
    """扫描生产代码里的字面量 `t("...")` / `_("...")` 键。"""
    used: dict[str, set[str]] = {}
    for root in ("pilotstd", "docker"):
        for dirpath, _dirs, names in os.walk(os.path.join(REPO_ROOT, root)):
            if "__pycache__" in dirpath or f"{os.sep}templates{os.sep}" in dirpath:
                continue
            if f"{os.sep}i18n" in dirpath:  # 词典目录自身
                continue
            for name in names:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(dirpath, name)
                rel = os.path.relpath(path, REPO_ROOT).replace("\\", "/")
                try:
                    tree = ast.parse(open(path, encoding="utf-8").read())
                except SyntaxError:
                    continue
                for node in ast.walk(tree):
                    if not isinstance(node, ast.Call):
                        continue
                    fn = node.func
                    fname = fn.id if isinstance(fn, ast.Name) else ""
                    if fname not in ("t", "_"):
                        continue
                    if not node.args:
                        continue
                    arg = node.args[0]
                    if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
                        continue
                    key = arg.value
                    # 只校验「像层级键」的（含点号或下划线全小写），排除普通中文句子
                    if "." in key or (key.isascii() and key.replace("_", "").isalnum()):
                        used.setdefault(key, set()).add(rel)
    return used


@pytest.mark.parametrize("lang", LANGS)
def test_all_used_keys_exist_in_dictionary(lang: str) -> None:
    """生产代码用到的每个 i18n 键都必须在该语言词典中存在（否则显示原始键名）。"""
    dictionary = _load(lang)
    used = _used_keys()
    missing = {k: sorted(v)[:2] for k, v in used.items() if k not in dictionary}
    assert not missing, (
        f"{lang} 缺失 {len(missing)} 个被使用的 i18n 键（t() 会原样返回键名）：\n"
        + "\n".join(f"  - {k}  ← {src}" for k, src in list(missing.items())[:20])
    )


def test_wechat_token_failed_key_present_in_all_languages() -> None:
    """具体回归：本轮修复的 `wechat.token_failed` 三语必须都存在且非键名。"""
    for lang in LANGS:
        dictionary = _load(lang)
        assert "notification.channel.wechat.token_failed" in dictionary, f"{lang} 缺 wechat.token_failed"


def test_zh_tw_has_no_missing_keys_vs_zh_cn() -> None:
    """zh_TW ⊆ zh_CN 的对齐守卫：此前 zh_TW 缺 83 个 GUI 文案（显示原始键名）。"""
    zh_cn = _load("zh_CN.json")
    zh_tw = _load("zh_TW.json")
    missing = sorted(zh_cn - zh_tw)
    assert not missing, f"zh_TW 缺 {len(missing)} 个键：{missing[:20]}"


# ═══════════════════════════════════════════════════════════════════
# Win UI i18n 收口（0.268.0，P1-C）
# ═══════════════════════════════════════════════════════════════════


def _load_map(lang: str) -> dict[str, str]:
    with open(os.path.join(I18N_DIR, lang), encoding="utf-8") as f:
        return json.load(f)


def test_three_languages_have_identical_key_sets() -> None:
    """三语键集必须完全一致（不只是 zh_TW ⊆ zh_CN，en 也不得漏/多）。"""
    zh_cn = _load("zh_CN.json")
    zh_tw = _load("zh_TW.json")
    en = _load("en.json")
    assert zh_cn == zh_tw, f"zh_TW 与 zh_CN 键集不一致：{sorted(zh_cn ^ zh_tw)[:20]}"
    assert zh_cn == en, f"en 与 zh_CN 键集不一致：{sorted(zh_cn ^ en)[:20]}"


def test_all_dictionary_values_are_non_empty() -> None:
    """空值等同用户看到空白（i18n 键存在但没文案），按缺失处理。"""
    for lang in LANGS:
        empty = sorted(k for k, v in _load_map(lang).items() if not str(v).strip())
        assert not empty, f"{lang} 有 {len(empty)} 个空值键：{empty[:20]}"


def _module_dict_keys(path: str, var_name: str) -> list[str]:
    """AST 读取模块级 `var_name = {...}` 的键（不 import 模块，避免后端 CI 缺 PyQt6）。"""
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in tree.body:
        targets = []
        if isinstance(node, ast.Assign):
            targets = [t for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target]
        if any(t.id == var_name for t in targets) and isinstance(node.value, ast.Dict):
            return [k.value for k in node.value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
    raise AssertionError(f"未找到模块级字典 {var_name}: {path}")


def _class_dict_values(path: str, class_name: str, attr_name: str) -> list[str]:
    """AST 读取类属性 `attr_name = {...}` 的 values（不 import 模块）。"""
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                targets = []
                if isinstance(item, ast.Assign):
                    targets = [t for t in item.targets if isinstance(t, ast.Name)]
                elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    targets = [item.target]
                if any(t.id == attr_name for t in targets) and isinstance(item.value, ast.Dict):
                    return [
                        v.value
                        for v in item.value.values
                        if isinstance(v, ast.Constant) and isinstance(v.value, str)
                    ]
    raise AssertionError(f"未找到类属性字典 {class_name}.{attr_name}: {path}")


def test_win_ui_cleanup_keys_present_in_all_languages() -> None:
    """P1-C 新增/动态消费的 UI 键三语齐备（防回归到显示原始键名）。

    覆盖三类：① 配置页/工具栏/对话框静态键；② 经 `_(THEME_OPTIONS 键)` 等
    **动态查表**消费的键（静态 AST 扫描看不到）；③ 查询汇总原因映射键。
    """
    static_keys = [
        "settings.storage.root_placeholder",
        "settings.network.announce_cache_enabled",
        "settings.notification.auto_pause_hint",
        "settings.notification.resume_now",
        "settings.ocr.provider_label",
        "settings.ocr.model_download",
        "menu.tip.import_file",
        "toolbar.tip.query",
        "table.tip.remove_selected",
        "dialog.source_folder",
        "welcome.html",
        "summary.section_title",
    ]
    handlers_dir = os.path.join(REPO_ROOT, "pilotstd", "ui", "core", "handlers")
    theme_keys = _module_dict_keys(os.path.join(handlers_dir, "settings_io_flow_engine.py"), "THEME_OPTIONS")
    icon_keys = _module_dict_keys(os.path.join(handlers_dir, "settings_io_flow_engine.py"), "ICON_OPTIONS")
    status_keys = _class_dict_values(
        os.path.join(handlers_dir, "query_summary_flow_engine.py"),
        "QuerySummaryFlowEngine",
        "STATUS_LABEL_KEYS",
    )
    dynamic_keys = theme_keys + icon_keys + status_keys
    required = static_keys + dynamic_keys
    for lang in LANGS:
        dictionary = _load_map(lang)
        missing = [k for k in required if k not in dictionary]
        assert not missing, f"{lang} 缺 {len(missing)} 个 P1-C 键：{missing[:10]}"
        values = [dictionary[k] for k in required]
        assert all(str(v).strip() for v in values), f"{lang} 存在空值键"
