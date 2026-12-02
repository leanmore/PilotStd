# tests/unit/platform/test_offline_queue.py
"""B0.6 离线下载排队持久化（`pilotstd/platform/offline_queue.py`）。

验收点：入队/去重/上限/TTL/原子写/坏文件容错/进程重启后仍可恢复（同一路径重读）。
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from pilotstd.models import ParsedStdInfo
from pilotstd.platform import offline_queue as oq


def _item(number: int = 1, year: int = 2020, name: str = "") -> ParsedStdInfo:
    """构造最小的 ParsedStdInfo 排队条目。"""
    return ParsedStdInfo(
        raw_filename=f"GB {number}-{year}.pdf",
        logical_code="GB",
        number=number,
        year=year,
        std_name=name or f"标准{number}",
        source_name=f"GB {number}-{year}.pdf",
    )


class _Clock:
    """可推进的假时钟（TTL 测试）。"""

    def __init__(self) -> None:
        self.now = oq.now_dt()

    def __call__(self):
        """返回当前假时间。"""
        return self.now

    def advance(self, hours: float) -> None:
        """推进小时数。"""
        self.now = self.now + timedelta(hours=hours)


@pytest.fixture
def queue(tmp_path) -> oq.OfflineDownloadQueue:
    """指向临时目录的排队表。"""
    return oq.OfflineDownloadQueue(path=str(tmp_path / "queue.json"))


class TestEnqueueAndDrain:
    """入队 / 读取 / 取出。"""

    def test_enqueue_pending_drain(self, queue: oq.OfflineDownloadQueue) -> None:
        """入队后可读、drain 后清空（返回原对象字段）。"""
        assert queue.enqueue([_item(1), _item(2)]) == 2
        assert queue.size() == 2
        pending = queue.pending()
        assert [p.number for p in pending] == [1, 2]
        drained = queue.drain()
        assert [p.number for p in drained] == [1, 2]
        assert queue.size() == 0
        assert queue.drain() == []

    def test_deduplicate_by_number(self, queue: oq.OfflineDownloadQueue) -> None:
        """同编号重复入队只保留一条。"""
        assert queue.enqueue([_item(1), _item(1, name="重复")]) == 1
        assert queue.size() == 1

    def test_persisted_between_instances(self, tmp_path) -> None:
        """同一路径重建实例仍能读到排队（进程重启恢复）。"""
        path = str(tmp_path / "queue.json")
        first = oq.OfflineDownloadQueue(path=path)
        first.enqueue([_item(7)])
        second = oq.OfflineDownloadQueue(path=path)
        assert [p.number for p in second.pending()] == [7]

    def test_enqueue_empty(self, queue: oq.OfflineDownloadQueue) -> None:
        """空列表返回 0 且不写文件。"""
        assert queue.enqueue([]) == 0
        assert queue.size() == 0


class TestLimitsAndTtl:
    """上限与 TTL。"""

    def test_overflow_drops_oldest(self, tmp_path) -> None:
        """超过上限时丢最旧（保留最近点击的任务）。"""
        queue = oq.OfflineDownloadQueue(path=str(tmp_path / "q.json"), limit=2)
        queue.enqueue([_item(1)])
        queue.enqueue([_item(2)])
        queue.enqueue([_item(3)])
        assert [p.number for p in queue.pending()] == [2, 3]

    def test_expired_items_skipped(self, tmp_path) -> None:
        """入队超过 TTL 的条目被跳过（不无限堆积）。"""
        clock = _Clock()
        queue = oq.OfflineDownloadQueue(path=str(tmp_path / "q.json"), ttl_hours=24, clock=clock)
        queue.enqueue([_item(1)])
        clock.advance(25)
        assert queue.pending() == []
        assert queue.drain() == []

    def test_clear(self, queue: oq.OfflineDownloadQueue) -> None:
        """clear 清空排队文件。"""
        queue.enqueue([_item(1)])
        queue.clear()
        assert queue.size() == 0

    def test_remove_by_number(self, queue: oq.OfflineDownloadQueue) -> None:
        """按编号移除排队任务。"""
        queue.enqueue([_item(1), _item(2)])
        assert queue.remove("GB|1|2020") is True
        assert queue.remove("GB|1|2020") is False
        assert queue.size() == 1


class TestRobustness:
    """坏文件 / 坏条目 / 不可写目录。"""

    def test_corrupt_file_treated_empty(self, tmp_path) -> None:
        """JSON 损坏时告警并按空表处理（不崩主流程）。"""
        path = tmp_path / "q.json"
        path.write_text("{not json", encoding="utf-8")
        queue = oq.OfflineDownloadQueue(path=str(path))
        assert queue.size() == 0

    def test_malformed_item_skipped(self, tmp_path) -> None:
        """缺必填字段的条目被跳过，好的条目仍可读。"""
        path = tmp_path / "q.json"
        now = oq.iso_now()
        payload = {
            "version": 1,
            "updated_at": now,
            "items": [
                {"queued_at": now, "data": {"number": 1}},
                {"queued_at": now, "data": None},
                {
                    "queued_at": now,
                    "data": {
                        "raw_filename": "GB 2-2020.pdf",
                        "logical_code": "GB",
                        "number": 2,
                        "year": 2020,
                    },
                },
            ],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        assert [p.number for p in oq.OfflineDownloadQueue(path=str(path)).pending()] == [2]

    def test_unwritable_path_does_not_raise(self, tmp_path) -> None:
        """目录不可写时只告警不抛异常（离线排队失败不阻断下载主流程）。"""
        target = tmp_path / "a_file"
        target.write_text("x", encoding="utf-8")
        queue = oq.OfflineDownloadQueue(path=str(target / "cannot" / "write.json"))
        assert queue.enqueue([_item(1)]) == 1
