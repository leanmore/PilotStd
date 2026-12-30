# -*- mode: python ; coding: utf-8 -*-
#
# Win 打包 spec（v0.260.0，2026-12-03）。
# ─────────────────────────────────────────────────────────────────────────────
# 发布形态：**默认 onefile 单文件 exe + zip**（zip 根目录仅 `PilotStd.exe`）；
# `PILOTSTD_ONEDIR=1` 时构建 onedir（`dist/PilotStd/PilotStd.exe + _internal/`），
# 仅作 CI 调试 artifact，**绝不进 Release**。
#
# 为什么从 onedir 改回 onefile（v0.260.0 用户明确要求）：v0.258.0 的 onedir zip 解压后
# 是目录树，用户需要先解压再找 `PilotStd/PilotStd.exe`；发布物改为单文件 exe 更直接。
# 历史 onedir 的解释（AV/排障）保留在 docs/ops/2026-12-03-win-onedir-packaging.md。
#
# 构建期自证（v0.260.0 启动崩溃教训）：
#   1. **路径注入用 SPECPATH**：PyInstaller 6.22 的 spec_namespace 不含 `__file__`，
#      旧写法 `except NameError: os.getcwd()` 在 CI 里取到 repo 根再拼 `..` →
#      插入 repo 父目录，导致 `collect_submodules("pilotstd")` 子进程 import 失败返回 []。
#      现在 repo 根 = `os.path.dirname(SPECPATH)`，并打印 sys.path 前 3 项与 collect 数量；
#   2. **关键动态模块显式清单**：`pilotstd/platform/win_required_modules.py`（14 构建器 + 设置页 +
#      任务链 + 渠道 + 监控等）。清单缺文件/缺模块、collect 数为 0 或 < 400 → 构建期
#      `SystemExit`，不允许产出缺模块的 Release 包；
#   3. 构建日志打印 `[BUILD] builder_ref modules (14)` 与实际 collect 到的 `_builders_*`，
#      CI 另有 `scripts/verify_win_bundle.py` 对**产物 PYZ** 做 14/14 断言。

import ast
import os
import sys
from pathlib import Path

# SPECPATH 由 PyInstaller 在 exec spec 时注入（= desktop/ 目录）；不要用 __file__/cwd 拼 ".."。
_SPEC_DIR = Path(SPECPATH).resolve()  # noqa: F821 - PyInstaller 注入的 spec 命名空间变量
_PROJECT_ROOT = _SPEC_DIR.parent
sys.path.insert(0, str(_PROJECT_ROOT))

import PyQt6
from PyInstaller.utils.hooks import collect_all, collect_submodules

block_cipher = None
_ONEDIR = os.environ.get("PILOTSTD_ONEDIR") == "1"
_BUILD_MODE = "onedir" if _ONEDIR else "onefile"
print(f"[BUILD] mode={_BUILD_MODE}")
print(f"[BUILD] project_root={_PROJECT_ROOT}")
print(f"[BUILD] sys.path[:3]={sys.path[:3]}")


# ── 1. 关键动态模块显式清单（唯一真相：pilotstd/platform/win_required_modules.py）──
# 为什么是 Python 模块而非 desktop/*.txt：repo-compliance 的 FILENAME_BLACKLIST 含 `*.txt`
# 且 desktop/ 不在 WHITELIST_PREFIXES（PR #148 实测被拦）；pilotstd/ 前缀受白名单支持，
# 且 spec/校验脚本/测试可直接 import，避免路径猜测与解析歧义。
from pilotstd.platform.win_required_modules import REQUIRED_MODULES as _REQUIRED_MODULES  # noqa: E402

if not _REQUIRED_MODULES:
    raise SystemExit(
        "[BUILD][FATAL] 关键动态模块清单为空: pilotstd/platform/win_required_modules.py"
    )
# 源码存在性校验：清单 typo/删文件必须在构建期失败，不允许带缺模块产物
_missing_required_files = [
    module
    for module in _REQUIRED_MODULES
    if not (_PROJECT_ROOT / f"{module.replace('.', '/')}.py").is_file()
    and not (_PROJECT_ROOT / module.replace(".", "/") / "__init__.py").is_file()
]
if _missing_required_files:
    raise SystemExit(f"[BUILD][FATAL] 清单中模块源码不存在: {_missing_required_files}")
print(f"[BUILD] required dynamic modules ({len(_REQUIRED_MODULES)}): pilotstd/platform/win_required_modules.py")

# ── 2. 从 event_spec_data 构建期解析全部 builder_ref 模块 ─────────────────────────
_EVENT_SPEC_DATA = _PROJECT_ROOT / "pilotstd" / "core" / "notification" / "event_spec_data.py"
_BUILDER_MODULES_ON_DISK = sorted(
    f"pilotstd.core.notification.{p.stem}"
    for p in (_PROJECT_ROOT / "pilotstd" / "core" / "notification").glob("_builders_*.py")
    if p.stem != "_builders_registry"  # 注册表本身不是构建器实现模块
)
if len(_BUILDER_MODULES_ON_DISK) != 14:
    raise SystemExit(
        f"[BUILD][FATAL] 期望 14 个 _builders_* 模块，实际 {len(_BUILDER_MODULES_ON_DISK)}: "
        f"{_BUILDER_MODULES_ON_DISK}"
    )


def _parse_builder_ref_modules() -> list[str]:
    """AST 解析 event_spec_data.py 的 builder_ref 字面量 → 模块名（不 import 被检对象）。"""
    tree = ast.parse(_EVENT_SPEC_DATA.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "builder_ref" and isinstance(kw.value, ast.Constant):
                    module = str(kw.value.value).partition(":")[0]
                    modules.add(module)
    return sorted(modules)


_BUILDER_REF_MODULES = _parse_builder_ref_modules()
if not _BUILDER_REF_MODULES:
    raise SystemExit("[BUILD][FATAL] event_spec_data.py 未解析出任何 builder_ref")
if len(_BUILDER_REF_MODULES) != 11:
    raise SystemExit(
        f"[BUILD][FATAL] builder_ref 引用模块数异常（期望 11 个引用模块，覆盖 14 个实现模块中的 11 个）: "
        f"{_BUILDER_REF_MODULES}"
    )
_missing_from_required = [m for m in _BUILDER_REF_MODULES if m not in _REQUIRED_MODULES]
if _missing_from_required:
    raise SystemExit(f"[BUILD][FATAL] builder_ref 模块不在显式清单中: {_missing_from_required}")
_missing_builder_files = [m for m in _BUILDER_MODULES_ON_DISK if m not in _REQUIRED_MODULES]
if _missing_builder_files:
    raise SystemExit(f"[BUILD][FATAL] 构建器模块不在显式清单中: {_missing_builder_files}")

print(f"[BUILD] builder_ref modules ({len(_BUILDER_REF_MODULES)}): {_BUILDER_REF_MODULES}")
print(f"[BUILD] builder modules on disk ({len(_BUILDER_MODULES_ON_DISK)}): {_BUILDER_MODULES_ON_DISK}")

# ── 3. collect_submodules("pilotstd")：修好路径/安装后必须 >400，0 直接失败 ─────────
_collected_pilotstd = collect_submodules("pilotstd")
_collected_builders = sorted(m for m in _collected_pilotstd if "._builders_" in m)
print(f"[BUILD] collect_submodules(pilotstd)={len(_collected_pilotstd)}")
print(f"[BUILD] collected builder modules ({len(_collected_builders)}): {_collected_builders}")
if len(_collected_pilotstd) == 0:
    raise SystemExit(
        "[BUILD][FATAL] collect_submodules('pilotstd') 返回 0：CI 必须 `pip install -e .` 且 spec "
        "必须用 SPECPATH 注入项目根；否则动态导入模块会静默缺失（v0.259.0 启动崩溃根因）"
    )
if len(_collected_pilotstd) < 400:
    raise SystemExit(
        f"[BUILD][FATAL] collect_submodules('pilotstd') 仅 {len(_collected_pilotstd)} 个模块（期望 >=400），"
        "疑似路径/安装未生效，拒绝产出缺模块的发布包"
    )

# hiddenimports = collect 全量 + 显式清单双保险（显式清单保证即使 collect 再次退化也不缺关键模块）
hiddenimports = list(dict.fromkeys(_collected_pilotstd + list(_REQUIRED_MODULES)))

# v0.260.0：构建器注册表本身也必须显式登记（event_spec 静态 import 它，双保险）
hiddenimports.append("pilotstd.core.notification._builders_registry")
# ctypes.wintypes：core/config/dpapi.py 的 `from ctypes import wintypes`（Windows 凭据加密路径）
hiddenimports.append("ctypes.wintypes")
# win32crypt：pywin32 可选依赖（dpapi.py 延迟 import，装了就带上；未装则跳过）
try:
    import win32crypt  # noqa: F401

    hiddenimports.append("win32crypt")
    print("[BUILD] win32crypt: available (hiddenimport)")
except Exception:
    print("[BUILD] win32crypt: not installed (optional, skipped)")

# 收集 ddddocr（验证码识别库）—— 隐藏导入
try:
    hiddenimports += collect_submodules("ddddocr")
except Exception:
    pass

# Win 本地 OCR：RapidOCR + ONNX Runtime + PDFium（公告域本地 OCR 复用，与 Docker 同版本）。
# 缺依赖必须构建期失败，避免再次产出“设置页可下载模型、运行时 _create_local 静默 None”的 exe。
import importlib.util

_WIN_OCR_PACKAGES = ("rapidocr_onnxruntime", "pypdfium2", "onnxruntime")
_missing_win_ocr = [p for p in _WIN_OCR_PACKAGES if importlib.util.find_spec(p) is None]
if _missing_win_ocr:
    raise SystemExit(
        f"[BUILD][FATAL] Win 本地 OCR 依赖缺失: {_missing_win_ocr}；"
        "请先 pip install -r desktop/requirements-win.txt（rapidocr-onnxruntime==1.2.3 / pypdfium2==5.14.0）"
    )
_ocr_datas: list = []
_ocr_binaries: list = []
for _ocr_pkg in _WIN_OCR_PACKAGES:
    _d, _b, _h = collect_all(_ocr_pkg)
    _ocr_datas += _d
    _ocr_binaries += _b
    hiddenimports += _h
    print(f"[BUILD] Win OCR collect_all({_ocr_pkg}): datas={len(_d)} binaries={len(_b)} hidden={len(_h)}")

hiddenimports = list(dict.fromkeys(hiddenimports))

# ── 4. 数据文件（全部绝对路径，避免 cwd 假设）─────────────────────────────────────
qt_trans_dir = str(Path(PyQt6.__file__).parent / "Qt6" / "translations")
datas = [
    (str(_SPEC_DIR / "icon.ico"), "."),
    (str(_SPEC_DIR / "assets" / "icons"), "assets/icons"),
    (str(_PROJECT_ROOT / "pilotstd" / "i18n"), "pilotstd/i18n"),
    # B2：聚合搜索路由能力模型（桌面聚合窗口只读消费；运行时优先 exe 同级 config/，
    # 找不到再回退包内 config/，两者都没有则无路由降级，见 platform/aggregate_factory.py）
    (str(_PROJECT_ROOT / "config" / "site_capabilities.yaml"), "config"),
    (qt_trans_dir, "qt_translations"),
    # v0.258.0：包内运行时数据字典（模块级 import 读取，漏打包会直接影响启动/聚合）。
    (str(_PROJECT_ROOT / "pilotstd" / "core" / "topic_index_data.json"), "pilotstd/core"),
    # P1-01/2026-12-29：迁移 checksum 清单（源码/冻结统一口径）；缺失会退回 co_code 旧口径。
    (str(_PROJECT_ROOT / "pilotstd" / "core" / "db" / "migration_checksums.json"), "pilotstd/core/db"),
    (
        str(_PROJECT_ROOT / "pilotstd" / "core" / "notification" / "user_moments_data.json"),
        "pilotstd/core/notification",
    ),
    (
        str(_PROJECT_ROOT / "pilotstd" / "announcement" / "data" / "source_code_corrections.json"),
        "pilotstd/announcement/data",
    ),
    # P1-01：LLM 提示词/终止词 JSON 运行时按 `Path(__file__).with_name("prompts")` 读取；
    # 缺包时打包 exe 的 `--cli` 在 import compliance→llm.structured 阶段 FileNotFoundError。
    # GUI 本地命中链路不 import 该模块，但打包完整性/CLI 可用性要求登记进 datas。
    (str(_PROJECT_ROOT / "pilotstd" / "llm" / "prompts"), "pilotstd/llm/prompts"),
    # v0.263.0（A4）：Windows manifest 进包根，供 `--selfcheck` 读回校验 PerMonitorV2 DPI
    # （构建期缺失/未声明 DPI 已在下方 `_MANIFEST` 断言中 SystemExit）。
    (str(_SPEC_DIR / "PilotStd.manifest"), "."),
    # v0.263.0：QSS 配色回滚快照（PILOTSTD_LEGACY_QSS=1 时 themes.py 按模块同级读取）。
    (str(_PROJECT_ROOT / "pilotstd" / "ui" / "legacy_qss_colors.json"), "pilotstd/ui"),
]
# Win 本地 OCR 的模型/配置（rapidocr wheel 内置 onnx）+ onnxruntime/pdfium 动态库；
# 统一并入 Analysis 的 datas/binaries，onefile 会把它们打进 exe，运行时按包路径定位。
datas += _ocr_datas
# data/ 首次运行数据目录：CI 会预创建；本地缺失时跳过（不因空目录阻塞构建），存在则带上。
if (_PROJECT_ROOT / "data").is_dir():
    datas.append((str(_PROJECT_ROOT / "data"), "data"))

# 收集 ddddocr ONNX 模型文件（须在 datas 定义之后）
try:
    import ddddocr

    ddddocr_root = Path(ddddocr.__file__).parent
    for model_file in ddddocr_root.glob("*.onnx"):
        datas.append((str(model_file), "ddddocr"))
except Exception:
    pass

a = Analysis(
    [str(_PROJECT_ROOT / "main.py")],
    pathex=[str(_PROJECT_ROOT)],
    binaries=_ocr_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 服务端 Web 框架
        "uvicorn",
        "uvicorn.*",
        "fastapi",
        "fastapi.*",
        "starlette",
        "starlette.*",
        # ddddocr 内嵌 API 子模块（依赖 fastapi，桌面端不需要）
        "ddddocr.api",
        "ddddocr.api.*",
        # 定时任务
        "apscheduler",
        "apscheduler.*",
        # JWT 认证
        "jose",
        "jose.*",
        "passlib",
        "passlib.*",
        # 系统监控（仅 Linux 容器需要）
        "psutil",
        "psutil.*",
        # 防止被 pandas/PIL 隐式拖入的 GUI 工具包
        "tkinter",
        "tkinter.*",
        "tcl",
        "tcl.*",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# UPX 关闭：UPX 压缩壳是 AV 误报的常见来源；zip 分发下压缩收益由 zip 承担。
# v0.263.0（A4 系统级显示）：自定义 manifest 声明 PerMonitorV2 DPI awareness。
# 缺失即构建失败（不允许产出无 DPI 声明的发布包）；`--selfcheck` 会在包内读回校验。
_MANIFEST = _SPEC_DIR / "PilotStd.manifest"
if not _MANIFEST.is_file():
    raise SystemExit(f"[BUILD][FATAL] Windows manifest 缺失，无法声明 PerMonitorV2 DPI: {_MANIFEST}")
if "PerMonitorV2" not in _MANIFEST.read_text(encoding="utf-8"):
    raise SystemExit(f"[BUILD][FATAL] manifest 未声明 PerMonitorV2 DPI: {_MANIFEST}")
print(f"[BUILD] windows manifest: {_MANIFEST.name} (PerMonitorV2 DPI)")
_exec_common = dict(
    name="PilotStd",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    manifest=str(_MANIFEST),
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(_SPEC_DIR / "icon.ico"),
)

if _ONEDIR:
    # 调试形态：EXE 只放脚本与 PYZ，二进制/数据交给 COLLECT 落到 `_internal/`。
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **_exec_common)
    coll = COLLECT(
        exe,
        a.binaries,
        a.zipfiles,
        a.datas,
        strip=False,
        upx=False,
        name="PilotStd",
    )
else:
    # 发布形态（默认）：单文件 exe，PYZ/binaries/datas 全部内嵌。
    exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [], **_exec_common)
