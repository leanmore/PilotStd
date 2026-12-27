"""真实归档入口 → B 入队钩子 → 队列消费 → 本地检索的集成测试。

与 `test_archive_pdf_b_queue.py` 的入队函数单测不同：这里用真实 OrganizerService
实际搬移文件、真实 file_index 写入元数据，再经 `archive_standards` 的归档钩子自动
入队，最后消费队列并检索，锁定“归档成功才入队、入队不建 attempt、元数据可 JOIN”。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from pilotstd.archive_pdf.b_queue import drain_pending_jobs, pending_job_count
from pilotstd.archive_pdf.b_search import search_local_pdf_text
from pilotstd.core.config.manager import ConfigManager
from pilotstd.core.db import Database
from pilotstd.core.file_index import FileIndexRepository
from pilotstd.core.notification.context import NotificationContext
from pilotstd.manager.facade._organize import OrganizeHandler
from pilotstd.manager.organize import OrganizerService
from pilotstd.models import ParsedStdInfo
from pilotstd.organizer.dir_builder import DirBuilder
from pilotstd.organizer.mover import FileMover

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")


def test_real_archive_moves_pdf_enqueues_then_indexes_with_metadata(tmp_path) -> None:
    """归档搬移 → PENDING 作业 → 队列索引 → 本地命中带标准号/名称/状态。"""
    library = tmp_path / "library"
    library.mkdir()
    db = Database(str(tmp_path / "archive-e2e.db"))
    try:
        cfg = ConfigManager(str(tmp_path / "config.json"))
        cfg.set("storage.root_dir", str(library))
        cfg.set("notification.enabled", False)
        cfg.save()
        dir_builder = DirBuilder(str(library))
        organizer = OrganizerService(
            cfg=cfg,
            file_index=FileIndexRepository(db),
            dir_builder=dir_builder,
            file_mover=FileMover(dir_builder),
            db=db,
        )
        core = SimpleNamespace(
            organizer_svc=organizer,
            db=db,
            cfg=cfg,
            parsed_results=[],
            notification_mgr=None,
            validity_checker=None,
            pending_svc=None,
        )
        handler = OrganizeHandler(core)
        src = tmp_path / "inbox" / "GB 1-2020 测试标准.pdf"
        src.parent.mkdir()
        src.write_bytes(TEXT_FIXTURE.read_bytes())
        parsed = ParsedStdInfo(
            raw_filename=src.name,
            logical_code="GB",
            number=1,
            year=2020,
            raw_number="1",
            std_name="测试标准",
            source_path=str(src),
            ext=".pdf",
        )
        target = Path(organizer.target_path(parsed))
        assert target.parent.is_relative_to(library)

        result = handler.archive_standards([parsed], notify=False, context=NotificationContext(scope="system"))

        # 归档真实搬移成功，钩子只登记 PENDING 作业，不提前创建 attempt/索引。
        assert result["moved"] == 1 and result["failed"] == 0
        assert not src.exists() and target.is_file()
        assert target.read_bytes() == TEXT_FIXTURE.read_bytes()
        job = db.fetchone(
            "SELECT j.*, l.current_path, l.file_status FROM archive_pdf_job j "
            "JOIN archive_pdf_lineage l ON l.lineage_id=j.lineage_id"
        )
        assert job is not None and job["status"] == "PENDING" and job["attempt_count"] == 0
        assert job["current_path"] == str(target) and job["file_status"] == "ACTIVE"
        assert pending_job_count(db) == 1
        assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt")["n"] == 0
        meta = db.fetchone("SELECT * FROM file_index WHERE file_path=?", (str(target),))
        assert meta is not None
        assert (meta["logical_code"], meta["number"], meta["year"]) == ("GB", 1, 2020)
        assert meta["std_name"] == "测试标准" and meta["status"] == "现行"

        def no_ocr(_raw, _page_no):
            raise AssertionError("文字层 PDF 不应调用 OCR")

        drained = drain_pending_jobs(db, ocr=no_ocr)

        assert drained.attempted == 1 and not drained.errors and drained.remaining_pending == 0
        job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job["job_id"],))
        assert job is not None
        assert (job["status"], job["result_type"], job["index_state"]) == (
            "COMPLETED",
            "B",
            "INDEXED",
        )
        assert job["attempt_count"] == 1
        hits = search_local_pdf_text(db, "Article 1")
        assert hits, "队列索引完成后应能检索到正文"
        hit = hits[0]
        assert hit.standard_number == "GB 1-2020" and hit.standard_name == "测试标准"
        assert hit.status == "现行" and hit.file_name == target.name
        assert "Article 1" in hit.snippet
        assert target.read_bytes() == TEXT_FIXTURE.read_bytes()
    finally:
        db.close_all()
