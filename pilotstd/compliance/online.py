"""在线/标准依据提供器协议（默认不注入 = 不联网、不启用标准全文）。"""

from __future__ import annotations

from typing import Any, Protocol

from .models import BasisCandidate


class StandardBasisProvider(Protocol):
    """标准依据提供器：只有带官方全文+URL+scope/adoption 证据的候选才能被冻结。"""

    def candidates(self, policy_text: str, scope: dict[str, Any], now: str) -> list[BasisCandidate]: ...


class OnlineBasisProvider(Protocol):
    """显式在线现查适配器；成功只进 P4 快照，不回写抓取层。"""

    def candidates(self, policy_text: str, scope: dict[str, Any], now: str) -> list[BasisCandidate]: ...
