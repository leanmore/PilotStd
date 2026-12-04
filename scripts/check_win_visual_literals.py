#!/usr/bin/env python3
"""G-058 Win 视觉字面量门禁：`pilotstd/ui/**` 与 `main.py` 不得写死颜色字面量。

## 背景（2026-12-04，v0.263.0 视觉令牌收口 A1~A3）

Win 端视觉令牌此前有两个第二色源：

1. `pilotstd/ui/themes.py` 手写 QSS 配色（4 主题 × 20 键，76 hex / 4 rgba）；
2. 约 22 处控件内联样式写死 hex（状态色、横幅、提示、进度条…）。

本批已把配色收敛到「Web 真相源 → `scripts/gen_win_tokens.py` → `tokens_generated.py`
→ `themes.py` / `theme_tokens.py`」单链。本门禁防止回潮：**只要还能写 hex/rgba，
下一个人就会再把第二色源写回来**。

## 判定口径

- 扫描范围：`pilotstd/ui/**/*.py` + `main.py`（Qt 控件的全部落点）；
- 命中：字符串常量里的 `#rgb` / `#rrggbb` / `#rrggbbaa`、`rgb(...)` / `rgba(...)`、`hsl(...)`；
- **忽略**：注释（AST 里不存在）、docstring（函数/类/模块首条字符串）、以及允许清单文件；
- 允许清单：仅 `pilotstd/ui/tokens_generated.py`（生成产物，颜色字面量是它的正当内容）。
  其它文件确需颜色时必须走 `theme_tokens` 的语义令牌，不得加白名单。

## 用法

```bash
python scripts/check_win_visual_literals.py                 # 检查（check_all --fast / CI）
python scripts/check_win_visual_literals.py --root <dir>    # 受控测试用（扫指定目录）
```

退出码：0 = 通过；1 = 有违规（逐条打印 文件:行: 字面量）；2 = 扫描根不存在。
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: 扫描目标（相对仓库根的路径；文件或目录）
SCAN_TARGETS: tuple[str, ...] = ("pilotstd/ui", "main.py")

#: 允许清单：只有生成产物可含颜色字面量（内容由 Web 令牌生成，非手写）
ALLOWLIST_FILES: frozenset[str] = frozenset({"pilotstd/ui/tokens_generated.py"})

#: 颜色字面量模式（hex / rgb(a) / hsl(a)）
COLOR_LITERAL = re.compile(
    r"#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3,4}\b|\brgba?\s*\(|\bhsla?\s*\(",
)


@dataclass(frozen=True)
class Finding:
    """一条命中：相对路径 + 行号 + 字面量 + 所在符号（便于定位）。"""

    file: str
    line: int
    literal: str
    symbol: str


def _iter_py_files(target: Path) -> list[Path]:
    """目标文件 → 文件列表；目录 → 递归 *.py（跳过 __pycache__）。"""
    if target.is_file():
        return [target]
    files = [p for p in sorted(target.rglob("*.py")) if "__pycache__" not in p.parts]
    return files


def _docstring_nodes(tree: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> set[int]:
    """返回 docstring 常量节点的 id 集合（模块/类/函数首条 Expr 字符串）。"""
    body = getattr(tree, "body", [])
    if not body:
        return set()
    first = body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return {id(first.value)}
    return set()


def scan_file(path: Path, rel: str) -> list[Finding]:
    """扫描单个 Python 文件；语法错误向上抛（调用方转成违规，不静默跳过）。"""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel)
    docstrings: set[int] = set()

    parents: dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[id(child)] = node
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            docstrings |= _docstring_nodes(node)

    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in docstrings:
            continue
        matches = COLOR_LITERAL.findall(node.value)
        if not matches:
            continue
        symbol = _enclosing_symbol(node, parents)
        for literal in matches:
            findings.append(Finding(rel, getattr(node, "lineno", 0), literal, symbol))
    return findings


def _enclosing_symbol(node: ast.AST, parents: dict[int, ast.AST]) -> str:
    """向上找最近的函数/类名（只用于报告可读性）。"""
    current: ast.AST | None = node
    names: list[str] = []
    while current is not None:
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(current.name)
            if len(names) >= 2:
                break
        current = parents.get(id(current))
    return ".".join(reversed(names))


def collect(root: Path) -> tuple[list[Finding], list[str]]:
    """扫描全部目标，返回 (命中, 解析失败文件)。"""
    findings: list[Finding] = []
    unparsable: list[str] = []
    for target_name in SCAN_TARGETS:
        target = root / target_name
        if not target.exists():
            unparsable.append(f"{target_name}（扫描目标不存在）")
            continue
        for path in _iter_py_files(target):
            rel = path.relative_to(root).as_posix()
            if rel in ALLOWLIST_FILES:
                continue
            try:
                findings.extend(scan_file(path, rel))
            except SyntaxError as exc:
                unparsable.append(f"{rel}:{exc.lineno} 语法错误，无法验证")
    return findings, unparsable


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：逐条打印违规并返回退出码。"""
    parser = argparse.ArgumentParser(description="G-058 Win 视觉字面量门禁")
    parser.add_argument("--root", type=Path, default=ROOT, help="扫描根（默认仓库根，受控测试可替换）")
    args = parser.parse_args(argv)

    if not args.root.is_dir():
        print(f"[FAIL] 扫描根不存在: {args.root}", file=sys.stderr)
        return 2

    findings, unparsable = collect(args.root)
    if unparsable:
        print("[FAIL] 无法完成扫描：", file=sys.stderr)
        for line in unparsable:
            print(f"  - {line}", file=sys.stderr)
        return 1
    if findings:
        print(f"[FAIL] G-058 Win 视觉字面量门禁：{len(findings)} 处硬编码颜色", file=sys.stderr)
        for item in sorted(findings, key=lambda f: (f.file, f.line)):
            symbol = f" [{item.symbol}]" if item.symbol else ""
            print(f"  {item.file}:{item.line}  {item.literal}{symbol}", file=sys.stderr)
        print(
            "\n改用语义令牌：控件/处理器从 `pilotstd/ui/theme_tokens.py` 取色"
            "（`qss_color` / `qss_foreground` / `qss_badge` / `token_color`），"
            "全局 QSS 配色改 `web/src/config/themes.ts` 后跑 `python scripts/gen_win_tokens.py`。",
            file=sys.stderr,
        )
        return 1

    print(
        f"[PASS] G-058 Win 视觉字面量门禁（扫描 {', '.join(SCAN_TARGETS)}；"
        f"允许清单 {len(ALLOWLIST_FILES)} 个生成产物；A=0）"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
