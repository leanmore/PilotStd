# tests/test_bootstrap_capabilities.py
"""容器启动引导 `docker/bootstrap_capabilities.py`（0.272.0）：能力书版本比对 + 实测播种。

覆盖：book_version 解析、卷缺失播种、唯一 fail-fast（卷缺失+镜像非法）、镜像更新→备份+覆盖、
镜像 ≤ 卷不动、同版本 hash 不同/版本非法 → ERROR 继续用卷、旧卷无版本按 0 处理、
实测 JSON 只补不覆盖（同 hash 跳过 / 不同 hash 保留卷）、文件权限、CLI 退出码。
全部临时目录，零 Docker 依赖。
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from docker import bootstrap_capabilities as boot


def _write_yaml(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _book(version: str | None, extra: str = "") -> str:
    """生成最小能力书 YAML 文本（version=None 表示旧卷无版本）。"""
    lines = ['schema_version: "3.0"']
    if version is not None:
        lines.append(f'book_version: "{version}"')
    lines.append("sites: []")
    return "\n".join(lines) + "\n" + extra


class TestParseBookVersion:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("20261207.1", (2026, 12, 7, 1)),
            ("20261207.12", (2026, 12, 7, 12)),
            (" 20261207.3 ", (2026, 12, 7, 3)),
        ],
    )
    def test_valid(self, raw: str, expected: tuple[int, int, int, int]) -> None:
        parsed = boot.parse_book_version(raw)
        assert parsed is not None
        day, number = parsed
        assert (day.year, day.month, day.day, number) == expected

    @pytest.mark.parametrize(
        "raw",
        [None, 20261207.1, "", "20261207", "20261207.", "20261207.0", "20260230.1",
         "20261301.1", "2026-12-07.1", "abc"],
    )
    def test_invalid(self, raw) -> None:
        assert boot.parse_book_version(raw) is None


class TestCapabilitiesBootstrap:
    def test_seed_when_volume_missing(self, tmp_path: Path) -> None:
        image = _write_yaml(tmp_path / "image.yaml", _book("20261207.1"))
        volume = tmp_path / "config" / "site_capabilities.yaml"
        assert boot.bootstrap_capabilities(image, volume) == "seeded"
        assert volume.read_bytes() == image.read_bytes()
        if os.name != "nt":  # Windows 的 os.chmod 只处理只读位，权限断言仅在 POSIX 有意义
            assert volume.stat().st_mode & 0o777 == 0o644

    def test_fatal_only_when_volume_missing_and_image_invalid(self, tmp_path: Path) -> None:
        broken = _write_yaml(tmp_path / "image.yaml", "schema_version: [\n")
        with pytest.raises(boot.BootstrapFatalError):
            boot.bootstrap_capabilities(broken, tmp_path / "volume.yaml")
        with pytest.raises(boot.BootstrapFatalError):
            boot.bootstrap_capabilities(tmp_path / "absent.yaml", tmp_path / "volume.yaml")

    def test_main_exit_1_when_image_invalid_on_fresh_volume(self, tmp_path: Path) -> None:
        broken = _write_yaml(tmp_path / "image.yaml", "schema_version: [\n")
        code = boot.main(
            [
                "--image-capabilities", str(broken),
                "--volume-capabilities", str(tmp_path / "volume.yaml"),
                "--skip-measurements",
            ]
        )
        assert code == 1

    def test_image_newer_backup_then_overwrite(self, tmp_path: Path) -> None:
        image = _write_yaml(tmp_path / "image.yaml", _book("20261207.2"))
        volume = _write_yaml(tmp_path / "config" / "site_capabilities.yaml", _book("20261201.1"))
        assert boot.bootstrap_capabilities(image, volume) == "updated"
        assert volume.read_bytes() == image.read_bytes()
        backups = sorted((tmp_path / "config").glob("site_capabilities.yaml.bak.*"))
        assert len(backups) == 1
        assert b"20261201.1" in backups[0].read_bytes()

    def test_old_volume_without_version_is_overwritten(self, tmp_path: Path) -> None:
        image = _write_yaml(tmp_path / "image.yaml", _book("20261207.1"))
        volume = _write_yaml(tmp_path / "config" / "site_capabilities.yaml", _book(None))
        assert boot.bootstrap_capabilities(image, volume) == "updated"
        assert b"20261207.1" in volume.read_bytes()

    def test_image_older_kept(self, tmp_path: Path) -> None:
        image = _write_yaml(tmp_path / "image.yaml", _book("20261201.1"))
        volume = _write_yaml(tmp_path / "config" / "site_capabilities.yaml", _book("20261207.1"))
        before = volume.read_bytes()
        assert boot.bootstrap_capabilities(image, volume) == "kept"
        assert volume.read_bytes() == before
        assert not list((tmp_path / "config").glob("*.bak.*"))

    def test_same_version_same_hash_kept(self, tmp_path: Path) -> None:
        text = _book("20261207.1")
        image = _write_yaml(tmp_path / "image.yaml", text)
        volume = _write_yaml(tmp_path / "config" / "site_capabilities.yaml", text)
        assert boot.bootstrap_capabilities(image, volume) == "kept"

    def test_same_version_different_hash_is_error_kept(self, tmp_path: Path, caplog) -> None:
        image = _write_yaml(tmp_path / "image.yaml", _book("20261207.1", "# image\n"))
        volume = _write_yaml(tmp_path / "config" / "site_capabilities.yaml", _book("20261207.1", "# volume\n"))
        before = volume.read_bytes()
        with caplog.at_level(logging.INFO, logger="pilotstd.bootstrap"):
            assert boot.bootstrap_capabilities(image, volume) == "kept"
        assert volume.read_bytes() == before
        assert any(r.levelno >= logging.ERROR and "sha256" in r.getMessage() for r in caplog.records)

    def test_invalid_volume_version_is_error_kept(self, tmp_path: Path, caplog) -> None:
        image = _write_yaml(tmp_path / "image.yaml", _book("20261207.1"))
        volume = _write_yaml(tmp_path / "config" / "site_capabilities.yaml", _book("bad-version"))
        before = volume.read_bytes()
        with caplog.at_level(logging.INFO, logger="pilotstd.bootstrap"):
            assert boot.bootstrap_capabilities(image, volume) == "kept"
        assert volume.read_bytes() == before
        assert any(r.levelno >= logging.ERROR and "非法" in r.getMessage() for r in caplog.records)

    def test_invalid_image_version_is_error_kept(self, tmp_path: Path, caplog) -> None:
        image = _write_yaml(tmp_path / "image.yaml", _book("bad-version"))
        volume = _write_yaml(tmp_path / "config" / "site_capabilities.yaml", _book("20261207.1"))
        before = volume.read_bytes()
        with caplog.at_level(logging.INFO, logger="pilotstd.bootstrap"):
            assert boot.bootstrap_capabilities(image, volume) == "kept"
        assert volume.read_bytes() == before
        assert any(r.levelno >= logging.ERROR and "镜像 book_version" in r.getMessage() for r in caplog.records)

    def test_unparsable_volume_kept(self, tmp_path: Path) -> None:
        image = _write_yaml(tmp_path / "image.yaml", _book("20261207.2"))
        volume = _write_yaml(tmp_path / "config" / "site_capabilities.yaml", "schema_version: [\n")
        before = volume.read_bytes()
        assert boot.bootstrap_capabilities(image, volume) == "kept"
        assert volume.read_bytes() == before


class TestMeasurementsBootstrap:
    def _seed_measurement(self, path: Path, payload: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")
        return path

    def test_seed_missing_and_skip_same_hash(self, tmp_path: Path) -> None:
        image_dir = tmp_path / "image"
        volume_dir = tmp_path / "data" / "capability_measurements"
        self._seed_measurement(image_dir / "run-a.json", '{"run_id": "run-a"}')
        self._seed_measurement(image_dir / "run-b.json", '{"run_id": "run-b"}')
        self._seed_measurement(volume_dir / "run-b.json", '{"run_id": "run-b"}')
        summary = boot.bootstrap_measurements(image_dir, volume_dir)
        assert summary == {"seeded": 1, "skipped": 1, "conflicts": 0}
        assert (volume_dir / "run-a.json").read_text(encoding="utf-8") == '{"run_id": "run-a"}'
        if os.name != "nt":  # Windows 的 os.chmod 只处理只读位
            assert (volume_dir / "run-a.json").stat().st_mode & 0o777 == 0o644

    def test_hash_conflict_keeps_volume(self, tmp_path: Path, caplog) -> None:
        image_dir = tmp_path / "image"
        volume_dir = tmp_path / "data" / "capability_measurements"
        self._seed_measurement(image_dir / "run-a.json", '{"run_id": "image"}')
        self._seed_measurement(volume_dir / "run-a.json", '{"run_id": "volume"}')
        with caplog.at_level(logging.INFO, logger="pilotstd.bootstrap"):
            summary = boot.bootstrap_measurements(image_dir, volume_dir)
        assert summary == {"seeded": 0, "skipped": 0, "conflicts": 1}
        assert (volume_dir / "run-a.json").read_text(encoding="utf-8") == '{"run_id": "volume"}'
        assert any(r.levelno >= logging.ERROR for r in caplog.records)

    def test_ignores_bad_filenames_and_missing_source(self, tmp_path: Path) -> None:
        image_dir = tmp_path / "image"
        image_dir.mkdir()
        self._seed_measurement(image_dir / ".hidden.json", "{}")
        self._seed_measurement(image_dir / "bad name.json", "{}")
        summary = boot.bootstrap_measurements(image_dir, tmp_path / "volume")
        assert summary == {"seeded": 0, "skipped": 0, "conflicts": 0}
        assert boot.bootstrap_measurements(tmp_path / "absent", tmp_path / "volume") == {
            "seeded": 0,
            "skipped": 0,
            "conflicts": 0,
        }


class TestCli:
    def test_main_wires_both_sections(self, tmp_path: Path) -> None:
        image_caps = _write_yaml(tmp_path / "image.yaml", _book("20261207.1"))
        volume_caps = tmp_path / "config" / "site_capabilities.yaml"
        image_meas = tmp_path / "image-meas"
        volume_meas = tmp_path / "data" / "capability_measurements"
        self._seed(image_meas / "run-a.json")
        code = boot.main(
            [
                "--image-capabilities", str(image_caps),
                "--volume-capabilities", str(volume_caps),
                "--image-measurements", str(image_meas),
                "--volume-measurements", str(volume_meas),
            ]
        )
        assert code == 0
        assert volume_caps.is_file()
        assert (volume_meas / "run-a.json").is_file()

    @staticmethod
    def _seed(path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"run_id": "run-a"}', encoding="utf-8")

    def test_skip_measurements_flag(self, tmp_path: Path) -> None:
        image_caps = _write_yaml(tmp_path / "image.yaml", _book("20261207.1"))
        code = boot.main(
            [
                "--image-capabilities", str(image_caps),
                "--volume-capabilities", str(tmp_path / "config" / "site_capabilities.yaml"),
                "--image-measurements", str(tmp_path / "absent"),
                "--volume-measurements", str(tmp_path / "absent-volume"),
                "--skip-measurements",
            ]
        )
        assert code == 0
        assert not (tmp_path / "absent-volume").exists()
