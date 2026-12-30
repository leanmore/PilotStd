"""M4 Win 真实窗口关闭：_quit_app（标题栏关闭与托盘退出共同路径）停止 B worker。"""

from __future__ import annotations

import pilotstd.archive_pdf.b_worker as b_worker


def test_quit_app_stops_archive_pdf_worker(window, monkeypatch) -> None:
    """退出应用前先停本地正文 worker；幂等且不依赖管理器是否就绪。"""
    calls: list[str] = []
    monkeypatch.setattr(b_worker, "stop_queue_worker", lambda: calls.append("stop"))
    monkeypatch.setattr(window, "_mgr_ready", False)
    window._quit_app()
    assert calls == ["stop"]
