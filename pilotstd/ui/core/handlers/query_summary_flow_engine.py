# 模块：项目//核心/处理器/查询___引擎脚本
"""QuerySummaryFlowEngine — 查询汇总的纯逻辑层（零 Qt 依赖）。

数据分组、状态描述映射、安全字符串转换、统计消息构建。
"""

from __future__ import annotations

from typing import Any

from ....i18n import _


class QuerySummaryFlowEngine:
    """查询汇总的纯逻辑处理：分桶、原因映射、安全字符串、统计。"""

    # ═══════════════════════════════════════════════════════════════ 分隔
    # 类常量
    # ═══════════════════════════════════════════════════════════════ 分隔

    STATUS_LABEL_KEYS: dict[str, str] = {
        "chain_exhausted": "summary.reason.chain_exhausted",
        "match_not_exact": "summary.reason.match_not_exact",
        "name_conflict": "summary.reason.name_conflict",
        "source_path_empty": "summary.reason.source_path_empty",
        "replacement_manual": "summary.reason.replacement_manual",
        "user_retained": "summary.reason.user_retained",
        "version_mismatch": "summary.reason.version_mismatch",
    }
    """stage_status / match_status → 中文描述。"""

    ACTION_TO_BUCKET: dict[str, str] = {
        "archive": "organize",
        "normalize": "normalize",
        "expire": "expire",
        "download": "download",
        "manual_download": "manual_download",
        "pending": "pending",
        "not_found": "not_found",
    }
    """next_action → 桶名映射。"""

    BUCKET_NAMES: tuple[str, ...] = (
        "organize",
        "normalize",
        "expire",
        "download",
        "manual_download",
        "pending",
        "not_found",
    )
    """所有桶名，按逻辑顺序排列。"""

    # ═══════════════════════════════════════════════════════════════ 分隔
    # 分桶
    # ═══════════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def build_buckets(standards: list[Any]) -> dict[str, list[Any]]:
        """将 ParsedStdInfo 列表按 next_action 分组到对应桶中。

        Args:
            standards: ParsedStdInfo 列表

        Returns:
            {桶名: [条目列表]}，所有 BUCKET_NAMES 中的桶都会出现（即使为空列表）。
        """
        buckets: dict[str, list[Any]] = {k: [] for k in QuerySummaryFlowEngine.BUCKET_NAMES}
        if not isinstance(standards, list):
            return buckets
        for p in standards:
            action = getattr(p, "next_action", "") or ""
            key = QuerySummaryFlowEngine.ACTION_TO_BUCKET.get(action)
            if key is not None:
                buckets[key].append(p)
        return buckets

    # ═══════════════════════════════════════════════════════════════ 分隔
    # 待确认原因
    # ═══════════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def get_pending_reason(status: str) -> str:
        """返回状态码对应的中文描述。

        Args:
            status: stage_status 或 match_status 值

        Returns:
            中文描述字符串；未知状态码返回空字符串。
        """
        if not isinstance(status, str):
            return ""
        label_key = QuerySummaryFlowEngine.STATUS_LABEL_KEYS.get(status, "")
        return _(label_key) if label_key else ""

    # ═══════════════════════════════════════════════════════════════ 分隔
    # 安全字符串转换
    # ═══════════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def safe_str(value: Any) -> str:
        """空值安全的字符串转换。

        - bool 值返回空字符串（避免 False → "False"）
        - None / 0 / 空字符串返回 ""
        - 其他值调用 str()
        """
        if isinstance(value, bool):
            return ""
        return str(value) if value else ""

    # ═══════════════════════════════════════════════════════════════ 分隔
    # 统计消息
    # ═══════════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def build_summary_message(buckets: dict[str, list[Any]] | None, total: int) -> str:
        """从分桶结果构建统计摘要文本。

        Args:
            buckets: build_buckets 的输出
            total: 总条目数

        Returns:
            可读的统计摘要字符串。
        """
        if not isinstance(buckets, dict):
            buckets = {}
        archive = len(buckets.get("organize", []))
        pending = len(buckets.get("pending", []))
        expire = len(buckets.get("expire", []))
        return _("summary.total").format(total=total, archive=archive, pending=pending, expire=expire)
