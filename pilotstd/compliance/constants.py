"""P4 状态机/边界常量；所有枚举集中在此，禁止散落魔法字符串。"""

from __future__ import annotations

ITEM_PENDING = "pending"
ITEM_REVIEWED_OK = "reviewed_ok"
ITEM_FINDING = "finding"
ITEM_UNVERIFIABLE = "unverifiable"
ITEM_INVALID_OUTPUT = "invalid_output"
ITEM_FAILED = "failed"
ITEM_STATES = (
    ITEM_PENDING,
    ITEM_REVIEWED_OK,
    ITEM_FINDING,
    ITEM_UNVERIFIABLE,
    ITEM_INVALID_OUTPUT,
    ITEM_FAILED,
)
TERMINAL_ITEM_STATES = frozenset({ITEM_REVIEWED_OK, ITEM_FINDING, ITEM_UNVERIFIABLE})

REVIEW_PENDING = "pending"
REVIEW_RUNNING = "running"
REVIEW_INCOMPLETE = "incomplete"
REVIEW_COMPLETED = "completed"
REVIEW_FAILED = "failed"
REVIEW_STATUSES = (REVIEW_PENDING, REVIEW_RUNNING, REVIEW_INCOMPLETE, REVIEW_COMPLETED, REVIEW_FAILED)

FINDING_PENDING = "pending"
FINDING_CONFIRMED = "confirmed"
FINDING_REJECTED = "rejected"
FINDING_FIXED = "fixed"
FINDING_REVIEW_STATUSES = (FINDING_PENDING, FINDING_CONFIRMED, FINDING_REJECTED, FINDING_FIXED)
FINDING_REVIEW_ACTIONS = frozenset({FINDING_CONFIRMED, FINDING_REJECTED, FINDING_FIXED})

# P4 MVP 只允许三类；义务/程序缺口保留枚举但标灰不启用（不得落 finding/不得计覆盖）。
MVP_ISSUE_TYPES = frozenset({"conflict", "outdated_reference", "unverifiable"})
GREY_ISSUE_TYPES = frozenset({"obligation_missing", "procedure_gap"})
ISSUE_TYPES = frozenset(MVP_ISSUE_TYPES | GREY_ISSUE_TYPES)
SEVERITIES = frozenset({"low", "medium", "high"})
# 每档 partial coverage 降 0.1，避免人工高估置信度；P4 只用整数档位。
CONFIDENCE_PENALTY_PER_LEVEL = 0.1
# 单条款最多 8 条依据，避免上下文膨胀与无关法条硬凑。
MAX_BASIS_PER_CLAUSE = 8
# 制度原文上限 20MB，防止超大文件占满内存/解析预算。
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_POLICY_EXTS = frozenset({"docx", "pdf", "txt"})
# 年度复核周期 365 天，避免长期不复核。
ANNUAL_REVIEW_DAYS = 365
OBLIGATIONS_ENABLED = False
