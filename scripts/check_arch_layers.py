#!/usr/bin/env python3
"""边界门禁：Core / Desktop(UI+platform) / Server(docker) 的 import 方向检查（B0.5 V6）。

架构依据：`docs/plans/2026-12-02-architecture-layer-matrix.md` §六「边界门禁草案」。

规则（依赖方向只能"外壳 → Core"，Core 反向依赖即越界）：
- Core（`pilotstd/{core,manager,query,...}`，完整清单见 `CORE_PACKAGES`）：
  禁止 `PyQt6` / `PySide6` / `fastapi` / `starlette` / `docker` / `pilotstd.ui` /
  `pilotstd.platform`；
- Desktop-UI（`pilotstd/ui`）与 Desktop-platform（`pilotstd/platform`）：
  禁止 `docker` / `fastapi` / `starlette`（Qt 允许）；
- Server（`docker/**`）：允许 import `pilotstd.*`（不检查）。

基线豁免：`BASELINE_EXEMPTIONS` 只登记"已定位、归后续批次修复"的既有越界；**基线不得长期
存活**——当某条豁免在代码中不再出现时本门禁会 FAIL，提示删除该条（修复后清空）。

已知边界：本检查基于 AST 的 `import`/`from ... import`，不解析 `importlib.import_module("...")`
这类动态导入（动态导入由代码评审兜底）；相对导入（`from ...platform import`）在 Core 中同样
会解析为绝对模块名并被识别。

用法：
    python scripts/check_arch_layers.py            # 门禁判定（CI/本地）
    python scripts/check_arch_layers.py --list     # 只打印豁免清单
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path
from typing import Iterator, NamedTuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Core 层包目录（与架构矩阵 §二"归属模块"一致）
CORE_PACKAGES: tuple[str, ...] = (
    "core",
    "manager",
    "query",
    "download",
    "scan",
    "announcement",
    "announce",
    "organizer",
    "pipeline",
    "quality",
    "services",
    "task",
    "tasks",
    "monitor",
    "i18n",
    "constants",
    "legal",
    "llm",
    "compliance",
    "archive_pdf",
)

# 各层禁止的顶层模块前缀：命中 "xxx" 或 "xxx.yyy" 均算违规
CORE_FORBIDDEN: tuple[str, ...] = (
    "PyQt6",
    "PySide6",
    "fastapi",
    "starlette",
    "docker",
    "pilotstd.ui",
    "pilotstd.platform",
)
UI_FORBIDDEN: tuple[str, ...] = ("docker", "fastapi", "starlette")
PLATFORM_FORBIDDEN: tuple[str, ...] = ("docker", "fastapi", "starlette")

# 基线豁免：(仓库相对路径 POSIX 形式, 顶层模块) -> 理由
# 要求：每条必须写明"归属批次 + 修复方式"，且修复后必须删除（stale 会 FAIL）。
# 2026-12-02（v0.252.0）：V2（query/defense_probe_report.py → docker.manager）已由 B0.6
# 改为 manager_provider 注入，豁免已删除，基线**清空**——此后任何新越界都直接阻断。
BASELINE_EXEMPTIONS: dict[tuple[str, str], str] = {}


class Violation(NamedTuple):
    """一条越界记录：文件/行号/模块/所属层/禁止原因。"""

    path: str
    lineno: int
    module: str
    layer: str
    reason: str

    def render(self) -> str:
        """人类可读格式（CI 日志直接可定位）。"""
        return f"[{self.layer}] {self.path}:{self.lineno}: import {self.module}（禁止：{self.reason}）"


def _iter_imports(path: Path, root: Path = PROJECT_ROOT) -> Iterator[tuple[int, str]]:
    """解析文件，产出 (行号, 被导入的绝对模块名)；相对导入按包名还原。"""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    package = _package_of(path, root)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            module = _resolve_from(node, package)
            if module:
                yield node.lineno, module


def _package_of(path: Path, root: Path = PROJECT_ROOT) -> str:
    """推算文件所属包名（用于解析 from ... import 的相对层级）。"""
    try:
        rel = path.resolve().relative_to(root)
    except ValueError as e:
        # 扫描根外文件无法推导包名（正常扫描路径不会出现）：留痕后按绝对导入处理
        print(f"[WARN] 无法推导包名（文件不在扫描根内）: {path} ({e})", file=sys.stderr)
        return ""
    return ".".join(rel.with_suffix("").parts[:-1])


def _resolve_from(node: ast.ImportFrom, package: str) -> str:
    """把 `from .` / `from ..x import` 还原为绝对模块名；绝对导入原样返回。"""
    if not node.level:
        return node.module or ""
    bits = package.split(".") if package else []
    # level=1 表示当前包；level=2 再向上一层
    keep = len(bits) - (node.level - 1)
    if keep <= 0:
        return node.module or ""
    base = ".".join(bits[:keep])
    return f"{base}.{node.module}" if node.module else base


def _matches(module: str, forbidden: str) -> bool:
    """模块名是否命中禁止前缀（精确匹配或点分前缀）。"""
    return module == forbidden or module.startswith(forbidden + ".")


def _layer_targets(root: Path) -> Iterator[tuple[str, tuple[str, ...], Path]]:
    """产出 (层名, 禁止表, 目录)：Core 多包、UI、platform 三组。"""
    for pkg in CORE_PACKAGES:
        directory = root / "pilotstd" / pkg
        if directory.is_dir():
            yield "core", CORE_FORBIDDEN, directory
    ui_dir = root / "pilotstd" / "ui"
    if ui_dir.is_dir():
        yield "ui", UI_FORBIDDEN, ui_dir
    platform_dir = root / "pilotstd" / "platform"
    if platform_dir.is_dir():
        yield "platform", PLATFORM_FORBIDDEN, platform_dir


def scan(root: Path = PROJECT_ROOT) -> list[Violation]:
    """扫描全部层目录，返回越界列表（未做基线过滤；顺序稳定便于断言）。"""
    violations: list[Violation] = []
    for layer, forbidden, directory in _layer_targets(root):
        for path in sorted(directory.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            try:
                imports = list(_iter_imports(path, root))
            except (SyntaxError, UnicodeDecodeError, OSError) as e:
                print(f"[WARN] 跳过无法解析的文件 {path}: {e}", file=sys.stderr)
                continue
            rel = path.resolve().relative_to(root).as_posix()
            for lineno, module in imports:
                hit = next((f for f in forbidden if _matches(module, f)), None)
                if hit is not None:
                    violations.append(Violation(rel, lineno, module, layer, hit))
    return violations


def _split_baseline(
    violations: list[Violation],
) -> tuple[list[Violation], list[Violation], list[tuple[str, str]]]:
    """按基线拆分：(未豁免违规, 已豁免违规, 已失效豁免键)。"""
    active: list[Violation] = []
    exempted: list[Violation] = []
    hit_keys: set[tuple[str, str]] = set()
    for item in violations:
        matched = next(
            (
                (key, reason)
                for key, reason in BASELINE_EXEMPTIONS.items()
                if key[0] == item.path and _matches(item.module, key[1])
            ),
            None,
        )
        if matched is None:
            active.append(item)
            continue
        exempted.append(item)
        hit_keys.add(matched[0])
    stale = sorted(set(BASELINE_EXEMPTIONS) - hit_keys)
    return active, exempted, stale


def main(argv: list[str] | None = None) -> int:
    """入口：扫描 → 输出违规/豁免/失效基线；存在未豁免违规或失效基线即 FAIL。"""
    parser = argparse.ArgumentParser(description="PilotStd 架构层 import 边界门禁")
    parser.add_argument("--list", action="store_true", help="仅打印基线豁免清单")
    args = parser.parse_args(argv)

    if args.list:
        for (path, module), reason in sorted(BASELINE_EXEMPTIONS.items()):
            print(f"{path}: {module} — {reason}")
        return 0

    violations = scan(PROJECT_ROOT)
    active, exempted, stale = _split_baseline(violations)

    print("=" * 64)
    print("架构层边界门禁（Core / Desktop / Server import 方向）")
    print("=" * 64)
    print(f"  扫描越界: {len(violations)}   已豁免: {len(exempted)}   未豁免: {len(active)}")
    for item in exempted:
        print(f"  [BASELINE] {item.render()}")
    for item in active:
        print(f"  [VIOLATION] {item.render()}")
    for path, module in stale:
        print(f"  [STALE] 豁免已失效，请从 BASELINE_EXEMPTIONS 删除: {path}: {module}")

    if active or stale:
        print()
        print("FAIL: 存在架构越界或失效基线；修复方式见 docs/plans/2026-12-02-architecture-layer-matrix.md §六。")
        return 1
    print()
    print("PASS: 未发现未豁免的架构越界。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
