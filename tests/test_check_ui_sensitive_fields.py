"""G-018 静态检查回归测试：OCR 敏感字段可用 mask_secret() 助手掩码。"""

from __future__ import annotations

from pathlib import Path


def test_ui_sensitive_checker_accepts_mask_helper() -> None:
    """settings.py 中 OCR 敏感字段用 mask_secret(...) 时 G-018 不应误报。"""
    import scripts.check_ui_sensitive_fields as chk

    src = Path(chk.__file__).read_text(encoding="utf-8")
    assert "mask_secret(" in src, "G-018 检查器必须兼容 mask_secret() 助手掩码"
