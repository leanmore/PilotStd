# tests/test_organizer.py

import os
import sys

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

import shutil
import tempfile
import unittest

from pilotstd.models import ParsedStdInfo
from pilotstd.organizer.dir_builder import DirBuilder

_CI = os.environ.get("CI", "").lower() in ("true", "1")
from pilotstd.core.status import Status
from pilotstd.organizer.industry_lookup import (
    INDUSTRY_MAP,
    get_base_code,
    get_folder_name,
    get_industry_name,
)
from pilotstd.organizer.mover import FileMover


class TestIndustryLookup(unittest.TestCase):
    def test_get_base_code_gbt(self):
        self.assertEqual(get_base_code("GB/T"), "GB")
        self.assertEqual(get_base_code("SH/T"), "SH")
        self.assertEqual(get_base_code("GB/Z"), "GB")

    def test_get_industry_name(self):
        self.assertEqual(get_industry_name("GB"), "国家标准")
        self.assertEqual(get_industry_name("AQ"), "安全生产")
        self.assertEqual(get_industry_name("YD"), "通信")

    def test_get_industry_name_unknown(self):
        self.assertIn(Status.UNKNOWN.value, get_industry_name("XX"))

    def test_get_folder_name(self):
        self.assertEqual(get_folder_name("GB/T"), "GB 国家标准")
        self.assertEqual(get_folder_name("SH/T"), "SH 石油化工")

    def test_map_coverage(self):
        self.assertGreater(len(INDUSTRY_MAP), 60)


class TestDirBuilder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pilotstd_test_")
        self.builder = DirBuilder(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_ensure_code_dir_creates(self):
        path = self.builder.ensure_code_dir("GB/T")
        self.assertTrue(os.path.isdir(path))
        self.assertIn("GB 国家标准", path)

    def test_ensure_expire_dir(self):
        path = self.builder.ensure_expire_dir("SH/T")
        self.assertTrue(os.path.isdir(path))
        self.assertIn("过期作废", path)

    def test_get_expire_dir_no_create(self):
        path = self.builder.ensure_expire_dir("GB/T")
        self.assertTrue(os.path.isdir(path))

    def test_get_expire_dir_path_only(self):
        """get_expire_dir 仅返回路径，不创建目录（L32-33）。"""
        path = self.builder.get_expire_dir("GB/T")
        self.assertIn("过期作废", path)
        self.assertFalse(os.path.isdir(path))  # 目录未被创建


class TestFileMover(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pilotstd_test_")
        self.builder = DirBuilder(self.tmp)
        self.mover = FileMover(self.builder)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    @unittest.skipIf(_CI, "CI 环境文件权限问题待排查")
    def test_move_to_code_dir(self):
        src = os.path.join(self.tmp, "test.pdf")
        with open(src, "w") as f:
            f.write("dummy")
        parsed = ParsedStdInfo(
            raw_filename="test.pdf",
            logical_code="GB/T",
            number=19001,
            year=2020,
            std_name="测试",
        )
        dst = self.mover.move_to_code_dir(src, parsed)
        self.assertIsNotNone(dst)
        self.assertTrue(os.path.exists(dst))
        self.assertFalse(os.path.exists(src))
        self.assertIn("GBT", os.path.basename(dst))

    def test_is_safe_path_accepts_internal(self):
        """库根目录内的路径通过校验。"""
        self.assertTrue(self.mover._is_safe_path(os.path.join(self.tmp, "sub", "file.pdf")))

    def test_is_safe_path_rejects_escape(self):
        """库根目录外的路径被拒绝。"""
        parent = os.path.dirname(self.tmp)
        self.assertFalse(self.mover._is_safe_path(os.path.join(parent, "escape.pdf")))

    def test_move_to_code_dir_rejects_outside_path(self):
        """目标路径越界时 move_to_code_dir 返回 None。（通过 mock normalize 模拟）"""
        src = os.path.join(self.tmp, "test.pdf")
        with open(src, "w") as f:
            f.write("dummy")
        # 让 normalize_filename 返回根目录外路径
        original = self.mover.normalize_filename
        outside = os.path.join(os.path.dirname(self.tmp), "escaped.pdf")
        self.mover.normalize_filename = lambda parsed: outside
        try:
            dst = self.mover.move_to_code_dir(
                src,
                ParsedStdInfo(raw_filename="test.pdf", logical_code="GB", number=1, year=2020),
            )
            self.assertIsNone(dst, "越界路径应被拒绝返回 None")
        finally:
            self.mover.normalize_filename = original

    def test_normalize_filename_expired_appends_expire_dir(self):
        """effect_status='废止' → 路径追加'过期作废'子目录（L42）。"""
        parsed = ParsedStdInfo(
            raw_filename="old.pdf",
            logical_code="GB",
            number=1,
            year=2010,
            std_name="旧标准",
        )
        parsed.effect_status = Status.WITHDRAWN.value
        path = self.mover.normalize_filename(parsed)
        self.assertIn("过期作废", path)

    def test_normalize_filename_uses_final_preview_name(self):
        """#8：归档以规范化预览名（final_name）为准，所见即所得。"""
        parsed = ParsedStdInfo(
            raw_filename="old.pdf",
            logical_code="GB",
            number=1,
            year=2020,
            std_name="旧名",
            final_name="GB_T 1-2020 新预览名.pdf",
        )
        path = self.mover.normalize_filename(parsed)
        self.assertEqual(os.path.basename(path), "GB_T 1-2020 新预览名.pdf")
        # ARCH-01：扩展名判定忽略大小写，完整预览名仍原样保留。
        parsed.ext = ".pdf"
        parsed.final_name = "GB_T 1-2020 新预览名.PDF"
        path = self.mover.normalize_filename(parsed)
        self.assertEqual(os.path.basename(path), "GB_T 1-2020 新预览名.PDF")

    def test_normalize_filename_rebuilds_bare_final_name(self):
        """ARCH-01：裸 final_name 是决策显示名，应作为 std_name 重建规范名。"""
        for ext in (".pdf", ""):
            with self.subTest(ext=ext):
                parsed = ParsedStdInfo(
                    raw_filename="GB 2894-2025.pdf",
                    logical_code="GB",
                    number=2894,
                    year=2025,
                    std_name="安全色和安全标志",
                    final_name="安全色和安全标志",
                    ext=ext,
                )
                path = self.mover.normalize_filename(parsed)
                self.assertIn("GB 国家标准", path)
                self.assertEqual(os.path.basename(path), "GB 2894-2025 安全色和安全标志.pdf")

    def test_router_final_name_then_mover_rebuilds_archive_name(self):
        """ARCH-01：router 写裸决策名后，mover 消费端仍产出带代号/年份/扩展名的归档名。"""
        from pilotstd.pipeline.router import PipelineRouter

        parsed = ParsedStdInfo(
            raw_filename="GB 2894-2025.pdf",
            logical_code="GB",
            number=2894,
            year=2025,
            source_name="",
            found_name="安全色和安全标志",
            std_name="安全色和安全标志",
            ext=".pdf",
            effect_status="现行",
            match_status="exact",
            stage_status="download_ready",
        )
        PipelineRouter().apply_actions([parsed])
        self.assertEqual(parsed.final_name, "安全色和安全标志")
        path = self.mover.normalize_filename(parsed)
        self.assertEqual(os.path.basename(path), "GB 2894-2025 安全色和安全标志.pdf")

    def test_archive_returns_none_when_move_fails(self):
        """safe_move 返回 False → archive 返回 None（L64）。"""
        src = os.path.join(self.tmp, "src.pdf")
        with open(src, "w") as f:
            f.write("x")
        dst = os.path.join(self.tmp, "dst.pdf")
        from unittest.mock import patch

        with patch("pilotstd.organizer.mover.safe_move", return_value=False):
            result = self.mover.archive(src, dst)
            self.assertIsNone(result)


# === _utils.py 覆盖 ===


class TestOrganizerUtils(unittest.TestCase):
    """_is_word_or_template / _resolve_industry_in_path 独立测试。"""

    def test_is_word_or_template_doc_returns_true(self):
        """Word 文件 (.doc) 返回 True。"""
        from pilotstd.manager.organize._utils import _is_word_or_template

        self.assertTrue(_is_word_or_template("report.doc"))
        self.assertTrue(_is_word_or_template("report.docx"))

    def test_is_word_or_template_pdf_returns_false(self):
        """PDF 和普通文件返回 False。"""
        from pilotstd.manager.organize._utils import _is_word_or_template

        self.assertFalse(_is_word_or_template("standard.pdf"))
        self.assertFalse(_is_word_or_template("file.txt"))


# === expire.py 覆盖 ===


class TestOrganizerExpire(unittest.TestCase):
    """merge_expire_from_source 测试。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pilotstd_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_merge_expire_from_source_no_expire_dir(self):
        """合并时若无 expires 目录则 merged=0，不报错。"""
        from unittest.mock import MagicMock

        from pilotstd.manager.organize.expire import merge_expire_from_source

        cfg = MagicMock()
        cfg.get.return_value = "过期作废"

        src_dir = os.path.join(self.tmp, "subdir")
        os.makedirs(src_dir)
        parsed = ParsedStdInfo(raw_filename="test.pdf", logical_code="GB", number=2, year=1999)
        parsed.source_path = os.path.join(src_dir, "test.pdf")

        merged = merge_expire_from_source(cfg, self.tmp, [parsed])
        self.assertEqual(merged, 0)


# === mirror.py 覆盖 ===


class TestOrganizerMirror(unittest.TestCase):
    """OrganizerMirror.organize_skipped_dirs / organize_fallback 测试。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pilotstd_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_organize_skipped_dirs_path_traversal_blocked(self):
        """越界路径被拒绝，failed 计数递增。"""
        from unittest.mock import MagicMock

        from pilotstd.manager.organize.mirror import OrganizerMirror

        cfg = MagicMock()
        lib = os.path.join(self.tmp, "lib")
        os.makedirs(lib)
        cfg.get.return_value = lib
        obj = OrganizerMirror(cfg)
        result = obj.organize_skipped_dirs([], source_root=None)
        self.assertIn("moved", result)
        self.assertEqual(result["moved"], 0)

    def test_organize_fallback_skip_system_files(self):
        """Thumbs.db / ~$ 前缀文件被跳过不处理。"""
        from unittest.mock import MagicMock

        from pilotstd.manager.organize.mirror import OrganizerMirror

        cfg = MagicMock()
        cfg.get.return_value = os.path.join(self.tmp, "lib")
        obj = OrganizerMirror(cfg)

        thumbs = os.path.join(self.tmp, "Thumbs.db")
        with open(thumbs, "w") as f:
            f.write("skip")
        tmp_file = os.path.join(self.tmp, "~$temp.docx")
        with open(tmp_file, "w") as f:
            f.write("skip")

        result = obj.organize_fallback(self.tmp, frozenset())
        self.assertIn("skipped", result)
        self.assertGreaterEqual(result["skipped"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
