# tests/test_convert_capability_measurements.py
"""实测原始 JSON → 能力书程序契约 JSON 的转换脚本（0.272.0）受控测试。

覆盖：exact/semi/miss/name_hit/name_miss 判定（含采集标点损坏的归一化）、
ok=false 不计入命中但警告、sample_size、measured_at 取本地日期、
24 站/每站 4 行/kind/计数校验、**时间戳口径**（raw 显式 → inferred=false；
缺时间字段 → artifact 文件名启动时间 + elapsed_ms 求和推导，inferred=true；禁止用 mtime）、
输出幂等与 `--force`、CLI 退出码。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "ops" / "convert_capability_measurements.py"


def _load_converter():
    """按文件路径加载转换脚本（scripts/ 非包）。"""
    spec = importlib.util.spec_from_file_location("_convert_capability_measurements", SCRIPT)
    assert spec and spec.loader, f"无法加载 {SCRIPT}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CONV = _load_converter()
LOCAL_TZ = timezone(timedelta(hours=8))
STARTED = datetime(2026, 12, 7, 12, 10, 24, tzinfo=LOCAL_TZ)
ROWS_ELAPSED_MS = 1000
FINISHED = STARTED + timedelta(milliseconds=ROWS_ELAPSED_MS * 96)


def _rows(*, exact: int = 3, semi: int = 0, miss: int = 0, ok: bool = True) -> list[dict]:
    """构造一站的 4 行（3 标准号 + 1 名称）；semi 行的首条号与查询号不同。"""
    terms = ["GB/T 1.1-2020", "GB 50015-2019", "JB/T 13964-2020"]
    rows: list[dict] = []
    for index, term in enumerate(terms, start=1):
        if index <= exact:
            rows.append(
                {"term": term, "kind": f"number{index}", "ok": ok, "count": 1, "first_number": term,
                 "elapsed_ms": ROWS_ELAPSED_MS}
            )
        elif index <= exact + semi:
            rows.append(
                {"term": term, "kind": f"number{index}", "ok": ok, "count": 2, "first_number": "OTHER-1",
                 "elapsed_ms": ROWS_ELAPSED_MS}
            )
        else:
            rows.append(
                {"term": term, "kind": f"number{index}", "ok": ok, "count": 0, "first_number": "",
                 "elapsed_ms": ROWS_ELAPSED_MS}
            )
    rows.append(
        {"term": "压力容器", "kind": "name", "ok": ok, "count": 5, "first_number": "GB 50015-2019",
         "elapsed_ms": ROWS_ELAPSED_MS}
    )
    return rows


def _raw(sites: int = 24, *, rows: list[dict] | None = None) -> dict:
    """构造 24 站 raw（站点名 s00..s23，内容相同）。"""
    return {f"s{index:02d}": rows if rows is not None else _rows() for index in range(sites)}


def _convert(raw: dict, run_id: str = "r-test") -> dict:
    return CONV.convert(raw, run_id, STARTED, FINISHED, inferred=True, timestamp_source="test")


class TestClassification:
    def test_counts_and_sample_size(self) -> None:
        payload = _convert(_raw(rows=_rows(exact=2, semi=1)))
        site = payload["sites"]["s00"]
        assert (site["exact"], site["semi"], site["miss"]) == (2, 1, 0)
        assert (site["name_hit"], site["name_miss"]) == (1, 0)
        assert site["sample_size"] == 4
        assert payload["run_id"] == "r-test"
        assert payload["started_at"] == STARTED.isoformat()
        assert payload["finished_at"] == FINISHED.isoformat()
        assert payload["inferred"] is True

    def test_punctuation_damage_is_normalized(self) -> None:
        """采集把 `-` 落成替换字符时仍能识别 exact（归一化只保留 ASCII 字母数字）。"""
        rows = _rows(exact=1)
        rows[0]["first_number"] = "GB/T 1.1\u20142020"
        rows[1] = {"term": "GB 50015-2019", "kind": "number2", "ok": True, "count": 1,
                   "first_number": "GB 50015\u20142019", "elapsed_ms": ROWS_ELAPSED_MS}
        rows[2] = {"term": "JB/T 13964-2020", "kind": "number3", "ok": True, "count": 1,
                   "first_number": "JB/T 13964\u20142020", "elapsed_ms": ROWS_ELAPSED_MS}
        assert _convert(_raw(rows=rows))["sites"]["s00"]["exact"] == 3

    def test_ok_false_warns_and_is_not_counted(self, capsys) -> None:
        payload = _convert(_raw(rows=_rows(exact=1, ok=False)))
        site = payload["sites"]["s00"]
        assert (site["exact"], site["semi"], site["miss"]) == (0, 0, 0)
        assert site["sample_size"] == 4  # 样本量仍如实反映 4 次探测
        out = capsys.readouterr()
        assert "[WARN]" in out.err and "ok=false" in out.err

    def test_measured_at_uses_local_offset_date(self) -> None:
        """`+08:00` 的 01:00 是本地 12-07（UTC 会是 12-06），measured_at 按原偏移。"""
        started = datetime(2026, 12, 7, 1, 0, 0, tzinfo=LOCAL_TZ)
        finished = started + timedelta(milliseconds=ROWS_ELAPSED_MS * 96)
        payload = CONV.convert(_raw(), "r-test", started, finished, inferred=True, timestamp_source="test")
        assert payload["sites"]["s00"]["measured_at"] == "2026-12-07"


class TestTimestamps:
    def test_raw_explicit_timestamps_are_trusted(self, tmp_path: Path) -> None:
        raw = _raw()
        raw["started_at"] = "2026-12-07T12:00:00+08:00"
        raw["finished_at"] = "2026-12-07T12:05:00+08:00"
        started, finished, inferred, source = CONV.resolve_timestamps(raw, tmp_path / "whatever.json", None)
        assert started.isoformat() == "2026-12-07T12:00:00+08:00"
        assert finished.isoformat() == "2026-12-07T12:05:00+08:00"
        assert inferred is False and source == "raw"

    def test_artifact_filename_plus_elapsed_when_raw_lacks_times(self, tmp_path: Path) -> None:
        path = tmp_path / "adapter_capability_r1b-20261207_20261207-121024.json"
        started, finished, inferred, source = CONV.resolve_timestamps(_raw(), path, None)
        assert started == datetime(2026, 12, 7, 12, 10, 24, tzinfo=LOCAL_TZ)
        assert finished == started + timedelta(milliseconds=ROWS_ELAPSED_MS * 96)
        assert inferred is True
        assert "artifact-filename" in source and "elapsed_ms" in source

    def test_raw_only_started_infers_finished(self, tmp_path: Path) -> None:
        raw = _raw()
        raw["started_at"] = "2026-12-07T12:00:00+08:00"
        started, finished, inferred, source = CONV.resolve_timestamps(raw, tmp_path / "x.json", None)
        assert started.hour == 12
        assert finished == started + timedelta(milliseconds=ROWS_ELAPSED_MS * 96)
        assert inferred is True and "raw started_at" in source

    def test_cli_started_at_override(self, tmp_path: Path) -> None:
        started, finished, inferred, source = CONV.resolve_timestamps(
            _raw(), tmp_path / "no-timestamp.json", "2026-12-07T08:00:00+08:00"
        )
        assert started.hour == 8
        assert inferred is True and "cli" in source

    def test_no_run_record_is_error_not_mtime(self, tmp_path: Path) -> None:
        with pytest.raises(CONV.ConversionError) as exc:
            CONV.resolve_timestamps(_raw(), tmp_path / "no-timestamp.json", None)
        assert "mtime" in str(exc.value)

    def test_timezone_required(self) -> None:
        with pytest.raises(CONV.ConversionError):
            CONV.parse_iso("2026-12-07T12:00:00", "started_at")
        with pytest.raises(CONV.ConversionError):
            CONV.parse_iso("not-a-time", "started_at")

    def test_finished_before_started_rejected(self) -> None:
        with pytest.raises(CONV.ConversionError):
            CONV.convert(_raw(), "r-test", FINISHED, STARTED, inferred=True, timestamp_source="test")

    def test_invalid_elapsed_ms_rejected(self) -> None:
        rows = _rows()
        rows[0]["elapsed_ms"] = -1
        with pytest.raises(CONV.ConversionError):
            CONV.total_elapsed_ms(_raw(rows=rows))


class TestValidation:
    @pytest.mark.parametrize("sites", [23, 25])
    def test_wrong_site_count(self, sites: int) -> None:
        with pytest.raises(CONV.ConversionError):
            _convert(_raw(sites))

    def test_wrong_rows_per_site(self) -> None:
        raw = _raw()
        raw["s00"] = raw["s00"][:3]
        with pytest.raises(CONV.ConversionError):
            _convert(raw)

    def test_wrong_kind(self) -> None:
        rows = _rows()
        rows[0]["kind"] = "number9"
        with pytest.raises(CONV.ConversionError):
            _convert(_raw(rows=rows))

    def test_negative_count(self) -> None:
        rows = _rows()
        rows[0]["count"] = -1
        with pytest.raises(CONV.ConversionError):
            _convert(_raw(rows=rows))


class TestArtifactMetadata:
    """v0.272.x：实测 artifact 顶层自带时间戳/元数据键——不得被当成站点计数。"""

    def test_native_timestamps_are_preferred_over_filename(self, tmp_path: Path) -> None:
        raw = _raw()
        raw["started_at"] = "2026-12-07T12:10:24+08:00"
        raw["finished_at"] = "2026-12-07T12:12:13.445000+08:00"
        started, finished, inferred, source = CONV.resolve_timestamps(raw, tmp_path / "x_20200101-000000.json", None)
        assert inferred is False and source == "raw"
        assert started.isoformat() == "2026-12-07T12:10:24+08:00"
        assert finished.isoformat() == "2026-12-07T12:12:13.445000+08:00"

    def test_metadata_keys_are_not_sites(self) -> None:
        raw = _raw()
        raw["started_at"] = STARTED.isoformat()
        raw["finished_at"] = FINISHED.isoformat()
        raw["run_id"] = "r-test"
        payload = _convert(raw)
        assert len(payload["sites"]) == 24
        assert payload["sites"]["s00"]["exact"] == 3

    def test_metadata_only_does_not_count_as_site(self) -> None:
        raw = _raw(sites=23)
        raw["started_at"] = STARTED.isoformat()
        raw["finished_at"] = FINISHED.isoformat()
        with pytest.raises(CONV.ConversionError):
            _convert(raw)  # 仍是 23 站，元数据键不补足站点数

    def test_elapsed_sum_ignores_metadata(self) -> None:
        raw = _raw()
        raw["started_at"] = STARTED.isoformat()
        raw["finished_at"] = FINISHED.isoformat()
        assert CONV.total_elapsed_ms(raw) == ROWS_ELAPSED_MS * 96


class TestCli:
    def _write_raw(self, tmp_path: Path, name: str = "raw_20261207-121024.json") -> Path:
        path = tmp_path / name
        path.write_text(json.dumps(_raw(), ensure_ascii=False), encoding="utf-8")
        return path

    def _args(self, tmp_path: Path, output: Path, raw_name: str = "raw_20261207-121024.json") -> list[str]:
        return [
            "--input", str(self._write_raw(tmp_path, raw_name)),
            "--run-id", "r-test-20261207",
            "--output", str(output),
        ]

    def test_generates_deterministic_output_with_inferred_times(self, tmp_path: Path) -> None:
        first, second = tmp_path / "a.json", tmp_path / "b.json"
        assert CONV.main(self._args(tmp_path, first)) == 0
        assert CONV.main(self._args(tmp_path, second)) == 0
        assert first.read_bytes() == second.read_bytes()
        payload = json.loads(first.read_text(encoding="utf-8"))
        assert len(payload["sites"]) == 24
        assert payload["inferred"] is True
        assert payload["started_at"] == "2026-12-07T12:10:24+08:00"
        assert payload["finished_at"] == FINISHED.isoformat()

    def test_existing_different_output_requires_force(self, tmp_path: Path) -> None:
        output = tmp_path / "out.json"
        output.write_text("stale", encoding="utf-8")
        assert CONV.main(self._args(tmp_path, output)) == 1
        assert CONV.main([*self._args(tmp_path, output), "--force"]) == 0

    def test_invalid_run_id_exit_2(self, tmp_path: Path) -> None:
        args = self._args(tmp_path, tmp_path / "out.json")
        args[args.index("--run-id") + 1] = "../escape"
        assert CONV.main(args) == 2

    def test_same_input_output_rejected(self, tmp_path: Path) -> None:
        raw = self._write_raw(tmp_path)
        args = ["--input", str(raw), "--run-id", "r-test", "--output", str(raw)]
        assert CONV.main(args) == 2

    def test_missing_input_exit_2(self, tmp_path: Path) -> None:
        args = ["--input", str(tmp_path / "absent.json"), "--run-id", "r-test", "--output", str(tmp_path / "out.json")]
        assert CONV.main(args) == 2

    def test_no_run_record_exit_1(self, tmp_path: Path) -> None:
        args = self._args(tmp_path, tmp_path / "out.json", raw_name="raw-no-time.json")
        assert CONV.main(args) == 1
