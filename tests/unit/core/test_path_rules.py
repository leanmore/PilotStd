# tests/unit/core/test_path_rules.py
"""path_rules 归位准入目录（2026-12-14 库根 900 文件分目录归位）。

锁定两件事：
1. `标准图集` / `工程资料` / `参考资料` 是**额外**合法顶层目录，且 `工程资料/图纸` 为允许的嵌套目录；
2. 它们**没有**被误加进跳过目录——跳过（`@eaDir`/`.recycle`）与归位准入是两套口径。
"""

from __future__ import annotations

import pytest

from pilotstd.core import path_rules


def test_legal_dir_names_are_the_decided_dirs() -> None:
    assert path_rules.LEGAL_DIR_NAMES == frozenset({"标准图集", "工程资料", "参考资料"})
    assert path_rules.LEGAL_REL_DIRS == frozenset({"工程资料/图纸"})


@pytest.mark.parametrize("name", ["标准图集", "工程资料", "参考资料", " 工程资料 "])
def test_is_legal_dir_accepts_decided_dirs(name: str) -> None:
    assert path_rules.is_legal_dir(name) is True


@pytest.mark.parametrize("name", ["", "GB 国家标准", "其他", "工程资料/图纸"])
def test_is_legal_dir_only_checks_top_level_name(name: str) -> None:
    # 单段判定：带分隔符的路径不是"顶层目录名"，交给 is_legal_rel_path
    assert path_rules.is_legal_dir(name) is False


@pytest.mark.parametrize(
    "rel_dir",
    [
        "工程资料",
        "工程资料/图纸",
        r"工程资料\图纸",
        "参考资料",
        "参考资料/法规",
        "标准图集",
        "标准图集/SEI图集",
        " 工程资料/图纸 ",
    ],
)
def test_is_legal_rel_path_accepts_legal_top_and_descendants(rel_dir: str) -> None:
    assert path_rules.is_legal_rel_path(rel_dir) is True


@pytest.mark.parametrize(
    "rel_dir",
    [
        "",
        "其他",
        "GB 国家标准",
        "其他/工程资料",
        "/工程资料",
        "\\工程资料",
        "工程资料/../其他",
        "工程资料/./图纸",
        "Y:/standards/工程资料",
    ],
)
def test_is_legal_rel_path_rejects_unknown_or_escaping_paths(rel_dir: str) -> None:
    assert path_rules.is_legal_rel_path(rel_dir) is False


def test_legal_dirs_are_not_skipped_dirs() -> None:
    """归位准入与扫描跳过是两套口径：标准图集在 scan.skip_folders，但不是元数据跳过目录。"""
    assert path_rules.is_skipped_dir("标准图集") is False
    assert path_rules.is_skipped_dir("工程资料") is False
    assert path_rules.is_skipped_dir("@eaDir") is True
    assert path_rules.is_skipped_path("/standards/工程资料/图纸/a.dwg") is False
    assert path_rules.is_skipped_path("/standards/@eaDir/a.pdf") is True
