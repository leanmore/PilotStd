"""0.274.21：retire AST 白名单新增恢复临时目录清理与隔离区到期移除（均带理由）。"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_new_retire_whitelist_entries_have_reasons() -> None:
    data = json.loads((ROOT / "scripts" / "retire_ast_whitelist.json").read_text(encoding="utf-8"))
    entries = {(item["file"], item["function"]): item for item in data["entries"]}
    for key in (
        ("pilotstd/manager/backup_restore.py", "restore_backup"),
        ("pilotstd/core/retention_groups.py", "cleanup_quarantine"),
    ):
        assert key in entries, key
        assert entries[key]["reason"].strip(), key
