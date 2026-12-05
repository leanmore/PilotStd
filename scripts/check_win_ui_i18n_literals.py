#!/usr/bin/env python3
"""G-061: Win UI i18n 文案门禁（AST）——`pilotstd/ui/**` 不得残留未翻译中文文案。

## 起因

2026-12-04 Win 硬编码数据审计（`docs/plans/2026-12-04-win-hardcoded-data-analysis.md`
§三-C）实测：`pilotstd/ui/**` 有 **72 处 UI 上下文中文串 / 25 文件** 未走 `_()/tr()`，
zh_TW / en 切换后仍显示简体中文。既有 G-047 只做"Python 侧围栏 + 全库基线"，
UI 文案被埋在大基线里无法逐项收紧；本门禁把 **UI 层收紧为 0 违规**，
使新增漏网文案在提交时即被拦截。

## 判定口径（AST，禁止行级正则）

扫描 `pilotstd/ui/**/*.py` 的 `ast.Constant(str)`，含 CJK 统一表意文字即候选，
再按下列规则排除（与 G-047 / G-040 的既有约定一致）：

1. **docstring**：模块/类/函数首个表达式，以及**属性 docstring**（仅作为说明的
   裸字符串表达式，如紧跟在常量赋值后的三引号说明）——G-012 强制中文注释/docstring，
   排除它们是门禁的自我一致性要求；
2. **日志调用实参**：`logger.*` / `log.*` / `logr.*` 等 logging 方法的实参——
   日志按既有边界保留中文（`docs/onboarding/08-known-boundaries.md`）；
3. **`# i18n-allow` 行内豁免**：本行或上一行含标记（用于业务数据键、日志标签、
   非 UI 诊断等**逐行说明理由**的例外）；
4. **已被翻译包裹**：字符串是 `_()/tr()/t()/gettext()/ngettext()/translate()` 的实参；
5. **基线文件豁免**：`scripts/win_ui_i18n_baseline.json` 的 `exempt_files`
   （仅限"整文件非 UI 文案"的数据/诊断模块，必须附理由；不用于放过 UI 文案）。

## 用法

    python scripts/check_win_ui_i18n_literals.py            # 校验（CI/门禁）
    python scripts/check_win_ui_i18n_literals.py --check    # 同上，显式模式
    python scripts/check_win_ui_i18n_literals.py --report   # 只报告不判失败（盘点）
    python scripts/check_win_ui_i18n_literals.py <文件|目录> ...  # 本地排查局部目标

退出码：0 = 通过；1 = 存在违规；2 = 扫描根缺失 / 基线不可解析 / 待扫文件语法错误。

关联测试：`tests/test_check_win_ui_i18n_literals.py`
关联文档：`docs/governance/gates.md`（G-061）、`docs/architecture/modules/ui.md`。
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

# Windows 控制台默认编码无法输出中文，统一改 UTF-8
if isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
UI_ROOT = PROJECT_ROOT / "pilotstd" / "ui"
DEFAULT_BASELINE = PROJECT_ROOT / "scripts" / "win_ui_i18n_baseline.json"

# 中日韩统一表意文字（含扩展 A 与兼容区）；不含日文假名/韩文，避免误判
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

# 行内豁免标记（本行或上一行出现即跳过该字符串）
ALLOW_MARKER = "i18n-allow"

# 翻译调用名（`_` 是既有 UI 侧 API，`tr` 是别名）
TRANSLATION_FUNCS = frozenset({"_", "tr", "t", "gettext", "ngettext", "translate"})

# logging 方法名：调用者基名含 log（logger/log/logr/_logger）时视为日志调用
LOG_METHODS = frozenset({"debug", "info", "warning", "warn", "error", "exception", "critical", "log"})

SNIPPET_MAX = 80


@dataclass
class Violation:
    """单条违规：文件、行、列、源码片段。"""

    file: str
    line: int
    col: int
    snippet: str

    def render(self) -> str:
        return f"{self.file}:{self.line}:{self.col + 1}: {self.snippet}"


def _is_translation_call(call: ast.Call) -> bool:
    """判断调用是否为翻译入口（`_` / `tr` / `t` / gettext / ngettext / translate）。"""
    fn = call.func
    name = ""
    if isinstance(fn, ast.Name):
        name = fn.id
    elif isinstance(fn, ast.Attribute):
        name = fn.attr
    return name in TRANSLATION_FUNCS


def _is_logging_call(call: ast.Call) -> bool:
    """判断调用是否为 logger 方法（logger.info / log.debug / logr.warning ...）。"""
    fn = call.func
    if not isinstance(fn, ast.Attribute):
        return False
    if fn.attr not in LOG_METHODS:
        return False
    base = fn.value
    if isinstance(base, ast.Name):
        return "log" in base.id.lower()
    if isinstance(base, ast.Attribute):
        return "log" in base.attr.lower() or "log" in _dotted_name(base).lower()
    return False


def _dotted_name(node: ast.AST) -> str:
    """把 Name/Attribute 链还原为点号路径（用于判断日志调用基名）。"""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _docstring_ids(tree: ast.AST) -> set[int]:
    """收集模块/类/函数 docstring 的 Constant 节点 id。"""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                value = body[0].value.value
                if isinstance(value, str):
                    ids.add(id(body[0].value))
    return ids


def _line_has_allow(lines: list[str], lineno: int) -> bool:
    """本行或上一行含 `i18n-allow` 即豁免（1-based lineno）。"""
    if 1 <= lineno <= len(lines) and ALLOW_MARKER in lines[lineno - 1]:
        return True
    return lineno >= 2 and ALLOW_MARKER in lines[lineno - 2]


def _enclosing_calls(node: ast.Constant, parents: dict[int, ast.AST]) -> list[ast.Call]:
    """从字面量向上找所有把它当实参（位置/关键字）的 Call。"""
    calls: list[ast.Call] = []
    current: ast.AST = node
    while id(current) in parents:
        parent = parents[id(current)]
        if isinstance(parent, ast.Call) and any(arg is current for arg in parent.args):
            calls.append(parent)
        if isinstance(parent, ast.Call):
            for keyword in parent.keywords:
                if keyword.value is current:
                    calls.append(parent)
        current = parent
    return calls


def _load_baseline(path: Path) -> dict[str, str]:
    """读取基线；返回 {相对路径: 豁免理由}。文件缺失按空基线处理（不豁免任何文件）。"""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"基线不可解析: {path}: {exc}") from exc
    exempt = data.get("exempt_files", {})
    if not isinstance(exempt, dict):
        raise ValueError(f"基线格式错误（exempt_files 必须为对象）: {path}")
    return {str(k): str(v) for k, v in exempt.items()}


def find_violations(rel_path: str, source: str) -> list[Violation]:
    """解析单个文件并返回未翻译中文文案（不处理文件级豁免）。"""
    tree = ast.parse(source)
    docstrings = _docstring_ids(tree)
    lines = source.splitlines()
    parents: dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[id(child)] = node

    # 裸字符串表达式（属性 docstring）："""说明。""" 单独成句，非 UI 文案
    bare_expr_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            bare_expr_ids.add(id(node.value))

    results: list[Violation] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        if not CJK_RE.search(node.value):
            continue
        if id(node) in docstrings or id(node) in bare_expr_ids:
            continue
        if _line_has_allow(lines, node.lineno):
            continue
        calls = _enclosing_calls(node, parents)
        if any(_is_translation_call(call) or _is_logging_call(call) for call in calls):
            continue
        snippet = lines[node.lineno - 1].strip() if 0 < node.lineno <= len(lines) else node.value
        results.append(
            Violation(
                file=rel_path,
                line=node.lineno,
                col=node.col_offset,
                snippet=snippet[:SNIPPET_MAX],
            )
        )
    return results


def collect_files(targets: list[str] | None) -> list[Path]:
    """收集待扫描 .py 文件；无显式目标时扫描 UI_ROOT 全量。"""
    if not targets:
        if not UI_ROOT.is_dir():
            raise FileNotFoundError(f"扫描根不存在: {UI_ROOT}")
        return sorted(p for p in UI_ROOT.rglob("*.py") if "__pycache__" not in p.parts)
    files: list[Path] = []
    for raw in targets:
        path = Path(raw)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        if path.is_dir():
            files.extend(sorted(p for p in path.rglob("*.py") if "__pycache__" not in p.parts))
        elif path.is_file():
            files.append(path)
        else:
            raise FileNotFoundError(f"扫描目标不存在: {path}")
    return files


def scan(files: list[Path], exempt_files: dict[str, str]) -> tuple[list[Violation], int, int]:
    """扫描文件；返回 (违规列表, 扫描文件数, 豁免文件数)。"""
    violations: list[Violation] = []
    exempt_hits = 0
    for path in files:
        rel = path.relative_to(PROJECT_ROOT).as_posix() if path.is_relative_to(PROJECT_ROOT) else str(path)
        if rel in exempt_files:
            exempt_hits += 1
            continue
        try:
            source = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"读取失败: {path}: {exc}") from exc
        try:
            violations.extend(find_violations(rel, source))
        except SyntaxError as exc:
            raise SyntaxError(f"{rel} 语法错误: {exc}") from exc
    return violations, len(files), exempt_hits


def main(argv: list[str] | None = None) -> int:
    """命令行入口：解析参数并执行扫描，返回进程退出码（0/1/2）。"""
    parser = argparse.ArgumentParser(description="G-061 Win UI i18n 文案门禁")
    parser.add_argument("targets", nargs="*", help="可选：局部扫描的文件/目录（默认 pilotstd/ui）")
    parser.add_argument("--check", action="store_true", help="校验模式（默认即校验）")
    parser.add_argument("--report", action="store_true", help="只报告，不判失败")
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE), help="基线路径")
    args = parser.parse_args(argv)

    try:
        exempt_files = _load_baseline(Path(args.baseline))
        files = collect_files(args.targets)
        violations, scanned, exempt_hits = scan(files, exempt_files)
    except FileNotFoundError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 2
    except SyntaxError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 2

    print(f"[INFO] G-061 Win UI i18n：扫描 {scanned} 个文件（整文件豁免 {exempt_hits}），违规 {len(violations)} 处")
    for violation in violations:
        print(f"  {violation.render()}")
    if violations and not args.report:
        print(
            "[HINT] UI 文案请走 _()/tr() 三语键；日志/业务数据键等非 UI 文案请在该行或上一行加 `# i18n-allow: 理由`。",
            file=sys.stderr,
        )
        print(f"[FAIL] 发现 {len(violations)} 处未翻译的 UI 中文文案", file=sys.stderr)
        return 1
    print("[PASS] pilotstd/ui 无未翻译中文文案" if not violations else "[REPORT] 仅报告，不判失败")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
