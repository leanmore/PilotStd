# -*- mode: python ; coding: utf-8 -*-
#
# Win 打包形态：**onedir + zip**（2026-12-03，v0.258.0）。
#
# 为什么不再 `--onefile`（v0.257.1 用户反馈）：onefile 每次启动先把 exe 自解压到
# %TEMP%\_MEIxxxx，Qt/onnxruntime 体积大 → 冷启动慢；自解压 + 可执行体被 UPX/打包器
# 改动后更容易被 AV 误拦；且数据文件混进 `_MEIPASS` 后排查困难（用户日志显示运行时缺
# 模块/数据文件）。onedir 让二进制与数据文件**明文落盘**在 `dist/PilotStd/_internal/`
# 下，启动只做加载、不解压，杀软可逐文件扫描，排障可直接看文件清单。
#
# 产物：`dist/PilotStd/PilotStd.exe` + `dist/PilotStd/_internal/**`；CI 用
# `Compress-Archive` 打成 `PilotStd-v<version>-win64.zip` 上传 Release（用户解压即用，
# 免安装）。便携语义不变：数据目录不在 zip 内，首次运行由 `platform/portable_paths.py`
# 解析 `exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd`（见 docs/ops/2026-12-03-win-onedir-packaging.md）。

import os
import sys
from pathlib import Path

# 运行时路径注入：确保 collect_submodules 能找到项目包
# spec 由 PyInstaller 通过 exec() 执行，__file__ 在该上下文中不可用，
# 因此回退到 os.getcwd()（CI 和本地均从项目根目录运行 pyinstaller）
try:
    _spec_dir = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _spec_dir = os.getcwd()
sys.path.insert(0, os.path.abspath(os.path.join(_spec_dir, "..")))

import PyQt6
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

# 收集 pilotstd 下所有子模块（含动态引用的拆分 builder 模块）
hiddenimports = collect_submodules("pilotstd")

# 显式补齐（用户日志实测打包后缺失；collect_submodules 理论上已覆盖，显式登记用于：
# ① 防止将来 collect 失败/被 excludes 误伤时静默丢失；② 让"缺模块"类回归一眼可查）。
# - `_builders_defense`：`event_spec` 的 `builder_ref` 字符串动态引用，PyInstaller 静态
#   分析看不到（防御性巡检告警的构建器）；
# - `ctypes.wintypes`：`core/config/dpapi.py` 走 `from ctypes import wintypes`，
#   Windows 凭据加密路径依赖它（Linux 下无用，但本 spec 只用于 Win 打包）。
hiddenimports += [
    "pilotstd.core.notification._builders_defense",
    "ctypes.wintypes",
]

# 收集 ddddocr（验证码识别库）—— 隐藏导入
try:
    hiddenimports += collect_submodules("ddddocr")
except Exception:
    pass

# 数据文件（spec 在 desktop/ 下，路径加 ../ 回溯到项目根目录）
root = Path("..")
qt_trans_dir = str(Path(PyQt6.__file__).parent / "Qt6" / "translations")
datas = [
    ("icon.ico", "."),
    ("assets/icons", "assets/icons"),
    ("../data", "data"),
    ("../pilotstd/i18n", "pilotstd/i18n"),
    # B2：聚合搜索路由能力模型（桌面聚合窗口只读消费；运行时优先 exe 同级 config/，
    # 找不到再回退 _MEIPASS/config/，两者都没有则无路由降级，见 platform/aggregate_factory.py）
    ("../config/site_capabilities.yaml", "config"),
    (qt_trans_dir, "qt_translations"),
    # v0.258.0：包内运行时数据字典（模块级 import 读取，漏打包会直接影响启动/聚合）。
    # onedir 下落在 `_internal/pilotstd/core/`（onefile 时在 `_MEIPASS`，难以排查）。
    ("../pilotstd/core/topic_index_data.json", "pilotstd/core"),
    ("../pilotstd/core/notification/user_moments_data.json", "pilotstd/core/notification"),
    ("../pilotstd/announcement/data/source_code_corrections.json", "pilotstd/announcement/data"),
]

# 收集 ddddocr ONNX 模型文件（须在 datas 定义之后）
try:
    import ddddocr

    ddddocr_root = Path(ddddocr.__file__).parent
    for model_file in ddddocr_root.glob("*.onnx"):
        datas.append((str(model_file), "ddddocr"))
except Exception:
    pass

a = Analysis(
    ["../main.py"],
    pathex=[".."],
    binaries=[],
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

# onedir：EXE 只放脚本与 PYZ，二进制/数据交给 COLLECT 落到 `_internal/`。
# UPX 关闭（v0.258.0）：UPX 压缩壳是 AV 误报的常见来源，且压缩/解压换来的体积收益
# 在 zip 分发下意义不大；需要更小体积时可把两处 upx 改回 True（回滚见 docs/ops 文档）。
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PilotStd",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="PilotStd",
)
