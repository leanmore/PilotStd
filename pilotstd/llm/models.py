"""P3 LLM 接口层数据契约与错误类型（纯逻辑，不发起网络、不依赖 UI/FastAPI）。"""

# 约定：
# 一、LlmRequest/LlmResponse 是 Provider 协议唯一输入输出；P4 只经此契约调用。
# 二、LlmCallOutcome 是服务层返回给 P4 的结果；P4 负责映射 review_item/finding 状态。
# 三、ValidationContext 由 P4 从真实制度条款/冻结依据快照构建，P3 只做硬校验。
# 四、错误只带短码/字段路径，不带 prompt 原文、响应正文、密钥或带签名 URL。

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class LlmRequest:
    """一次 LLM 调用的最小输入；variables 只放不可信文本，不放密钥。"""

    prompt_key: str
    prompt_version: str
    response_schema: str
    variables: Mapping[str, str]
    basis_snapshot_hash: str
    policy_clause_id: str = ""
    review_id: int | None = None
    review_item_id: int | None = None
    temperature: float | None = None
    max_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class LlmResponse:
    """Provider 单次出站返回；payload 尚未通过结构化硬校验。"""

    provider: str
    model: str
    payload: dict[str, Any]
    prompt_hash: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cached: bool = False
    cache_key: str = ""
    usage_source: str = "provider"


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """单条结构化校验错误：只用稳定短码 + 字段路径，不携带模型原文。"""

    code: str
    path: str = ""


@dataclass(frozen=True, slots=True)
class LlmCallOutcome:
    """服务层结果；status 取值见 LlmService；P4 必须按状态映射，不得把失败当无问题。"""

    status: str
    payload: dict[str, Any] | None = None
    error_code: str = ""
    validation_errors: tuple[ValidationIssue, ...] = ()
    response: LlmResponse | None = None
    cached: bool = False


@dataclass(frozen=True, slots=True)
class PolicyClauseView:
    """P4 提供的真实制度条款视图（clause_id 来自真实制度条款表）。"""

    clause_id: str
    text: str


@dataclass(frozen=True, slots=True)
class BasisSnapshotView:
    """P4 冻结的本次依据快照视图；text 是快照全文，不读后续可能更新的正文。"""

    snapshot_id: str
    legal_clause_id: str | None
    text: str
    source_url: str
    status_at_review: str


@dataclass(frozen=True, slots=True)
class ValidationContext:
    """结构化硬校验的权威上下文；P4 负责构建，P3 不查 P4 表。"""

    policy_clause: PolicyClauseView
    basis_snapshots: Mapping[str, BasisSnapshotView]
    known_legal_clause_ids: frozenset[str] = field(default_factory=frozenset)


class LlmError(Exception):
    """LLM 接口层异常基类：只携带短错误码/是否可重试，不携带外部响应正文。"""

    def __init__(self, error_code: str, *, retryable: bool = False) -> None:
        super().__init__(error_code)
        self.error_code = error_code
        self.retryable = retryable


class LlmDisabledError(LlmError):
    """LLM 默认关闭或显式禁用：绝不发起出站请求。"""

    def __init__(self) -> None:
        super().__init__("llm_disabled", retryable=False)


class LlmConfigError(LlmError):
    """配置缺失/非法（base_url/model/provider/模板）：显式失败，不自动联网。"""

    def __init__(self, error_code: str) -> None:
        super().__init__(error_code, retryable=False)


class LlmProviderError(LlmError):
    """Provider 网络/HTTP/鉴权/超时错误；仅 retryable=True 时允许有界重试。"""


class LlmOutputFormatError(LlmError):
    """Provider 返回 200 但模型输出不是 JSON/缺少 choices：归 invalid_output 而非网络错误。"""

    def __init__(self, error_code: str = "invalid_json") -> None:
        super().__init__(error_code, retryable=False)
