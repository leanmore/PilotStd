#!/usr/bin/env python3
"""G-062：门禁「只读源码」硬规则门禁——禁止门禁在运行期 import 被测业务代码。

## 背景（2026-12 第二次同类病后规矩化）

已发生两次：G-059 能力书门禁 `import pilotstd.query.adapters` 在 CI `repo-compliance`
作业缺 `httpx` → 假红；i18n 完整性测试 import UI 缺 `PyQt6` → 后端 CI 假红。病根相同：
**门禁/门禁测试在运行期 import 被测业务代码**，于是「被检代码的依赖环境」变成门禁的前置条件。
本门禁把规矩机械化：门禁脚本一律 AST/文本解析，禁止运行期 import 被测代码。

## 判定口径

扫描集合：`scripts/check_*.py` 与 `scripts/ops/check_*.py`（存在时）。逐文件 AST：

1. **直接 import（违规）**：任意位置（模块级 / 函数级 / try 内）出现
   `import pilotstd…`、`from pilotstd…`、`import docker…`、`from docker…`。
2. **间接加载（保守判定）**：`importlib.import_module(...)`、`__import__(...)`、
   `runpy.run_path/run_module(...)`、`exec(...)`、`eval(...)`：
   - 仅有「字符串字面量常量实参」且拼起来不含 `pilotstd` / `docker` → 放行
     （明显常量且非业务路径，如 `exec("1 + 1")`）；
   - 其余（变量 / f-string / 表达式 / 无实参 / 常量里出现业务路径）→ 违规。
   `ast.literal_eval(...)` / `json.loads(...)` **不是** import 机制，不误报。
3. **允许**：`from __future__`、标准库与工具库（`ast` / `json` / `re` / `pathlib` /
   `sqlite3` 只读 schema 或内存回放 / `yaml` 等）。需要业务事实时用 AST 解析源码。

## 例外

无例外清单、无 `noqa` 后门：确需运行期 import 的检查器不是门禁，不得命名
`check_*.py`，也不得接入 `check_all.sh` / CI 门禁入口。新增例外必须先改
`docs/governance/gates.md` 的 G-062 规则并走评审。

## 用法与退出码

```bash
python scripts/check_gate_ast_only.py              # 门禁（--check 等价）
python scripts/check_gate_ast_only.py --root DIR   # 受控测试 / 排障
```

- 0 = 全部门禁只读源码；
- 1 = 存在违规（逐条 `文件:行: 原因`）；
- 2 = 无法判定（扫描根/`scripts/` 缺失、门禁脚本语法错误）。
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUSINESS_ROOTS = {"pilotstd", "docker"}
#: 间接加载入口（按“调用路径”或裸函数名识别）
INDIRECT_LOADERS = {
    "__import__",
    "importlib.import_module",
    "runpy.run_path",
    "runpy.run_module",
    "exec",
    "eval",
}
#: 直接 `from module import name` 形式导入的间接加载器
INDIRECT_LOADER_NAMES = {"import_module", "run_path", "run_module"}


class ScanError(Exception):
    """扫描根不完整 / 门禁脚本无法解析 → 门禁无法判定（exit 2）。"""


def _call_path(func: ast.expr) -> str:
    """把 `a.b.c` 形式的调用目标还原成点分路径；非 Name/Attribute 返回空串。"""
    parts: list[str] = []
    cur: ast.expr = func
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


def _constant_text(call: ast.Call) -> str | None:
    """返回调用实参的拼接文本；任一实参不是字符串字面量则返回 None（视为不可静态判定）。"""
    if call.keywords or not call.args:
        return None
    texts: list[str] = []
    for arg in call.args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            texts.append(arg.value)
        else:
            return None
    return "".join(texts)


def _import_violations(tree: ast.Module) -> list[tuple[int, str]]:
    """直接 import 违规：业务包根 `pilotstd` / `docker` 出现在任意 import 位置。"""
    bad: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in BUSINESS_ROOTS:
                    bad.append((node.lineno, f"运行期 import 被测业务代码 `import {alias.name}`"))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                continue  # 相对导入不可能从 scripts/ 指到 pilotstd/docker
            module = node.module or ""
            if module.split(".")[0] in BUSINESS_ROOTS:
                bad.append((node.lineno, f"运行期 import 被测业务代码 `from {module} import ...`"))
    return bad


def _indirect_violations(tree: ast.Module) -> list[tuple[int, str]]:
    """间接加载违规：importlib/__import__/runpy/exec/eval 加载业务代码（保守判定）。"""
    bad: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        path = _call_path(node.func)
        short = path.rsplit(".", 1)[-1]
        if path not in INDIRECT_LOADERS and short not in INDIRECT_LOADER_NAMES:
            continue
        text = _constant_text(node)
        if text is None:
            bad.append(
                (node.lineno, f"间接加载 `{path or short}(...)` 实参非字符串常量，无法静态判定目标（保守判违规）")
            )
            continue
        if any(root in text for root in BUSINESS_ROOTS):
            bad.append((node.lineno, f"间接加载被测业务代码 `{path or short}({text[:60]!r})`"))
    return bad


def scan_gate_file(path: Path, root: Path) -> list[str]:
    """扫描单个门禁脚本，返回 `文件:行: 原因` 违规行（语法错误向上抛 `ScanError`）。"""
    try:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
    except (OSError, SyntaxError) as exc:
        raise ScanError(f"{_rel(path, root)}: 无法解析（{exc}）") from exc
    violations = [
        f"{_rel(path, root)}:{lineno}: {reason}"
        for lineno, reason in _import_violations(tree) + _indirect_violations(tree)
    ]
    return violations


def _rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def gate_files(root: Path) -> list[Path]:
    """门禁脚本集合：`scripts/check_*.py` + `scripts/ops/check_*.py`（若存在）。"""
    scripts = root / "scripts"
    if not scripts.is_dir():
        raise ScanError(f"扫描根缺少 scripts/ 目录: {root}")
    files = sorted(scripts.glob("check_*.py"))
    files += sorted((scripts / "ops").glob("check_*.py")) if (scripts / "ops").is_dir() else []
    return files


def scan(root: Path) -> tuple[list[str], list[str], int]:
    """扫描全部门禁脚本，返回 (违规, 扫描错误, 文件数)。"""
    files = gate_files(root)
    violations: list[str] = []
    errors: list[str] = []
    for path in files:
        try:
            violations.extend(scan_gate_file(path, root))
        except ScanError as exc:
            errors.append(str(exc))
    return violations, errors, len(files)


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：违规 exit 1、无法判定 exit 2、全绿 exit 0。"""
    parser = argparse.ArgumentParser(
        description="G-062 门禁只读源码硬规则（禁止运行期 import 被测业务代码）"
    )
    parser.add_argument("--check", action="store_true", help="门禁模式（默认；保留参数兼容）")
    parser.add_argument("--root", type=Path, default=ROOT, help="扫描根（默认仓库根，受控测试用）")
    args = parser.parse_args(argv)

    try:
        violations, errors, file_count = scan(args.root)
    except ScanError as exc:
        print(f"[FAIL] G-062 无法判定: {exc}", file=sys.stderr)
        return 2

    if errors:
        print(f"[FAIL] G-062 无法判定：{len(errors)} 个门禁脚本解析失败", file=sys.stderr)
        for item in errors:
            print(f"  - {item}", file=sys.stderr)
        return 2
    if violations:
        print(f"[FAIL] G-062 门禁只读源码违规：{len(violations)} 处", file=sys.stderr)
        for item in violations:
            print(f"  - {item}", file=sys.stderr)
        print(
            "\n修复：门禁改为 AST/文本解析被测代码（见 docs/governance/gates.md「门禁依赖边界」）；"
            "禁止 import pilotstd/docker 或其运行期加载。",
            file=sys.stderr,
        )
        return 1

    print(f"[PASS] G-062 门禁只读源码：{file_count} 个门禁脚本均未在运行期 import 被测业务代码")
    return 0


if __name__ == "__main__":
    sys.exit(main())
