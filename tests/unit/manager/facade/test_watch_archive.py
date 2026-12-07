"""#9 文件监听落盘自动归档（`manager/facade/_watch_archive.py`）单元测试。

锁三条契约：
1. **环终止**：目标路径 == 源路径 ⇒ 判定「已在归档位置」跳过，不再调归档入口
   （否则归档 move 事件会再触发归档，形成环）；
2. **只走既有入口**：解析成功后调用 `handler.archive_standards([parsed], notify=False)`，
   不复制归档/搬移/去重算法；
3. **失败逐条可见**：按逐条 `outcome/reason_code/reason` 分级记录，不静默。
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

from pilotstd.manager.facade._organize import OrganizeHandler
from pilotstd.manager.facade._watch_archive import archive_watched_file

_UNSET = object()


class _FakeHandler:
    """最小 handler 替身：只需 parser / target_path / archive_standards 三个接触面。"""

    def __init__(
        self,
        *,
        parsed: Any = _UNSET,
        target: str = "",
        archive_result: dict[str, Any] | None = None,
        target_error: Exception | None = None,
    ) -> None:
        parsed = SimpleNamespace() if parsed is _UNSET else parsed
        self._core = SimpleNamespace(parser=SimpleNamespace(parse=lambda _name: parsed))
        self._target = target
        self._target_error = target_error
        self._archive_result = archive_result or {"moved": 0, "items": []}
        self.archive_calls: list[tuple[list[Any], bool]] = []

    def target_path(self, parsed: Any) -> str:
        if self._target_error is not None:
            raise self._target_error
        return self._target

    def archive_standards(self, parsed_list: list[Any], notify: bool = True) -> dict[str, Any]:
        self.archive_calls.append((parsed_list, notify))
        return self._archive_result


class TestArchiveWatchedFile:
    def test_unparsed_filename_is_reported_not_silent(self, caplog) -> None:
        """解析失败：返回 unparsed + reason_code，不调归档入口，日志留痕。"""
        handler = _FakeHandler(parsed=None)
        with caplog.at_level(logging.INFO, logger="pilotstd.manager.facade._watch_archive"):
            result = archive_watched_file(handler, "/lib/任意的文件名.pdf")  # type: ignore[arg-type]

        assert result["outcome"] == "unparsed"
        assert result["reason_code"] == "unparsed_filename"
        assert handler.archive_calls == []
        assert "不可解析" in caplog.text

    def test_already_at_target_skips_archive_entry(self) -> None:
        """目标路径 == 源路径 ⇒ already_archived，不调用归档入口（环终止判据）。"""
        handler = _FakeHandler(target="/lib/GB/GB_T_12345-2020.pdf")
        result = archive_watched_file(handler, "/lib/GB/GB_T_12345-2020.pdf")  # type: ignore[arg-type]

        assert result["outcome"] == "already_archived"
        assert result["moved"] == 0
        assert handler.archive_calls == [], "已在归档位置的文件不得再次进入归档（会形成事件环）"

    def test_moved_file_uses_archive_standards_with_notify_false(self, caplog) -> None:
        """正常归档：走 archive_standards(notify=False)，逐条回执透露 moved。"""
        handler = _FakeHandler(
            target="/lib/GB/GB_T_12345-2020.pdf",
            archive_result={
                "moved": 1,
                "items": [{"outcome": "moved", "reason_code": "", "reason": "", "to": "/lib/GB/GB_T_12345-2020.pdf"}],
            },
        )
        with caplog.at_level(logging.INFO, logger="pilotstd.manager.facade._watch_archive"):
            result = archive_watched_file(handler, "/lib/inbox/GB_T_12345-2020.pdf")  # type: ignore[arg-type]

        assert result["outcome"] == "moved"
        assert result["moved"] == 1
        assert len(handler.archive_calls) == 1
        parsed_list, notify = handler.archive_calls[0]
        assert notify is False, "单文件自动归档不得按批刷通知"
        assert parsed_list[0].source_path == "/lib/inbox/GB_T_12345-2020.pdf"
        assert "自动归档完成" in caplog.text

    def test_dedup_is_expected_skip_not_warning(self, caplog) -> None:
        """目标已存在同内容 → dedup_skipped 记 INFO，不是 WARNING。"""
        handler = _FakeHandler(
            target="/lib/GB/GB_T_12345-2020.pdf",
            archive_result={"moved": 0, "items": [{"outcome": "dedup_skipped", "reason": "同名同内容，已存在"}]},
        )
        with caplog.at_level(logging.INFO, logger="pilotstd.manager.facade._watch_archive"):
            result = archive_watched_file(handler, "/lib/inbox/GB_T_12345-2020.pdf")  # type: ignore[arg-type]

        assert result["outcome"] == "dedup_skipped"
        assert "自动归档跳过" in caplog.text
        assert not [r for r in caplog.records if r.levelno >= logging.WARNING]

    def test_failed_item_logs_reason_code(self, caplog) -> None:
        """归档失败：WARNING 带 reason_code/reason，返回结构可断言（不静默）。"""
        handler = _FakeHandler(
            target="/lib/GB/GB_T_12345-2020.pdf",
            archive_result={
                "moved": 0,
                "items": [{"outcome": "failed", "reason_code": "permission_denied", "reason": "文件被占用"}],
            },
        )
        with caplog.at_level(logging.WARNING, logger="pilotstd.manager.facade._watch_archive"):
            result = archive_watched_file(handler, "/lib/inbox/GB_T_12345-2020.pdf")  # type: ignore[arg-type]

        assert result["outcome"] == "failed"
        assert result["reason_code"] == "permission_denied"
        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert warnings, "归档失败必须留 WARNING 日志"
        assert "permission_denied" in caplog.text

    def test_target_path_error_still_archives(self, caplog) -> None:
        """目标路径算不出（如异常数据）→ 记 WARNING，但仍交给归档入口判定（不因判据失败丢文件）。"""
        handler = _FakeHandler(
            target_error=RuntimeError("bad parsed"),
            archive_result={"moved": 1, "items": [{"outcome": "moved", "to": "/lib/GB/x.pdf"}]},
        )
        result = archive_watched_file(handler, "/lib/inbox/GB_T_12345-2020.pdf")  # type: ignore[arg-type]

        assert result["outcome"] == "moved"
        assert len(handler.archive_calls) == 1
        assert any(r.levelno == logging.WARNING for r in caplog.records)

    def test_empty_items_falls_back_to_moved_count(self) -> None:
        """旧替身/降级路径不给逐条 items 时，用 moved 计数推断 outcome（不虚构条目）。"""
        handler = _FakeHandler(target="/lib/GB/x.pdf", archive_result={"moved": 1, "items": []})
        result = archive_watched_file(handler, "/lib/inbox/x.pdf")  # type: ignore[arg-type]

        assert result["outcome"] == "moved"
        assert result["moved"] == 1


class TestOrganizeHandlerWiring:
    """OrganizeHandler 的委托接触面：target_path / archive_watched_file。"""

    def test_target_path_delegates_to_organizer_service(self) -> None:
        """`target_path` 与 organizer 使用同一 `FileMover` 实现（不复制路径算法）。"""
        sentinel = object()
        svc = SimpleNamespace(target_path=lambda parsed: "/lib/GB/target.pdf")
        handler = OrganizeHandler(SimpleNamespace(organizer_svc=svc))  # type: ignore[arg-type]

        assert handler.target_path(sentinel) == "/lib/GB/target.pdf"  # type: ignore[arg-type]

    def test_archive_watched_file_delegates(self, monkeypatch) -> None:
        """`archive_watched_file` 委托到 `_watch_archive`（handler 自身不堆逻辑，守 G-010）。"""
        parsed = SimpleNamespace(source_path="", std_name="x")
        svc = SimpleNamespace(target_path=lambda parsed: "/lib/GB/target.pdf")
        core = SimpleNamespace(
            organizer_svc=svc,
            parser=SimpleNamespace(parse=lambda _name: parsed),
        )
        handler = OrganizeHandler(core)  # type: ignore[arg-type]
        captured: dict[str, Any] = {}

        def _fake_archive(parsed_list: list[Any], notify: bool = True) -> dict[str, Any]:
            captured["parsed_list"] = parsed_list
            captured["notify"] = notify
            return {"moved": 0, "items": [{"outcome": "dedup_skipped"}]}

        monkeypatch.setattr(handler, "archive_standards", _fake_archive)

        result = handler.archive_watched_file("/lib/inbox/x.pdf")

        assert result["outcome"] == "dedup_skipped"
        assert captured["notify"] is False
        assert captured["parsed_list"][0] is parsed
