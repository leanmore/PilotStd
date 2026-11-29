"""E1：日志不得输出密码/Token/API Key/Webhook 的值（静态文案允许）。

2026-11-29 密钥治理扩展：扫描范围从 `docker/api` 扩到配置/通知核心层
（`pilotstd/core/config`、`pilotstd/core/notification`、`pilotstd/manager`）——
密钥迁移/掩码/渠道凭证的核心实现都在这里，只扫 API 层会漏掉真正的落点。
"""

import ast
from pathlib import Path

ROOTS = [
    Path("docker/api"),
    Path("docker/auth.py"),
    Path("pilotstd/announcement"),
    Path("pilotstd/core/config"),
    Path("pilotstd/core/notification"),
    Path("pilotstd/manager"),
]
KEYWORDS = ("password", "token", "secret", "api_key", "apikey", "webhook", "authorization")


def _is_static_i18n(node: ast.AST) -> bool:
    """`t("静态键")` / `t("静态键").format(...)` 是文案，不是敏感值。"""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    # t("...") 形式
    if isinstance(func, ast.Name) and func.id == "t":
        return all(isinstance(a, ast.Constant) for a in node.args)
    # t("...").format(...) 形式
    if isinstance(func, ast.Attribute) and func.attr == "format":
        return _is_static_i18n(func.value)
    return False


def _dangerous(arg, text: str) -> bool:
    if _is_static_i18n(arg):
        return False
    snippet = (ast.get_source_segment(text, arg) or "").lower()
    if not any(k in snippet for k in KEYWORDS):
        return False
    # 纯静态文案（不含插值/变量）不算泄露
    return not isinstance(arg, ast.Constant)


def test_no_sensitive_values_in_logs():
    hits = []
    for root in ROOTS:
        paths = [root] if root.is_file() else list(root.rglob("*.py"))
        for p in paths:
            text = p.read_text(encoding="utf-8")
            tree = ast.parse(text)
            for n in ast.walk(tree):
                if isinstance(n, ast.Call):
                    is_log = isinstance(n.func, ast.Attribute) and n.func.attr in {
                        "debug", "info", "warning", "error", "exception", "critical"
                    }
                    is_print = isinstance(n.func, ast.Name) and n.func.id == "print"
                    if not (is_log or is_print):
                        continue
                    for a in n.args:
                        if _dangerous(a, text):
                            hits.append(f"{p}:{n.lineno}")
    assert hits == [], f"疑似敏感日志：{hits}"
