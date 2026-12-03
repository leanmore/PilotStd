#!/usr/bin/env python3
"""断言 Win 打包产物 PYZ 内含全部关键动态模块（v0.260.0 启动崩溃防线）。

## 为什么需要产物级校验

v0.259.0 用户实测启动即崩：
`ModuleNotFoundError: pilotstd.core.notification._builders_monitor`。根因不是源码缺模块，
而是 **CI 产物缺失**：PyInstaller 静态分析看不到 `event_spec_data.py` 里的
`builder_ref` 字符串，`collect_submodules("pilotstd")` 又因 CI 未 `pip install -e .`
在隔离子进程 import 失败、静默返回 []。源码测试全绿，产物是坏的。

本脚本直接读**产物二进制**（不 import 项目代码）：
- onefile：`PilotStd.exe` 内嵌 CArchive → `PYZ-00.pyz` → ZlibArchive 模块名表；
- onedir：`PilotStd/PilotStd.exe` 同样内嵌 PYZ（EXE 持有 PYZ，COLLECT 只放 binaries/datas）。
两者用同一解析路径，CI 与本地都跑。

## 用法

```bash
python scripts/verify_win_bundle.py dist/PilotStd.exe --expect-builders 14
python scripts/verify_win_bundle.py dist/PilotStd --expect-builders 14   # 目录 → 找 PilotStd.exe
```

退出码：0 = 全部通过；1 = 缺模块/数量不符；2 = 参数或归档解析失败。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
# 清单唯一真相：pilotstd/platform/win_required_modules.py（repo-compliance 白名单内；
# 不用 desktop/*.txt —— 该文件名模式会被 repo-compliance 的 FILENAME_BLACKLIST 拦截）。
from pilotstd.platform.win_required_modules import REQUIRED_MODULES  # noqa: E402

BUILDER_PREFIX = "pilotstd.core.notification._builders_"
BUILDER_REGISTRY = "pilotstd.core.notification._builders_registry"


def _resolve_exe(artifact: Path) -> Path:
    """接受 exe 文件或 onedir 目录；返回 exe 路径。"""
    if artifact.is_dir():
        artifact = artifact / "PilotStd.exe"
    if not artifact.is_file():
        raise FileNotFoundError(f"打包产物不存在: {artifact}")
    return artifact


def load_required_modules() -> list[str]:
    """返回关键动态模块清单（来自 `pilotstd.platform.win_required_modules`）。"""
    modules = list(REQUIRED_MODULES)
    if not modules:
        raise ValueError("关键模块清单为空: pilotstd/platform/win_required_modules.py")
    return modules


def read_pyz_module_names(artifact: Path) -> set[str]:
    """从 onefile/onedir 产物 exe 的 CArchive 中读出内嵌 PYZ 的模块名集合。"""
    from PyInstaller.archive.readers import PKG_ITEM_PYZ, CArchiveReader

    # onefile/onedir 的 PYZ 都在 exe 内：onefile 是唯一产物，onedir 的 EXE 也持有 PYZ
    exe = _resolve_exe(artifact)
    reader = CArchiveReader(str(exe))
    # CArchive TOC: name -> (offset, data_length, uncompressed_length, compression_flag, typecode)
    pyz_names = [name for name, entry in reader.toc.items() if entry[4] == PKG_ITEM_PYZ]
    if not pyz_names:
        raise RuntimeError(f"{exe} 中未找到 PYZ 归档（CArchive TOC 无 typecode=z 条目）")
    module_names: set[str] = set()
    for pyz_name in pyz_names:
        # 不落盘解压：ZlibArchiveReader 直接按偏移读内嵌归档（onefile 与 onedir 同路径）
        embedded = reader.open_embedded_archive(pyz_name)
        module_names.update(str(name) for name in embedded.toc)
    return module_names


def find_builder_modules(module_names: set[str]) -> list[str]:
    """PYZ 中的 `_builders_*` 模块（排除注册表本身）。"""
    return sorted(
        name
        for name in module_names
        if name.startswith(BUILDER_PREFIX) and name != BUILDER_REGISTRY and "._builders_" in name
    )


def check_bundle(
    artifact: Path,
    required_modules: list[str],
    expect_builders: int,
) -> tuple[list[str], list[str], int]:
    """执行断言；返回 `(缺失模块, 实际构建器模块, PYZ 模块总数)`。"""
    module_names = read_pyz_module_names(artifact)
    found_builders = find_builder_modules(module_names)
    expected_builders = [m for m in required_modules if m.startswith(BUILDER_PREFIX)]
    if len(expected_builders) != expect_builders:
        raise ValueError(f"关键模块清单中的构建器数 {len(expected_builders)} != --expect-builders {expect_builders}")
    missing = sorted(set(required_modules) - module_names)
    missing += [name for name in expected_builders if name not in found_builders]
    return sorted(set(missing)), found_builders, len(module_names)


def _force_utf8_stdio() -> None:
    """把 stdout/stderr 强制为 UTF-8（Windows 控制台默认 cp1252，打印中文会 UnicodeEncodeError）。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception as exc:  # pragma: no cover - 非文本流/不可重配时告警继续
            print(f"[VERIFY][WARN] 无法强制 UTF-8 输出: {exc}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdio()
    # 参数：产物路径（exe 或 onedir 目录）+ 期望构建器数（清单来自 pilotstd 模块）
    parser = argparse.ArgumentParser(description="校验 Win 打包产物 PYZ 的关键动态模块清单")
    parser.add_argument("artifact", type=Path, help="dist/PilotStd.exe 或 onedir 目录 dist/PilotStd")
    parser.add_argument("--expect-builders", type=int, default=14, help="期望的构建器模块数（默认 14）")
    args = parser.parse_args(argv)

    # 读取失败（非 PyInstaller 产物/清单缺失）与模块缺失分开：前者 exit 2，后者 exit 1
    try:
        required = load_required_modules()
        missing, found_builders, total = check_bundle(args.artifact, required, args.expect_builders)
    except Exception as exc:  # noqa: BLE001 — 校验工具边界：任何读取失败都必须显式非零
        print(f"[VERIFY][ERROR] {type(exc).__name__}: {exc}")
        return 2

    # 打印实际清单（CI 日志可留证）：构建器名单 + PYZ 模块总数 + 关键模块缺失项
    print(f"[VERIFY] artifact={args.artifact}")
    print(f"[VERIFY] PYZ modules={total}")
    print(f"[VERIFY] builder modules ({len(found_builders)}/{args.expect_builders}):")
    for name in found_builders:
        print(f"  - {name}")
    if missing:
        print(f"[VERIFY][FAIL] {len(missing)} 个关键模块缺失:")
        for name in missing:
            print(f"  ! {name}")
        return 1
    print(
        f"[VERIFY][PASS] {len(required)}/{len(required)} 关键模块存在，"
        f"构建器 {len(found_builders)}/{args.expect_builders}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
