"""Win 本地 OCR 打包回归：requirements-win 与 spec 必须携带公告域本地 OCR 运行库。

背景：v0.281.0 exe 只带 ddddocr，缺 rapidocr-onnxruntime/pypdfium2；设置页下载模型后
`announcement/ocr/_create_local` 仍因 find_spec 失败返回 None，本地 OCR 永远不可用。
本测试锁死“依赖版本与 Docker 同源 + spec collect_all/动态库纳入”两个不变量。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _pins(text: str) -> dict[str, str]:
    """解析 requirements 里的 == 精确版本（仅返回本测试关心的包）。"""
    result: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Za-z0-9_.-]+)==([^\s#]+)", line)
        if m:
            result[m.group(1).lower()] = m.group(2)
    return result


def test_win_requirements_include_local_ocr_runtime_matching_docker() -> None:
    win = _pins((ROOT / "desktop" / "requirements-win.txt").read_text(encoding="utf-8"))
    docker = _pins((ROOT / "docker" / "requirements-docker.txt").read_text(encoding="utf-8"))
    # 两个包必须随 Win 安装；版本与 Docker 同源，避免两端口径漂移。
    assert win.get("rapidocr-onnxruntime") == "1.2.3"
    assert win.get("pypdfium2") == "5.14.0"
    assert win["rapidocr-onnxruntime"] == docker["rapidocr-onnxruntime"]
    assert win["pypdfium2"] == docker["pypdfium2"]


def test_win_spec_collects_ocr_packages_and_onnx_assets() -> None:
    spec = (ROOT / "desktop" / "PilotStd.spec").read_text(encoding="utf-8")
    for package in ("rapidocr_onnxruntime", "pypdfium2", "onnxruntime"):
        assert f'"{package}"' in spec, f"spec 未声明 {package}（Win 本地 OCR 会静默不可用）"
    # collect_all 同时带 datas/binaries/hiddenimports；只 collect_submodules 会漏 onnx 模型/DLL。
    assert "collect_all(_ocr_pkg)" in spec
    assert "binaries=_ocr_binaries" in spec
    assert "datas += _ocr_datas" in spec
    assert "[BUILD][FATAL] Win 本地 OCR 依赖缺失" in spec
