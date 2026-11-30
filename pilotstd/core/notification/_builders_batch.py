# 模块：项目/核心//_构建器_脚本
# 通知消息构建器(批次/查询/下载)—原_，现为模块级纯函数
# 分隔
# 每个__*_()函数签名一致：接收→返回。
# 决策内聚在构建器内部（如>0→）。
# 设计原则：方法签名即文档，每个事件独立构建避免参数爆炸。
# 模板重写（批次2）：统一"标准号/名称/类型"行结构；错误经翻译映射；
# 标准号不再依赖发送层追加（电报渠道去重），由构建器正文完整承载。


from pilotstd.i18n import t

# ── 共享助手与下载族构建器（实现在 `_builders_common.py` / `_builders_batch_download.py`；
#    T-41/5 拆分，此处**再导出**保持既有导入方与 `builder_ref` 解析兼容）──
from ._builders_batch_download import favorite_title  # noqa: E402
from ._builders_common import (  # noqa: E402
    _STD_TYPE_LABEL_KEYS,  # noqa: E402  (T-41/5 再导出)
    _expected_download_date,
    _make_link,
    _std_type_text,
)
from .blocks import (
    ListBlock,
    NotificationBlock,
    TextBlock,
)
from .channel import NotificationMessage

# `__all__` 必须收录**再导出名**：否则 `ruff --fix` 会按「未使用」删除它们（T-41/3、T-41/5 两次实测）。
__all__ = [
    "_ABANDON_REASON_KEYS",
    "_ERROR_TYPE_KEYS",
    "_STD_TYPE_LABEL_KEYS",
    "_build_announcement_fetch_complete_message",
    "_build_archive_abandoned_message",
    "_build_auto_scan_failed_message",
    "_build_batch_query_summary_message",
    "_build_favorite_abandoned_summary_message",
    "_build_favorite_created_message",
    "_build_normalize_complete_message",
    "build_archive_complete_body",
    "build_failed_items_block",
    "_build_batch_download_complete_message",
    "_build_download_complete_message",
    "_build_download_failed_message",
    "_build_download_started_message",
    "_expected_download_date",
    "_make_link",
    "_std_type_text",
]

from ._builders_batch_download import (  # noqa: E402
    _build_batch_download_complete_message,
    _build_download_complete_message,
    _build_download_failed_message,
    _build_download_started_message,
)

# 标准类型 → 多语言键（收藏/下载模板共用）。
# 只存键、渲染时再取翻译：模块级直接求值会把语言固化在导入时刻，
# 运行时切换语言后标准类型名不会跟着变。

# 收藏放弃的**类别 key → 文案键**。
# 分类在 `favorite_chain_processor._classify_abandon_reason` 里只产出 key（不写死中文），
# 语言在渲染时由此处决定；未知 key 原样回显，便于新类别上线前也能看出内容。
_ABANDON_REASON_KEYS = {
    "copyright": "notification.abandon_reason.copyright",
    "legacy_link": "notification.abandon_reason.legacy_link",
    "session_defect": "notification.abandon_reason.session_defect",
    "db_race": "notification.abandon_reason.db_race",
    "archive_timeout": "notification.abandon_reason.archive_timeout",
    "network": "notification.abandon_reason.network",
    "other": "notification.abandon_reason.other",
}








def _build_announcement_fetch_complete_message(data: dict) -> NotificationMessage:
    """公告抓取完成（原 Mixin 方法，现为模块级纯函数）。

    **2026-11-29 通知颗粒度 P0-2（与 `announce_fetch_summary` 分工）**：本事件只承担
    **新增/异常**——新增公告计数与标题明细、抓取失败站点；逐站抓取计数由
    `announce_fetch_summary` 承载。因此 count=0 且无失败时该事件**不会被发送**
    （发送侧已拦截，"新增 0 条"不再刷屏）。

    模板：来源行 →（有新增时）"新增公告：N；其中国标：G…" →（有失败时）异常站点行
    → 新增公告标题明细（≤N 行）。
    """
    blocks: list[NotificationBlock] = []
    if data.get("source"):
        blocks.append(
            TextBlock(
                text=t("notification.announce.announcement_fetch_complete.body.source").format(s=data["source"])
            )
        )
    count = int(data.get("count", 0) or 0)
    if count > 0:
        summary = t("notification.announce.announcement_fetch_complete.body.summary").format(
            n=count,
            g=data.get("gb_count", 0),
            h=data.get("hb_count", 0),
            d=data.get("db_count", 0),
        )
        blocks.append(TextBlock(text=summary))
    failed_sites = [str(s) for s in (data.get("failed_sites") or []) if s]
    failed_count = int(data.get("failed_count", 0) or 0)
    if failed_sites:
        blocks.append(
            TextBlock(
                text=t("notification.announce.announcement_fetch_complete.body.failed_sites").format(
                    sites="、".join(failed_sites)
                )
            )
        )
    elif failed_count > 0:
        blocks.append(
            TextBlock(
                text=t("notification.announce.announcement_fetch_complete.body.failed_count").format(
                    n=failed_count
                )
            )
        )
    announcements = data.get("announcements") or []
    titles = [a.get("title", "") for a in announcements if a.get("title")]
    if titles:
        # 明细仅在本次确有新增公告时出现（列表头 + 逐行 "• {title}"）
        blocks.append(
            TextBlock(text=t("notification.announce.announcement_fetch_complete.body.list_header"))
        )
        item_key = "notification.announce.announcement_fetch_complete.body.item"
        blocks.append(TextBlock(text="\n".join(t(item_key).format(t=tt) for tt in titles)))
    return NotificationMessage(
        title=t("notification.announce.announcement_fetch_complete.title"),
        blocks=blocks,
        level="info",
        event_type="announcement_fetch_complete",
        icon="pi pi-megaphone",
    )




def _build_favorite_abandoned_summary_message(data: dict) -> NotificationMessage:
    """收藏告终汇总：**仅在实际发生放弃时**发送（P0 修复）。

    `abandoned` 是**终态**——调度只捡 `pending`/`failed`，故系统**永远不会再自动重试**。
    原先该状态被并进 `batch_download_complete` 的 `failed` 计数，用户看不出
    "哪些已经彻底放弃、需要人工介入"。本事件承担该告终语义。

    载荷：`total`（放弃总数）、`reasons`（原因分类 → 条数）、
    `retryable`（其中"重试有效"的条数，用于给出可执行建议）、`details`（示例明细）。
    """
    total = int(data.get("total", 0) or 0)
    reasons = data.get("reasons") or {}
    retryable = int(data.get("retryable", 0) or 0)
    details = [str(d) for d in (data.get("details") or []) if d][:5]

    blocks: list[NotificationBlock] = [
        TextBlock(
            text=t("notification.download.favorite_abandoned_summary.body.total").format(total=total)
        )
    ]

    # 原因分类：载荷里是**类别 key**（分类层不写死中文），此处翻译成文案再展示
    if reasons:
        items = [
            {
                "reason": t("notification.download.favorite_abandoned_summary.body.reason_label"),
                "count": t("notification.download.favorite_abandoned_summary.body.count_unit").format(
                    count=n
                ),
                "name": t(_ABANDON_REASON_KEYS[name]) if name in _ABANDON_REASON_KEYS else str(name),
            }
            for name, n in sorted(reasons.items(), key=lambda kv: -int(kv[1] or 0))[:5]
        ]
        blocks.append(
            ListBlock(
                title=t("notification.download.favorite_abandoned_summary.body.list_header"),
                items=items,
                total=len(reasons),
            )
        )

    # 操作建议：区分"重试有效"与"永久失败"，两者处置方式完全不同
    if retryable > 0:
        blocks.append(
            TextBlock(
                text=t("notification.download.favorite_abandoned_summary.body.advice_retryable").format(
                    retryable=retryable
                )
            )
        )
    else:
        blocks.append(
            TextBlock(
                text=t("notification.download.favorite_abandoned_summary.body.advice_permanent")
            )
        )

    if details:
        blocks.append(
            ListBlock(
                title=t("notification.download.favorite_abandoned_summary.body.detail_header"),
                items=[{"number": d} for d in details],
                total=total,
            )
        )

    return NotificationMessage(
        title=t("notification.download.favorite_abandoned_summary.title"),
        blocks=blocks,
        level="warning",
        event_type="favorite_abandoned_summary",
        icon="pi pi-exclamation-triangle",
    )


def _batch_query_detail_blocks(data: dict) -> list[NotificationBlock]:
    """查询汇总的明细块：未收录/未识别逐条文案 + 站点失败 4 列明细。

    正文由 `ensure_body` 收敛到 ≤6 行（超出显式提示「另有 N 行」），**完整明细保留在 blocks**。
    """
    blocks: list[NotificationBlock] = []
    not_found_items = [str(x).strip() for x in (data.get("not_found_items") or []) if str(x).strip()]
    if not_found_items:
        blocks.append(
            TextBlock(
                text="\n".join(
                    t("notification.query.batch_query_summary.body.not_found_item").format(number=num)
                    for num in not_found_items
                )
            )
        )
    unrecognized_items = [str(x).strip() for x in (data.get("unrecognized_items") or []) if str(x).strip()]
    if unrecognized_items:
        # 引导文案内联在每条明细里：输入问题要告诉用户「检查格式/名称搜索」
        blocks.append(
            TextBlock(
                text="\n".join(
                    t("notification.query.batch_query_summary.body.unrecognized_item").format(text=raw)
                    for raw in unrecognized_items
                )
            )
        )
    failed_block = build_failed_items_block(data)
    if failed_block is not None:
        blocks.append(failed_block)
    return blocks


def _batch_query_summary_level(
    total: int, found: int, not_found: int, unrecognized: int, failed: int
) -> str:
    """查询汇总级别（唯一口径，见 `docs/reference/notification-user-guide.md` §2.1）。

    站点失败 ⇒ error；未收录/未识别 ⇒ warning（说明性缺口）；旧载荷全未找到 ⇒ error；
    `pending` 不参与判定（0.237 真机口径：需人工确认不是失败）。
    """
    if failed > 0:
        return "error"
    if not_found > 0 or unrecognized > 0:
        return "warning"
    if total > 0 and found == 0:
        return "error"
    return "info"


def _build_batch_query_summary_message(data: dict) -> NotificationMessage:
    """标准查询汇总：级别按**失败语义**判定 + 四分类明细（0.237/0.238 两批合并口径）。

    **0.237 生产缺陷（真机企微实证）**：8 条查询正常完成、3 条待人工确认，却显示
    `⚠️ 警告` 且标题重复两次——`pending` 被误当失败映射为 warning。故：
    `pending` **不改变级别**，只在正文补一行「其中 N 条需人工确认」。

    **0.238 四分类**（载荷见 `_query_notify.build_query_summary_plan`）：
    `total/found/not_found/unrecognized/failed/pending` + `not_found_items`（标准号）+
    `unrecognized_items`（用户原输入）+ `failed_items`（4 列）+ `correlation_id`。

    级别矩阵（与 `docs/reference/notification-user-guide.md` §2.1 同口径）：
    - 有站点失败（`failed`>0 / `failed_items` 非空）⇒ **error**（故障才红色）；
    - 有未收录/未识别（`not_found`/`unrecognized`>0）⇒ **warning**（说明性缺口）；
    - 旧载荷 `found`==0 且无四分类计数（全未找到）⇒ **error**（0.237 口径）；
    - 正常完成 ⇒ **info**。
    正文由 blocks 自动收敛到 ≤6 行，逐条明细全量保留在 blocks。
    """
    total = int(data.get("total", 0) or 0)
    # 旧载荷无 `found` 键（早期字段是 success）：缺省视为全部找到，避免误判为全失败
    found = int(data.get("found", total) or 0)
    not_found = int(data.get("not_found", 0) or 0)
    unrecognized = int(data.get("unrecognized", 0) or 0)
    failed = int(data.get("failed", 0) or 0)
    pending = int(data.get("pending", 0) or 0)
    results = data.get("results", []) or []
    failed_items = data.get("failed_items") or []
    if isinstance(failed_items, list):
        failed = max(failed, len(failed_items))
    n = len(results) if results else total
    blocks: list[NotificationBlock] = [
        TextBlock(text=t("notification.query.batch_query_summary.body.total").format(n=n))
    ]
    if total > 0:
        blocks.append(
            TextBlock(
                text=t("notification.query.batch_query_summary.body.stats").format(
                    found=found, not_found=not_found, unrecognized=unrecognized, failed=failed
                )
            )
        )
    if pending > 0:
        blocks.append(
            TextBlock(text=t("notification.query.batch_query_summary.body.pending").format(n=pending))
        )
    if results:
        items = [{"number": r.get("number", ""), "name": r.get("name", "")} for r in results]
        blocks.append(
            ListBlock(
                title=t("notification.query.batch_query_summary.body.list_header"),
                items=items,
                total=n,
            )
        )
    blocks.extend(_batch_query_detail_blocks(data))
    level = _batch_query_summary_level(total, found, not_found, unrecognized, failed)
    return NotificationMessage(
        title=t("notification.query.batch_query_summary.title"),
        blocks=blocks,
        level=level,
        event_type="batch_query_summary",
        icon="pi pi-search",
    )


def _build_auto_scan_failed_message(data: dict) -> NotificationMessage:
    """原 Mixin 方法，现为模块级纯函数。"""
    blocks: list[NotificationBlock] = [
        TextBlock(text=t("notification.scan.auto_scan_failed.body.path").format(p=data.get("path", "")))
    ]
    if data.get("error"):
        blocks.append(TextBlock(text=t("notification.common.error").format(e=data["error"])))
    return NotificationMessage(
        title=t("notification.scan.auto_scan_failed.title"),
        blocks=blocks,
        level="error",
        event_type="auto_scan_failed",
        icon="pi pi-exclamation-triangle",
    )




def _build_favorite_created_message(data: dict) -> NotificationMessage:
    """收藏成功事件构建器：告知用户收藏已建立并进入下载队列。

    收藏动作本身立即成功，但文件下载要等冷却期后由 cron 触发，
    故消息明确给出预计下载日期（publish_date + 冷却期），避免用户误判时效。
    """
    std_no = data.get("standard_no", "")
    std_name = data.get("standard_name", "")
    standard_type = data.get("standard_type", "")
    publish_date = data.get("publish_date", "")
    blocks: list[NotificationBlock] = []
    # 标准号与名称非空时才展示，避免消息中出现空字段占位
    if std_no:
        blocks.append(TextBlock(text=t("notification.common.std_no").format(s=std_no)))
    if std_name:
        blocks.append(TextBlock(text=t("notification.common.std_name").format(s=std_name)))
    std_type_text = _std_type_text(standard_type)
    if std_type_text:
        blocks.append(TextBlock(text=t("notification.common.std_type").format(t=std_type_text)))
    # 明确告知排队语义：给出预计下载日期（发布日期 + 冷却期），
    # 日期不可得时回退通用提示，避免用户误判时效
    expected = _expected_download_date(publish_date)
    if expected:
        blocks.append(
            TextBlock(
                text=t("notification.download.favorite_created.body.queue_with_date").format(date=expected)
            )
        )
    else:
        blocks.append(TextBlock(text=t("notification.download.favorite_created.body.queue_generic")))
    # 用户要求：标题必须能回答“哪个标准收藏成功”，标准号/名称都带上
    return NotificationMessage(
        title=favorite_title(std_no, std_name),
        blocks=blocks,
        level="info",
        standard_number=std_no or None,
        event_type="favorite_created",
        link=_make_link(std_no) if std_no else None,
        icon="pi pi-star",
    )






def _build_archive_abandoned_message(data: dict) -> NotificationMessage:
    """归档任务放弃（与 archive_failed 语义区分：本事件指单条收藏下载重试 7 次
    后放弃，面向用户告知该收藏不再自动重试；archive_failed 指批量归档失败汇总）。"""
    blocks: list[NotificationBlock] = [
        TextBlock(
            text=t("notification.archive.archive_abandoned.body.std_info").format(
                s=data.get("standard_info", "")
            )
        ),
        TextBlock(
            text=t("notification.common.error").format(
                e=data.get("error", t("notification.common.unknown_error"))
            )
        ),
    ]
    return NotificationMessage(
        title=t("notification.archive.archive_abandoned.title"),
        blocks=blocks,
        level="error",
        event_type="archive_abandoned",
        icon="pi pi-folder-open",
    )


# 失败明细渲染与归档正文（实现在 `_builders_archive.py`；2026-11-29 拆出守 G-049）。
# 此处**再导出**，保持既有导入方（`_builders_task_results` / `_builders_system` / 测试）兼容。
from ._builders_archive import (  # noqa: E402
    _ERROR_TYPE_KEYS,  # noqa: E402  (再导出)
    build_archive_complete_body,  # noqa: E402  (再导出)
    build_failed_items_block,  # noqa: E402  (再导出)
)


def _build_normalize_complete_message(data: dict) -> NotificationMessage:
    """原 Mixin 方法，现为模块级纯函数。"""
    total = data.get("total", 0)
    success = data.get("success", total)
    failed = data.get("failed", 0)
    blocks: list[NotificationBlock] = [
        TextBlock(
            text=t("notification.archive.normalize_complete.body.stats").format(
                total=total, success=success, failed=failed
            )
        ),
    ]
    # 2026-10-05 通知聚合 B1：失败明细（payload.failed_items）渲染为列表块。
    # 为什么在构建器而不是聚合器：构建器是"每条消息长什么样"的唯一出处；
    # 聚合器只负责把多条消息的 blocks **按到达序拼接**（Z-21），**不做行数截断**——
    # 超长由渠道侧按"转义后字符数"分段（见分段块）。
    failed_block = build_failed_items_block(data)
    if failed_block is not None:
        blocks.append(failed_block)
    return NotificationMessage(
        title=t("notification.archive.normalize_complete.title"),
        blocks=blocks,
        level="info",
        event_type="normalize_complete",
        icon="pi pi-check-square",
    )
