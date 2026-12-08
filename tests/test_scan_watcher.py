# tests/test_scan_watcher.py
"""pilotstd/scan/watcher.py 单元测试 — 覆盖文件事件处理和监控器生命周期。

2026-12-07（#9）：补「落盘后自动归档」契约——去抖、回调异常隔离、删除/停止取消 timer、
`watchdog.auto_archive` 开关退回只索引。
"""

import logging
import os
import time
from unittest.mock import MagicMock, patch

import pytest

from pilotstd.core.status import Status
from pilotstd.scan.watcher import FileWatcher, FileWatchHandler


def _wait_until(predicate, timeout: float = 3.0) -> bool:
    """轮询等待条件成立（timer 线程异步，禁止固定 sleep 断言）。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class TestFileWatchHandler:
    """FileWatchHandler — 文件事件处理器测试。"""

    @pytest.fixture
    def mock_index(self):
        return MagicMock()

    @pytest.fixture
    def mock_parser(self):
        parser = MagicMock()
        parsed = MagicMock()
        parsed.logical_code = "GB"
        parsed.number = 12345
        parsed.year = 2020
        parsed.part = None
        parsed.std_name = "测试标准"
        parsed.effect_status = Status.ACTIVE.value
        parsed.raw_number = "12345"
        parser.parse.return_value = parsed
        return parser

    @pytest.fixture
    def handler(self, mock_index, mock_parser):
        return FileWatchHandler(
            file_index=mock_index,
            parser=mock_parser,
            patterns=["*.pdf", "*.doc"],
            ignore_patterns=["*~*"],
            skip_dir_patterns=["过期作废"],
        )

    def test_init_stores_dependencies(self, handler, mock_index, mock_parser):
        """初始化后依赖和模式应正确存储。"""
        assert handler._file_index is mock_index
        assert handler._parser is mock_parser
        assert handler._skip_dir_patterns == ["过期作废"]

    def test_should_skip_matching_dir(self, handler):
        """路径包含跳过目录时应返回 True。"""
        assert handler._should_skip(os.path.join("/root", "过期作废", "file.pdf")) is True

    def test_should_skip_not_matching(self, handler):
        """正常路径不应被跳过。"""
        assert handler._should_skip("/root/normal/file.pdf") is False

    def test_should_skip_case_insensitive(self, handler):
        """跳过检查应大小写不敏感。"""
        assert handler._should_skip("/root/过期作废/sub/file.pdf") is True

    def test_on_created_with_valid_file(self, handler, tmp_path):
        """文件创建事件应触发索引更新。"""
        test_file = tmp_path / "test.pdf"
        test_file.write_text("dummy content")
        mock_event = MagicMock()
        mock_event.src_path = str(test_file)
        handler.on_created(mock_event)
        # 文件存在时应调用 file_index.upsert
        assert handler._file_index.upsert.called

    def test_on_created_skips_in_excluded_dir(self, handler):
        """排除目录下的文件创建应被跳过。"""
        mock_event = MagicMock()
        mock_event.src_path = os.path.join("/root", "过期作废", "file.pdf")
        handler.on_created(mock_event)
        assert not handler._file_index.upsert.called

    def test_on_modified(self, handler, tmp_path):
        """文件修改事件应触发重新索引。"""
        test_file = tmp_path / "test.pdf"
        test_file.write_text("content")
        mock_event = MagicMock()
        mock_event.src_path = str(test_file)
        handler.on_modified(mock_event)
        assert handler._file_index.upsert.called

    def test_on_deleted(self, handler):
        """文件删除事件应软删索引（D1：保留登记并标 missing）。"""
        mock_event = MagicMock()
        mock_event.src_path = "/root/normal/file.pdf"
        handler.on_deleted(mock_event)
        handler._file_index.mark_missing.assert_called_once_with("/root/normal/file.pdf")

    def test_on_deleted_skips_excluded_dir(self, handler):
        """排除目录下的文件删除不应触发索引移除。"""
        mock_event = MagicMock()
        mock_event.src_path = os.path.join("/root", "过期作废", "file.pdf")
        handler.on_deleted(mock_event)
        assert not handler._file_index.remove.called

    def test_on_deleted_handles_remove_exception(self, handler):
        """索引移除异常应被静默处理。"""
        handler._file_index.remove.side_effect = RuntimeError("boom")
        mock_event = MagicMock()
        mock_event.src_path = "/root/normal/file.pdf"
        handler.on_deleted(mock_event)
        # 不应抛出异常

    def test_on_moved(self, handler, tmp_path):
        """文件移动应删除旧索引并添加新索引。"""
        src_file = tmp_path / "old.pdf"
        src_file.write_text("content")
        dst_file = tmp_path / "new.pdf"
        dst_file.write_text("content")
        mock_event = MagicMock()
        mock_event.src_path = str(src_file)
        mock_event.dest_path = str(dst_file)
        handler.on_moved(mock_event)
        handler._file_index.remove.assert_called_once_with(str(src_file))
        assert handler._file_index.upsert.called

    def test_on_moved_skips_excluded_dest(self, handler):
        """目标在排除目录下的移动事件应被跳过。"""
        mock_event = MagicMock()
        mock_event.src_path = "/root/normal/old.pdf"
        mock_event.dest_path = os.path.join("/root", "过期作废", "new.pdf")
        handler.on_moved(mock_event)
        assert not handler._file_index.upsert.called

    def test_handle_new_or_modified_handles_permission_error(self, handler, tmp_path):
        """文件被锁定时应静默处理而不是抛出异常。"""
        test_file = tmp_path / "test.pdf"
        test_file.write_text("content")
        mock_event = MagicMock()
        mock_event.src_path = str(test_file)
        with patch("pilotstd.core.file_utils.hash_file_content", side_effect=OSError("permission denied")):
            handler.on_created(mock_event)
        # 不应抛出异常


class TestFileWatcher:
    """FileWatcher — 文件系统监控器生命周期测试。"""

    @pytest.fixture
    def mock_index(self):
        return MagicMock()

    @pytest.fixture
    def mock_parser(self):
        return MagicMock()

    @pytest.fixture
    def mock_config(self):
        cfg = MagicMock()
        cfg.get.side_effect = lambda key, default=None: {
            "scan.extensions": [".pdf"],
            "scan.skip_folders": ["过期作废"],
            "scan.exclude_patterns": [],
        }.get(key, default)
        return cfg

    @pytest.fixture
    def watcher(self, mock_index, mock_parser, mock_config):
        return FileWatcher(file_index=mock_index, parser=mock_parser, config_manager=mock_config)

    def test_init_stores_dependencies(self, watcher, mock_index, mock_parser):
        """初始化后依赖应正确存储。"""
        assert watcher._file_index is mock_index
        assert watcher._parser is mock_parser
        assert watcher._observer is None

    def test_init_config_defaults(self, watcher):
        """配置默认值应正确解析。"""
        assert watcher._patterns == ["*.pdf"]
        assert watcher._skip_dir_names == ["过期作废"]

    def test_is_running_initially_false(self, watcher):
        """初始化后 is_running 应为 False。"""
        assert watcher.is_running is False

    def test_start_creates_observer(self, watcher, tmp_path):
        """start 应创建 Observer 并在有效目录上调度。"""
        root = tmp_path / "watch"
        root.mkdir()
        with patch("pilotstd.scan.watcher.Observer") as MockObserver:
            mock_obs = MagicMock()
            MockObserver.return_value = mock_obs
            watcher.start([str(root)])
            assert watcher._observer is mock_obs
            mock_obs.schedule.assert_called_once()
            mock_obs.start.assert_called_once()

    def test_start_skips_nonexistent_dir(self, watcher):
        """不存在的目录应跳过并警告。"""
        with patch("pilotstd.scan.watcher.Observer") as MockObserver:
            mock_obs = MagicMock()
            MockObserver.return_value = mock_obs
            watcher.start(["/nonexistent/path"])
            mock_obs.schedule.assert_not_called()

    def test_start_twice_noop(self, watcher, tmp_path):
        """已在运行时重复 start 应为空操作。"""
        root = tmp_path / "watch"
        root.mkdir()
        with patch("pilotstd.scan.watcher.Observer") as MockObserver:
            mock_obs = MagicMock()
            MockObserver.return_value = mock_obs
            watcher.start([str(root)])
            first_observer = watcher._observer
            watcher.start([str(root)])
            assert watcher._observer is first_observer

    def test_stop_cleans_up(self, watcher, tmp_path):
        """stop 应正确停止并清理 observer。"""
        root = tmp_path / "watch"
        root.mkdir()
        with patch("pilotstd.scan.watcher.Observer") as MockObserver:
            mock_obs = MagicMock()
            MockObserver.return_value = mock_obs
            watcher.start([str(root)])
            watcher.stop()
            mock_obs.stop.assert_called_once()
            mock_obs.join.assert_called_once_with(timeout=5)
            assert watcher._observer is None

    def test_stop_without_start_no_error(self, watcher):
        """未启动时 stop 不应抛异常。"""
        watcher.stop()
        assert watcher._observer is None

    def test_is_running_when_observer_alive(self, watcher, tmp_path):
        """Observer 存活时 is_running 应为 True。"""
        root = tmp_path / "watch"
        root.mkdir()
        with patch("pilotstd.scan.watcher.Observer") as MagicMockObserver:
            mock_obs = MagicMock()
            mock_obs.is_alive.return_value = True
            MagicMockObserver.return_value = mock_obs
            watcher.start([str(root)])
            assert watcher.is_running is True


# ════════════════════════════════════════════════════════════
# #9：落盘后自动归档（可注入回调 + 去抖 + 失败不打断监听）
# ════════════════════════════════════════════════════════════


class TestWatcherAutoArchive:
    """FileWatchHandler 的自动归档回调契约。"""

    @pytest.fixture
    def parsed(self):
        parsed = MagicMock()
        parsed.logical_code = "GB"
        parsed.number = 12345
        parsed.year = 2020
        parsed.part = None
        parsed.std_name = "测试标准"
        parsed.effect_status = Status.ACTIVE.value
        parsed.raw_number = "12345"
        return parsed

    @pytest.fixture
    def handler_with_archive(self, parsed):
        parser = MagicMock()
        parser.parse.return_value = parsed
        calls: list[str] = []

        def callback(path: str) -> None:
            calls.append(path)

        handler = FileWatchHandler(
            file_index=MagicMock(),
            parser=parser,
            patterns=["*.pdf"],
            skip_dir_patterns=["过期作废"],
            archive_callback=callback,
            archive_delay_seconds=0.01,
        )
        handler.archive_calls = calls  # type: ignore[attr-defined]  # 测试观测点
        return handler

    def test_created_file_triggers_archive_once(self, handler_with_archive, tmp_path):
        """文件创建 → 索引更新 + 去抖后调用一次归档回调。"""
        target = tmp_path / "GB_T_12345-2020.pdf"
        target.write_text("content")
        event = MagicMock()
        event.src_path = str(target)

        handler_with_archive.on_created(event)

        assert handler_with_archive._file_index.upsert.called
        assert _wait_until(lambda: len(handler_with_archive.archive_calls) == 1)  # type: ignore[attr-defined]
        assert handler_with_archive.archive_calls == [str(target)]  # type: ignore[attr-defined]

    def test_burst_events_are_debounced(self, handler_with_archive, tmp_path):
        """created+modified 连发只归档一次（同路径 timer 被后一个事件覆盖）。"""
        target = tmp_path / "GB_T_12345-2020.pdf"
        target.write_text("content")
        event = MagicMock()
        event.src_path = str(target)

        handler_with_archive.on_created(event)
        handler_with_archive.on_modified(event)
        handler_with_archive.on_modified(event)

        assert _wait_until(lambda: len(handler_with_archive.archive_calls) == 1)  # type: ignore[attr-defined]
        time.sleep(0.1)
        assert len(handler_with_archive.archive_calls) == 1  # type: ignore[attr-defined]

    def test_callback_exception_does_not_break_watcher(self, parsed, tmp_path, caplog):
        """归档回调抛异常 → 只记 WARNING，不抛给 watchdog 线程。"""
        parser = MagicMock()
        parser.parse.return_value = parsed

        def _boom(path: str) -> None:
            raise RuntimeError("archive boom")

        handler = FileWatchHandler(
            file_index=MagicMock(),
            parser=parser,
            patterns=["*.pdf"],
            archive_callback=_boom,
            archive_delay_seconds=0.01,
        )
        target = tmp_path / "GB_T_12345-2020.pdf"
        target.write_text("content")
        event = MagicMock()
        event.src_path = str(target)

        with caplog.at_level(logging.WARNING, logger="pilotstd.scan.watcher"):
            handler.on_created(event)
            assert _wait_until(lambda: "自动归档回调失败" in caplog.text)

    def test_deleted_file_cancels_pending_archive(self, handler_with_archive, tmp_path):
        """删除事件应取消未到期的归档 timer（不归档已消失文件）。"""
        target = tmp_path / "GB_T_12345-2020.pdf"
        target.write_text("content")
        created = MagicMock()
        created.src_path = str(target)
        handler_with_archive._archive_delay = 0.3  # 拉长窗口确保删除先到
        handler_with_archive.on_created(created)

        deleted = MagicMock()
        deleted.src_path = str(target)
        handler_with_archive.on_deleted(deleted)

        time.sleep(0.5)
        assert handler_with_archive.archive_calls == []  # type: ignore[attr-defined]

    def test_unparsed_file_still_notifies_archive_entry(self, tmp_path):
        """不可解析文件也调归档入口：由归档侧逐条记录原因（不静默丢文件）。"""
        parser = MagicMock()
        parser.parse.return_value = None
        calls: list[str] = []
        handler = FileWatchHandler(
            file_index=MagicMock(),
            parser=parser,
            patterns=["*.pdf"],
            archive_callback=calls.append,
            archive_delay_seconds=0.01,
        )
        target = tmp_path / "random.pdf"
        target.write_text("content")
        event = MagicMock()
        event.src_path = str(target)

        handler.on_created(event)
        assert _wait_until(lambda: calls == [str(target)])

    def test_no_callback_keeps_index_only_behavior(self, parsed, tmp_path):
        """未注入回调（watchdog.auto_archive=false / 旧调用）→ 只索引、不起 timer。"""
        parser = MagicMock()
        parser.parse.return_value = parsed
        handler = FileWatchHandler(file_index=MagicMock(), parser=parser, patterns=["*.pdf"])
        target = tmp_path / "GB_T_12345-2020.pdf"
        target.write_text("content")
        event = MagicMock()
        event.src_path = str(target)

        handler.on_created(event)

        assert handler._file_index.upsert.called
        assert handler._archive_timers == {}


class TestFileWatcherArchiveWiring:
    """FileWatcher：回调注入 / 开关 / stop 取消。"""

    @pytest.fixture
    def mock_config(self):
        def _get(key, default=None):
            return {
                "scan.extensions": [".pdf"],
                "scan.skip_folders": ["过期作废"],
                "scan.exclude_patterns": [],
                "watchdog.auto_archive": True,
            }.get(key, default)

        cfg = MagicMock()
        cfg.get.side_effect = _get
        return cfg

    def test_callback_passed_to_handler(self, mock_config):
        """注入的归档回调传到 FileWatchHandler。"""
        callback = MagicMock()
        watcher = FileWatcher(
            file_index=MagicMock(),
            parser=MagicMock(),
            config_manager=mock_config,
            archive_callback=callback,
            archive_delay_seconds=0.01,
        )
        with patch("pilotstd.scan.watcher.Observer") as MockObserver:
            MockObserver.return_value = MagicMock()
            watcher.start([str(os.getcwd())])
        assert watcher._handler is not None
        assert watcher._handler._archive_callback is callback
        watcher.stop()

    def test_auto_archive_false_disables_callback(self):
        """`watchdog.auto_archive=false` → 退回只索引（handler 不持有回调）。"""
        cfg = MagicMock()
        cfg.get.side_effect = lambda key, default=None: (
            False if key == "watchdog.auto_archive" else {"scan.extensions": [".pdf"]}.get(key, default)
        )
        watcher = FileWatcher(
            file_index=MagicMock(),
            parser=MagicMock(),
            config_manager=cfg,
            archive_callback=MagicMock(),
            archive_delay_seconds=0.01,
        )
        with patch("pilotstd.scan.watcher.Observer") as MockObserver:
            MockObserver.return_value = MagicMock()
            watcher.start([str(os.getcwd())])
        assert watcher._handler is not None
        assert watcher._handler._archive_callback is None
        watcher.stop()

    def test_stop_cancels_pending_archives(self, mock_config):
        """stop 应取消未到期 timer（进程退出不再触发归档）。"""
        watcher = FileWatcher(
            file_index=MagicMock(),
            parser=MagicMock(),
            config_manager=mock_config,
            archive_callback=MagicMock(),
            archive_delay_seconds=0.3,
        )
        with patch("pilotstd.scan.watcher.Observer") as MockObserver:
            MockObserver.return_value = MagicMock()
            watcher.start([str(os.getcwd())])
        assert watcher._handler is not None
        watcher._handler._schedule_archive("not-exists.pdf")
        assert watcher._handler._archive_timers
        watcher.stop()
        assert watcher._handler._archive_timers == {}
