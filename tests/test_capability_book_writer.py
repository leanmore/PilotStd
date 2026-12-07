# tests/test_capability_book_writer.py
"""能力书 YAML round-trip 写入器（0.271.0 能力书回写 P0）。

覆盖（真实基线 `config/site_capabilities.yaml` 副本 + 临时文件，零生产写入）：
- round-trip 逐字节一致（24 站点/字段/41 行历史注释/顺序；CRLF 与 LF 两种行尾）；
- 头标记幂等、插在首个非注释行（`schema_version`）之前且保历史注释；
- 只改目标站点 status 字段，其他站点数据与注释顺序不动；
- 原子写失败不留 `.tmp`；备份逐字节可恢复；
- ruamel 未安装时 lazy import 明确报 `yaml_writer_unavailable`（不静默降级丢注释）。
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
import yaml

from pilotstd.monitor import capability_book_writer as writer

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "config" / "site_capabilities.yaml"


@pytest.fixture()
def baseline_copy(tmp_path: Path) -> Path:
    """真实能力书副本（保留仓库工作树行尾，通常 CRLF）。"""
    target = tmp_path / "config" / "site_capabilities.yaml"
    target.parent.mkdir()
    shutil.copyfile(BASELINE, target)
    return target


@pytest.fixture()
def writes() -> list[dict]:
    """只改 hbba 一个站点的合法写回项。"""
    return [
        {
            "site_id": "hbba",
            "fields": {
                "measurement_status": "measured",
                "measured_at": "2026-12-07",
                "sample_size": 9,
                "measurement_a": {
                    "run_id": "round-a",
                    "started_at": "2026-12-05T05:30:00+00:00",
                    "finished_at": "2026-12-05T06:00:00+00:00",
                    "inferred": False,
                    "exact": 3,
                    "semi": 0,
                    "miss": 0,
                    "name_hit": 1,
                    "name_miss": 0,
                    "sample_size": 4,
                    "measured_at": "2026-12-05",
                },
                "measurement_b": {
                    "run_id": "round-b",
                    "started_at": "2026-12-06T06:30:00+00:00",
                    "finished_at": "2026-12-06T07:00:00+00:00",
                    "inferred": False,
                    "exact": 2,
                    "semi": 1,
                    "miss": 0,
                    "name_hit": 1,
                    "name_miss": 0,
                    "sample_size": 4,
                    "measured_at": "2026-12-06",
                },
                "measurement_aggregate": {"status": "semi", "unstable": True},
            },
        }
    ]


def _comments(text: str) -> list[str]:
    """抽取全部注释行文本（顺序敏感），用于断言历史注释不丢。"""
    return [line.rstrip() for line in text.splitlines() if line.lstrip().startswith("#")]


class TestRoundTrip:
    def test_noop_dump_is_byte_identical(self, baseline_copy: Path) -> None:
        """不做任何写回时（只加头标记）输出与「源文件 + 标记行」逐字节一致。"""
        source = writer.read_text(baseline_copy)
        expected = writer.ensure_marker(source)
        assert writer.apply_writes(source, []) == expected

    def test_round_trip_preserves_24_sites_and_comments(self, baseline_copy: Path) -> None:
        """24 站点/字段值/注释顺序全部保持（ruamel round-trip）。"""
        source = writer.read_text(baseline_copy)
        written = writer.apply_writes(source, [])
        before = yaml.safe_load(source)
        after = yaml.safe_load(written)
        assert [site["site_id"] for site in after["sites"]] == [site["site_id"] for site in before["sites"]]
        assert len(after["sites"]) == 24
        assert after == before, "只加头标记不得改变任何 YAML 数据"
        assert _comments(written) == _comments(writer.ensure_marker(source)), "历史注释行必须原样保留（含顺序）"

    def test_marker_inserted_before_schema_version(self, baseline_copy: Path) -> None:
        source = writer.read_text(baseline_copy)
        marked = writer.ensure_marker(source)
        lines = marked.splitlines()
        marker_index = next(index for index, line in enumerate(lines) if line.strip() == writer.MARKER_LINE)
        schema_index = next(index for index, line in enumerate(lines) if line.startswith("schema_version:"))
        assert marker_index < schema_index
        assert writer.ensure_marker(marked) == marked, "标记必须幂等（apply 两次不重复加行）"
        assert marked.count(writer.MARKER_LINE) == 1

    def test_lf_round_trip_preserved(self, baseline_copy: Path) -> None:
        """LF 形态同样逐字节往返（容器内行尾）。"""
        source = writer.read_text(baseline_copy).replace("\r\n", "\n")
        expected = writer.ensure_marker(source)
        written = writer.apply_writes(source, [])
        assert written == expected
        assert "\r\n" not in written

    def test_only_target_site_status_changes(self, baseline_copy: Path, writes: list[dict]) -> None:
        source = writer.read_text(baseline_copy)
        written = writer.apply_writes(source, writes)
        before = yaml.safe_load(source)
        after = yaml.safe_load(written)
        by_id_before = {site["site_id"]: site for site in before["sites"]}
        by_id_after = {site["site_id"]: site for site in after["sites"]}
        assert set(by_id_after) == set(by_id_before)
        for site_id in by_id_before:
            if site_id == "hbba":
                assert by_id_after[site_id]["status"]["measurement_aggregate"] == {
                    "status": "semi",
                    "unstable": True,
                }
                assert by_id_after[site_id]["status"]["measurement_a"]["run_id"] == "round-a"
                continue
            assert by_id_after[site_id] == by_id_before[site_id], f"非目标站点 {site_id} 不得被改动"
        # 路由字段（capabilities/constraints/classification/notes）也不得被写回触碰
        assert by_id_after["hbba"]["capabilities"] == by_id_before["hbba"]["capabilities"]
        assert by_id_after["hbba"]["constraints"] == by_id_before["hbba"]["constraints"]
        assert by_id_after["hbba"]["classification"] == by_id_before["hbba"]["classification"]

    def test_unknown_site_rejected(self, baseline_copy: Path) -> None:
        source = writer.read_text(baseline_copy)
        with pytest.raises(writer.WriterError) as exc:
            writer.apply_writes(source, [{"site_id": "ghost", "fields": {"measurement_status": "measured"}}])
        assert exc.value.code == "site_not_found"

    def test_ruamel_missing_raises_controlled_error(self, baseline_copy: Path, monkeypatch) -> None:
        """Docker 依赖缺失时明确失败，不静默用 PyYAML 丢注释写盘。"""
        monkeypatch.setitem(sys.modules, "ruamel", None)
        monkeypatch.setitem(sys.modules, "ruamel.yaml", None)
        with pytest.raises(writer.WriterError) as exc:
            writer._yaml()  # noqa: SLF001 - 直接验证 lazy import 边界
        assert exc.value.code == "yaml_writer_unavailable"


class TestAtomicWrite:
    def test_write_atomic_replaces_content(self, tmp_path: Path) -> None:
        target = tmp_path / "book.yaml"
        target.write_text("old\n", encoding="utf-8")
        writer.write_atomic(target, "new\n")
        assert target.read_text(encoding="utf-8") == "new\n"
        assert not list(tmp_path.glob("*.tmp"))

    def test_failed_replace_leaves_no_tmp(self, tmp_path: Path, monkeypatch) -> None:
        """替换失败（磁盘/占用）→ 抛受控错误且不留 `.tmp`（任务 D 明确要求）。"""
        target = tmp_path / "book.yaml"
        target.write_text("old\n", encoding="utf-8")

        def broken_replace(_src, _dst):
            raise OSError("synthetic replace failure")

        monkeypatch.setattr(writer.os, "replace", broken_replace)
        with pytest.raises(writer.WriterError) as exc:
            writer.write_atomic(target, "new\n")
        assert exc.value.code == "yaml_write_failed"
        assert target.read_text(encoding="utf-8") == "old\n"
        assert not list(tmp_path.glob("*.tmp")), "原子写失败不得残留 .tmp"

    def test_failed_dump_does_not_touch_target(self, baseline_copy: Path, writes: list[dict]) -> None:
        """序列化阶段失败（非法文档）→ 目标文件未变、无 .tmp。"""
        source = writer.read_text(baseline_copy)
        original = baseline_copy.read_bytes()
        broken = [{"site_id": "hbba", "fields": {"status": {"nested": "invalid"}}}]
        broken[0]["fields"] = {"measurement_a": {"x": object()}}
        with pytest.raises(writer.WriterError):
            writer.apply_writes(source, broken)
        assert baseline_copy.read_bytes() == original
        assert not list(baseline_copy.parent.glob("*.tmp"))


class TestBackupRestore:
    def test_backup_byte_identical_and_restore(self, baseline_copy: Path) -> None:
        original = baseline_copy.read_bytes()
        backup = writer.backup(baseline_copy)
        assert Path(backup).read_bytes() == original
        assert Path(backup).name.startswith(BASELINE.name + writer.BACKUP_SUFFIX)
        baseline_copy.write_bytes(b"corrupted")
        writer.restore(baseline_copy, backup)
        assert baseline_copy.read_bytes() == original, "备份恢复必须逐字节一致"

    def test_backup_name_unique_within_same_second(self, baseline_copy: Path) -> None:
        first = writer.backup(baseline_copy)
        second = writer.backup(baseline_copy)
        assert first != second
        assert Path(first).exists() and Path(second).exists()

    def test_prune_backups_keeps_latest_five(self, baseline_copy: Path) -> None:
        """#3：第 6 个出现时删最旧；只处理同名 `.bak.`。"""
        names = []
        for index in range(6):
            backup = writer.backup(baseline_copy)
            names.append(Path(backup))
            # 确保 mtime 可区分（同秒创建时按文件名/顺序不可靠）
            Path(backup).touch()
        removed = writer.prune_backups(baseline_copy, keep=5)
        remaining = sorted(p.name for p in baseline_copy.parent.glob(baseline_copy.name + writer.BACKUP_SUFFIX + "*"))
        assert len(remaining) == 5
        assert len(removed) == 1
        assert removed[0] in {p.name for p in names}

    def test_restore_missing_backup_raises(self, baseline_copy: Path) -> None:
        with pytest.raises(writer.WriterError) as exc:
            writer.restore(baseline_copy, baseline_copy.with_name("missing.bak"))
        assert exc.value.code == "backup_restore_failed"


def test_detect_newline() -> None:
    assert writer.detect_newline("a\r\nb\r\n") == "\r\n"
    assert writer.detect_newline("a\nb\n") == "\n"


def test_write_atomic_keeps_original_bytes(baseline_copy: Path) -> None:
    """原子写不改变编码/行尾（逐字节写回；`read_bytes` 校验，避免文本模式换行翻译）。"""
    source = writer.read_text(baseline_copy)
    writer.write_atomic(baseline_copy, source)
    assert baseline_copy.read_bytes() == source.encode("utf-8")
    assert "\r\n" in writer.detect_newline(source) or "\r\n" not in source


class TestTopLevelBookVersion:
    """0.272.0：apply 回写时更新顶层 `book_version`（ruamel round-trip 保留注释/顺序/引号）。"""

    def test_top_level_written_with_quotes_and_comments_kept(self, baseline_copy: Path) -> None:
        source = writer.read_text(baseline_copy)
        before = yaml.safe_load(source)
        assert before["book_version"] == "20261207.1"
        new_text = writer.apply_writes(source, [], top_level={"book_version": "20991231.9"})
        after = yaml.safe_load(new_text)
        assert after["book_version"] == "20991231.9"
        assert 'book_version: "20991231.9"' in new_text, "版本号必须保持双引号风格"
        assert _comments(new_text) == _comments(writer.ensure_marker(source)), "历史注释不得丢失"
        assert [site["site_id"] for site in after["sites"]] == [site["site_id"] for site in before["sites"]]

    def test_empty_top_level_keeps_version(self, baseline_copy: Path) -> None:
        source = writer.read_text(baseline_copy)
        after = yaml.safe_load(writer.apply_writes(source, []))
        assert after["book_version"] == "20261207.1"
