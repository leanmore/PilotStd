"""P4 领域错误：只携带短码/HTTP 状态，不携带原文、路径或密钥。"""

from __future__ import annotations


class ComplianceError(Exception):
    """显式业务错误；API 层按 status_code 映射，响应不返回堆栈。"""

    def __init__(self, code: str, *, status_code: int = 400) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code
