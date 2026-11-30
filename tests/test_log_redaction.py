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


def _is_redacted(node: ast.AST) -> bool:
    """`redact_secrets(...)` 的返回值是**已脱敏文本**，记日志不算泄露。

    N-05（2026-12-01）把四家渠道的应用日志统一改为 `logger.warning(..., redact_secrets(str(e)))`
    ——函数名本身含 `secret` 关键字会被本静态扫描误判；而它正是项目的掩码 SSOT
    （`pilotstd/core/notification/_redact.py`），参数保证已掩凭据本体后才会返回。
    这里只放行**对该函数的直接调用**，不放过任何裸值。
    """
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "redact_secrets"
    )


def _dangerous(arg, text: str) -> bool:
    if _is_static_i18n(arg) or _is_redacted(arg):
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
