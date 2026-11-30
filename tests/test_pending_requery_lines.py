"""Q-08：多行粘贴逐行结果状态（`POST /api/pending/requery` 后端契约）。

背景（颗粒度审计 Q-08）：旧 `query_by_numbers` 对不可解析行 `if p:` 直接跳过 ⇒ `results`
条数少于输入行数，前端无法知道"第几行没被处理"。0.241 起输入层按原顺序回填
`result_kind=unrecognized` 占位；本文件锁定 0.245 收口后的接口契约：

1. **输入 N 行 ⇒ 输出 N 条**（含不可解析行，不再丢行）；
2. 每条带 `line_no`（1-based）/`raw_input`/`result_kind`（四分类）/`input_kind`（输入形态）；
3. "确认"只针对真正命中的条目（未收录/未识别不误确认）。
"""

from __future__ import annotations

from unittest.mock import MagicMock

import docker.api.pending as pending_api
from pilotstd.query.models import RESULT_KIND_UNRECOGNIZED, QueryResult


def _call(results: list[QueryResult]) -> tuple[dict, MagicMock]:
    mgr = MagicMock()
    mgr.query_by_numbers.return_value = (results, MagicMock())
    payload = pending_api.requery_pending.__wrapped__(  # type: ignore[attr-defined]
        request=None, numbers=["raw-1", "raw-2", "raw-3"], site="", mgr=mgr
    )
    return payload, mgr


def test_one_row_per_input_line_including_unrecognized() -> None:
    """3 行输入 ⇒ 3 条结果；不可解析行也占位并标行号/形态。"""
    results = [
        QueryResult(standard_number="GB/T 1-2020", standard_name="标准1", status="现行"),
        QueryResult(
            standard_number="乱码 ABC",
            result_kind=RESULT_KIND_UNRECOGNIZED,
            input_kind="unrecognized",
            raw_input="乱码 ABC",
        ),
        QueryResult(standard_number="GB/T 2-2020", error_message="未找到匹配结果"),
    ]
    payload, _ = _call(results)
    items = payload["results"]
    assert len(items) == 3
    assert [item["line_no"] for item in items] == [1, 2, 3]
    assert [item["result_kind"] for item in items] == ["matched", "unrecognized", "not_found"]
    assert items[1]["input_kind"] == "unrecognized"
    assert items[1]["raw_input"] == "乱码 ABC"
    # 旧字段保持（向后兼容）
    assert {"standard_number", "standard_name", "status", "status_key", "source_site"} <= set(items[0])


def test_confirm_only_matched_rows() -> None:
    """未收录/未识别不进入"确认"名单，只有 matched 行被确认。"""
    results = [
        QueryResult(standard_number="GB/T 1-2020", standard_name="标准1", status="现行"),
        QueryResult(
            standard_number="乱码 ABC",
            result_kind=RESULT_KIND_UNRECOGNIZED,
            input_kind="unrecognized",
            raw_input="乱码 ABC",
        ),
        QueryResult(standard_number="GB/T 2-2020", error_message="未找到匹配结果"),
    ]
    _, mgr = _call(results)
    mgr.resolve_pending_by_numbers.assert_called_once_with(["GB/T 1-2020"], "confirmed")


def test_empty_results_keeps_contract() -> None:
    """空结果返回空列表（不因新字段破坏既有空态）。"""
    payload, mgr = _call([])
    assert payload == {"results": []}
    mgr.resolve_pending_by_numbers.assert_not_called()
