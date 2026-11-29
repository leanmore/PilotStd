# tests/ops/test_backup_drill_script.py
"""离线脚本 `scripts/ops/backup_drill.py` 的受控测试（零网络、零生产库）。

只测 `--dry-run` 路径：脚本在临时目录自造假备份并走完整校验链路；
另验证假备份本身含演练要求的三个关键表（否则"通过"是假绿）。
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

OPS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts" / "ops"
sys.path.insert(0, str(OPS_DIR))

import backup_drill as cli  # noqa: E402


def test_dry_run_passes_with_temp_fake_backup(capsys):
    """`--dry-run` 必须自造假备份并输出通过的报告（退出码 0）。"""
    rc = cli.main(["--dry-run"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert '"ok": true' in out
    assert "pilotstd_20260101_050000.bak" in out
    assert '"reason": "ok"' in out


def test_fake_backup_contains_critical_tables(tmp_path):
    """假备份必须真的含 file_index / standards / notification_log，否则演练会缺表。"""
    backup = cli._create_fake_backup(tmp_path / "backups")
    conn = sqlite3.connect(backup)
    try:
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        file_rows = conn.execute("SELECT COUNT(*) FROM file_index").fetchone()[0]
    finally:
        conn.close()
    assert {"file_index", "standards", "notification_log"} <= names
    assert file_rows >= 2
    assert backup.name.startswith("pilotstd_") and backup.suffix == ".bak"


def test_dry_run_does_not_need_production_db(monkeypatch, capsys):
    """dry-run 不得解析本机 data 目录：把真实入口改成抛错即可证明它不会被调用。"""
    import pilotstd.core.config as core_config

    def fail_if_called():
        raise AssertionError("dry-run 不应读取本机 data 目录")

    monkeypatch.setattr(core_config, "get_db_path", fail_if_called)
    assert cli.main(["--dry-run"]) == 0
    capsys.readouterr()
