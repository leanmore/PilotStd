"""PR2：retire/AST 删除门禁（按 ast.Call + 文件+函数白名单）。

允许：pilotstd/core/retire.py、迁移脚本、测试固件（不在扫描范围）、scripts/ops 运维脚本
（不在扫描范围）；业务代码裸 os.remove/os.unlink/shutil.move/shutil.rmtree 或
execute 常量 DELETE FROM 必须显式登记“文件+函数+理由”，否则 red。
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_ROOTS = ("pilotstd", "docker")
WHITELIST_PATH = Path(__file__).with_name("retire_ast_whitelist.json")
TARGETS = {"os.remove", "os.unlink", "shutil.move", "shutil.rmtree", "Path.unlink", "Path.rmdir"}


def _callee(node: ast.Call) -> str:
    # 只识别 `模块.函数` 形式；复杂表达式不猜。
    func = node.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return f"{func.value.id}.{func.attr}"
    return ""


def _load_whitelist() -> dict[tuple[str, str], str]:
    """加载“文件+函数+理由”白名单；缺理由直接拒绝启动。"""
    # 理由为空视为配置错误，不允许“静默豁免”。
    data = json.loads(WHITELIST_PATH.read_text(encoding="utf-8"))
    result: dict[tuple[str, str], str] = {}
    for entry in data.get("entries") or []:
        file = str(entry.get("file") or "").replace("\\", "/")
        func = str(entry.get("function") or "")
        reason = str(entry.get("reason") or "").strip()
        if not file or not func or not reason:
            raise SystemExit(f"白名单条目缺 file/function/reason: {entry!r}")
        result[(file, func)] = reason
    return result


def _is_sql_delete(node: ast.Call) -> bool:
    """只看 execute/executemany 的常量 SQL 参数，避免把普通文档字符串当删除。"""
    if not isinstance(node.func, ast.Attribute) or node.func.attr not in {"execute", "executemany"}:
        return False
    for arg in node.args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            if "DELETE FROM" in arg.value.upper():
                return True
    return False


def _scan_file(path: Path, whitelist: dict[tuple[str, str], str]) -> list[dict[str, object]]:
    """AST 扫描单文件；按调用所在函数匹配白名单。"""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError as exc:
        return [{"file": str(path), "function": "<syntax>", "line": exc.lineno or 0, "kind": "syntax"}]
    violations: list[dict[str, object]] = []
    rel = path.relative_to(ROOT).as_posix()

    def walk(node: ast.AST, func: str) -> None:
        """递归遍历，进入函数定义时更新当前函数名。"""
        # 函数名用于白名单键；嵌套函数以最近一层为准。
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            func = node.name
        if isinstance(node, ast.Call):
            kind = _callee(node) if _callee(node) in TARGETS else ("SQL DELETE" if _is_sql_delete(node) else "")
            if kind and (rel, func) not in whitelist:
                violations.append({"file": rel, "function": func, "line": node.lineno, "kind": kind})
        for child in ast.iter_child_nodes(node):
            walk(child, func)

    walk(tree, "<module>")
    return violations


def main() -> int:
    """门禁入口：有任何未登记违规即 exit 1。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true", help="只打印白名单")
    args = parser.parse_args()
    whitelist = _load_whitelist()
    if args.list:
        for (file, func), reason in sorted(whitelist.items()):
            print(f"{file}::{func}\t{reason}")
        return 0
    violations: list[dict[str, object]] = []
    for top in SCAN_ROOTS:
        for path in (ROOT / top).rglob("*.py"):
            if "__pycache__" in path.parts or "templates" in path.parts:
                continue
            violations.extend(_scan_file(path, whitelist))
    for item in violations:
        print(f"{item['file']}::{item['function']}:{item['line']} [{item['kind']}]")
    print(f"whitelist={len(whitelist)} violations={len(violations)}")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())

# 说明：本门禁只解析 AST，不做全文 grep；白名单按文件+函数精确匹配。
# 允许范围：retire 原语、迁移脚本、测试固件、scripts/ops 显式运维脚本；业务代码必须登记理由。
