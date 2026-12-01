# 模块：项目/管理器/门面/逐条回执契约脚本
"""归档/下载逐条回执的**稳定契约文案**（生产方与消费方的唯一来源）。

## 为什么需要本模块

`archive_standards()` / `download_stream()` 的 `on_result(idx, status)` 回调当前以**文本**
回执（UI 直接写进工作表格「工作状态」列，并按文本分类统计）。历史上生产方
（`_organize.py` / `_download.py`）与消费方（`ui/workers` / `ui/core/handlers`）各自书写
字面量：一边改字（例如给下载的「跳过」细分出「已存在跳过」）而另一边仍按旧文本判断，
就会产生「汇总恒 0」「把跳过算失败」这类静默错位（2026-12-01 Win B0 的 BUG-1 / BUG-5）。

故把回执文本收敛到本模块：生产方 `return/emit` 这些常量，消费方也只比较这些常量。
**这些文本是机器契约、不是展示文案**——UI 按它分类统计，翻译即失效，故不接 i18n；
若未来要本地化，应先把回执改成机器键（详见 `docs/architecture/modules/manager.md`
「逐条回执契约」）。修改取值属于契约变更，必须同批改两侧与测试。
"""

from __future__ import annotations

# ── 归档逐条回执（`on_result(idx, status)` 的 status 取值）──────────────
ARCHIVE_MOVED = "已归档"  # i18n-allow: 逐条回执机器契约（UI 按文本分类，翻译即失效）
ARCHIVE_SKIPPED = "跳过"  # i18n-allow: 逐条回执机器契约（UI 按文本分类，翻译即失效）
ARCHIVE_FAILED = "归档失败"  # i18n-allow: 逐条回执机器契约（UI 按文本分类，翻译即失效）

# ── 下载逐条回执（`on_result(idx, status)` 的 status 取值）──────────────
DOWNLOAD_SUCCESS = "已下载"  # i18n-allow: 逐条回执机器契约（UI 按文本分类，翻译即失效）
DOWNLOAD_FAILED = "下载失败"  # i18n-allow: 逐条回执机器契约（UI 按文本分类，翻译即失效）
# 文件已存在跳过：与下面「采标受限」分开，汇总里不再把跳过计成失败（BUG-5）。
DOWNLOAD_SKIPPED_EXISTS = "已存在跳过"  # i18n-allow: 逐条回执机器契约（UI 按文本分类，翻译即失效）
DOWNLOAD_SKIPPED_ADOPTED = "采标受限"  # i18n-allow: 逐条回执机器契约（UI 按文本分类，翻译即失效）

#: 下载「跳过」回执全集（消费方据此判断"非失败的业务终态"）。
DOWNLOAD_SKIPPED_STATUSES: frozenset[str] = frozenset(
    {DOWNLOAD_SKIPPED_EXISTS, DOWNLOAD_SKIPPED_ADOPTED}
)

__all__ = [
    "ARCHIVE_MOVED",
    "ARCHIVE_SKIPPED",
    "ARCHIVE_FAILED",
    "DOWNLOAD_SUCCESS",
    "DOWNLOAD_FAILED",
    "DOWNLOAD_SKIPPED_EXISTS",
    "DOWNLOAD_SKIPPED_ADOPTED",
    "DOWNLOAD_SKIPPED_STATUSES",
]
