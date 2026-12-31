"""pnpm 11 构建脚本授权（esbuild）的配置契约。

背景：2026-12-31 阶段三，`D:\\PilotStd-main\\web` 的 `pnpm install` 因
`ERR_PNPM_IGNORED_BUILDS: esbuild` 返回 exit 1；esbuild 的 postinstall 是
Vite 构建的前置。pnpm 11.9.0 实测使用 `allowBuilds` 映射
（`onlyBuiltDependencies` 未生效），因此把授权写进 `web/pnpm-workspace.yaml`，
避免干净环境 / CI / 无人值守发布依赖人工 `pnpm approve-builds`。
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_FILE = ROOT / "web" / "pnpm-workspace.yaml"
PACKAGE_JSON = ROOT / "web" / "package.json"


def _workspace() -> dict:
    """读取 web/pnpm-workspace.yaml 并确保是映射配置。"""
    assert WORKSPACE_FILE.is_file(), "web/pnpm-workspace.yaml 缺失：pnpm 11 的 esbuild 授权必须有仓库事实"
    data = yaml.safe_load(WORKSPACE_FILE.read_text(encoding="utf-8"))
    assert isinstance(data, dict), "web/pnpm-workspace.yaml 应为映射配置"
    return data


def test_esbuild_build_is_authorized_for_pnpm_11() -> None:
    """esbuild 的构建脚本必须显式授权为 true，否则会出现 ERR_PNPM_IGNORED_BUILDS。"""
    data = _workspace()
    allow = data.get("allowBuilds")
    assert isinstance(allow, dict), "pnpm 11 需要 allowBuilds 映射"
    assert allow.get("esbuild") is True, "esbuild 的构建脚本必须显式授权为 true"


def test_allow_builds_has_no_interactive_placeholder() -> None:
    """不允许保留 pnpm 交互提示的占位值（那会让安装继续以 exit 1 结束）。"""
    text = WORKSPACE_FILE.read_text(encoding="utf-8")
    assert "set this to true or false" not in text


def test_vite_build_script_remains_the_build_entry() -> None:
    """构建脚本必须仍走 vite build（授权只影响 postinstall，不改构建入口）。"""
    pkg = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))
    build = pkg.get("scripts", {}).get("build", "")
    assert "vite build" in build
