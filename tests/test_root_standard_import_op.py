"""root_standard_import 维护 op：受控库根标准 PDF 导入（2027-01-02）。

覆盖：new_import / replace_stale（713.7 形态）/ 713.1–713.8 同族 / needs_review 歧义 /
skip / dry-run 零写入 / apply 移动+两本账+审计+框架备份 / 幂等 / 计划过期 / 失败回滚 /
崩溃后 recover_intent / 已提交日志清理 / 歧义日志阻断 / 损坏日志拒绝。
全部临时 DB + 临时库根。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from pilotstd.core.db import Database
from pilotstd.core.file_utils import hash_file_content
from pilotstd.monitor import maintenance_ops
from pilotstd.monitor import root_standard_import as op
from pilotstd.monitor import root_standard_import_apply as apply_mod
from pilotstd.monitor import root_standard_import_journal as journal
from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.scan.parser import StandardParser

FOLDER = "GB 国家标准"
PARSER = StandardParser(build_code_mapping())


@pytest.fixture(autouse=True)
def _reset_tokens():
    """令牌是进程内状态：每个用例前后清空，避免跨用例串味。"""
    maintenance_ops.reset_tokens()
    yield
    maintenance_ops.reset_tokens()


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
    """临时库根（含 GB 国家标准 目录）+ 临时完整迁移库；STANDARD_ROOT 指向临时库根。"""
    root = tmp_path / "standards"
    (root / FOLDER).mkdir(parents=True)
    db = Database(str(tmp_path / "root_import.db"))
    monkeypatch.setenv("STANDARD_ROOT", str(root))
    yield root, db
    db.close_all()


def _std_name(filename: str) -> str:
    parsed = PARSER.parse(filename)
    assert parsed is not None, filename
    return str(parsed.std_name or "")


def _write_pdf(root: Path, name: str, body: bytes = b"%PDF-1.4 fixture") -> Path:
    path = root / name
    path.write_bytes(body)
    return path


def _name(part: int, suffix: str) -> str:
    return f"GBT 713.{part}-2023 承压设备用钢板和钢带 第{part}部分-{suffix}.pdf"


def _insert_standard(
    db: Database,
    *,
    sha: str,
    name: str,
    size: int,
    local_path: Path | str | None,
    code: str = "GB/T",
    status: str = "indexed",
) -> int:
    db.execute(
        "INSERT INTO standards (sha256, code, name, size, scan_status, local_path) VALUES (?, ?, ?, ?, ?, ?)",
        (sha, code, name, size, status, str(local_path) if local_path is not None else None),
    )
    return int(db.fetchone("SELECT id FROM standards ORDER BY id DESC LIMIT 1")["id"])


def _insert_index(db: Database, path: Path | str, *, digest: str = "", code: str = "GB/T") -> int:
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, file_hash,"
        " status, scanned_at, raw_number, file_status)"
        " VALUES (?, ?, 713, 2023, -1, 'x', ?, '现行', '2026-12-10', '713', 'active')",
        (str(path), code, digest),
    )
    return int(db.fetchone("SELECT id FROM file_index ORDER BY id DESC LIMIT 1")["id"])


def _intent(
    source: Path,
    target: Path,
    *,
    action: str = "new_import",
    digest: str | None = None,
    standard_id: int = 0,
    std_name: str = "",
) -> dict:
    """手工构造一条意图日志（模拟 apply 已写意图后崩溃）。"""
    size = source.stat().st_size if source.exists() else target.stat().st_size
    return {
        "plan_hash": "p" * 64,
        "action": action,
        "filename": source.name,
        "source": str(source),
        "target": str(target),
        "sha256": digest if digest is not None else hash_file_content(str(source if source.exists() else target)),
        "size": size,
        "standard_id": standard_id,
        "expected": {"code": "GB/T", "name": std_name or _std_name(source.name), "size": size},
        "created_at": "2027-01-02T00:00:00+08:00",
    }


# ── 契约与三语 ────────────────────────────────────────────────
def test_registered_contract_and_three_locales() -> None:
    op_obj = maintenance_ops.get_op("root_standard_import")
    assert op_obj.risk_level == maintenance_ops.RISK_HIGH
    assert op_obj.mutates_db is True
    assert op_obj.backup_required is True
    assert op_obj.dry_run_supported is True
    assert op_obj.timeout_seconds == 300
    assert set(op_obj.categories) == {"new_import", "replace_stale", "recover_intent", "needs_review", "skip"}
    # 三语标题/描述由 test_maintenance_ops 的通用守卫检查；这里只确认 op 已注册
    assert "root_standard_import" in {item.op_id for item in maintenance_ops.list_ops()}


# ── new_import：dry-run 只读 + apply 移动/账本/审计/备份 ────────
def test_new_import_dry_run_is_readonly_and_apply_writes_ledgers(env, tmp_path: Path, monkeypatch) -> None:
    root, db = env
    name = _name(1, "一般要求")
    source = _write_pdf(root, name, b"%PDF-1.4 713.1 root copy")
    digest = hash_file_content(str(source))
    target = root / FOLDER / name

    before_files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
    dry = maintenance_ops.dry_run("root_standard_import", db.path)
    counts = dry["counts"]
    assert counts["new_import"] == 1
    assert counts["planned_updates"] == 1
    assert counts["standard_pdfs"] == 1 and counts["scanned_files"] == 1
    assert counts["needs_review"] == 0 and counts["skipped"] == 0
    item = dry["items"][0]
    assert item["action"] == "new_import"
    assert item["source"] == str(source) and item["target"] == str(target)
    assert {"no_standard_row", "no_index_row", "target_dir_exists", "target_free"} <= set(item["basis"])
    assert item["evidence"]["standard_rows_code_name"] == []
    # API 干跑响应通过 observed/unresolved 透出逐文件明细（通用 items 形状放不下文件名/证据）。
    assert dry["observed"]["root"] == str(root)
    assert dry["observed"]["items"][0]["filename"] == name
    assert dry["unresolved"] == []
    # dry-run 零写入/零移动/无意图日志
    assert source.is_file() and not target.exists()
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM standards")["c"] == 0
    assert sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()) == before_files
    assert not journal.journal_path(tmp_path).exists()

    captured: list[dict] = []
    monkeypatch.setattr(maintenance_ops, "write_audit", lambda **kw: captured.append(kw))
    backups: list[str] = []

    def _backup() -> str:
        path = str(tmp_path / "maintenance_backup.bak")
        backups.append(path)
        return db.backup(path)

    result = maintenance_ops.apply(
        "root_standard_import",
        dry["plan_token"],
        db.path,
        backup_fn=_backup,
        audit_resource="POST /api/maintenance/ops/root_standard_import/apply",
    )
    assert result["applied_rows"] == 1
    assert result["already_clean"] is False
    assert result["backup_file"] == backups[0] and Path(backups[0]).is_file()
    assert not source.exists() and target.is_file() and target.read_bytes() == b"%PDF-1.4 713.1 root copy"

    fi = db.fetchone("SELECT * FROM file_index")
    assert fi["file_path"] == str(target)
    assert fi["logical_code"] == "GB/T" and fi["number"] == 713 and fi["part"] == 1 and fi["year"] == 2023
    assert fi["std_name"] == _std_name(name)
    assert fi["file_hash"] == digest and fi["status"] == "现行"
    assert fi["file_status"] == "active" and fi["raw_number"] == "713"

    std = db.fetchone("SELECT * FROM standards")
    assert std["sha256"] == digest and std["code"] == "GB/T" and std["name"] == _std_name(name)
    assert int(std["size"]) == len(b"%PDF-1.4 713.1 root copy")
    assert std["scan_status"] == "indexed" and std["local_path"] == str(target)

    audits = db.fetchall("SELECT action, detail FROM audit_logs WHERE action='ROOT_STANDARD_IMPORT'")
    assert len(audits) == 1
    detail = json.loads(audits[0]["detail"])
    assert detail["plan_hash"] == dry["plan_hash"]
    assert detail["applied"] == {"new_import": 1, "replace_stale": 0}
    row = detail["rows"][0]
    assert row["filename"] == name and row["action"] == "new_import"
    assert row["file_index_id"] == int(fi["id"]) and row["standard_id"] == int(std["id"])
    # 审计 detail 不放完整路径/正文
    assert str(root) not in audits[0]["detail"]
    assert captured and captured[-1]["action"] == maintenance_ops.AUDIT_APPLY
    assert captured[-1]["detail"]["applied_rows"] == 1
    assert not journal.journal_path(tmp_path).exists()

    again = maintenance_ops.dry_run("root_standard_import", db.path)
    assert again["counts"]["planned_updates"] == 0 and again["counts"]["new_import"] == 0
    assert again["counts"]["standard_pdfs"] == 0


# ── replace_stale：713.7 形态（同名同大小、旧路径缺失、hash 不同）──
def test_replace_stale_713_7_updates_old_standard_in_place(env) -> None:
    root, db = env
    name = "GBT 713.7-2023 承压设备用钢板和钢带 第7部分-不锈钢和耐热钢.pdf"
    source = _write_pdf(root, name, b"%PDF-1.4 713.7 root copy")
    size = source.stat().st_size
    digest = hash_file_content(str(source))
    old_path = root / FOLDER / "GBT 713-2023 承压设备用钢板和钢带 第7部分-不锈钢和耐热钢.pdf"
    old_sha = "e" * 64
    old_id = _insert_standard(db, sha=old_sha, name=_std_name(name), size=size, local_path=old_path)
    assert not old_path.exists()

    plan = op.build_plan_from_db(db.path)
    counts = plan["counts"]
    assert counts["replace_stale"] == 1 and counts["new_import"] == 0 and counts["planned_updates"] == 1
    item = plan["items"][0]
    assert item["action"] == "replace_stale"
    assert item["standard_id"] == old_id
    assert item["old_sha256"] == old_sha and item["old_local_path"] == str(old_path)
    assert {
        "same_code_name_size",
        "old_path_missing",
        "root_hash_differs_from_record",
        "unique_standard_row",
        "no_other_same_hash_copy",
        "target_free",
    } <= set(item["basis"])
    ev = item["evidence"]
    assert ev["standard_rows_code_name"][0]["id"] == old_id
    assert ev["standard_rows_code_name"][0]["path_exists"] is False
    assert ev["standard_rows_code_name"][0]["sha256"] == old_sha

    result = op.apply_plan_from_db(db.path, plan)
    assert result["applied_rows"] == 1
    target = root / FOLDER / name
    assert not source.exists() and target.is_file()
    stds = db.fetchall("SELECT * FROM standards")
    assert len(stds) == 1
    std = stds[0]
    assert std["id"] == old_id and std["sha256"] == digest and int(std["size"]) == size
    assert std["local_path"] == str(target) and std["scan_status"] == "indexed"
    assert std["code"] == "GB/T" and std["name"] == _std_name(name)
    fi = db.fetchone("SELECT * FROM file_index")
    assert fi["file_path"] == str(target) and fi["file_hash"] == digest and fi["part"] == 7
    again = op.build_plan_from_db(db.path)
    assert again["counts"]["planned_updates"] == 0
    assert journal.load_intents(Path(db.path).parent) == []


# ── replace_stale 的安全子集：旧记录 hash 相同、仅旧路径缺失 ──
def test_replace_stale_with_same_hash_only_repoints_path(env) -> None:
    root, db = env
    name = _name(8, "钢种8")
    source = _write_pdf(root, name, b"%PDF-1.4 713.8 same content")
    size = source.stat().st_size
    digest = hash_file_content(str(source))
    old_path = root / FOLDER / "GBT 713-2023 old-location.pdf"
    old_id = _insert_standard(db, sha=digest, name=_std_name(name), size=size, local_path=old_path)

    plan = op.build_plan_from_db(db.path)
    item = plan["items"][0]
    assert item["action"] == "replace_stale" and item["standard_id"] == old_id
    assert "hash_matches_old_record" in item["basis"]
    assert "root_hash_differs_from_record" not in item["basis"]

    op.apply_plan_from_db(db.path, plan)
    std = db.fetchone("SELECT * FROM standards WHERE id=?", (old_id,))
    assert std["sha256"] == digest and std["local_path"] == str(root / FOLDER / name)
    assert db.fetchone("SELECT COUNT(*) AS c FROM standards")["c"] == 1


# ── 同族 713.1–713.8：6 个无记录新建 + 2 个旧记录原位更新 ──────
def test_gb713_family_classifies_and_imports_all_eight(env) -> None:
    root, db = env
    for part in range(1, 9):
        suffix = "不锈钢和耐热钢" if part == 7 else f"钢种{part}"
        name = _name(part, suffix)
        source = _write_pdf(root, name, f"%PDF-1.4 713.{part} family".encode())
        if part in (7, 8):
            old_path = root / FOLDER / f"GBT 713-2023 承压设备用钢板和钢带 第{part}部分-{suffix}.pdf"
            _insert_standard(
                db,
                sha=str(part) * 64,
                name=_std_name(name),
                size=source.stat().st_size,
                local_path=old_path,
            )
    plan = op.build_plan_from_db(db.path)
    counts = plan["counts"]
    assert counts["standard_pdfs"] == 8
    assert counts["new_import"] == 6 and counts["replace_stale"] == 2
    assert counts["planned_updates"] == 8 and counts["needs_review"] == 0
    result = op.apply_plan_from_db(db.path, plan)
    assert result["applied_rows"] == 8
    assert len(list((root / FOLDER).glob("*.pdf"))) == 8
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 8
    assert db.fetchone("SELECT COUNT(*) AS c FROM standards")["c"] == 8
    again = op.build_plan_from_db(db.path)
    assert again["counts"]["planned_updates"] == 0


# ── needs_review：冲突/多记录/旧路径仍在/大小不符/坏名/目标目录缺失 ──
def test_needs_review_items_are_reported_and_never_touched(env) -> None:
    root, db = env
    good_name = _name(1, "一般要求")
    good = _write_pdf(root, good_name, b"good")
    good_target = root / FOLDER / good_name

    conflict_name = _name(2, "冲突")
    conflict = _write_pdf(root, conflict_name, b"root version")
    conflict_target = root / FOLDER / conflict_name
    conflict_target.write_bytes(b"other version")

    multi_name = _name(3, "多记录")
    multi = _write_pdf(root, multi_name, b"multi")
    for index in range(2):
        _insert_standard(
            db,
            sha=str(index) * 64,
            name=_std_name(multi_name),
            size=multi.stat().st_size,
            local_path=root / FOLDER / f"missing-{index}.pdf",
        )

    alive_name = _name(4, "旧版仍在")
    alive = _write_pdf(root, alive_name, b"new root")
    alive_old = root / FOLDER / "GBT 713-2023 old-still-here.pdf"
    alive_old.write_bytes(b"old copy")
    _insert_standard(db, sha="a" * 64, name=_std_name(alive_name), size=alive.stat().st_size, local_path=alive_old)

    size_name = _name(5, "大小不符")
    size_src = _write_pdf(root, size_name, b"size mismatch root")
    _insert_standard(
        db,
        sha="b" * 64,
        name=_std_name(size_name),
        size=size_src.stat().st_size + 1,
        local_path=root / FOLDER / "missing-size.pdf",
    )

    bad = _write_pdf(root, "无法解析.pdf", b"bad name")
    aq_name = "AQ 6111-2023 个体防护装备安全管理规范.pdf"
    aq = _write_pdf(root, aq_name, b"aq")

    plan = op.build_plan_from_db(db.path)
    counts = plan["counts"]
    assert counts["new_import"] == 1 and counts["planned_updates"] == 1
    assert counts["needs_review"] == 6 and counts["parse_failed"] == 1
    view = op.public_plan_view(plan)
    reasons = view["needs_review_reasons"]
    assert reasons == {
        "target_conflict": 1,
        "multiple_standard_rows": 1,
        "standard_path_alive": 1,
        "standard_size_mismatch": 1,
        "parse_failed": 1,
        "target_dir_missing": 1,
    }
    assert {item["reason"] for item in view["unresolved"]} == set(reasons)

    result = op.apply_plan_from_db(db.path, plan)
    assert result["applied_rows"] == 1
    assert good_target.is_file() and not good.exists()
    # 所有 needs_review 文件原处未动，目标未被创建/覆盖
    assert conflict.is_file() and conflict_target.read_bytes() == b"other version"
    assert multi.is_file() and not (root / FOLDER / multi_name).exists()
    assert alive.is_file() and alive_old.read_bytes() == b"old copy"
    assert size_src.is_file() and bad.is_file() and aq.is_file()
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 1
    # 只有 good 新增 1 条 standards；4 条旧记录保持原样
    assert db.fetchone("SELECT COUNT(*) AS c FROM standards")["c"] == 5
    again = op.build_plan_from_db(db.path)
    assert again["counts"]["planned_updates"] == 0 and again["counts"]["needs_review"] == 6


# ── skip：源路径已登记 / 同 hash 已在别处 / 目标已有同内容 ──────
def test_skip_existing_index_same_hash_and_duplicate_target(env) -> None:
    root, db = env
    indexed_name = _name(5, "已登记")
    indexed = _write_pdf(root, indexed_name, b"indexed-source")
    _insert_index(db, indexed, digest=hash_file_content(str(indexed)))

    same_name = _name(6, "同内容")
    same = _write_pdf(root, same_name, b"same-content")
    other = root / FOLDER / "GBT other-file.pdf"
    other.write_bytes(b"same-content")
    _insert_index(db, other, digest=hash_file_content(str(same)))

    dup_name = _name(7, "目标重复")
    _write_pdf(root, dup_name, b"dup-content")
    (root / FOLDER / dup_name).write_bytes(b"dup-content")

    plan = op.build_plan_from_db(db.path)
    counts = plan["counts"]
    assert counts["skipped"] == 3 and counts["planned_updates"] == 0
    assert counts["needs_review"] == 0 and counts["new_import"] == 0
    by_name = {item["filename"]: item for item in plan["items"]}
    assert by_name[indexed_name]["reason"] == "already_indexed_source"
    assert by_name[same_name]["reason"] == "same_hash_indexed"
    assert by_name[dup_name]["reason"] == "dup_at_target"
    # apply 无计划项时直接空操作
    result = op.apply_plan_from_db(db.path, plan)
    assert result["applied_rows"] == 0
    assert indexed.is_file() and same.is_file()


def test_target_indexed_without_target_file_is_needs_review(env) -> None:
    root, db = env
    name = _name(8, "目标已有行")
    source = _write_pdf(root, name, b"body")
    _insert_index(db, root / FOLDER / name, digest="old")
    plan = op.build_plan_from_db(db.path)
    item = plan["items"][0]
    assert item["action"] == "needs_review" and item["reason"] == "target_indexed"
    assert plan["counts"]["planned_updates"] == 0
    op.apply_plan_from_db(db.path, plan)
    assert source.is_file() and not (root / FOLDER / name).exists()


def test_same_code_and_size_other_name_is_ambiguous_not_new(env) -> None:
    """同代号、同标题/同分册但名称不同：可能是改过名/改过大小的旧记录，不能当无记录新建。"""
    root, db = env
    name = _name(6, "名称不符")
    source = _write_pdf(root, name, b"rename-root")
    old_id = _insert_standard(
        db,
        sha="c" * 64,
        name="承压设备用钢板和钢带 旧名称",
        size=source.stat().st_size,
        local_path=root / FOLDER / "missing-old-name.pdf",
    )
    # 同分册（第7部分）、名称不同且大小也不同：仍应视为同一份标准的待核对旧记录
    renamed_name = _name(7, "改名不同大小")
    renamed = _write_pdf(root, renamed_name, b"renamed-different-size-root")
    renamed_old_id = _insert_standard(
        db,
        sha="f" * 64,
        name="承压设备用钢板和钢带 第7部分-旧名称",
        size=renamed.stat().st_size + 9,
        local_path=root / FOLDER / "missing-renamed.pdf",
    )
    plan = op.build_plan_from_db(db.path)
    assert plan["counts"]["needs_review"] == 2
    assert plan["counts"]["planned_updates"] == 0 and plan["counts"]["new_import"] == 0
    by_name = {item["filename"]: item for item in plan["items"]}
    first = by_name[name]
    assert first["action"] == "needs_review" and first["reason"] == "standard_name_mismatch"
    rows = first["evidence"]["standard_rows_same_code"]
    assert any(row["id"] == old_id and row["name"] == "承压设备用钢板和钢带 旧名称" for row in rows)
    second = by_name[renamed_name]
    assert second["action"] == "needs_review" and second["reason"] == "standard_name_mismatch"
    rows2 = second["evidence"]["standard_rows_same_code"]
    assert any(row["id"] == renamed_old_id and row["name"] == "承压设备用钢板和钢带 第7部分-旧名称" for row in rows2)
    op.apply_plan_from_db(db.path, plan)
    assert source.is_file() and renamed.is_file()
    assert db.fetchone("SELECT COUNT(*) AS c FROM standards")["c"] == 2
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 0


# ── 计划过期：dry-run 后文件/目标变化 → 409 plan_stale ────────
@pytest.mark.parametrize("change", ["content", "target", "remove"])
def test_apply_rejects_stale_plan(env, tmp_path: Path, change: str) -> None:
    root, db = env
    name = _name(1, "过期计划")
    source = _write_pdf(root, name, b"original")
    dry = maintenance_ops.dry_run("root_standard_import", db.path)
    assert dry["counts"]["new_import"] == 1
    target = root / FOLDER / name
    if change == "content":
        source.write_bytes(b"changed content")
    elif change == "target":
        target.write_bytes(b"competitor file")
    else:
        source.unlink()
    backups: list[str] = []
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply(
            "root_standard_import",
            dry["plan_token"],
            db.path,
            backup_fn=lambda: backups.append("called") or str(tmp_path / "unused.bak"),
        )
    assert exc.value.code == "plan_stale"
    assert backups == []
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM standards")["c"] == 0
    assert not journal.journal_path(tmp_path).exists()
    if change == "target":
        assert target.read_bytes() == b"competitor file" and source.is_file()
    elif change == "content":
        assert source.read_bytes() == b"changed content" and not target.exists()
    else:
        assert not target.exists()


# ── apply 失败回滚：文件移回、DB 回滚、意图清理、可重试 ─────────
def test_apply_failure_restores_files_and_db(env, tmp_path: Path, monkeypatch) -> None:
    root, db = env
    first_name, second_name = _name(1, "回滚甲"), _name(2, "回滚乙")
    first = _write_pdf(root, first_name, b"first")
    second = _write_pdf(root, second_name, b"second")
    dry = maintenance_ops.dry_run("root_standard_import", db.path)
    assert dry["counts"]["new_import"] == 2

    real_write = apply_mod.ledger.write_ledger
    calls = {"count": 0}

    def _failing_write(conn, item, stamp):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("simulated ledger failure")
        return real_write(conn, item, stamp)

    monkeypatch.setattr(apply_mod.ledger, "write_ledger", _failing_write)
    captured: list[dict] = []
    monkeypatch.setattr(maintenance_ops, "write_audit", lambda **kw: captured.append(kw))
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply(
            "root_standard_import",
            dry["plan_token"],
            db.path,
            backup_fn=lambda: str(tmp_path / "failure_backup.bak"),
        )
    assert exc.value.code == "apply_failed"
    assert first.is_file() and second.is_file()
    assert not (root / FOLDER / first_name).exists() and not (root / FOLDER / second_name).exists()
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM standards")["c"] == 0
    assert journal.load_intents(tmp_path) == []
    rec = db.fetchall("SELECT detail FROM audit_logs WHERE action='ROOT_STANDARD_IMPORT_RECOVER'")
    assert rec and json.loads(rec[-1]["detail"])["outcome"] == "rolled_back_after_apply_failure"
    assert any(call["action"] == maintenance_ops.AUDIT_APPLY_FAILED for call in captured)

    # 修复故障后重试：两份文件都能导入，表明回滚干净
    monkeypatch.setattr(apply_mod.ledger, "write_ledger", real_write)
    dry2 = maintenance_ops.dry_run("root_standard_import", db.path)
    assert dry2["counts"]["new_import"] == 2
    result = maintenance_ops.apply(
        "root_standard_import",
        dry2["plan_token"],
        db.path,
        backup_fn=lambda: str(tmp_path / "retry_backup.bak"),
    )
    assert result["applied_rows"] == 2
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 2


# ── 崩溃恢复：意图在、文件已在目标、DB 未更新 → recover_intent ──
def test_crash_after_move_requires_recover_then_can_reimport(env, tmp_path: Path) -> None:
    root, db = env
    name = _name(1, "崩溃恢复")
    source = _write_pdf(root, name, b"crash-case")
    target = root / FOLDER / name
    digest = hash_file_content(str(source))
    shutil.move(str(source), str(target))  # 模拟：DB 未提交、文件已移动
    entry = _intent(source, target, digest=digest, std_name=_std_name(name))
    journal.save_intents(tmp_path, [entry])

    plan = op.build_plan_from_db(db.path)
    counts = plan["counts"]
    assert counts["recover_intent"] == 1 and counts["planned_updates"] == 1
    assert counts["new_import"] == 0 and counts["needs_review"] == 0
    item = plan["items"][0]
    assert item["action"] == "recover_intent" and item["file_move"] is True
    assert item["source"] == str(target) and item["target"] == str(source)

    result = op.apply_plan_from_db(db.path, plan)
    assert result["applied_rows"] == 1
    assert source.is_file() and not target.exists()
    assert journal.load_intents(tmp_path) == []
    rec = db.fetchall("SELECT detail FROM audit_logs WHERE action='ROOT_STANDARD_IMPORT_RECOVER'")
    assert rec and json.loads(rec[-1]["detail"])["outcome"] == "rolled_back"
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 0

    # 回滚后重新 dry-run → 重新变为可导入；apply 后收敛
    plan2 = op.build_plan_from_db(db.path)
    assert plan2["counts"]["new_import"] == 1 and plan2["counts"]["recover_intent"] == 0
    op.apply_plan_from_db(db.path, plan2)
    assert target.is_file() and db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 1
    assert op.build_plan_from_db(db.path)["counts"]["planned_updates"] == 0


def test_committed_import_with_leftover_journal_is_resolved(env, tmp_path: Path) -> None:
    root, db = env
    name = _name(1, "日志残留")
    source = _write_pdf(root, name, b"committed")
    target = root / FOLDER / name
    digest = hash_file_content(str(source))
    plan = op.build_plan_from_db(db.path)
    op.apply_plan_from_db(db.path, plan)
    # 模拟：DB 已提交、文件已移动，但进程在清理意图日志前崩溃 → 日志条目仍在
    entry = _intent(source, target, digest=digest, std_name=_std_name(name))
    journal.save_intents(tmp_path, [entry])

    plan2 = op.build_plan_from_db(db.path)
    assert plan2["counts"]["recover_intent"] == 0 and plan2["counts"]["planned_updates"] == 0
    assert plan2["counts"]["journal_resolved"] == 1
    assert plan2["items"] == []
    # 再来一个可导入文件时，apply 会顺带清理已提交残留
    other_name = _name(2, "清理日志")
    _write_pdf(root, other_name, b"other")
    plan3 = op.build_plan_from_db(db.path)
    assert plan3["counts"]["new_import"] == 1 and plan3["counts"]["journal_resolved"] == 1
    op.apply_plan_from_db(db.path, plan3)
    assert journal.load_intents(tmp_path) == []
    assert op.build_plan_from_db(db.path)["counts"]["planned_updates"] == 0


def test_ambiguous_journal_blocks_apply_and_stays_visible(env, tmp_path: Path, monkeypatch) -> None:
    root, db = env
    name = _name(1, "双份歧义")
    source = _write_pdf(root, name, b"ambiguous")
    target = root / FOLDER / name
    target.write_bytes(b"ambiguous")  # 源与目标同时在：文件归属不明
    entry = _intent(source, target, digest=hash_file_content(str(source)), std_name=_std_name(name))
    journal.save_intents(tmp_path, [entry])
    other_name = _name(2, "另一份可导入")
    other = _write_pdf(root, other_name, b"other")

    plan = op.build_plan_from_db(db.path)
    counts = plan["counts"]
    assert counts["needs_review"] == 1 and counts["journal_needs_review"] == 1
    assert counts["recover_intent"] == 0
    assert counts["journal_covered_files"] == 1
    assert counts["new_import"] == 1  # 另一份文件仍可执行
    review = [item for item in plan["items"] if item["action"] == "needs_review"]
    assert review and review[0]["reason"] == "file_state_ambiguous"
    assert review[0]["evidence"]["journal_state"] == "ambiguous"

    captured: list[dict] = []
    monkeypatch.setattr(maintenance_ops, "write_audit", lambda **kw: captured.append(kw))
    token = maintenance_ops.dry_run("root_standard_import", db.path)["plan_token"]
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply(
            "root_standard_import",
            token,
            db.path,
            backup_fn=lambda: str(tmp_path / "ambiguous.bak"),
        )
    assert exc.value.code == "apply_failed"
    # 歧义未解时不导入任何东西
    assert other.is_file() and not (root / FOLDER / other_name).exists()
    assert source.is_file() and target.is_file()
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 0
    assert journal.load_intents(tmp_path) == [entry]


def test_corrupt_journal_is_review_and_apply_refuses(env, tmp_path: Path) -> None:
    root, db = env
    name = _name(1, "损坏日志")
    source = _write_pdf(root, name, b"corrupt-journal")
    jpath = journal.journal_path(tmp_path)
    jpath.parent.mkdir(parents=True, exist_ok=True)
    jpath.write_text("not-json", encoding="utf-8")
    plan = op.build_plan_from_db(db.path)
    assert plan["counts"]["new_import"] == 1
    assert plan["counts"]["needs_review"] == 1 and plan["counts"]["journal_needs_review"] == 1
    review = [item for item in plan["items"] if item["action"] == "needs_review"]
    assert review[0]["reason"] == "journal_corrupt"
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply(
            "root_standard_import",
            maintenance_ops.dry_run("root_standard_import", db.path)["plan_token"],
            db.path,
            backup_fn=lambda: str(tmp_path / "corrupt.bak"),
        )
    assert exc.value.code == "apply_failed"
    assert source.is_file() and db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 0
