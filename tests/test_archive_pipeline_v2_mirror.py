# tests/test_archive_pipeline_v2_mirror.py
"""归档管道 v2 · 兜底收窄/去重/隔离/外部循环切断（实现前先失败）。

覆盖：
- A：默认配置下跳过目录 pdf → 逐文件镜像 + doc_index 行（reason=skip_folder）；
  受支持但解析失败的 pdf 不再兜底镜像；.dwg / exclude_pattern 命中才镜像（reason 记录命中规则）；
- B：镜像前内容哈希去重（标准索引 / doc_index / 同批重复），重复内容移隔离区并记 `dup_of`；
- D4：先落盘后登记，登记失败把文件移回 inbox 并记 ERROR，不留半状态；
- D8：`inbox/_external` 终态（两条镜像路径都跳过）；持久 SENT 审计跨“重启”仍不重复搬；
  watcher 忽略 `_external` 事件与自写事件；auto_run 拒绝以 `_external` 为根的批次。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pilotstd.core.config import ConfigManager
from pilotstd.core.db import Database
from pilotstd.core.file_utils import hash_file_content
from pilotstd.manager.organize.mirror import OrganizerMirror
from pilotstd.monitor.doc_index import upsert_doc
from pilotstd.monitor.external_writes import (
    clear_self_write,
    is_self_write,
    mark_self_write,
    record_sent_to_inbox,
)

QUARANTINE_ACTION = "QUARANTINE_DUP"


# ── 夹具 ────────────────────────────────────────────────


@pytest.fixture
def env(tmp_path, monkeypatch):
    """真实 settings（ConfigManager）+ 临时库/收件箱/隔离区 + 独立 DB。"""
    library = tmp_path / "library"
    library.mkdir()
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    quarantine = tmp_path / "quarantine"
    quarantine.mkdir()
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    cfg = ConfigManager(str(tmp_path / "config.json"))
    db = Database(str(tmp_path / "mirror.db"))
    yield SimpleNamespace(cfg=cfg, db=db, library=library, inbox=inbox, quarantine=quarantine, tmp=tmp_path)
    db.close()


def _write(root: Path, rel: str, content: bytes) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _mirror(env: SimpleNamespace) -> OrganizerMirror:
    return OrganizerMirror(env.cfg, db=env.db, quarantine_dir=str(env.quarantine))


def _doc_row(env: SimpleNamespace, path: Path | str) -> dict | None:
    return env.db.fetchone("SELECT * FROM doc_index WHERE path=?", (str(path),))


def _doc_count(env: SimpleNamespace) -> int:
    row = env.db.fetchone("SELECT COUNT(*) AS cnt FROM doc_index")
    return int(row["cnt"]) if row else 0


def _quarantine_files(env: SimpleNamespace) -> list[Path]:
    return [p for p in env.quarantine.rglob("*") if p.is_file()]


def _audit_rows(env: SimpleNamespace, action: str) -> list[dict]:
    return env.db.fetchall("SELECT * FROM audit_logs WHERE action=?", (action,))


def _register_existing_doc(env: SimpleNamespace, path: Path) -> None:
    upsert_doc(
        env.db,
        path=str(path),
        sha256=hash_file_content(str(path)),
        size=path.stat().st_size,
        source="legacy",
        reason="test_seed",
    )


# ── A：默认配置下跳过目录镜像 + doc_index ───────────────


def test_default_config_skipped_dir_mirrors_file_and_registers_doc(env):
    """默认配置：跳过目录内的 pdf 逐文件镜像进库，并写 doc_index(source=fallback, reason=skip_folder)。"""
    assert env.cfg.get("storage.mirror_skipped_dirs") is True
    mirror = _mirror(env)
    src = _write(env.inbox, "过期作废/批次/培训资料.pdf", b"%PDF skip-folder")
    skipped_dir = env.inbox / "过期作废"

    result = mirror.organize_skipped_dirs([str(skipped_dir)], source_root=str(env.inbox))

    dst = env.library / "过期作废" / "批次" / "培训资料.pdf"
    assert result["moved"] == 1, result
    assert dst.is_file()
    assert not src.exists(), "镜像后源文件应已移出 inbox"
    row = _doc_row(env, dst)
    assert row is not None, "镜像成功必须写 doc_index（不得整目录搬运后无登记）"
    assert row["source"] == "fallback"
    assert row["reason"] == "skip_folder"
    assert row["sha256"] == hash_file_content(str(dst))


def test_default_config_skipped_dir_keeps_supported_subtree_structure(env):
    """跳过目录镜像保留相对目录结构，首段行业代号解析沿用旧行为。"""
    mirror = _mirror(env)
    _write(env.inbox, "DB11/过期作废/说明.pdf", b"%PDF db")
    skipped_dir = env.inbox / "DB11" / "过期作废"

    result = mirror.organize_skipped_dirs([str(skipped_dir)], source_root=str(env.inbox))

    assert result["moved"] == 1, result
    dst = env.library / "DB 地方标准" / "北京 11" / "过期作废" / "说明.pdf"
    assert dst.is_file(), f"未找到镜像结果: {list(env.library.rglob('*'))}"


def test_whol_dir_mirror_can_be_disabled_and_fallback_covers_skip_folder(env):
    """storage.mirror_skipped_dirs=False 时（跳过目录阶段不跑），fallback 仍按 skip_folders 规则覆盖。"""
    env.cfg.set("storage.mirror_skipped_dirs", False)
    mirror = _mirror(env)
    _write(env.inbox, "过期作废/fallback覆盖.pdf", b"%PDF fallback-cover")

    result = mirror.organize_fallback(str(env.inbox))

    dst = env.library / "过期作废" / "fallback覆盖.pdf"
    assert result["moved"] == 1, result
    assert dst.is_file()
    row = _doc_row(env, dst)
    assert row is not None and row["reason"] == "skip_folder"


# ── B：fallback 规则收窄 ────────────────────────────────


def test_fallback_mirrors_unsupported_extension(env):
    """扩展名不在 scan.extensions（.dwg）→ 镜像 + doc_index(reason=unsupported_ext)。"""
    result = _mirror(env).organize_fallback(str(env.inbox))
    assert result["moved"] == 0 and result["skipped_unmatched"] == 0, result

    src = _write(env.inbox, "资料/设备图纸.dwg", b"DWG-bytes")
    result = _mirror(env).organize_fallback(str(env.inbox))

    dst = env.library / "资料" / "设备图纸.dwg"
    assert result["moved"] == 1, result
    assert dst.is_file() and not src.exists()
    row = _doc_row(env, dst)
    assert row is not None and row["reason"] == "unsupported_ext"


def test_fallback_mirrors_exclude_pattern_with_reason(env):
    """文件名命中 scan.exclude_patterns → 镜像 + doc_index(reason=exclude_pattern)。"""
    _write(env.inbox, "GB 1-2020 征求意见稿.pdf", b"%PDF draft")
    result = _mirror(env).organize_fallback(str(env.inbox))

    dst = env.library / "GB 1-2020 征求意见稿.pdf"
    assert result["moved"] == 1, result
    row = _doc_row(env, dst)
    assert row is not None and row["reason"] == "exclude_pattern"


def test_fallback_leaves_parse_failed_supported_pdf_in_inbox(env):
    """受支持扩展名但解析失败（无跳过命中）→ 不再镜像，留 inbox。"""
    src = _write(env.inbox, "无法识别的随手拍.pdf", b"%PDF unknown")
    result = _mirror(env).organize_fallback(str(env.inbox))

    assert result["moved"] == 0, result
    assert result["skipped_unmatched"] == 1, result
    assert src.is_file(), "解析失败文件必须留在 inbox"
    assert _doc_count(env) == 0


def test_fallback_skips_archive_conflict_sources(env):
    """被归档阶段标记为跳过的源（同名不同内容冲突）→ fallback 不再镜像。"""
    mirror = _mirror(env)
    src = _write(env.inbox, "过期作废/冲突.pdf", b"%PDF conflict")
    mirror._skipped_source_files.add(str(src))

    result = mirror.organize_fallback(str(env.inbox))

    assert result["moved"] == 0 and result["skipped_by_organize"] == 1, result
    assert src.is_file()


# ── C：去重 / 隔离 / dup_of ─────────────────────────────


def test_duplicate_against_doc_index_quarantined_with_dup_of(env):
    """同内容已在 doc_index → 不重复写库，移隔离区并在审计里记 dup_of。"""
    existing = _write(env.library, "资料/已有.pdf", b"same-content-bytes")
    _register_existing_doc(env, existing)
    copy = _write(env.inbox, "副本.dwg", b"same-content-bytes")

    result = _mirror(env).organize_fallback(str(env.inbox))

    assert result["moved"] == 0, result
    assert result["skipped_dup"] == 1 and result["quarantined"] == 1, result
    assert not copy.exists(), "重复内容不得留在会被兜底扫到的位置"
    assert not (env.library / "副本.dwg").exists(), "同内容不得重复写库"
    assert _doc_count(env) == 1
    qfiles = _quarantine_files(env)
    assert len(qfiles) == 1, f"隔离区应有 1 个文件: {qfiles}"
    details = result["details"]
    assert any("dup_of=" in str(item) for item in details), details
    audits = _audit_rows(env, QUARANTINE_ACTION)
    assert len(audits) == 1
    payload = json.loads(audits[0]["detail"])
    assert payload["dup_of"] == str(existing)
    assert payload["quarantined_path"] == str(qfiles[0])


def test_duplicate_against_standard_index_quarantined(env):
    """同内容已在标准索引（file_index.file_hash）→ 隔离，不再镜像。"""
    from pilotstd.monitor.file_registration import FileRegistrationService

    existing = _write(env.library, "GB 1-2020 已有.pdf", b"standard-content")
    FileRegistrationService(env.db, library_root=str(env.library)).register_standard(
        path=str(existing),
        sha256=hash_file_content(str(existing)),
        size=existing.stat().st_size,
        logical_code="GB",
        number=1,
        year=2020,
        name="已有",
    )
    _write(env.inbox, "同内容.dwg", b"standard-content")

    result = _mirror(env).organize_fallback(str(env.inbox))

    assert result["moved"] == 0 and result["skipped_dup"] == 1, result
    payload = json.loads(_audit_rows(env, QUARANTINE_ACTION)[0]["detail"])
    assert payload["dup_of"] == str(existing)


def test_same_batch_duplicate_only_first_mirrored(env):
    """同一批次内两份同内容 → 只镜像一份，另一份进隔离区（dup_of=已镜像路径）。"""
    _write(env.inbox, "a.dwg", b"batch-dup")
    _write(env.inbox, "b.dwg", b"batch-dup")
    env.cfg.set("scan.skip_folders", [])  # 规则只由扩展名命中，排除目录名干扰

    result = _mirror(env).organize_fallback(str(env.inbox))

    assert result["moved"] == 1 and result["skipped_dup"] == 1, result
    mirrored = [p for p in env.library.rglob("*.dwg")]
    assert len(mirrored) == 1, mirrored
    assert len(_quarantine_files(env)) == 1
    detail = json.loads(_audit_rows(env, QUARANTINE_ACTION)[0]["detail"])
    assert detail["dup_of"] == str(mirrored[0])


def test_existing_same_content_at_target_quarantined_as_dup(env):
    """目标路径已有同内容（索引未登记）→ 源文件进隔离区并记 dup_of=目标路径。"""
    existing = _write(env.library, "已有内容.dwg", b"target-dup")
    env.cfg.set("scan.skip_folders", [])
    _write(env.inbox, "已有内容.dwg", b"target-dup")

    result = _mirror(env).organize_fallback(str(env.inbox))

    assert result["moved"] == 0 and result["skipped_dup"] == 1, result
    audits = _audit_rows(env, QUARANTINE_ACTION)
    assert len(audits) == 1
    assert json.loads(audits[0]["detail"])["dup_of"] == str(existing)


# ── D4：先落盘后登记 + 登记失败补偿 ─────────────────────


def test_registration_failure_rolls_file_back_to_inbox(env, caplog):
    """登记失败 → 文件移回 inbox + ERROR，库内无新文件、doc_index 无半状态。"""
    from pilotstd.monitor.file_registration import FileRegistrationService

    src = _write(env.inbox, "回滚.dwg", b"rollback-bytes")
    dst = env.library / "回滚.dwg"
    # 目标路径预登记为标准（索引互斥）→ register_doc 抛 RegistrationConflict
    FileRegistrationService(env.db, library_root=str(env.library)).register_standard(
        path=str(dst),
        sha256="f" * 128,
        size=1,
        logical_code="GB",
        number=2,
        year=2021,
        name="占位",
    )

    with caplog.at_level(logging.ERROR):
        result = _mirror(env).organize_fallback(str(env.inbox))

    assert result["failed"] == 1, result
    assert src.is_file(), "登记失败后文件必须移回 inbox"
    assert not dst.exists(), "登记失败不得在库里留文件"
    assert _doc_row(env, dst) is None, "登记失败不得留 doc_index 半状态"
    assert any("回滚" in rec.getMessage() or "登记失败" in rec.getMessage() for rec in caplog.records)


def test_skipped_dir_registration_failure_compensates_and_fallback_does_not_retry(env):
    """跳过目录路径登记失败同样补偿；同轮 fallback 不重复处理该文件。"""
    from pilotstd.monitor.file_registration import FileRegistrationService

    src = _write(env.inbox, "过期作废/回滚.pdf", b"skipdir-rollback")
    dst = env.library / "过期作废" / "回滚.pdf"
    FileRegistrationService(env.db, library_root=str(env.library)).register_standard(
        path=str(dst),
        sha256="e" * 128,
        size=1,
        logical_code="GB",
        number=3,
        year=2022,
        name="占位",
    )

    mirror = _mirror(env)
    skipped = mirror.organize_skipped_dirs([str(env.inbox / "过期作废")], source_root=str(env.inbox))
    assert skipped["failed"] == 1, skipped
    assert src.is_file()

    fallback = mirror.organize_fallback(str(env.inbox))
    assert fallback["skipped_handled"] == 1, fallback
    assert src.is_file(), "同轮 fallback 不得重复处理已尝试过的文件"


# ── D8：外部循环切断 ───────────────────────────────────


def test_external_inbox_is_terminal_for_both_mirror_paths(env):
    """inbox/_external 是终态：fallback 与跳过目录镜像都不得搬它。"""
    external = _write(env.inbox, "_external/2026-12-08/orphan.dwg", b"external-orphan")
    env.cfg.set("scan.skip_folders", ["_external"])

    fallback = _mirror(env).organize_fallback(str(env.inbox))
    assert fallback["moved"] == 0, fallback
    assert external.is_file()

    skipped = _mirror(env).organize_skipped_dirs(
        [str(env.inbox / "_external" / "2026-12-08")], source_root=str(env.inbox)
    )
    assert skipped["moved"] == 0, skipped
    assert external.is_file()
    assert _doc_count(env) == 0


def test_persistent_sent_audit_prevents_remirror_after_restart(env):
    """持久 SENT 审计：目标路径曾被送回 inbox → 跨实例（重启）都不再镜像回来。"""
    src = _write(env.inbox, "送回.bin", b"sent-bytes")
    dst = env.library / "送回.bin"
    record_sent_to_inbox(
        env.db,
        original_path=str(dst),
        inbox_path=str(env.inbox / "_external" / "2026-12-08" / "送回.bin"),
        sent_at="2026-12-08T00:00:00+08:00",
    )

    first = _mirror(env).organize_fallback(str(env.inbox))
    assert first["moved"] == 0 and first["skipped_sent"] == 1, first
    assert src.is_file()

    # “重启”：新实例，进程内状态全部重建；正确性靠 DB 里的持久审计
    second = _mirror(env).organize_fallback(str(env.inbox))
    assert second["moved"] == 0 and second["skipped_sent"] == 1, second
    assert src.is_file()
    assert _doc_count(env) == 0


def test_mirror_marks_self_write_for_target(env):
    """镜像自身写入前 mark_self_write（watcher 可据此加速忽略自写事件）。"""
    src = _write(env.inbox, "自写.dwg", b"self-write-bytes")
    env.cfg.set("scan.skip_folders", [])
    dst = env.library / "自写.dwg"
    try:
        result = _mirror(env).organize_fallback(str(env.inbox))
        assert result["moved"] == 1, result
        assert not src.exists()
        assert is_self_write(dst) is True
    finally:
        clear_self_write(dst)


# ── watcher：_external 跳过 + 自写忽略 ─────────────────


class _FakeFileIndex:
    def __init__(self) -> None:
        self.upserts: list[dict] = []
        self.removed: list[str] = []

    def upsert(self, **kwargs) -> None:
        self.upserts.append(kwargs)

    def remove(self, path: str) -> None:
        self.removed.append(path)


class _FakeParser:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def parse(self, filename: str):
        self.calls.append(filename)
        return None


def _watch_handler(index: _FakeFileIndex, parser: _FakeParser):
    from pilotstd.scan.watcher import FileWatchHandler

    return FileWatchHandler(file_index=index, parser=parser, skip_dir_patterns=[])


def test_watcher_skips_external_inbox_events(tmp_path):
    """monitor/watcher 不得把 `_external` 当普通 inbox 处理。"""
    index, parser = _FakeFileIndex(), _FakeParser()
    handler = _watch_handler(index, parser)
    path = _write(tmp_path, "inbox/_external/2026-12-08/orphan.pdf", b"%PDF")

    handler._handle_new_or_modified(str(path))

    assert parser.calls == [], "_external 事件不应进入解析/索引/归档回调"
    assert index.upserts == []


def test_watcher_ignores_self_write_and_clears_marker(tmp_path):
    """自写事件被忽略（只作加速）；普通事件仍正常处理。"""
    index, parser = _FakeFileIndex(), _FakeParser()
    handler = _watch_handler(index, parser)
    path = str(tmp_path / "library" / "self.pdf")
    _write(tmp_path, "library/self.pdf", b"%PDF")
    mark_self_write(path)
    try:
        handler._handle_new_or_modified(path)
        assert parser.calls == [], "自写事件必须被忽略"
        assert is_self_write(path) is False, "命中后应清除内存加速标记"
    finally:
        clear_self_write(path)

    handler._handle_new_or_modified(path)
    assert parser.calls == ["self.pdf"], "非自写事件应正常进入解析"


# ── auto_run：`_external` 根直接拒绝 ───────────────────


def _auto_pipeline() -> tuple:
    from pilotstd.manager.facade._auto import AutoPipeline

    core = MagicMock()
    core.pipeline_store = None
    core.cfg.get.side_effect = lambda key, default=None: default
    scan = MagicMock()
    query = MagicMock()
    download = MagicMock()
    organize = MagicMock()
    return AutoPipeline(core, scan, query, download, organize), scan, organize


def test_auto_run_refuses_external_root(tmp_path):
    from pilotstd.monitor.external_writes import is_external_inbox

    root = str(tmp_path / "inbox" / "_external" / "2026-12-08")
    assert is_external_inbox(root) is True
    pipeline, scan, organize = _auto_pipeline()

    report = pipeline._auto_run_impl(root)

    assert report == {"scan": 0, "query_found": 0, "download_success": 0, "organize_moved": 0}
    scan.scan_directory.assert_not_called()
    organize.organize_fallback.assert_not_called()


def test_auto_run_drops_external_scan_entries(tmp_path):
    """monitor 递归扫 inbox 时即使扫到 `_external` 条目，也不得进入归档/镜像主链。"""
    external = SimpleNamespace(source_path=str(tmp_path / "inbox" / "_external" / "2026-12-08" / "GB 1-2020.pdf"))
    normal = SimpleNamespace(source_path=str(tmp_path / "inbox" / "GB 2-2021.pdf"))
    pipeline, scan, organize = _auto_pipeline()
    scan.scan_directory.return_value = [external, normal]
    pipeline._query.query.return_value = (None, SimpleNamespace(found=0))
    pipeline._download.download.return_value = ([], SimpleNamespace(success=0))
    organize.archive_standards.return_value = {"moved": 0}
    organize.organize_skipped_dirs.return_value = {"moved": 0}
    organize.organize_fallback.return_value = {"moved": 0}

    report = pipeline._auto_run_impl(str(tmp_path / "inbox"))

    assert report["scan"] == 1, report
    archived = organize.archive_standards.call_args.args[0]
    assert [item.source_path for item in archived] == [normal.source_path]
