# 模块：项目/管理器/归类/镜像兜底辅助脚本
"""`mirror.py` 的纯函数辅助（拆分自 mirror.py，守 G-010 单文件规模）。

内容：镜像规则快照/命中判定（scan.skip_folders / exclude_patterns / extensions，
一律从 settings 读）、相对路径计算、隔离区路径净化、路径越界校验。
不含 IO 副作用，便于单测与复用。
"""

from __future__ import annotations

import logging
import os
from typing import Any

from ._utils import _resolve_industry_in_path

logger = logging.getLogger(__name__)

# 命中规则 → doc_index.reason（与测试/文档的机器键契约一致）
REASON_SKIP_FOLDER = "skip_folder"
REASON_EXCLUDE_PATTERN = "exclude_pattern"
REASON_UNSUPPORTED_EXT = "unsupported_ext"
DEFAULT_EXTENSIONS = (".pdf", ".doc", ".docx", ".txt")


# ── 路径工具（无 IO 副作用）──────────────────────────────


def norm_rel(rel: str) -> str:
    """相对路径归一（空串/`.` → 空；去掉残留前导分隔符）。"""
    if not rel or rel == ".":
        return ""
    return rel.lstrip("\\/")


def unique_dst(dst: str) -> str:
    """目标已存在时找不冲突的 `name (2).ext` 路径；用尽返回原路径（由调用方判失败）。"""
    if not os.path.exists(dst):
        return dst
    base, ext = os.path.splitext(dst)
    for n in range(2, 100):
        alt = f"{base} ({n}){ext}"
        if not os.path.exists(alt):
            return alt
    return dst


# 配置读取：规则必须来自 settings，类型异常时回退默认值（不臆造规则）
def cfg_list(cfg: Any, key: str, default: list[str]) -> list[str]:
    """读列表型设置；类型不符（旧测试替身/脏配置）时回退默认值，避免迭代 bool。"""
    value = cfg.get(key, default)
    if isinstance(value, (list, tuple, set, frozenset)):
        return [str(item) for item in value if str(item)]
    if isinstance(value, str) and value:
        return [value]
    return list(default)


def rules_snapshot(cfg: Any) -> dict[str, Any]:
    """本次镜像的规则快照（skip_folders / exclude_patterns / extensions）。"""
    return {
        "skip_folders": cfg_list(cfg, "scan.skip_folders", []),
        "exclude_patterns": cfg_list(cfg, "scan.exclude_patterns", []),
        "extensions": [ext.lower() for ext in cfg_list(cfg, "scan.extensions", list(DEFAULT_EXTENSIONS))],
    }


# 规则优先级：跳过目录 → 文件名排除词 → 扩展名不支持（命中即停）
def rule_for(rel: str, filename: str, rules: dict[str, Any]) -> str:
    """命中哪条跳过规则；未命中返回空串（= 不允许镜像）。"""
    dirs = rel.split(os.sep)[:-1] if rel else []
    if any(part in rules["skip_folders"] for part in dirs):
        return REASON_SKIP_FOLDER
    if any(keyword and keyword in filename for keyword in rules["exclude_patterns"]):
        return REASON_EXCLUDE_PATTERN
    ext = os.path.splitext(filename)[1].lower()
    if rules["extensions"] and ext not in rules["extensions"]:
        return REASON_UNSUPPORTED_EXT
    return ""


# 路径计算：跳过目录镜像与兜底扫描共用同一套相对路径归一逻辑
def skipped_rel_dir(src_dir: str, dirpath: str, clean_root: str) -> str:
    """跳过目录内文件相对库根的目录（有 source_root 用其相对路径，否则用目录名）。"""
    clean_dir = dirpath[4:] if dirpath.startswith("\\\\?\\") else dirpath
    clean_src = src_dir[4:] if src_dir.startswith("\\\\?\\") else src_dir
    if clean_root:
        try:
            return norm_rel(os.path.relpath(clean_dir, clean_root))
        except ValueError:
            logger.warning("跳过目录相对路径计算失败，按目录名回退: %s", clean_dir)  # i18n-allow: 内部日志
    base = os.path.basename(os.path.normpath(clean_src))
    try:
        sub = os.path.relpath(clean_dir, clean_src)
    except ValueError:
        logger.warning("跳过目录子路径计算失败，按目录名镜像: %s", clean_dir)  # i18n-allow: 内部日志
        sub = "."
    return norm_rel(os.path.join(base, sub)) if sub not in (".", "") else base


# 兜底扫描目录相对于源根的相对路径（跨盘等无法计算时回退空串，调用方按根目录处理）
def fallback_rel_dir(dirpath: str, clean_root: str) -> str:
    """兜底扫描目录相对源根的相对路径（保留目录结构，行业代号后处理）。"""
    clean_dir = dirpath[4:] if dirpath.startswith("\\\\?\\") else dirpath
    try:
        rel = os.path.relpath(clean_dir, clean_root)
    except ValueError:
        logger.warning("兜底相对路径计算失败，回退到根目录: %s", clean_dir)  # i18n-allow: 内部日志
        rel = ""
    return norm_rel(rel)


# 旧接口兼容：镜像目标 = 库根 + 行业解析后的相对路径
def resolve_skipped_relative(src_dir: str, root: str, source_root: str | None) -> tuple[str | None, str]:
    """路径清理 + relpath 计算 + 行业路径替换。返回 (rel_path, dst_path)。"""
    if not os.path.isdir(src_dir):
        return (None, "skipped: directory not found")
    clean_root = source_root[4:] if source_root and source_root.startswith("\\\\?\\") else source_root
    rel = fallback_rel_dir(src_dir, clean_root) if clean_root else ""
    if not rel:
        rel = os.path.basename(os.path.normpath(src_dir))
    rel = _resolve_industry_in_path(rel)
    return rel, os.path.join(root, rel)


def safe_rel(rel: str) -> str:
    """隔离区内的相对路径净化：丢弃盘符/`..`/空段，防越界。"""
    parts = [part for part in os.path.normpath(rel).split(os.sep) if part not in ("", ".", "..")]
    return os.path.join(*parts) if parts else "quarantined.bin"


def check_path_traversal(dst: str, root: str) -> bool:
    """校验目标路径不越界。返回 True 表示安全。"""
    return os.path.realpath(dst).startswith(os.path.realpath(root) + os.sep)
