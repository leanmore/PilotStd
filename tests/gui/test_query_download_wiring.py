"""GUI-01 regression: Enter Download must invoke the wired download entry."""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from pilotstd.i18n import _ as tr  # noqa: E402
from pilotstd.models import ParsedStdInfo  # noqa: E402
from pilotstd.ui.widgets.base_button import BaseButton  # noqa: E402


def test_enter_download_button_calls_download_entry(window, monkeypatch):
    summary = window._core.query._summary
    assert summary._on_download_cb is not None
    calls: list[str] = []
    monkeypatch.setattr(window._core.download, "on_download", lambda: calls.append("download"))

    item = ParsedStdInfo(
        raw_filename="GB/T 1-2020.pdf",
        logical_code="GB/T",
        number=1,
        year=2020,
        next_action="download",
        stage_status="download_ready",
    )
    summary._parsed_results[:] = [item]
    buckets = summary.build_buckets()
    assert buckets["download"] == [item]

    dlg = summary.build_summary_dialog(buckets, len(summary._parsed_results), True)
    try:
        button = next(b for b in dlg.findChildren(BaseButton) if b.text() == tr("btn_enter_download"))
        assert button.isEnabled()
        button.click()
        assert calls == ["download"]
    finally:
        dlg.deleteLater()
