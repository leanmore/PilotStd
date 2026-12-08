# tests/test_archive_pipeline_v2_registration.py
"""归档管道 v2：标准索引/doc_index 互斥失败测试（实现前预期失败）。"""

from __future__ import annotations

import importlib

from pilotstd.core.db import Database


def test_registration_service_module_exists() -> None:
    mod = importlib.import_module("pilotstd.monitor.file_registration")
    assert hasattr(mod, "FileRegistrationService"), "必须有统一登记入口，防止直接双写两张索引"
    assert hasattr(mod, "RegistrationKind"), "必须显式区分 standard/doc"


def test_same_path_cannot_be_in_standard_and_doc_index(tmp_path) -> None:
    mod = importlib.import_module("pilotstd.monitor.file_registration")
    db = Database(str(tmp_path / "reg.db"))
    try:
        svc = mod.FileRegistrationService(db, library_root=str(tmp_path / "lib"))
        svc.register_doc(path="/standards/x.pdf", sha256="a" * 64, size=1, source="fallback", reason="skip_folder")
        try:
            svc.register_standard(
                path="/standards/x.pdf",
                sha256="a" * 64,
                size=1,
                logical_code="GB/T",
                number=1,
                name="x",
            )
        except mod.RegistrationConflict:
            pass
        else:
            raise AssertionError("同一 path 同时登记 standard 与 doc 必须拒绝")
    finally:
        db.close()


def test_legacy_891_source_is_explicit(tmp_path) -> None:
    mod = importlib.import_module("pilotstd.monitor.file_registration")
    db = Database(str(tmp_path / "legacy.db"))
    try:
        svc = mod.FileRegistrationService(db, library_root=str(tmp_path / "lib"))
        svc.register_doc(
            path="/standards/legacy.pdf",
            sha256="b" * 64,
            size=2,
            source="legacy",
            reason="parse_failed_existing",
        )
        row = db.fetchone("SELECT source, reason, status FROM doc_index WHERE path='/standards/legacy.pdf'")
        assert row == {"source": "legacy", "reason": "parse_failed_existing", "status": "active"}
    finally:
        db.close()
