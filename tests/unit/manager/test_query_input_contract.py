"""Q-02：查询/下载入口的输入 → 引擎条目契约（0.245.0 收口）。

背景（颗粒度审计 Q-02）：`query_by_numbers` 旧实现用 6 元组且顺序错位（把 `num_prefix`
当 `std_name`、把原始输入当 `num_prefix`）；`download_by_numbers` 先 `if p:` 丢弃不可解析行、
再 `zip(numbers, query_results)` 对齐 ⇒ **一旦有 1 行不可解析，第 2..N 条的查询结果/下载目标
整体错位**（P0 数据面事故）。

本文件锁定：
1. 输入 N 行、其中 1 行不可解析 ⇒ 引擎只收到可解析项且条目是 7 元组、代号用 `raw_code`；
2. 引擎结果按**原下标**回填，下载任务的标准号与 query_result 一一对应（不错位）；
3. 不可解析行不构造下载任务（无 target），其它行不受影响。
"""

from __future__ import annotations

from unittest.mock import MagicMock

from pilotstd.manager.scheduled_service import ScheduledService
from pilotstd.query.models import QueryResult


def _service(engine) -> tuple[ScheduledService, MagicMock]:
    download_engine = MagicMock()
    download_engine.download_batch.side_effect = lambda tasks: (list(tasks), {"total": len(tasks)})
    service = ScheduledService(
        cfg=MagicMock(),
        scanner=MagicMock(),
        parser=MagicMock(),
        query_engine=engine,
        file_index=MagicMock(),
        quota_tracker=MagicMock(),
        download_engine=download_engine,
    )
    return service, download_engine


class _RecordingEngine:
    """记录引擎收到的条目，并按条目顺序返回查询结果（模拟引擎 1:1 回填）。"""

    def __init__(self, results: list[QueryResult]) -> None:
        self.results = results
        self.calls: list[list[tuple]] = []

    def query_standards(self, items, use_parallel: bool = True):
        self.calls.append(list(items))
        return list(self.results)


def test_download_targets_stay_aligned_when_one_input_unparseable() -> None:
    """3 行输入含 1 行不可解析：第 1/3 行下载目标不变，不出现「A 的结果配到 B 号」。"""
    engine = _RecordingEngine(
        [
            QueryResult(standard_number="GB/T 1-2020", standard_name="标准1", source_site="site-a"),
            QueryResult(standard_number="GB/T 3-2020", standard_name="标准3", source_site="site-b"),
        ]
    )
    service, download_engine = _service(engine)

    tasks, _ = service.download_by_numbers(["GB/T 1-2020", "这不是标准号", "GB/T 3-2020"])

    # 引擎只收到可解析项，且条目为 7 元组（code, number, year, std_name, part, num_prefix, num_suffix）
    assert len(engine.calls) == 1
    items = engine.calls[0]
    assert [item[0] for item in items] == ["GB/T", "GB/T"]
    assert [item[1] for item in items] == [1, 3]
    assert all(len(item) == 7 for item in items)

    # 下载任务按原下标对齐：标准号 ↔ query_result 不错位
    assert [task.standard_number for task in tasks] == ["GB/T 1-2020", "GB/T 3-2020"]
    assert [task.query_result.source_site for task in tasks] == ["site-a", "site-b"]
    download_engine.download_batch.assert_called_once()


def test_download_adopted_skip_does_not_shift_other_rows() -> None:
    """采标行跳过只影响自身：前后行的目标/结果仍对齐。"""
    adopted = QueryResult(standard_number="GB/T 2-2020", standard_name="采标", is_adopted=True)
    engine = _RecordingEngine(
        [
            QueryResult(standard_number="GB/T 1-2020", standard_name="标准1", source_site="site-a"),
            adopted,
            QueryResult(standard_number="GB/T 3-2020", standard_name="标准3", source_site="site-b"),
        ]
    )
    service, _ = _service(engine)

    tasks, _ = service.download_by_numbers(["GB/T 1-2020", "GB/T 2-2020", "GB/T 3-2020"])

    assert [task.standard_number for task in tasks] == ["GB/T 1-2020", "GB/T 3-2020"]
    assert [task.query_result.source_site for task in tasks] == ["site-a", "site-b"]


def test_all_inputs_unparseable_returns_empty_stats() -> None:
    """全部不可解析：不调用引擎、不产生任务，统计 total 仍为输入条数。"""
    engine = _RecordingEngine([])
    service, _ = _service(engine)

    tasks, stats = service.download_by_numbers(["不是标准号", "还是不是"])

    assert tasks == []
    assert engine.calls == []
    assert stats.total == 2
