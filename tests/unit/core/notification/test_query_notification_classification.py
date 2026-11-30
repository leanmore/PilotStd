# 模块：测试/单元/核心/通知/查询四分类文案
"""查询四分类通知文案矩阵（0.240.0，fix/query-input-classification）。

生产真机背景：`TSG 气瓶安全技术规程 23-2021` 被报「查询失败：未找到匹配结果」——
「未收录 / 输入未识别 / 站点失败」三类语义混成一条 error。本文件锁定：
- `batch_query_summary`：四分类计数行 + 未收录/未识别明细；级别 info/warning/error 三档；
- `query_failed`：只承载站点失败（标准号 + 原因 + 建议）；
- `query_empty`：普通形态（全未命中）与引导形态（全部输入未识别）；
- 通知计划路由：全未识别/全未命中/混合三类分别走哪个事件。
"""

from __future__ import annotations

from pilotstd.core.notification.manager import NotificationManager
from pilotstd.manager.facade._query_notify import (
    build_query_failed_payloads,
    build_query_summary_plan,
)
from pilotstd.query.models import (
    RESULT_KIND_UNRECOGNIZED,
    BatchQueryStats,
    QueryResult,
)


def _build(event_type: str, data: dict):
    """生产构建出口（与 `test_notification_body_granularity` 同一夹具形态，不启渠道）。"""
    mgr = NotificationManager.__new__(NotificationManager)
    mgr._cfg = {}
    mgr._init_event_builders()
    return mgr._build_message(event_type, data)


def _blocks_text(msg) -> str:
    """全部 blocks 的纯文本（明细全量断言的依据）。"""
    parts: list[str] = []
    for block in msg.blocks:
        text = getattr(block, "text", "")
        if not text and hasattr(block, "items"):
            text = "\n".join(str(item) for item in block.items)
        parts.append(text)
    return "\n".join(parts)


class TestBatchQuerySummaryLevels:
    """汇总级别：全成功 info / 有缺口 warning / 有站点失败 error。"""

    def test_all_matched_is_info_without_error_noise(self) -> None:
        msg = _build(
            "batch_query_summary",
            {"total": 3, "found": 3, "not_found": 0, "unrecognized": 0, "failed": 0, "pending": 0},
        )
        assert msg.level == "info"
        assert "成功 3 · 未收录 0 · 未识别 0 · 站点失败 0" in msg.body
        assert "失败" not in msg.body.replace("站点失败", ""), msg.body

    def test_mixed_gap_is_warning_with_details(self) -> None:
        msg = _build(
            "batch_query_summary",
            {
                "total": 4,
                "found": 1,
                "not_found": 2,
                "unrecognized": 1,
                "failed": 0,
                "pending": 0,
                "correlation_id": "qry-1",
                "not_found_items": ["GB/T 99999-2020", "GB/T 99998-2020"],
                "unrecognized_items": ["TSG 气瓶安全技术规程 23-2021"],
            },
        )
        assert msg.level == "warning", "未收录/未识别是说明性缺口，不应升级为 error"
        assert "成功 1 · 未收录 2 · 未识别 1 · 站点失败 0" in msg.body
        assert "GB/T 99999-2020" in msg.body
        assert "建议检查格式或使用名称搜索" in msg.body
        # 明细全量保留在 blocks（正文只取前几行）
        all_text = _blocks_text(msg)
        assert "GB/T 99998-2020" in all_text
        assert "TSG 气瓶安全技术规程 23-2021" in all_text
        assert len(msg.body.splitlines()) <= 6

    def test_site_failure_is_error(self) -> None:
        msg = _build(
            "batch_query_summary",
            {
                "total": 2,
                "found": 1,
                "not_found": 0,
                "unrecognized": 0,
                "failed": 1,
                "pending": 0,
                "failed_items": [
                    {
                        "standard_number": "GB/T 2-2020",
                        "standard_name": "-",
                        "error_type": "unknown",
                        "error_message": "网络错误",
                    }
                ],
            },
        )
        assert msg.level == "error"
        assert "站点失败 1" in msg.body
        assert "GB/T 2-2020" in _blocks_text(msg)

    def test_legacy_payload_still_builds(self) -> None:
        """旧载荷（只有 total/found/pending/results）不得崩；pending 只进明细、不升级级别。

        合并口径（0.237 真机缺陷）：`pending`（需人工确认）不是失败，warning 曾因此误报；
        0.237 后 pending>0 仍为 info，正文补「其中 N 条需人工确认」。
        """
        msg = _build(
            "batch_query_summary",
            {"total": 5, "found": 3, "pending": 2, "results": [{"number": "GB/T 1", "name": "甲"}]},
        )
        assert msg.level == "info"
        assert "其中 2 条需人工确认" in msg.body

    def test_legacy_all_not_found_is_error(self) -> None:
        """旧载荷（无四分类计数）全未找到 ⇒ error：保留 0.237 的失败语义口径。"""
        msg = _build("batch_query_summary", {"total": 5, "found": 0, "pending": 0})
        assert msg.level == "error"



class TestQueryFailedBuilder:
    """`query_failed`：标准号 + 失败原因 + 建议。"""

    def test_body_has_number_reason_advice(self) -> None:
        msg = _build(
            "query_failed",
            {"standard_number": "GB/T 2-2020", "error": "网络错误"},
        )
        assert msg.level == "error"
        assert "GB/T 2-2020" in msg.body
        assert "网络错误" in msg.body
        assert "建议" in msg.body and "重试" in msg.body
        assert len(msg.body.splitlines()) <= 6


class TestQueryEmptyForms:
    """`query_empty`：普通（全未命中）与引导（全部输入未识别）。"""

    def test_normal_form_unchanged(self) -> None:
        msg = _build("query_empty", {"total": 2, "standards": ["GB/T 1-2020", "GB/T 2-2020"]})
        assert msg.title == "查询完成"
        assert "共 2 条标准，均未查询到结果" in msg.body
        assert "GB/T 1-2020" in msg.body

    def test_unrecognized_guidance_form(self) -> None:
        samples = [
            "TSG 气瓶安全技术规程 23-2021",
            "气瓶安全技术规程",
            "12345",
            "GB/T 12",
            "@@@###",
        ]
        msg = _build(
            "query_empty",
            {
                "total": 5,
                "unrecognized": samples,
                "unrecognized_total": 5,
                "name_only": True,
            },
        )
        assert msg.title == "标准号未识别", "引导形态标题必须明确是输入问题"
        assert "未执行查询" in msg.body
        assert "请检查格式" in msg.body and "名称搜索" in msg.body
        all_text = _blocks_text(msg)
        for sample in samples:
            assert sample in all_text, f"原输入 {sample} 必须在 blocks 中回显"
        assert len(msg.body.splitlines()) <= 6
        assert msg.event_type == "query_empty"


class TestNotificationPlanRouting:
    """门面通知计划：三类输入各走对应事件与载荷。"""

    def test_all_unrecognized_goes_to_guidance(self) -> None:
        results = [
            QueryResult(
                standard_number=raw,
                raw_input=raw,
                input_kind="name_only",
                result_kind=RESULT_KIND_UNRECOGNIZED,
            )
            for raw in ("气瓶安全技术规程", "压力容器规程")
        ]
        stats = BatchQueryStats.from_results(results)
        plan = build_query_summary_plan(stats, results, "qry-1", pending_count=0)
        assert plan.event == "query_empty"
        assert plan.payload["unrecognized"] == ["气瓶安全技术规程", "压力容器规程"]
        assert plan.payload["unrecognized_total"] == 2
        assert plan.payload["name_only"] is True

    def test_all_not_found_keeps_query_empty(self) -> None:
        results = [QueryResult(standard_number="GB/T 1-2020", error_message="未找到匹配结果")]
        stats = BatchQueryStats.from_results(results)
        plan = build_query_summary_plan(stats, results, "qry-1", pending_count=0)
        assert plan.event == "query_empty"
        assert plan.payload["standards"] == ["GB/T 1-2020"]

    def test_mixed_goes_to_summary_with_items(self) -> None:
        results = [
            QueryResult(standard_number="GB/T 1-2020", standard_name="甲"),
            QueryResult(standard_number="GB/T 2-2020", error_message="未找到匹配结果"),
            QueryResult(
                standard_number="TSG 气瓶 23-2021",
                raw_input="TSG 气瓶 23-2021",
                input_kind="mixed_with_name",
                result_kind=RESULT_KIND_UNRECOGNIZED,
            ),
            QueryResult(standard_number="GB/T 3-2020", error_message="网络错误"),
        ]
        stats = BatchQueryStats.from_results(results)
        plan = build_query_summary_plan(stats, results, "qry-1", pending_count=0)
        assert plan.event == "batch_query_summary"
        payload = plan.payload
        assert (payload["found"], payload["not_found"], payload["unrecognized"], payload["failed"]) == (
            1,
            1,
            1,
            1,
        )
        assert payload["not_found_items"] == ["GB/T 2-2020"]
        assert payload["unrecognized_items"] == ["TSG 气瓶 23-2021"]
        assert payload["correlation_id"] == "qry-1"
        assert payload["failed_items"][0]["standard_number"] == "GB/T 3-2020"


class TestQueryFailedPayloads:
    """逐条失败载荷只取 site_failed（未收录/未识别不得触发 error）。"""

    def test_only_site_failed_and_capped(self) -> None:
        results = [
            QueryResult(standard_number="GB/T 1-2020", error_message="未找到匹配结果"),
            QueryResult(
                standard_number="TSG 气瓶 23-2021",
                result_kind=RESULT_KIND_UNRECOGNIZED,
                input_kind="name_only",
            ),
        ] + [
            QueryResult(standard_number=f"GB/T {i}-2020", error_message="网络错误")
            for i in range(1, 8)
        ]
        payloads = build_query_failed_payloads(results)
        assert len(payloads) == 5, "站点失败最多 5 条（防轰炸）"
        assert {p["error"] for p in payloads} == {"网络错误"}
        assert all(p["standard_number"].startswith("GB/T") for p in payloads)
