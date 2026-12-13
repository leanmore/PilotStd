# tests/test_archive_pipeline_v2_reconcile.py
"""归档管道 v2（C/D/F/H/I）：scan_and_index 补行/修复、对账三查询、外部送回、缺件生命周期、每日五数。

全部用例只使用 `tmp_path` 临时库/临时目录：不写生产库、不碰 Y:\\standards、不删真实文件。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from pilotstd.core.db import Database
from pilotstd.core.file_index import FileIndexRepository
from pilotstd.core.file_utils import hash_file_content
from pilotstd.manager.scheduled_service import ScheduledService

# ── 通用替身/夹具 ─────────────────────────────────────────────


class _Cfg:
    """最小 ConfigManager 替身：点分键 get，缺键走调用方默认值。"""

    def __init__(self, data: dict | None = None) -> None:
        self._data = dict(data or {})

    def get(self, key, default=None):
        return self._data.get(key, default)


class _Notification:
    """记录 send_event 调用的通知管理器替身。"""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    def send_event(self, event: str, data: dict) -> None:
        self.events.append((event, data))


class _Parsed:
    """最小解析结果替身（字段与 `ParsedStdInfo` 对齐）。"""

    def __init__(self, code: str = "GB", name: str = "测试标准", number: int = 50011) -> None:
        self.logical_code = code
        self.raw_logical_code = ""
        self.std_name = name
        self.number = number
        self.year = 2010
        self.part = None
        self.ext = ".pdf"
        self.effect_status = ""
        self.raw_number = str(number)


def _db(tmp_path: Path) -> Database:
    """建真实迁移库（空库自带 v85 全部表）。"""
    return Database(str(tmp_path / "pilotstd.db"))


def _write(path: Path, data: bytes = b"payload") -> Path:
    """落一个真实文件（父目录自动创建，仅 tmp_path 内）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _sha(path: Path) -> str:
    return hash_file_content(str(path))


def _insert_std(
    db: Database,
    *,
    sha256: str,
    code: str = "GB",
    name: str = "测试标准",
    size: int = 7,
    scan_status: str = "pending",
    local_path: str | None = None,
) -> int:
    """插入一条 standards 行，返回 id。"""
    db.execute(
        "INSERT INTO standards (sha256, code, name, size, scan_status, local_path) VALUES (?, ?, ?, ?, ?, ?)",
        (sha256, code, name, size, scan_status, local_path),
    )
    row = db.fetchone("SELECT id FROM standards ORDER BY id DESC LIMIT 1")
    return int(row["id"])


def _insert_file_index(
    db: Database,
    path: str,
    *,
    sha256: str = "",
    file_status: str = "active",
    missing_at: str | None = None,
    number: int = 50011,
) -> int:
    """插入一条 file_index 行，返回 id。"""
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, file_hash, "
        "status, scanned_at, file_status, missing_at) VALUES (?, 'GB', ?, 2010, -1, '测试标准', ?, '现行', "
        "'2026-12-08T00:00:00+08:00', ?, ?)",
        (path, number, sha256, file_status, missing_at),
    )
    row = db.fetchone("SELECT id FROM file_index WHERE file_path=?", (path,))
    return int(row["id"])


def _insert_doc(
    db: Database,
    path: str,
    *,
    sha256: str = "",
    size: int = 7,
    status: str = "active",
    missing_at: str | None = None,
) -> int:
    """插入一条 doc_index 行，返回 id。"""
    db.execute(
        "INSERT INTO doc_index (path, sha256, size, source, reason, status, created_at, updated_at, missing_at) "
        "VALUES (?, ?, ?, 'fallback', 'skip_folder', ?, '2026-12-08T00:00:00+08:00', "
        "'2026-12-08T00:00:00+08:00', ?)",
        (path, sha256, size, status, missing_at),
    )
    row = db.fetchone("SELECT id FROM doc_index WHERE path=?", (path,))
    return int(row["id"])


def _audit_actions(db: Database) -> list[dict]:
    return db.fetchall("SELECT action, resource, detail FROM audit_logs ORDER BY id")


def _make_scan_service(tmp_path: Path, monkeypatch, db: Database, parser: MagicMock) -> tuple[Any, FileIndexRepository]:
    """构造真实 DB + FileIndexRepository 的 ScheduledService（扫描根=tmp_path/lib）。"""
    monkeypatch.setenv("PILOTSTD_TEST_MODE", "1")  # 跳过 file_index 后台校验延迟
    lib = tmp_path / "lib"
    lib.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("STANDARD_ROOT", str(lib))
    file_index = FileIndexRepository(db)
    svc = ScheduledService(
        cfg=_Cfg({"storage.root_dir": str(lib)}),
        scanner=MagicMock(),
        parser=parser,
        query_engine=MagicMock(),
        file_index=file_index,
        quota_tracker=MagicMock(),
        download_engine=MagicMock(),
    )
    return svc, file_index


# ══════════════════════════════════════════════════════════════════
# 1. scan_and_index：四要素命中 → 补 file_index 行 / 修 local_path
# ══════════════════════════════════════════════════════════════════


class TestScanAndIndexRepair:
    def test_inserts_missing_file_index_row_and_links_standards(self, tmp_path, monkeypatch) -> None:
        """四要素命中但无 file_index 行 → 补行（file_index + standards 关联），inserted=1。"""
        db = _db(tmp_path)
        file_index = None
        try:
            lib = tmp_path / "lib"
            f = _write(lib / "GB 50011-2010 建筑抗震设计规范.pdf")
            parser = MagicMock()
            parser.parse.return_value = _Parsed(name="建筑抗震设计规范")
            svc, file_index = _make_scan_service(tmp_path, monkeypatch, db, parser)
            sid = _insert_std(
                db, sha256=_sha(f), name="建筑抗震设计规范", size=f.stat().st_size, scan_status="pending"
            )

            result = svc.scan_and_index()

            assert result["inserted"] == 1, result
            assert result["indexed"] == 1, result
            assert result["repaired"] == 0, result
            assert result["still_missing"] == 0, result
            fi_row = db.fetchone("SELECT file_path, file_hash FROM file_index WHERE file_path=?", (str(f),))
            assert fi_row is not None, "四要素命中后必须补 file_index 行"
            assert fi_row["file_hash"] == _sha(f)
            std = db.fetchone("SELECT scan_status, local_path FROM standards WHERE id=?", (sid,))
            assert std == {"scan_status": "indexed", "local_path": str(f)}
        finally:
            if file_index is not None:
                file_index.stop()
            db.close()

    def test_repairs_stale_local_path_instead_of_skipping(self, tmp_path, monkeypatch) -> None:
        """已 indexed 但 local_path 失效 → 修路径（repaired=1），不再一律 skip_not_pending。"""
        db = _db(tmp_path)
        file_index = None
        try:
            lib = tmp_path / "lib"
            f = _write(lib / "GB 50011-2010 建筑抗震设计规范.pdf")
            parser = MagicMock()
            parser.parse.return_value = _Parsed(name="建筑抗震设计规范")
            svc, file_index = _make_scan_service(tmp_path, monkeypatch, db, parser)
            stale = str(lib / "GB 国家标准" / "已改名.pdf")
            sid = _insert_std(
                db,
                sha256=_sha(f),
                name="建筑抗震设计规范",
                size=f.stat().st_size,
                scan_status="indexed",
                local_path=stale,
            )
            _insert_file_index(db, str(f), sha256=_sha(f))  # file_index 已有本路径行

            result = svc.scan_and_index()

            assert result["repaired"] == 1, result
            assert result["inserted"] == 0, result
            assert result["indexed"] == 0, result
            assert result["skip_not_pending"] == 0, result
            std = db.fetchone("SELECT scan_status, local_path FROM standards WHERE id=?", (sid,))
            assert std == {"scan_status": "indexed", "local_path": str(f)}
        finally:
            if file_index is not None:
                file_index.stop()
            db.close()

    def test_counts_still_missing_when_file_index_insert_fails(self, tmp_path, monkeypatch) -> None:
        """补行失败（insert 返回 False）→ still_missing=1，且不静默丢样本。"""
        db = _db(tmp_path)
        file_index = None
        try:
            lib = tmp_path / "lib"
            f = _write(lib / "GB 50011-2010 建筑抗震设计规范.pdf")
            parser = MagicMock()
            parser.parse.return_value = _Parsed(name="建筑抗震设计规范")
            svc, file_index = _make_scan_service(tmp_path, monkeypatch, db, parser)
            _insert_std(db, sha256=_sha(f), name="建筑抗震设计规范", size=f.stat().st_size)
            monkeypatch.setattr(svc, "_insert_file_index", lambda *a, **k: False)

            result = svc.scan_and_index()

            assert result["still_missing"] == 1, result
            assert result["inserted"] == 0, result
            assert result["failed"] == 0, result
            assert db.fetchone("SELECT id FROM file_index WHERE file_path=?", (str(f),)) is None
        finally:
            if file_index is not None:
                file_index.stop()
            db.close()

    def test_consistent_file_still_skips_and_keeps_legacy_counts(self, tmp_path, monkeypatch) -> None:
        """已一致（indexed + 同一有效路径 + file_index 行存在）→ skip_not_pending，旧计数键保留。"""
        db = _db(tmp_path)
        file_index = None
        try:
            lib = tmp_path / "lib"
            f = _write(lib / "GB 50011-2010 建筑抗震设计规范.pdf")
            parser = MagicMock()
            parser.parse.return_value = _Parsed(name="建筑抗震设计规范")
            svc, file_index = _make_scan_service(tmp_path, monkeypatch, db, parser)
            _insert_std(
                db,
                sha256=_sha(f),
                name="建筑抗震设计规范",
                size=f.stat().st_size,
                scan_status="indexed",
                local_path=str(f),
            )
            _insert_file_index(db, str(f), sha256=_sha(f))

            result = svc.scan_and_index()

            assert result["skip_not_pending"] == 1, result
            assert result["inserted"] == result["repaired"] == result["still_missing"] == 0
            for key in ("indexed", "skipped", "failed", "skip_parse_failed", "skip_no_match", "skip_not_pending"):
                assert key in result, f"旧计数键 {key} 必须保留"
            assert result["skipped"] == (
                result["skip_parse_failed"] + result["skip_no_match"] + result["skip_not_pending"]
            )
        finally:
            if file_index is not None:
                file_index.stop()
            db.close()


# ══════════════════════════════════════════════════════════════════
# 2. 对账三查询：重复 / 缺件 / 孤儿
# ══════════════════════════════════════════════════════════════════


class TestReconcileChecks:
    def test_duplicate_groups_cover_both_indexes_and_cross_index(self, tmp_path) -> None:
        """同 sha256 多行按索引统计；同一 sha 跨标准/资料也算重复（库内只留一份）。"""
        from pilotstd.monitor import reconcile_checks as rc

        db = _db(tmp_path)
        try:
            _insert_file_index(db, "/lib/a.pdf", sha256="a" * 64)
            _insert_file_index(db, "/lib/b.pdf", sha256="a" * 64)  # 标准侧重复组
            _insert_file_index(db, "/lib/c.pdf", sha256="b" * 64)
            _insert_doc(db, "/lib/doc1.pdf", sha256="c" * 64)
            _insert_doc(db, "/lib/doc2.pdf", sha256="c" * 64)  # 资料侧重复组
            _insert_doc(db, "/lib/doc3.pdf", sha256="b" * 64)  # 跨索引同 sha：也算重复
            _insert_file_index(db, "/lib/missing_marked.pdf", sha256="d" * 64, file_status="missing")
            _insert_doc(db, "/lib/doc_missing.pdf", sha256="d" * 64, status="missing")

            groups = rc.collect_duplicate_groups(db)
            group = rc.check_duplicates(db, limit=10)
        finally:
            db.close()
        assert len(groups) == 3, groups
        assert {item["source"] for item in groups} == {"file_index", "doc_index", "cross_index"}
        assert group["drift"] == 3, group
        assert group["checked"] == 6, group  # 3 file_index(active) + 3 doc_index(active)
        assert len(group["samples"]) == 3

    def test_quarantine_rows_are_not_library_duplicates(self, tmp_path) -> None:
        """隔离区是移出库的旧版：同 sha 的 target + _quarantine 不算库内重复。"""
        from pilotstd.monitor import reconcile_checks as rc

        lib = tmp_path / "lib"
        db = _db(tmp_path)
        try:
            _insert_file_index(db, str(lib / "target.pdf"), sha256="a" * 64)
            _insert_file_index(
                db, str(lib / "_quarantine" / "root_consistency" / "target.pdf"), sha256="a" * 64
            )

            groups = rc.collect_duplicate_groups(db, library_root=str(lib))
            group = rc.check_duplicates(db, limit=10, library_root=str(lib))
        finally:
            db.close()
        assert groups == []
        assert group["drift"] == 0
        assert group["checked"] == 1  # 只算库内 target，不算隔离行

    def test_user_dir_named_suffix_quarantine_is_still_library(self, tmp_path) -> None:
        """只有库根第一段严格等于 _quarantine 才排除；foo_quarantine 仍是库内。"""
        from pilotstd.monitor import reconcile_checks as rc

        lib = tmp_path / "lib"
        db = _db(tmp_path)
        try:
            _insert_file_index(db, str(lib / "target.pdf"), sha256="a" * 64)
            _insert_file_index(db, str(lib / "foo_quarantine" / "target.pdf"), sha256="a" * 64)

            groups = rc.collect_duplicate_groups(db, library_root=str(lib))
            group = rc.check_duplicates(db, limit=10, library_root=str(lib))
        finally:
            db.close()
        assert len(groups) == 1 and groups[0]["source"] == "file_index"
        assert group["drift"] == 1
        assert group["checked"] == 2

    def test_doc_index_missing_detected_and_marked_rows_not_recounted(self, tmp_path) -> None:
        """资料登记有、盘上无 → 单列缺件组；已 status=missing 的不重复计漂移。"""
        from pilotstd.monitor import reconcile_checks as rc

        db = _db(tmp_path)
        try:
            exists = _write(tmp_path / "lib" / "ok.pdf")
            _insert_doc(db, str(exists), sha256="a" * 64)
            _insert_doc(db, str(tmp_path / "lib" / "gone.pdf"), sha256="b" * 64)
            _insert_doc(db, str(tmp_path / "lib" / "gone_marked.pdf"), sha256="c" * 64, status="missing")

            group = rc.check_doc_index_missing(db, limit=10)
        finally:
            db.close()
        assert group["group"] == rc.GROUP_DOC_INDEX_MISSING
        assert group["drift"] == 1, group
        assert group["samples"] == [str(tmp_path / "lib" / "gone.pdf")], group

    def test_disk_orphans_skip_recycle_and_external_and_respect_registrations(self, tmp_path) -> None:
        """孤儿=盘上有、两索引均无；跳过 `.recycle` 与 `_external`；库根孤儿可识别。"""
        from pilotstd.monitor import reconcile_checks as rc

        db = _db(tmp_path)
        try:
            lib = tmp_path / "lib"
            root_orphan = _write(lib / "root_orphan.pdf")
            registered = _write(lib / "registered.pdf")
            doc_registered = _write(lib / "doc_registered.pdf")
            cat_orphan = _write(lib / "分类" / "cat_orphan.pdf")
            _write(lib / ".recycle" / "old.pdf")
            _write(lib / "_external" / "2026-12-08" / "sent.pdf")
            cat_registered = _write(lib / "分类" / "cat_registered.pdf")
            _insert_file_index(db, str(registered), sha256="a" * 64)
            _insert_file_index(db, str(cat_registered), sha256="b" * 64)
            _insert_doc(db, str(doc_registered), sha256="c" * 64)

            settings = {"library_root": str(lib), "sample_limit": 10}
            checked, orphans = rc.collect_orphans(db, settings)
            group = rc.check_orphans(db, settings, limit=10)
        finally:
            db.close()
        orphan_paths = {item["path"] for item in orphans}
        assert orphan_paths == {str(root_orphan), str(cat_orphan)}, orphans
        assert checked == 5, checked
        assert group["drift"] == 2, group
        root_flags = {item["path"]: item["at_root"] for item in orphans}
        assert root_flags[str(root_orphan)] is True
        assert root_flags[str(cat_orphan)] is False

    def test_run_all_checks_includes_new_groups_and_skips_orphan_without_root(self, tmp_path) -> None:
        """新三组进周巡检；未配置库根时孤儿组降级为 skipped（不误报）。"""
        from pilotstd.monitor import reconcile_checks as rc

        db = _db(tmp_path)
        try:
            settings = {
                "sample_limit": 10,
                "lookback_days": 30,
                "announce_scan_limit": 10,
                "stale_days": 30,
                "library_root": "",
            }
            groups = {g["group"]: g for g in rc.run_all_checks(db, settings)}
        finally:
            db.close()
        assert rc.GROUP_DUPLICATE_SHA256 in groups
        assert rc.GROUP_DOC_INDEX_MISSING in groups
        assert rc.GROUP_DISK_ORPHAN in groups
        orphan = groups[rc.GROUP_DISK_ORPHAN]
        assert orphan["skipped"] is True and orphan["drift"] == 0, orphan
        assert orphan["reason"] == "no_library_root"


# ══════════════════════════════════════════════════════════════════
# 3. 外部孤儿 → inbox/_external（审计 + 持久防重复 + 不写 doc_index）
# ══════════════════════════════════════════════════════════════════


class TestExternalSendBack:
    def test_send_root_orphans_moves_with_audit_and_persistent_dedupe(self, tmp_path) -> None:
        from pilotstd.monitor import data_reconcile as dr
        from pilotstd.monitor import reconcile_checks as rc

        db = _db(tmp_path)
        try:
            lib = tmp_path / "lib"
            orphan = _write(lib / "root_orphan.pdf", b"external-write")
            inbox = tmp_path / "inbox"
            settings = {"library_root": str(lib), "sample_limit": 10}
            _, orphans = rc.collect_orphans(db, settings)

            stats = dr.send_external_orphans(db, orphans, str(inbox), date="2026-12-08")
            target = inbox / "_external" / "2026-12-08" / "root_orphan.pdf"
            assert stats["moved"] == 1, stats
            assert stats["skipped"] == 0, stats
            assert not orphan.exists(), "库根孤儿必须移出库"
            assert target.is_file(), "必须落到 inbox/_external/<日期>/"
            assert db.fetchone("SELECT id FROM doc_index WHERE path=?", (str(orphan),)) is None, (
                "外部送回不写 doc_index"
            )
            audits = _audit_actions(db)
            assert len(audits) == 1 and audits[0]["action"] == "SENT_TO_INBOX"
            detail = json.loads(audits[0]["detail"])
            assert detail["original_path"] == str(orphan)
            assert detail["inbox_path"] == str(target)

            # 持久防重复：同一原路径再次出现（重启后审计仍在）→ 不再搬、不再写审计
            _write(lib / "root_orphan.pdf", b"external-write-again")
            _, orphans2 = rc.collect_orphans(db, settings)
            again = dr.send_external_orphans(db, orphans2, str(inbox), date="2026-12-08")
            assert again["moved"] == 0, again
            assert again["skipped"] == 1, again
            assert len(_audit_actions(db)) == 1, "同一原路径不得重复写归档审计"
        finally:
            db.close()

    def test_send_ignores_category_subdir_orphans(self, tmp_path) -> None:
        """分类子目录里的孤儿只报告不搬（891 存量需人工定性），避免整类误移。"""
        from pilotstd.monitor import data_reconcile as dr

        db = _db(tmp_path)
        try:
            lib = tmp_path / "lib"
            cat_orphan = _write(lib / "分类" / "legacy.pdf")
            orphans = [{"path": str(cat_orphan), "at_root": False}]
            stats = dr.send_external_orphans(db, orphans, str(tmp_path / "inbox"), date="2026-12-08")
        finally:
            db.close()
        assert stats["moved"] == 0, stats
        assert cat_orphan.is_file(), "分类目录孤儿不得自动移动"
        assert _audit_actions(db) == []


# ══════════════════════════════════════════════════════════════════
# 4. D1 缺件生命周期：核实顺序 → 软删 + 审计 → 30 天清理
# ══════════════════════════════════════════════════════════════════


class TestMissingLifecycle:
    def test_verify_order_quarantine_then_recycle_then_registered(self, tmp_path) -> None:
        from pilotstd.monitor import data_reconcile as dr
        from pilotstd.monitor import reconcile_checks as rc

        db = _db(tmp_path)
        try:
            content = b"same-content"
            lib = tmp_path / "lib"
            seed = _write(tmp_path / "seed.pdf", content)
            sha = _sha(seed)
            gone = str(lib / "gone.pdf")
            _insert_file_index(db, gone, sha256=sha)
            _insert_std(db, sha256=sha, size=len(content))
            quarantine = _write(tmp_path / "_quarantine" / "dup" / "copy.pdf", content)
            recycle = _write(lib / ".recycle" / "20261201" / "old.pdf", content)
            entry = rc.collect_missing_registrations(db)[0]

            evidence = dr.locate_missing_evidence(
                db,
                entry,
                quarantine_root=str(tmp_path / "_quarantine"),
                recycle_root=str(lib / ".recycle"),
            )
            assert evidence["location"] == "quarantine", evidence
            assert evidence["path"] == str(quarantine)

            os.remove(quarantine)
            evidence = dr.locate_missing_evidence(
                db,
                entry,
                quarantine_root=str(tmp_path / "_quarantine"),
                recycle_root=str(lib / ".recycle"),
            )
            assert evidence["location"] == "recycle", evidence
            assert evidence["path"] == str(recycle)

            # 其他登记路径同 hash：内容仍在库内另一登记行
            other = _write(lib / "moved.pdf", content)
            _insert_file_index(db, str(other), sha256=sha)
            os.remove(recycle)
            evidence = dr.locate_missing_evidence(
                db,
                entry,
                quarantine_root=str(tmp_path / "_quarantine"),
                recycle_root=str(lib / ".recycle"),
            )
            assert evidence["location"] == "registered", evidence
            assert evidence["path"] == str(other)
        finally:
            db.close()

    def test_mark_confirmed_missing_marks_both_indexes_with_audit(self, tmp_path) -> None:
        from pilotstd.monitor import data_reconcile as dr
        from pilotstd.monitor import reconcile_checks as rc

        db = _db(tmp_path)
        try:
            lib = tmp_path / "lib"
            gone_std = str(lib / "std_gone.pdf")
            gone_doc = str(lib / "doc_gone.pdf")
            _insert_file_index(db, gone_std, sha256="a" * 64)
            _insert_doc(db, gone_doc, sha256="b" * 64)
            entries = rc.collect_missing_registrations(db)
            assert {e["source"] for e in entries} == {"file_index", "doc_index"}, entries

            stats = dr.mark_confirmed_missing(db, entries, now="2026-12-08T00:00:00+08:00")

            assert stats["marked"] == 2, stats
            std = db.fetchone("SELECT file_status, missing_at FROM file_index WHERE file_path=?", (gone_std,))
            assert std["file_status"] == "missing"
            assert std["missing_at"] == "2026-12-08T00:00:00+08:00"
            doc = db.fetchone("SELECT status, missing_at FROM doc_index WHERE path=?", (gone_doc,))
            assert doc["status"] == "missing"
            assert doc["missing_at"] == "2026-12-08T00:00:00+08:00"
            actions = [a["action"] for a in _audit_actions(db)]
            assert actions.count("MISSING_CONFIRMED") == 2, actions
        finally:
            db.close()

    def test_cleanup_removes_only_stale_soft_deletes_never_files(self, tmp_path) -> None:
        from pilotstd.monitor import data_reconcile as dr

        db = _db(tmp_path)
        try:
            lib = tmp_path / "lib"
            stale = str(lib / "stale_missing.pdf")  # 登记 missing 但文件本就不存在
            recent = str(lib / "recent_missing.pdf")
            normal = _write(lib / "normal.pdf")
            _insert_file_index(
                db, stale, sha256="a" * 64, file_status="missing", missing_at="2020-01-01T00:00:00+08:00"
            )
            _insert_file_index(
                db, recent, sha256="b" * 64, file_status="missing", missing_at="2026-12-01T00:00:00+08:00"
            )
            _insert_file_index(db, str(normal), sha256="c" * 64)
            _insert_doc(db, str(lib / "stale_doc.pdf"), sha256="d" * 64, status="missing",
                        missing_at="2020-01-01T00:00:00+08:00")

            stats = dr.cleanup_missing_registrations(
                db, retention_days=30, now="2026-12-08T00:00:00+08:00"
            )

            assert stats["file_index_cleared"] == 1, stats
            assert stats["doc_index_cleared"] == 1, stats
            assert db.fetchone("SELECT id FROM file_index WHERE file_path=?", (stale,)) is None
            assert db.fetchone("SELECT id FROM file_index WHERE file_path=?", (recent,)) is not None
            assert db.fetchone("SELECT id FROM file_index WHERE file_path=?", (str(normal),)) is not None
            assert normal.is_file(), "清理任务绝不删正常文件"
        finally:
            db.close()


# ══════════════════════════════════════════════════════════════════
# 5. 每日报告五数 + 阈值告警（复用现有通知渠道/报告结构）
# ══════════════════════════════════════════════════════════════════


class TestDailyReport:
    def _seed(self, db: Database, tmp_path: Path) -> Path:
        """库根散件 1 + 索引行 3（含重复组 1）+ 缺件 2（标准/资料各 1）。"""
        lib = tmp_path / "lib"
        lib.mkdir(parents=True, exist_ok=True)
        _write(lib / "loose.pdf", b"loose")
        reg = _write(lib / "reg.pdf", b"reg")
        dup_a = _write(lib / "dup_a.pdf", b"dup-a")
        dup_b = _write(lib / "dup_b.pdf", b"dup-b")
        _insert_file_index(db, str(reg), sha256="a" * 64)
        _insert_file_index(db, str(dup_a), sha256="b" * 64)
        _insert_file_index(db, str(dup_b), sha256="b" * 64)  # 重复组 1
        _insert_file_index(db, str(lib / "std_gone.pdf"), sha256="c" * 64)
        _insert_doc(db, str(lib / "doc_gone.pdf"), sha256="d" * 64)
        return lib

    def test_daily_report_five_counts_and_threshold_alert(self, tmp_path) -> None:
        from pilotstd.monitor import data_reconcile as dr

        db = _db(tmp_path)
        notification = _Notification()
        try:
            lib = self._seed(db, tmp_path)
            report = dr.run_daily_report(
                db=db,
                cfg=_Cfg({"storage.root_dir": str(lib)}),
                notification_mgr=notification,
                now="2026-12-08T00:00:00+08:00",
                library_root=str(lib),
                inbox_root=str(tmp_path / "inbox"),
                quarantine_root=str(tmp_path / "_quarantine"),
                recycle_root=str(lib / ".recycle"),
                apply=True,
            )
            stored = dr.load_latest_report(db=db, state_key=dr.STATE_KEY_DAILY)
        finally:
            db.close()
        counts = report["counts"]
        assert set(counts) == {
            "library_files",
            "top_level_files",
            "unregistered_files",
            "duplicate_groups",
            "missing_files",
        }
        assert counts["library_files"] == 3, counts  # reg + dup_a + dup_b（缺件已软删出库）
        assert counts["top_level_files"] == 3, counts  # reg + dup_a + dup_b（散件已送回、缺件本就不在盘上）
        assert counts["unregistered_files"] == 0, counts  # 库根孤儿已送回
        assert counts["duplicate_groups"] == 1, counts
        assert counts["missing_files"] == 2, counts  # 标准/资料各 1 条已软删
        assert report["external"]["moved"] == 1, report["external"]
        assert report["missing"]["marked"] == 2, report["missing"]
        # 超阈值：复用现有 data_reconcile_alert 载荷（不新增事件类型/忽略开关）
        assert report["exceeded"], report
        assert len(notification.events) == 1, notification.events
        event, data = notification.events[0]
        assert event == "data_reconcile_alert"
        assert set(data) == {"drift_total", "groups", "db_size_mb"}
        # 报告落独立状态键且可只读回读
        assert stored["available"] is True
        assert stored["counts"]["missing_files"] == 2

    def test_daily_report_is_silent_when_clean(self, tmp_path) -> None:
        from pilotstd.monitor import data_reconcile as dr

        db = _db(tmp_path)
        notification = _Notification()
        try:
            lib = tmp_path / "lib"
            ok = _write(lib / "ok.pdf")
            _insert_file_index(db, str(ok), sha256="a" * 64)
            report = dr.run_daily_report(
                db=db,
                cfg=_Cfg({"storage.root_dir": str(lib)}),
                notification_mgr=notification,
                library_root=str(lib),
                inbox_root=str(tmp_path / "inbox"),
                quarantine_root=str(tmp_path / "_quarantine"),
                recycle_root=str(lib / ".recycle"),
            )
        finally:
            db.close()
        assert report["exceeded"] == {}, report
        assert notification.events == [], "无超阈值不得发通知"
        assert report["counts"]["unregistered_files"] == 0
        assert report["counts"]["duplicate_groups"] == 0
        assert report["counts"]["missing_files"] == 0

    def test_daily_report_mass_delete_guard_skips_missing_marking(self, tmp_path) -> None:
        """挂载异常保护：整库大面积缺件（≥50 行且 ≥90%）时不软删，避免误标/误清理。"""
        from pilotstd.monitor import data_reconcile as dr

        db = _db(tmp_path)
        try:
            lib = tmp_path / "lib"
            lib.mkdir(parents=True)
            for index in range(60):
                _insert_file_index(db, str(lib / f"gone_{index}.pdf"), sha256=f"{index:064d}")
            report = dr.run_daily_report(
                db=db,
                cfg=_Cfg({"storage.root_dir": str(lib)}),
                notification_mgr=_Notification(),
                library_root=str(lib),
                inbox_root=str(tmp_path / "inbox"),
                quarantine_root=str(tmp_path / "_quarantine"),
                recycle_root=str(lib / ".recycle"),
                apply=True,
            )
            marked = db.fetchone("SELECT COUNT(*) AS c FROM file_index WHERE file_status='missing'")
        finally:
            db.close()
        assert report["missing"]["guard"] == "mount_guard", report["missing"]
        assert marked["c"] == 0, "挂载异常保护下不得软删任何行"

    def test_daily_report_apply_false_is_read_only(self, tmp_path) -> None:
        from pilotstd.monitor import data_reconcile as dr

        db = _db(tmp_path)
        try:
            lib = tmp_path / "lib"
            loose = _write(lib / "loose.pdf", b"loose")
            gone = str(lib / "gone.pdf")
            _insert_file_index(db, gone, sha256="a" * 64)
            report = dr.run_daily_report(
                db=db,
                cfg=_Cfg({"storage.root_dir": str(lib)}),
                notification_mgr=None,
                library_root=str(lib),
                inbox_root=str(tmp_path / "inbox"),
                quarantine_root=str(tmp_path / "_quarantine"),
                recycle_root=str(lib / ".recycle"),
                apply=False,
            )
            row = db.fetchone("SELECT file_status FROM file_index WHERE file_path=?", (gone,))
        finally:
            db.close()
        assert report["counts"]["unregistered_files"] == 1, report["counts"]
        assert loose.is_file(), "apply=False 不得移动外部孤儿"
        assert row["file_status"] == "active", "apply=False 不得软删缺件"

    def test_daily_report_defaults_to_read_only(self, tmp_path) -> None:
        """事故回归：run_daily_report 默认必须只读；定时任务不得自动送回。"""
        from pilotstd.monitor import data_reconcile as dr

        db = _db(tmp_path)
        try:
            lib = tmp_path / "lib"
            loose = _write(lib / "loose.pdf", b"loose")
            report = dr.run_daily_report(
                db=db,
                cfg=_Cfg({"storage.root_dir": str(lib)}),
                notification_mgr=None,
                library_root=str(lib),
                inbox_root=str(tmp_path / "inbox"),
            )
        finally:
            db.close()
        assert loose.is_file(), "默认调用不得移动外部孤儿"
        assert report["external"]["moved"] == 0
        assert report["missing"]["marked"] == 0


# ══════════════════════════════════════════════════════════════════
# 6. watcher：`_external` 与自身写入事件不得再入索引/归档（循环切断）
# ══════════════════════════════════════════════════════════════════


class TestWatcherExternalIgnore:
    def test_should_skip_external_inbox_and_self_write(self) -> None:
        from pilotstd.monitor.external_writes import clear_self_write, mark_self_write
        from pilotstd.scan.watcher import FileWatchHandler

        handler = FileWatchHandler(file_index=MagicMock(), parser=MagicMock())
        external = os.path.join("inbox", "_external", "2026-12-08", "sent.pdf")
        normal = os.path.join("inbox", "normal.pdf")
        assert handler._should_skip(external) is True
        assert handler._should_skip(normal) is False
        mark_self_write(normal)
        try:
            assert handler._should_skip(normal) is True
        finally:
            clear_self_write(normal)
        assert handler._should_skip(normal) is False

    def test_moved_to_external_is_not_indexed_nor_archived(self, tmp_path) -> None:
        from pilotstd.monitor.external_writes import mark_self_write
        from pilotstd.scan.watcher import FileWatchHandler

        file_index = MagicMock()
        parser = MagicMock()
        archived: list[str] = []
        handler = FileWatchHandler(
            file_index=file_index,
            parser=parser,
            archive_callback=archived.append,
            archive_delay_seconds=0,
        )
        src = str(tmp_path / "lib" / "loose.pdf")
        dest = str(tmp_path / "inbox" / "_external" / "2026-12-08" / "loose.pdf")
        _write(Path(dest))
        mark_self_write(dest)
        handler.on_moved(SimpleNamespace(src_path=src, dest_path=dest, is_directory=False))
        assert file_index.upsert.called is False, "外部送回目标不得再写 file_index"
        assert parser.parse.called is False
        assert archived == []
