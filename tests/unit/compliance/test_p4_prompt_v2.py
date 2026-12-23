"""P4 审查 prompt v2 回归：真实模型必须拿到 policy_clause_id，否则 finding 会被硬校验拒绝。"""

from __future__ import annotations

from pilotstd.compliance.reviewer import PROMPT_KEY, PROMPT_VERSION, build_request
from pilotstd.llm.prompts import prompt_set_version, render_prompt


def test_review_prompt_v2_includes_real_policy_clause_id() -> None:
    """v2 请求变量含真实条款 ID；提示词版本/缓存键随 v2 变化，不静默复用 v1。"""
    review = {"id": 7}
    item = {"id": 11}
    policy_clause = {"id": 42, "text": "第一条 公司无需取得生产许可即可从事生产活动。"}
    snapshots = [
        {
            "id": 31,
            "legal_clause_id": 41,
            "clause_no": "第一条",
            "text_hash": "hash-31",
            "source_site": "flk",
            "source_id": "doc-1",
            "partial_coverage": 0,
            "basis_text": "第一条 禁止未取得许可从事生产活动，违反者责令改正。",
            "source_url": "https://example.gov.cn/rule",
            "status_at_review": "现行",
        }
    ]
    req = build_request(review, item, policy_clause, snapshots)
    assert req.prompt_key == PROMPT_KEY
    assert req.prompt_version == "v2" == PROMPT_VERSION
    assert req.variables["policy_clause_id"] == "42"
    assert "policy_clause_id" in req.variables
    rendered = render_prompt(req)
    assert "policy_clause_id" in rendered.messages[1]["content"]
    assert '"policy_clause_id": "42"' in rendered.messages[1]["content"]
    assert prompt_set_version(req) == "review_basis@v2"
