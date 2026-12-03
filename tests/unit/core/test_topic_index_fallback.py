"""`pilotstd/core/_topic_index.py` 数据缺失兜底契约（2026-12-03，v0.258.0）。

背景：v0.257.1 的 onefile 发布包在用户机器上出现"运行时缺模块/数据文件"，启动链报错。
`_topic_index` 被 `core/notification_aggregator.py` **模块级 import**，一旦导入期抛异常，
设置页/托盘/主窗口整条启动链都会崩（比"主题分组退化"严重得多）。

新契约（v0.258.0 起）：

1. 数据文件缺失 / JSON 损坏 / 字段缺失 → **空字典 + 空关键词表 + WARNING（含路径与异常类型）**，
   绝不抛异常；
2. 数据正常时照常加载（兜底不能把功能改没）；
3. 即使数据不可用，`notification_aggregator` 模块仍能被 import（子进程实测）。

> 已查阅：`pilotstd/core/_topic_index.py` 现状、`pilotstd/core/topic_index_data.json`
> （44 条 `topic_by_event` + 10 组 `legacy_topic_keywords`）、
> `docs/architecture/modules/core.md` 主题索引段落。
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LOGGER_NAME = "pilotstd.core._topic_index"


def _topic_index():
    from pilotstd.core import _topic_index as ti

    return ti


# ════════════════════════════════════════════════════════════════
# 1. 正常态：数据照常加载
# ════════════════════════════════════════════════════════════════


class TestNormalData:
    def test_loads_bundled_data(self):
        """内置数据文件可读 → 非空映射（防止兜底实现把正常路径也短路成空表）。"""
        ti = _topic_index()

        by_event, legacy = ti._load(ti._DATA_PATH)

        assert len(by_event) >= 40
        assert by_event["scan_complete"] == "done"
        assert len(legacy) >= 5

    def test_module_level_tables_loaded_at_import(self):
        """模块导入即完成加载，形态与既有消费方一致。"""
        ti = _topic_index()

        assert isinstance(ti._TOPIC_BY_EVENT, dict)
        assert isinstance(ti._LEGACY_TOPIC_KEYWORDS, tuple)
        assert ti._TOPIC_BY_EVENT["archive_complete"] == "done"


# ════════════════════════════════════════════════════════════════
# 2. 缺失态：空表 + WARNING，不抛异常
# ════════════════════════════════════════════════════════════════


class TestFallback:
    def _assert_empty_and_warned(self, caplog, path: Path, expected_type: str):
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            by_event, legacy = _topic_index()._load(path)
        assert by_event == {}
        assert legacy == ()
        records = [r for r in caplog.records if r.name == LOGGER_NAME]
        assert records, "数据不可用必须留 WARNING 痕迹（G-050 静默吞错不允许）"
        message = records[0].getMessage()
        assert str(path) in message, f"WARNING 必须含数据文件路径: {message}"
        assert expected_type in message, f"WARNING 必须含异常类型 {expected_type}: {message}"

    def test_missing_file(self, tmp_path, caplog):
        """文件不存在（onedir 漏打包/被杀软清理）→ 空表 + WARNING。"""
        self._assert_empty_and_warned(caplog, tmp_path / "topic_index_data.json", "FileNotFoundError")

    def test_corrupt_json(self, tmp_path, caplog):
        """JSON 损坏（截断/编码错）→ 空表 + WARNING。"""
        bad = tmp_path / "topic_index_data.json"
        bad.write_text("{not-json,,,", encoding="utf-8")
        self._assert_empty_and_warned(caplog, bad, "JSONDecodeError")

    def test_missing_required_key(self, tmp_path, caplog):
        """结构不完整（缺 `legacy_topic_keywords`）→ 空表 + WARNING。"""
        incomplete = tmp_path / "topic_index_data.json"
        incomplete.write_text(json.dumps({"topic_by_event": {"scan_complete": "done"}}), encoding="utf-8")
        self._assert_empty_and_warned(caplog, incomplete, "KeyError")


# ════════════════════════════════════════════════════════════════
# 3. 启动链：notification_aggregator 导入不得因数据缺失而失败
# ════════════════════════════════════════════════════════════════


IMPORT_WITH_MISSING_DATA = textwrap.dedent(
    """
    import pathlib

    _orig_read_text = pathlib.Path.read_text


    def _fake_read_text(self, *args, **kwargs):
        if self.name == "topic_index_data.json":
            raise FileNotFoundError(str(self))
        return _orig_read_text(self, *args, **kwargs)


    pathlib.Path.read_text = _fake_read_text

    import pilotstd.core.notification_aggregator as agg

    assert agg._TOPIC_BY_EVENT == {}, agg._TOPIC_BY_EVENT
    assert agg._LEGACY_TOPIC_KEYWORDS == (), agg._LEGACY_TOPIC_KEYWORDS
    print("IMPORT_OK")
    """
)


def test_notification_aggregator_import_survives_missing_data():
    """数据文件不可读时，聚合器模块仍可 import（启动链不崩）。"""
    result = subprocess.run(
        [sys.executable, "-c", IMPORT_WITH_MISSING_DATA],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )

    assert result.returncode == 0, f"导入期崩溃：\nSTDOUT:{result.stdout}\nSTDERR:{result.stderr}"
    assert "IMPORT_OK" in result.stdout


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
