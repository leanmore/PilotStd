"""GOV-12：fetch_failures.created_at 显式 UTC 写入 + 历史修复脚本（仅副本库演练）。

覆盖：
- 三个写入点（服务端 persistence、Win 附件归档、Docker 后台解析）都显式写 +00:00；
- 修复脚本默认 dry-run 不写库；--apply 先备份 + manifest 再修复；
- --rollback 精确恢复；当前值与 manifest 不符时整体拒绝、不写任何行；
- 重复 apply 幂等；未确认 v73 偏移时不猜测、不误改。
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

from pilotstd.core.time_utils import iso_now_utc, parse_iso

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "repair_fetch_failure_timestamps.py"

_CREATE_FETCH_FAILURES = (
    "CREATE TABLE fetch_failures (id INTEGER PRIMARY KEY AUTOINCREMENT, task_type TEXT NOT NULL, "
    "source_site TEXT NOT NULL, since_date TEXT NOT NULL, error_message TEXT, retry_count INTEGER DEFAULT 0, "
    "last_retry_at TEXT, resolved BOOLEAN DEFAULT FALSE, created_at TEXT DEFAULT CURRENT_TIMESTAMP, "
    "reason_code TEXT NOT NULL DEFAULT '')"
)


@pytest.fixture(scope="module")
def repair_mod():
    """按文件路径加载一次性修复脚本（scripts/ 不是包）。"""
    spec = importlib.util.spec_from_file_location("repair_fetch_failure_timestamps", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclass 解析注解时需要模块已登记在 sys.modules；否则抛 NoneType.__dict__。
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _seed_db(path: Path) -> None:
    """建最小 fetch_failures 并写入六种时间形态的“历史副本库”样本。"""
    conn = sqlite3.connect(str(path))
    conn.execute(_CREATE_FETCH_FAILURES)
    rows = [
        (1, "2026-12-01 10:00:00"),  # SQLite CURRENT_TIMESTAMP 的 UTC naive
        (2, "2026-12-02T10:00:00+08:00"),  # v73 把 UTC 墙上时间误标为本地 +08:00
        (3, "2026-12-03T10:00:00+00:00"),  # 显式 UTC：已正确
        (4, "2026-12-04T10:00:00+09:00"),  # 其它偏移：需人工核对，不自动改
        (5, "2026-12-05T10:00:00Z"),  # Z 结尾 UTC：已正确
        (6, "not-a-time"),  # 不可解析：不改
    ]
    for row_id, created in rows:
        conn.execute(
            "INSERT INTO fetch_failures (id, task_type, source_site, since_date, created_at) "
            "VALUES (?, 'scheduled', 's', '', ?)",
            (row_id, created),
        )
    conn.commit()
    conn.close()


def _snapshot(path: Path) -> dict[int, str]:
    """读取 id -> created_at 快照，用于断言 apply 前后与回滚还原。"""
    conn = sqlite3.connect(str(path))
    try:
        return {int(r[0]): r[1] for r in conn.execute("SELECT id, created_at FROM fetch_failures")}
    finally:
        conn.close()


def _assert_explicit_utc(raw: str) -> None:
    """新写入必须是显式 UTC（+00:00）且可被 parse_iso 识别为 aware UTC。"""
    assert raw.endswith("+00:00")
    dt = parse_iso(raw)
    assert dt is not None and dt.utcoffset() is not None and dt.utcoffset().total_seconds() == 0


def test_iso_now_utc_is_explicit_utc() -> None:
    """新增时间工具返回秒级 UTC +00:00，而不是 naive 或本地偏移。"""
    _assert_explicit_utc(iso_now_utc())


def test_server_record_failure_writes_explicit_utc(tmp_path) -> None:
    """服务端 persistence.record_failure 显式写 created_at（不再依赖 CURRENT_TIMESTAMP）。"""
    from pilotstd.announce.persistence import AnnouncePersistence

    db_path = tmp_path / "server.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(_CREATE_FETCH_FAILURES)
    conn.commit()
    try:
        AnnouncePersistence(conn).record_failure("samr_gb", "网络超时")
        row = conn.execute("SELECT created_at, reason_code FROM fetch_failures").fetchone()
    finally:
        conn.close()
    assert row is not None
    _assert_explicit_utc(row["created_at"])
    assert row["reason_code"] == "timeout"


def test_win_attachment_failure_writes_explicit_utc(tmp_path, monkeypatch) -> None:
    """Win 附件归档失败写入 fetch_failures 时显式写 created_at。"""
    from pilotstd.announcement import _raw_archive

    db_path = tmp_path / "win.db"
    _seed_db(db_path)
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: str(db_path))
    _raw_archive._record_attachment_failure("gb", "A-1", "rel/a.pdf", RuntimeError("disk full"))
    after = _snapshot(db_path)
    new_ids = [i for i in after if i > 6]
    assert new_ids, "附件失败必须写入 fetch_failures"
    _assert_explicit_utc(after[new_ids[0]])


def test_docker_parse_failure_writes_explicit_utc() -> None:
    """Docker 后台解析失败写 fetch_failures 时显式写 created_at。"""
    from docker.api import _announce_detail_parse as parse_mod

    class _FakeDB:
        """只记录 execute 调用，验证 INSERT 列与参数而不依赖真实库。"""

        def __init__(self) -> None:
            self.calls: list[tuple[str, tuple]] = []

        def execute(self, sql: str, params: tuple = ()) -> None:
            self.calls.append((sql, params))

    db = _FakeDB()
    parse_mod._record_parse_failure(
        db,
        announce_no="A-1",
        source_site="announcement_gb",
        pid="p1",
        attachment_url="https://example.invalid/a.pdf",
        reason_code=parse_mod.REASON_DOWNLOAD_FAILED,
        error="boom",
    )
    inserts = [(sql, params) for sql, params in db.calls if "INSERT INTO fetch_failures" in sql]
    assert len(inserts) == 1
    sql, params = inserts[0]
    assert "created_at" in sql
    _assert_explicit_utc(str(params[-1]))


def test_repair_dry_run_does_not_write(tmp_path, repair_mod) -> None:
    """默认 dry-run 只读盘点：不改行、不产生备份/清单。"""
    db_path = tmp_path / "dry.db"
    _seed_db(db_path)
    before = _snapshot(db_path)
    assert repair_mod.main(["--db", str(db_path), "--v73-offset", "+08:00"]) == 0
    assert _snapshot(db_path) == before
    assert not list(tmp_path.glob("dry.db.bak-*"))
    assert not list(tmp_path.glob("dry.db.repair-*.json"))


def test_repair_apply_and_rollback_on_copy(tmp_path, repair_mod) -> None:
    """副本库 apply/rollback：naive 与 v73 误标被修正，其它行不动，回滚精确还原。"""
    db_path = tmp_path / "copy.db"
    _seed_db(db_path)
    original = _snapshot(db_path)

    assert repair_mod.main(["--db", str(db_path), "--v73-offset", "+08:00", "--apply"]) == 0
    after = _snapshot(db_path)
    assert after[1] == "2026-12-01T10:00:00+00:00"
    assert after[2] == "2026-12-02T10:00:00+00:00"
    # 显式 UTC / Z / 其它偏移 / 不可解析都不应被改写。
    for row_id in (3, 4, 5, 6):
        assert after[row_id] == original[row_id]

    backups = list(tmp_path.glob("copy.db.bak-*"))
    manifests = list(tmp_path.glob("copy.db.repair-*.json"))
    assert backups, "apply 前必须复制整库备份"
    assert manifests, "apply 必须写 manifest 供回滚"
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert manifest["table"] == "fetch_failures"
    assert {row["id"] for row in manifest["rows"]} == {1, 2}

    # 幂等：再次 apply 没有可改行、不再生成新备份/清单。
    assert repair_mod.main(["--db", str(db_path), "--v73-offset", "+08:00", "--apply"]) == 0
    assert _snapshot(db_path) == after
    assert len(list(tmp_path.glob("copy.db.bak-*"))) == 1

    assert repair_mod.main(["--db", str(db_path), "--rollback", str(manifests[0])]) == 0
    assert _snapshot(db_path) == original


def test_offset_rows_need_explicit_v73_offset(tmp_path, repair_mod) -> None:
    """未给 --v73-offset 时不猜测偏移：只修 naive 行，+08:00 行留给人工核对。"""
    db_path = tmp_path / "no_offset.db"
    _seed_db(db_path)
    assert repair_mod.main(["--db", str(db_path), "--apply"]) == 0
    after = _snapshot(db_path)
    assert after[1] == "2026-12-01T10:00:00+00:00"
    assert after[2] == "2026-12-02T10:00:00+08:00"


def test_rollback_refuses_when_row_changed(tmp_path, repair_mod) -> None:
    """rollback 前逐行校验：当前值不等于 manifest 的 new 时整体拒绝、不写任何行。"""
    db_path = tmp_path / "guard.db"
    _seed_db(db_path)
    assert repair_mod.main(["--db", str(db_path), "--v73-offset", "+08:00", "--apply"]) == 0
    manifest = list(tmp_path.glob("guard.db.repair-*.json"))[0]

    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "UPDATE fetch_failures SET created_at=? WHERE id=2", ("2026-12-02T11:00:00+00:00",)
    )
    conn.commit()
    conn.close()
    before = _snapshot(db_path)

    assert repair_mod.main(["--db", str(db_path), "--rollback", str(manifest)]) == 2
    assert _snapshot(db_path) == before
