"""0.274.17：retire 原语签名/隔离路径/显式附件根。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pilotstd.core.retire import retire_path


def test_retire_default_quarantine_and_relative_path(tmp_path) -> None:
    root = tmp_path / "standards"
    src = root / "GB 国家标准" / "a.pdf"
    src.parent.mkdir(parents=True)
    src.write_bytes(b"x")
    calls = []
    target = retire_path(str(src), root=str(root), reason="retention", ledger=lambda a, d: calls.append((a, d)))
    assert not src.exists()
    assert target.startswith(str(root / "_quarantine" / "retention"))
    assert Path(target).parts[-2:] == ("GB 国家标准", "a.pdf")
    assert calls and calls[0][0] == "RETENTION_RETIRE"
    assert calls[0][1]["reason"] == "retention"


def test_retire_explicit_attachment_quarantine(tmp_path) -> None:
    root = tmp_path / "announcements"
    src = root / "gb" / "2026年第30号.pdf"
    src.parent.mkdir(parents=True)
    src.write_bytes(b"x")
    q = tmp_path / "announcement_quarantine"
    target = retire_path(str(src), root=str(root), quarantine_root=str(q), reason="attachment_retention")
    assert Path(target) == q / "gb" / "2026年第30号.pdf"
    assert Path(target).read_bytes() == b"x"


def test_retire_rejects_outside_root_and_missing(tmp_path) -> None:
    root = tmp_path / "standards"
    root.mkdir()
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"x")
    with pytest.raises(ValueError):
        retire_path(str(outside), root=str(root), reason="x")
    with pytest.raises(FileNotFoundError):
        retire_path(str(root / "gone.pdf"), root=str(root), reason="x")
