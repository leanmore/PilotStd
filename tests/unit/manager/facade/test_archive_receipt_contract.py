# tests/unit/manager/facade/test_archive_receipt_contract.py
"""BUG-1 真实门面契约：`archive_standards()` 必须逐条回调 `on_result(idx, status)`。

回归背景（2026-12-01 Win B0）：`archive_standards()` 声明并接收 `on_result`，却**从未调用**
——Win UI/自动管线依赖逐条回执刷新表格与汇总，导致文件实际已移动、界面恒显示
「已归档 0 个文件，跳过 0 个」、任务中心 0/0。

旧 GUI 用例用「替身自己回调」掩盖了真实契约（`tests/gui/test_archive_worker.py` 的
mock manager 在 fake_archive 里手动调用 `on_result`），故本文件用**真实 OrganizerService**
与临时文件做端到端断言：回执只能由门面按 `result["items"]` 回放产生。
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pilotstd.manager.facade._organize import OrganizeHandler
from pilotstd.manager.facade._receipts import (
    ARCHIVE_FAILED,
    ARCHIVE_MOVED,
    ARCHIVE_SKIPPED,
)
from pilotstd.manager.organize import OrganizerService
from pilotstd.models import ParsedStdInfo
from pilotstd.organizer.dir_builder import DirBuilder
from pilotstd.organizer.mover import FileMover


def _make_cfg(library_root: str) -> MagicMock:
    """最小配置替身：只回答归档链路真正读取的两个键。"""
    cfg = MagicMock()
    cfg.get.side_effect = lambda key, default=None: (
        library_root
        if key == "storage.root_dir"
        else {}
        if key == "scan.code_mapping"
        else default
    )
    return cfg


def _make_parsed(source_path: str = "", number: int = 1, std_name: str = "测试标准") -> ParsedStdInfo:
    return ParsedStdInfo(
        raw_filename=f"GB {number}-2020 测试.pdf",
        logical_code="GB",
        number=number,
        year=2020,
        raw_number=str(number),
        std_name=std_name,
        source_path=source_path,
        effect_status="现行",
    )


def _make_file_index() -> SimpleNamespace:
    """file_index 替身：去重查询恒空、索引写入与 standards 落库不产生副作用。"""
    return SimpleNamespace(
        upsert=lambda **kwargs: None,
        find_by_standard=lambda *args: [],
        remove=lambda path: None,
        db=SimpleNamespace(execute=lambda *args: None),
    )


def _make_core(library_root) -> SimpleNamespace:
    """用真实 OrganizerService（真实文件移动）构造门面核心替身。"""
    lib = library_root / "lib"
    lib.mkdir(parents=True, exist_ok=True)
    cfg = _make_cfg(str(lib))
    dir_builder = DirBuilder(str(lib))
    svc = OrganizerService(cfg, _make_file_index(), dir_builder, FileMover(dir_builder))
    return SimpleNamespace(
        organizer_svc=svc,
        db=SimpleNamespace(fetchone=lambda *args: None),
        parsed_results=[],
        notification_mgr=None,
        validity_checker=None,
        pending_svc=None,
    )


class TestArchiveReceiptRealContract:
    """真实 OrganizerService + 临时文件：回执必须来自门面，而不是替身自回调。"""

    def test_receipts_replayed_for_every_input(self, tmp_path) -> None:
        core = _make_core(tmp_path)
        handler = OrganizeHandler(core)

        moved_file = tmp_path / "src" / "GB 1-2020 测试.pdf"
        moved_file.parent.mkdir()
        moved_file.write_text("content", encoding="utf-8")
        p1 = _make_parsed(str(moved_file), number=1)
        p2 = _make_parsed("", number=2)  # 无源文件 → 跳过（非失败）
        p3 = _make_parsed("", number=1)  # 与 p1 同标准号 → organize 入口去重 ⇒ 无逐条结果

        receipts: list[tuple[int, str]] = []
        result = handler.archive_standards(
            parsed_list=[p1, p2, p3],
            on_result=lambda idx, status: receipts.append((idx, status)),
        )

        # 每条输入恰好一个回执，且下标就是输入下标
        assert [idx for idx, _status in receipts] == [0, 1, 2]
        assert receipts[0] == (0, ARCHIVE_MOVED)
        assert receipts[1] == (1, ARCHIVE_SKIPPED)
        # 去重项没有 organizer 逐条结果 → 回执"跳过"（保证 已归档+失败+跳过 == 输入总数）
        assert receipts[2] == (2, ARCHIVE_SKIPPED)
        # 计数与回执一致：moved 1、failed 0
        assert result["moved"] == 1
        assert result["failed"] == 0
        # 文件确实移动到库目录
        assert not moved_file.exists()

    def test_no_callback_when_organizer_returns_no_items(self, tmp_path) -> None:
        """旧替身/降级路径（无 `items` 键）不得虚构回执（保持既有语义）。"""
        core = _make_core(tmp_path)
        core.organizer_svc = MagicMock()
        core.organizer_svc.organize.return_value = {"moved": 1, "failed": 0, "skipped_exists": 0}
        handler = OrganizeHandler(core)

        on_result = MagicMock()
        handler.archive_standards(parsed_list=[_make_parsed("", number=1)], on_result=on_result)

        on_result.assert_not_called()


class TestArchiveReceiptOutcomeMapping:
    """门面回放按 `result["items"]` 的 outcome 映射回执（替身只返回数据、不回调）。"""

    def test_outcomes_mapped_without_self_callback(self, tmp_path) -> None:
        core = _make_core(tmp_path)
        core.organizer_svc = MagicMock()
        # 替身只返回结构化结果，**不**调用 on_result —— 回执必须由门面自己回放。
        core.organizer_svc.organize.return_value = {
            "moved": 1,
            "failed": 1,
            "skipped_exists": 1,
            "items": [
                {"number": "GB 1-2020", "from": "/src/a.pdf", "outcome": "moved"},
                {"number": "GB 2-2020", "from": "/src/b.pdf", "outcome": "word_mirrored"},
                {"number": "GB 3-2020", "from": "/src/c.pdf", "outcome": "failed"},
                {"number": "GB 4-2020", "from": "/src/d.pdf", "outcome": "dedup_skipped"},
            ],
        }
        handler = OrganizeHandler(core)
        items = [
            _make_parsed("/src/a.pdf", number=1),
            _make_parsed("/src/b.pdf", number=2),
            _make_parsed("/src/c.pdf", number=3),
            _make_parsed("/src/d.pdf", number=4),
        ]

        receipts: list[tuple[int, str]] = []
        handler.archive_standards(
            parsed_list=items,
            on_result=lambda idx, status: receipts.append((idx, status)),
        )

        assert receipts == [
            (0, ARCHIVE_MOVED),
            (1, ARCHIVE_MOVED),
            (2, ARCHIVE_FAILED),
            (3, ARCHIVE_SKIPPED),
        ]

    def test_missing_item_matched_by_standard_number(self, tmp_path) -> None:
        """无源路径的条目按标准号匹配（organizer 的 `from` 为空串）。"""
        core = _make_core(tmp_path)
        core.organizer_svc = MagicMock()
        core.organizer_svc.organize.return_value = {
            "moved": 0,
            "failed": 1,
            "items": [{"number": "GB 9-2020", "from": "", "outcome": "failed"}],
        }
        handler = OrganizeHandler(core)

        receipts: list[tuple[int, str]] = []
        handler.archive_standards(
            parsed_list=[_make_parsed("", number=9)],
            on_result=lambda idx, status: receipts.append((idx, status)),
        )

        assert receipts == [(0, ARCHIVE_FAILED)]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
