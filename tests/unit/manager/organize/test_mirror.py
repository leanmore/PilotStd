# tests/unit/manager/organize/test_mirror.py
"""mirror.py 单元测试 — 规则判定 / 路径工具 / 收窄后的兜底计数（归档管道 v2）。

端到端（真实 Database + doc_index + 隔离审计）在
`tests/test_archive_pipeline_v2_mirror.py`；本文件只做纯单元判定与错误分支，
用 FakeDB + monkeypatch 隔离真实登记/审计。
"""

import os
import sys
from unittest.mock import patch

import pytest

import pilotstd.manager.organize.mirror as mirror_mod
from pilotstd.manager.organize.mirror import OrganizerMirror
from pilotstd.manager.organize.mirror_helpers import (
    REASON_EXCLUDE_PATTERN,
    REASON_SKIP_FOLDER,
    REASON_UNSUPPORTED_EXT,
    cfg_list,
    fallback_rel_dir,
    norm_rel,
    rule_for,
    rules_snapshot,
    safe_rel,
    skipped_rel_dir,
    unique_dst,
)


class _FakeDB:
    """最小 DB 替身：无去重命中、登记/审计调用不落库。"""

    def fetchone(self, sql, params=()):
        return None

    def fetchall(self, sql, params=()):
        return []

    def execute(self, sql, params=()):
        return None


def _make_mirror(tmp_path, monkeypatch, rules=None):
    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    monkeypatch.setattr(mirror_mod, "get_library_root", lambda _: str(library))
    cfg_values = rules or {
        "scan.skip_folders": ["过期作废"],
        "scan.exclude_patterns": ["征求意见稿"],
        "scan.extensions": [".pdf", ".doc", ".docx", ".txt"],
    }
    cfg = type("Cfg", (), {})()
    cfg.get = lambda key, default=None: cfg_values.get(key, default)
    mirror = OrganizerMirror(cfg, db=_FakeDB(), quarantine_dir=str(tmp_path / "quarantine"))
    # 登记/去重在本文件用替身；真实补偿在 v2 集成测试覆盖。
    mirror._register_doc = lambda *args, **kwargs: True  # type: ignore[method-assign]
    # 不在单测里污染 external_writes 的全局自写集合（真实标记由集成测试覆盖）。
    mirror._mark_self_write = lambda dst: None  # type: ignore[method-assign]
    return mirror, library


def _touch(root, rel: str, content: bytes = b"x") -> str:
    path = os.path.normpath(os.path.join(str(root), rel))
    os.makedirs(os.path.dirname(path) or str(root), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(content)
    return path


# ════════════════════════════════════════════════════════════
# 规则快照 / 命中判定（必须读 settings，不写死）
# ════════════════════════════════════════════════════════════


class TestRules:
    def test_rules_read_from_cfg(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        rules = rules_snapshot(mirror._cfg)
        assert rules["skip_folders"] == ["过期作废"]
        assert rules["exclude_patterns"] == ["征求意见稿"]
        assert rules["extensions"] == [".pdf", ".doc", ".docx", ".txt"]

    def test_cfg_list_falls_back_on_wrong_type(self, tmp_path, monkeypatch):
        """旧测试替身 cfg.get 恒返回 bool 时不能把 True 当列表迭代。"""
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        cfg = type("Cfg", (), {})()
        cfg.get = lambda key, default=None: True
        mirror._cfg = cfg
        assert cfg_list(mirror._cfg, "scan.skip_folders", ["默认目录"]) == ["默认目录"]

    def test_cfg_list_accepts_single_string(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        cfg = type("Cfg", (), {})()
        cfg.get = lambda key, default=None: "过期作废"
        mirror._cfg = cfg
        assert cfg_list(mirror._cfg, "scan.skip_folders", []) == ["过期作废"]

    @pytest.mark.parametrize(
        ("rel", "filename", "expected"),
        [
            (os.path.join("过期作废", "a.pdf"), "a.pdf", REASON_SKIP_FOLDER),
            ("a征求意见稿.pdf", "a征求意见稿.pdf", REASON_EXCLUDE_PATTERN),
            ("a.dwg", "a.dwg", REASON_UNSUPPORTED_EXT),
            ("normal.pdf", "normal.pdf", ""),
        ],
    )
    def test_rule_for_matrix(self, rel, filename, expected):
        rules = {
            "skip_folders": ["过期作废"],
            "exclude_patterns": ["征求意见稿"],
            "extensions": [".pdf", ".doc", ".docx", ".txt"],
        }
        assert rule_for(rel, filename, rules) == expected

    def test_rule_for_empty_extensions_never_supports(self):
        """extensions 配置为空时不应把所有文件都判成不支持（避免误镜像）。"""
        rules = {"skip_folders": [], "exclude_patterns": [], "extensions": []}
        assert rule_for("x.dwg", "x.dwg", rules) == ""


# ════════════════════════════════════════════════════════════
# 纯路径工具
# ════════════════════════════════════════════════════════════


class TestPathHelpers:
    def test_norm_rel(self):
        assert norm_rel(".") == ""
        assert norm_rel("") == ""
        assert norm_rel(os.path.join("a", "b")) == os.path.join("a", "b")

    def test_unique_dst_returns_same_when_absent(self, tmp_path):
        dst = str(tmp_path / "a.pdf")
        assert unique_dst(dst) == dst

    def test_unique_dst_adds_suffix(self, tmp_path):
        dst = str(tmp_path / "a.pdf")
        _touch(tmp_path, "a.pdf")
        assert unique_dst(dst) == str(tmp_path / "a (2).pdf")

    def test_safe_rel_strips_traversal(self):
        assert safe_rel(os.path.join("..", "x.pdf")) == "x.pdf"
        assert safe_rel("") == "quarantined.bin"

    def test_fallback_rel_dir_no_value_error(self, tmp_path):
        assert fallback_rel_dir(str(tmp_path), str(tmp_path)) == ""

    def test_skipped_rel_dir_without_source_root(self, tmp_path):
        src_dir = str(tmp_path / "过期作废")
        rel = skipped_rel_dir(src_dir, src_dir, "")
        assert rel == "过期作废"


# ════════════════════════════════════════════════════════════
# 旧接口（仍被外部引用）
# ════════════════════════════════════════════════════════════


class TestResolveSkippedRelative:
    def test_normal_relpath(self, tmp_path):
        root = str(tmp_path / "library")
        src_root = str(tmp_path / "source")
        src_dir = os.path.join(src_root, "industry", "sub")
        os.makedirs(src_dir)
        mirror = OrganizerMirror(type("Cfg", (), {"get": lambda self, k, d=None: d})())
        rel, dst = mirror._resolve_skipped_relative(src_dir, root, src_root)
        assert rel == os.path.join("industry", "sub")
        assert dst == os.path.join(root, "industry", "sub")

    def test_source_root_none_uses_basename(self, tmp_path):
        src_dir = os.path.join(str(tmp_path), "source", "mydir")
        os.makedirs(src_dir)
        mirror = OrganizerMirror(type("Cfg", (), {"get": lambda self, k, d=None: d})())
        rel, _ = mirror._resolve_skipped_relative(src_dir, str(tmp_path / "lib"), None)
        assert rel == "mydir"

    @pytest.mark.skipif(sys.platform != "win32", reason="长路径前缀 \\\\?\\ 仅 Windows 支持")
    def test_long_path_prefix_stripped(self, tmp_path):
        src_root = str(tmp_path / "source")
        src_dir = os.path.join(src_root, "sub")
        os.makedirs(src_dir)
        mirror = OrganizerMirror(type("Cfg", (), {"get": lambda self, k, d=None: d})())
        rel, _ = mirror._resolve_skipped_relative("\\\\?\\" + src_dir, str(tmp_path / "lib"), "\\\\?\\" + src_root)
        assert rel is not None and "sub" in rel

    def test_nonexistent_dir_returns_skip(self):
        mirror = OrganizerMirror(type("Cfg", (), {"get": lambda self, k, d=None: d})())
        result = mirror._resolve_skipped_relative("/no/such/dir", "/root", "/src")
        assert result[0] is None
        assert "skipped" in result[1]


class TestCheckPathTraversal:
    def test_safe_path(self, tmp_path):
        root = str(tmp_path / "library")
        os.makedirs(root, exist_ok=True)
        mirror = OrganizerMirror(type("Cfg", (), {"get": lambda self, k, d=None: d})())
        assert mirror._check_path_traversal(os.path.join(root, "sub", "a.pdf"), root, "/src") is True

    def test_unsafe_path(self, tmp_path):
        root = str(tmp_path / "library")
        os.makedirs(root, exist_ok=True)
        mirror = OrganizerMirror(type("Cfg", (), {"get": lambda self, k, d=None: d})())
        assert mirror._check_path_traversal(str(tmp_path / "outside" / "a.pdf"), root, "/src") is False


# ════════════════════════════════════════════════════════════
# 跳过目录（逐文件）错误分支
# ════════════════════════════════════════════════════════════


class TestOrganizeSkippedDirs:
    def test_empty_list(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        result = mirror.organize_skipped_dirs([], source_root=str(tmp_path))
        assert result["moved"] == 0 and result["failed"] == 0

    def test_nonexistent_dir_skipped(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        result = mirror.organize_skipped_dirs([str(tmp_path / "missing")], source_root=str(tmp_path))
        assert result["moved"] == 0 and result["failed"] == 0

    def test_external_dir_skipped(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        external = tmp_path / "inbox" / "_external" / "2026-12-08"
        external.mkdir(parents=True)
        _touch(external, "orphan.pdf")
        result = mirror.organize_skipped_dirs([str(external)], source_root=str(tmp_path))
        assert result["moved"] == 0 and result["skipped_external"] == 1

    def test_move_oserror_counted_as_failed(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        src_dir = tmp_path / "过期作废"
        src_dir.mkdir()
        _touch(src_dir, "a.pdf")
        with patch.object(mirror_mod, "safe_move", side_effect=OSError("disk full")):
            result = mirror.organize_skipped_dirs([str(src_dir)], source_root=str(tmp_path))
        assert result["failed"] == 1
        assert "兜底镜像失败" in result["details"][0]

    def test_path_traversal_rejected(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        src_dir = tmp_path / "过期作废"
        src_dir.mkdir()
        _touch(src_dir, "a.pdf")
        with patch.object(mirror_mod, "_resolve_industry_in_path", return_value="../../escape"):
            result = mirror.organize_skipped_dirs([str(src_dir)], source_root=str(tmp_path))
        assert result["failed"] == 1
        assert "路径越界" in result["details"][0]


# ════════════════════════════════════════════════════════════
# 兜底：收窄后的计数 / 跳过分支
# ════════════════════════════════════════════════════════════


class TestOrganizeFallback:
    def test_skip_system_files(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        source = tmp_path / "source"
        for name in (".DS_Store", "Thumbs.db", "~$temp.docx"):
            _touch(source, name)
        result = mirror.organize_fallback(str(source))
        assert result["skipped"] == 3
        assert result["moved"] == 0

    def test_only_rule_hit_files_mirrored(self, tmp_path, monkeypatch):
        """受支持扩展名但没有任何跳过规则命中 → 不镜像（留 inbox）。"""
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        source = tmp_path / "source"
        _touch(source, "normal.pdf")
        result = mirror.organize_fallback(str(source))
        assert result["moved"] == 0
        assert result["skipped_unmatched"] == 1
        assert os.path.isfile(os.path.join(str(source), "normal.pdf"))

    def test_rules_each_mirrored(self, tmp_path, monkeypatch):
        mirror, library = _make_mirror(tmp_path, monkeypatch)
        source = tmp_path / "source"
        _touch(source, os.path.join("过期作废", "a.pdf"), b"a")
        _touch(source, "b征求意见稿.pdf", b"b")
        _touch(source, "c.dwg", b"c")
        result = mirror.organize_fallback(str(source))
        assert result["moved"] == 3, result
        assert os.path.isfile(os.path.join(str(library), "过期作废", "a.pdf"))
        assert os.path.isfile(os.path.join(str(library), "b征求意见稿.pdf"))
        assert os.path.isfile(os.path.join(str(library), "c.dwg"))

    def test_skip_pending_paths(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        source = tmp_path / "source"
        pending = _touch(source, "过期作废/pending.pdf")
        _touch(source, "过期作废/other.pdf")
        result = mirror.organize_fallback(str(source), pending_paths=frozenset([pending]))
        assert result["skipped_pending"] == 1, {"pending": pending, "result": result}
        assert result["moved"] == 1

    def test_skip_already_processed(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        source = tmp_path / "source"
        processed = _touch(source, "过期作废/processed.pdf")
        _touch(source, "过期作废/other.pdf")
        mirror._skipped_source_files.add(processed)
        result = mirror.organize_fallback(str(source))
        assert result["skipped_by_organize"] == 1
        assert result["moved"] == 1

    def test_skip_handled_from_skipped_dirs_stage(self, tmp_path, monkeypatch):
        """同轮跳过目录阶段已处理的源 → fallback 不重复处理。"""
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        source = tmp_path / "source"
        handled = _touch(source, "过期作废/handled.pdf")
        mirror._handled_sources.add(handled)
        mirror._skipped_stage_ran = True  # 模拟同轮跳过目录阶段先跑过
        result = mirror.organize_fallback(str(source))
        assert result["skipped_handled"] == 1
        assert result["moved"] == 0

    def test_stale_handled_not_reused_without_skipped_stage(self, tmp_path, monkeypatch):
        """跳过目录阶段未跑（本轮）时，上一轮残留 handled 集不得误跳过文件。"""
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        source = tmp_path / "source"
        stale = _touch(source, "过期作废/stale.pdf")
        mirror._handled_sources.add(stale)  # 上一轮残留
        result = mirror.organize_fallback(str(source))
        assert result["skipped_handled"] == 0
        assert result["moved"] == 1

    def test_external_root_fast_skip(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        result = mirror.organize_fallback(str(tmp_path / "inbox" / "_external" / "2026-12-08"))
        assert result["skipped_external"] == 1
        assert result["moved"] == 0

    def test_safe_move_returns_false_skipped(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        source = tmp_path / "source"
        _touch(source, "过期作废/exists.pdf")
        with patch.object(mirror_mod, "safe_move", return_value=False):
            result = mirror.organize_fallback(str(source))
        assert result["skipped"] == 1
        assert result["moved"] == 0

    def test_hash_failure_counted_as_failed(self, tmp_path, monkeypatch):
        mirror, _ = _make_mirror(tmp_path, monkeypatch)
        source = tmp_path / "source"
        _touch(source, "a.dwg")
        with patch.object(mirror_mod, "hash_file_content", return_value=""):
            result = mirror.organize_fallback(str(source))
        assert result["failed"] == 1
        assert "无法读取内容" in result["details"][0]
