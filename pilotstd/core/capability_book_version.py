# 模块：项目/核心/能力书版本契约
"""能力书文件版本（`book_version`）契约的唯一解析/格式化实现（Win 侧）。

## 契约（与 Docker `docker/bootstrap_capabilities.py` 同口径）

`config/site_capabilities.yaml` 顶层 `book_version: "YYYYMMDD.N"`：
8 位真实日期 + `.N`（N≥1；同日递增、跨日重置）。日期不存在或 N<1 视为**非法**
（按缺失处理，不抛异常）。比较语义 = `(date, N)` 元组比较，因此跨年/跨日自然有序。

## 为什么单独成模块

Win 的启动比对（`pilotstd/platform/capability_book_bootstrap.py`）与打包自检
（`pilotstd/core/selfcheck.py`）都要解析同一字段——放 Core 一处，避免两套正则。
Docker 侧因“启动脚本不 import pilotstd”的硬约束保留独立实现，两者由
`tests/test_win_capability_book_bootstrap.py` 的跨实现矩阵测试锁定同规则。
"""

from __future__ import annotations

import logging
import re
from datetime import date

logger = logging.getLogger(__name__)

#: `book_version` 形态：`YYYYMMDD.N`（N≥1；与 G-059 / Docker bootstrap 同一契约）
BOOK_VERSION_RE = re.compile(r"^(\d{8})\.(\d+)$")


def parse_book_version(value: object) -> tuple[date, int] | None:
    """解析 `YYYYMMDD.N`；非法/日期不存在/N<1 返回 None（不抛异常）。"""
    if not isinstance(value, str):
        return None
    match = BOOK_VERSION_RE.match(value.strip())
    if not match:
        return None
    try:
        day = date(int(match.group(1)[:4]), int(match.group(1)[4:6]), int(match.group(1)[6:]))
    except ValueError:
        # 格式对但日期不存在（如 20261332.1）：按缺失处理，但留痕（G-050：except 不得只 return）
        logger.info("book_version 日期非法（按缺失处理）: %r", value)  # i18n-allow: 内部运维日志
        return None
    number = int(match.group(2))
    return (day, number) if number >= 1 else None


def format_book_version(version: tuple[date, int]) -> str:
    """`(date, N)` → `YYYYMMDD.N`（日志/报告同一写法）。"""
    day, number = version
    return f"{day:%Y%m%d}.{number}"
