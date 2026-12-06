# tests/test_capability_measurement.py
"""能力书两轮实测输入契约 + 聚合规则（0.271.0 能力书回写 P0）。

覆盖：聚合 6 组合、单轮状态推导、缺失站点不写、轮次顺序/间隔校验、
文件结构校验（计数/JSON/缺文件/重复站点/路径越界）、时间字段优先级与文件名兜底。
全部临时文件，零生产依赖。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from pilotstd.monitor import capability_measurement as measurement


@pytest.fixture(autouse=True)
def _use_data_dir(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(measurement, "get_data_dir", lambda: str(data))


def _config(tmp_path: Path) -> Path:
    """返回一个临时能力书路径（测量文件目录与其同级）。"""
    return tmp_path / "config" / "site_capabilities.yaml"


def _measurements_dir(config_path: Path) -> Path:
    directory = measurement.measurements_dir(str(config_path))
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _write_round(config_path: Path, identifier: str, payload: dict) -> Path:
    directory = _measurements_dir(config_path)
    path = directory / f"{identifier}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _counts(exact: int = 0, semi: int = 0, miss: int = 0, *, name_hit: int = 0, sample_size: int | None = None) -> dict:
    payload = {"exact": exact, "semi": semi, "miss": miss, "name_hit": name_hit, "name_miss": 0}
    if sample_size is not None:
        payload["sample_size"] = sample_size
    return payload


def _round(run_id: str, finished_at: str, sites: dict[str, dict]) -> dict:
    return {"run_id": run_id, "finished_at": finished_at, "sites": sites}


class TestAggregateStatus:
    """用户拍板聚合规则：6 种组合逐一锁定。"""

    @pytest.mark.parametrize(
        ("status1", "status2", "expected", "unstable"),
        [
            (measurement.STATUS_EXACT, measurement.STATUS_EXACT, measurement.STATUS_EXACT, False),
            (measurement.STATUS_EXACT, measurement.STATUS_SEMI, measurement.STATUS_SEMI, True),
            (measurement.STATUS_SEMI, measurement.STATUS_EXACT, measurement.STATUS_SEMI, True),
            (measurement.STATUS_SEMI, measurement.STATUS_SEMI, measurement.STATUS_SEMI, True),
            (measurement.STATUS_EXACT, measurement.STATUS_MISS, measurement.STATUS_MISS, True),
            (measurement.STATUS_MISS, measurement.STATUS_MISS, measurement.STATUS_MISS, True),
        ],
    )
    def test_six_combinations(self, status1: str, status2: str, expected: str, unstable: bool) -> None:
        assert measurement.aggregate_status(status1, status2) == (expected, unstable)


class TestRoundStatus:
    def test_miss_dominates(self) -> None:
        assert measurement.round_status({"exact": 5, "semi": 2, "miss": 1}) == measurement.STATUS_MISS

    def test_semi_within_round(self) -> None:
        """同一轮 exact+semi 混合（njbz365 生产口径）→ semi。"""
        assert measurement.round_status({"exact": 2, "semi": 1, "miss": 0}) == measurement.STATUS_SEMI

    def test_zero_samples_is_empty(self) -> None:
        assert measurement.round_status({"exact": 0, "semi": 0, "miss": 0}) == ""
        assert measurement.has_samples({"exact": 0, "semi": 0, "miss": 0}) is False


class TestAggregateRounds:
    def test_missing_site_not_written(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _write_round(config, "r1", _round("r1", "2026-12-05T06:00:00+00:00", {"both": _counts(1), "only1": _counts(1)}))
        _write_round(config, "r2", _round("r2", "2026-12-06T07:00:00+00:00", {"both": _counts(1), "only2": _counts(1)}))
        r1 = measurement.load_round(str(config), "r1")
        r2 = measurement.load_round(str(config), "r2")
        result = measurement.aggregate_rounds(r1, r2)
        assert set(result.targets) == {"both"}, "任一缺失的站点不得出现在待写目标里"
        assert set(result.missing) == {"only1", "only2"}

    def test_target_fields_preserve_round_values(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        payload1 = _counts(3, name_hit=1, sample_size=8)
        payload2 = _counts(2, semi=1, name_hit=0, sample_size=9)
        _write_round(config, "r1", _round("r1", "2026-12-05T06:00:00+00:00", {"alpha": payload1}))
        _write_round(config, "r2", _round("r2", "2026-12-06T07:00:00+00:00", {"alpha": payload2}))
        target = measurement.aggregate_rounds(
            measurement.load_round(str(config), "r1"), measurement.load_round(str(config), "r2")
        ).targets["alpha"]
        assert target["measurement_status"] == "measured"
        assert target["measured_at"] == "2026-12-06"
        assert target["sample_size"] == 9
        assert target["measurement_round1"] == {
            "exact": 3,
            "semi": 0,
            "miss": 0,
            "name_hit": 1,
            "name_miss": 0,
            "source": "r1",
        }
        assert target["measurement_round2"] == {
            "exact": 2,
            "semi": 1,
            "miss": 0,
            "name_hit": 0,
            "name_miss": 0,
            "source": "r2",
        }
        assert target["measurement_aggregate"] == {"status": "semi", "unstable": True}

    def test_sample_size_falls_back_to_counts(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _write_round(config, "r1", _round("r1", "2026-12-05T06:00:00+00:00", {"alpha": _counts(1)}))
        _write_round(config, "r2", _round("r2", "2026-12-06T07:00:00+00:00", {"alpha": _counts(2, semi=1)}))
        target = measurement.aggregate_rounds(
            measurement.load_round(str(config), "r1"), measurement.load_round(str(config), "r2")
        ).targets["alpha"]
        assert target["sample_size"] == 3, "缺省 sample_size = exact+semi+miss（较晚一轮）"


class TestRoundValidation:
    def test_interval_too_short(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _write_round(config, "r1", _round("r1", "2026-12-06T06:00:00+00:00", {"a": _counts(1)}))
        _write_round(config, "r2", _round("r2", "2026-12-06T11:00:00+00:00", {"a": _counts(1)}))
        with pytest.raises(measurement.MeasurementError) as exc:
            measurement.validate_round_pair(
                measurement.load_round(str(config), "r1"), measurement.load_round(str(config), "r2")
            )
        assert exc.value.code == "rounds_interval_too_short"

    def test_order_reversed(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _write_round(config, "r1", _round("r1", "2026-12-06T06:00:00+00:00", {"a": _counts(1)}))
        _write_round(config, "r2", _round("r2", "2026-12-05T06:00:00+00:00", {"a": _counts(1)}))
        with pytest.raises(measurement.MeasurementError) as exc:
            measurement.validate_round_pair(
                measurement.load_round(str(config), "r1"), measurement.load_round(str(config), "r2")
            )
        assert exc.value.code == "rounds_order_invalid"

    def test_missing_file(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _measurements_dir(config)
        with pytest.raises(measurement.MeasurementError) as exc:
            measurement.load_round(str(config), "nope")
        assert exc.value.code == "measurement_missing"

    def test_path_escape_rejected(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _measurements_dir(config)
        with pytest.raises(measurement.MeasurementError) as exc:
            measurement.load_round(str(config), "../outside")
        assert exc.value.code in {"rounds_invalid", "measurement_invalid"}

    @pytest.mark.parametrize(
        "payload",
        [
            {"finished_at": "2026-12-05T00:00:00+00:00", "sites": {"a": {"exact": 1}}},
            {"finished_at": "2026-12-05T00:00:00+00:00", "sites": {"a": {"exact": -1, "semi": 0, "miss": 0}}},
            {"finished_at": "2026-12-05T00:00:00+00:00", "sites": {"a": {"exact": True, "semi": 0, "miss": 0}}},
            {"finished_at": "not-a-time", "sites": {}},
            {"sites": {}},
        ],
    )
    def test_structure_rejected(self, tmp_path: Path, payload: dict) -> None:
        config = _config(tmp_path)
        _write_round(config, "bad", payload)
        with pytest.raises(measurement.MeasurementError) as exc:
            measurement.load_round(str(config), "bad")
        assert exc.value.code == "measurement_invalid"

    def test_duplicate_site_in_list_rejected(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _write_round(
            config,
            "dup",
            {
                "finished_at": "2026-12-05T00:00:00+00:00",
                "sites": [
                    {"site_id": "a", "exact": 1, "semi": 0, "miss": 0},
                    {"site_id": "a", "exact": 1, "semi": 0, "miss": 0},
                ],
            },
        )
        with pytest.raises(measurement.MeasurementError) as exc:
            measurement.load_round(str(config), "dup")
        assert exc.value.code == "measurement_invalid"


class TestRoundIdentifiers:
    def test_normalize_accepts_json_suffix(self) -> None:
        assert measurement.normalize_round_identifiers(["r1.json", "r2"]) == ("r1", "r2")

    @pytest.mark.parametrize(
        "rounds",
        [None, [], ["only"], ["a", "b", "c"], ["a", "a"], ["../x", "b"], ["a/b", "c"], ["", "b"]],
    )
    def test_invalid_rounds_rejected(self, rounds) -> None:
        with pytest.raises(measurement.MeasurementError) as exc:
            measurement.normalize_round_identifiers(rounds)
        assert exc.value.code in {"rounds_required", "rounds_invalid"}


class TestTimestampSources:
    def test_generated_at_fallback(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _write_round(config, "gen", {"generated_at": "2026-12-05T01:02:03Z", "sites": {}})
        loaded = measurement.load_round(str(config), "gen")
        assert loaded.finished_at == datetime(2026, 12, 5, 1, 2, 3, tzinfo=timezone.utc)

    def test_filename_timestamp_fallback(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _write_round(config, "adapter_capability_full_r2_20261206-093041", {"sites": {}})
        loaded = measurement.load_round(str(config), "adapter_capability_full_r2_20261206-093041")
        assert loaded.finished_at == datetime(2026, 12, 6, 9, 30, 41, tzinfo=timezone.utc)

    def test_filename_date_fallback(self, tmp_path: Path) -> None:
        config = _config(tmp_path)
        _write_round(config, "report-2026-12-05", {"sites": {}})
        loaded = measurement.load_round(str(config), "report-2026-12-05")
        assert loaded.finished_at.date().isoformat() == "2026-12-05"
