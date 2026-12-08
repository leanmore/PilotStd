# tests/test_archive_pipeline_v2_external_loop.py
"""归档管道 v2：外部送回/兜底循环切断失败测试（实现前预期失败）。"""

from __future__ import annotations

import importlib

from pilotstd.core.db import Database


def test_external_writes_module_and_external_inbox_contract() -> None:
    mod = importlib.import_module("pilotstd.monitor.external_writes")
    assert hasattr(mod, "external_inbox_for"), "必须有 inbox/_external/<日期> 路径契约"
    assert hasattr(mod, "is_external_inbox"), "fallback/monitor 必须识别并跳过 _external"
    assert hasattr(mod, "record_sent_to_inbox"), "外部送回必须持久化到审计"


def test_sent_record_survives_restart(tmp_path) -> None:
    """D8：内存 ignore 只加速；正确性靠持久化 sent 记录，重启后仍在。"""
    mod = importlib.import_module("pilotstd.monitor.external_writes")
    db = Database(str(tmp_path / "external.db"))
    try:
        target = str(tmp_path / "inbox/_external/2026-12-08/orphan.pdf")
        mod.record_sent_to_inbox(
            db,
            original_path="/standards/orphan.pdf",
            inbox_path=target,
            sent_at="2026-12-08T00:00:00+08:00",
        )
        assert mod.was_sent_to_inbox(db, "/standards/orphan.pdf") is True
        # 新实例仍能读到（持久化，不是进程内 set）
        db.close()
        db2 = Database(str(tmp_path / "external.db"))
        try:
            assert mod.was_sent_to_inbox(db2, "/standards/orphan.pdf") is True
        finally:
            db2.close()
    finally:
        pass


def test_external_inbox_is_terminal_for_fallback(tmp_path) -> None:
    mod = importlib.import_module("pilotstd.monitor.external_writes")
    root = tmp_path / "inbox"
    ext = root / "_external" / "2026-12-08" / "orphan.pdf"
    ext.parent.mkdir(parents=True)
    ext.write_text("x", encoding="utf-8")
    assert mod.is_external_inbox(str(ext)) is True
    assert mod.is_external_inbox(str(root / "normal.pdf")) is False
