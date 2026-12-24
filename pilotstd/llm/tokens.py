"""LLM 预算用保守 token 估算（仅在没有 Provider usage 时使用，不冒充真实 usage）。"""

# 约定：估算只是预算上界，不是计费/统计的精确 tokenizer；Provider 返回 usage 时以 usage 为准。
# 中文/英文混合文本按字符数估算，宁可不低估导致预算超支；结果写入 usage_source=estimated。

from __future__ import annotations


def estimate_tokens(text: str) -> int:
    """保守字符估算：至少 1；仅作为预算预占/缺失 usage 时的上界，不声称精确。"""
    return max(1, len(str(text or "")))
