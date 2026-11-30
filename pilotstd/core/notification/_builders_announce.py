# 模块：项目/核心/通知/公告构建器
"""公告抓取完成（`announcement_fetch_complete`）构建器（2026-12-01 从 `_builders_batch.py` 拆出守 G-010）。

**为什么单独成模块**：N-02/N-04 要给该事件补"失败→级别矩阵 + 标题批次标识 + 正文明细"
（同一构建器从 ~60 行涨到 ~115 行，既超 G-010 单函数 80 行，也把 `_builders_batch.py`
推过 400 有效行警告线）。拆出后：级别/标题/正文口径只在本文件一处定义，
`_builders_batch` 仍**再导出**同名函数（`builder_ref` 与既有导入方零改动）。

**i18n 键必须写字面量**：G-045 覆盖度审计用 AST 只认 `t("notification.x")` 字面量键
（变量/拼接键静态不可求值，会被判"键缺失"）。故本文件不使用键前缀常量。

**事件分工（2026-11-29 P0-2）**：本事件只承担**新增/异常**——新增公告计数与标题明细、
抓取失败站点；逐站抓取计数由 `announce_fetch_summary` 承载。count=0 且无失败时该事件
**不会被发送**（发送侧已拦截，"新增 0 条"不再刷屏）。
"""

from __future__ import annotations

from pilotstd.i18n import t

from ._builders_common import batch_level
from .blocks import NotificationBlock, TextBlock
from .channel import NotificationMessage

# 正文/标题里最多展示的失败站点数（完整列表仍由 blocks 承载，正文 ≤6 行）
_FAILED_SITES_TOP = 5
# 正文里最多展示的新增公告标题数
_BODY_TITLES_TOP = 3


# 标题四档：有新增有失败 / 仅新增 / 仅失败 / 兜底（原固定标题）。
def _announcement_title(count: int, failed_count: int) -> str:
    """N-04：标题带"新增条数/异常站点数"，列表里可区分不同批次。"""
    if count > 0 and failed_count > 0:
        return t("notification.announce.announcement_fetch_complete.title.with_failure").format(
            n=count, failed=failed_count
        )
    if count > 0:
        return t("notification.announce.announcement_fetch_complete.title.with_count").format(n=count)
    if failed_count > 0:
        return t(
            "notification.announce.announcement_fetch_complete.title.failed_only"
        ).format(failed=failed_count)
    return t("notification.announce.announcement_fetch_complete.title")


# 结构块顺序与正文同源：来源 → 计数 → 异常 → 明细，渠道渲染与日志口径一致。
def _announcement_blocks(
    data: dict, count: int, failed_sites: list[str], failed_count: int, titles: list[str]
) -> list[NotificationBlock]:
    """渠道结构块：来源 → 新增计数 → 失败站点/计数 → 新增公告标题明细。"""
    blocks: list[NotificationBlock] = []
    if data.get("source"):
        blocks.append(
            TextBlock(
                text=t("notification.announce.announcement_fetch_complete.body.source").format(
                    s=data["source"]
                )
            )
        )
    if count > 0:
        blocks.append(
            TextBlock(
                text=t("notification.announce.announcement_fetch_complete.body.summary").format(
                    n=count,
                    g=data.get("gb_count", 0),
                    h=data.get("hb_count", 0),
                    d=data.get("db_count", 0),
                )
            )
        )
    if failed_sites:
        blocks.append(
            TextBlock(
                text=t(
                    "notification.announce.announcement_fetch_complete.body.failed_sites"
                ).format(sites="、".join(failed_sites))
            )
        )
    elif failed_count > 0:
        blocks.append(
            TextBlock(
                text=t(
                    "notification.announce.announcement_fetch_complete.body.failed_count"
                ).format(n=failed_count)
            )
        )
    if titles:
        # 明细仅在本次确有新增公告时出现（列表头 + 逐行 "• {title}"）
        blocks.append(
            TextBlock(
                text=t("notification.announce.announcement_fetch_complete.body.list_header")
            )
        )
        blocks.append(
            TextBlock(
                text="\n".join(
                    t("notification.announce.announcement_fetch_complete.body.item").format(t=tt)
                    for tt in titles
                )
            )
        )
    return blocks


def _announcement_body(
    data: dict, count: int, failed_sites: list[str], failed_count: int, titles: list[str]
) -> str:
    """日志/导出正文（≤6 行）：来源 + 新增计数 + 失败站点 top5 + 新增公告标题 top3。"""
    lines: list[str] = []
    if data.get("source"):
        lines.append(
            t("notification.announce.announcement_fetch_complete.body.source").format(
                s=data["source"]
            )
        )
    if count > 0:
        lines.append(
            t("notification.announce.announcement_fetch_complete.body.summary").format(
                n=count,
                g=data.get("gb_count", 0),
                h=data.get("hb_count", 0),
                d=data.get("db_count", 0),
            )
        )
    if failed_sites:
        shown = failed_sites[:_FAILED_SITES_TOP]
        suffix = ""
        if len(failed_sites) > len(shown):
            suffix = t("notification.announce.announcement_fetch_complete.body.and_more").format(
                n=len(failed_sites) - len(shown)
            )
        lines.append(
            t("notification.announce.announcement_fetch_complete.body.failed_sites").format(
                sites="、".join(shown) + suffix
            )
        )
    elif failed_count > 0:
        lines.append(
            t("notification.announce.announcement_fetch_complete.body.failed_count").format(
                n=failed_count
            )
        )
    if titles:
        lines.append(t("notification.announce.announcement_fetch_complete.body.list_header"))
        lines.extend(
            t("notification.announce.announcement_fetch_complete.body.item").format(t=tt)
            for tt in titles[:_BODY_TITLES_TOP]
        )
    return "\n".join(lines)


# 构建器只做编排：计数/标题/正文/级别分别由上面的纯函数负责，便于表驱动测试。
def _build_announcement_fetch_complete_message(data: dict) -> NotificationMessage:
    """公告抓取完成消息。

    N-02：级别按"新增成功数 / 失败站点数"矩阵判定（全失败 error、部分失败 warning、
    无失败 info）；N-04：标题带新增条数/异常站点数；正文补失败站点与新增标题明细。
    """
    count = int(data.get("count", 0) or 0)
    failed_sites = [str(s) for s in (data.get("failed_sites") or []) if s]
    failed_count = int(data.get("failed_count", 0) or 0)
    titles = [a.get("title", "") for a in (data.get("announcements") or []) if a.get("title")]
    return NotificationMessage(
        title=_announcement_title(count, failed_count),
        blocks=_announcement_blocks(data, count, failed_sites, failed_count, titles),
        body=_announcement_body(data, count, failed_sites, failed_count, titles),
        level=batch_level(count, failed_count),
        event_type="announcement_fetch_complete",
        icon="pi pi-megaphone",
    )
