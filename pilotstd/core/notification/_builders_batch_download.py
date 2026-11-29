"""下载/批量下载族事件构建器（T-41/5 从 `_builders_batch.py` 拆出，守 G-010）。

**职责**：`batch_download_complete` / `download_failed` / `download_started` / `download_complete`
四条事件的构建器。**依赖**：共享助手 `_builders_common`（单向，无环）。
"""

from __future__ import annotations

from pilotstd.i18n import t

from ._builders_common import _make_link, _std_label, _std_type_text
from ._format_utils import translate_error_message
from .blocks import (
    NotificationBlock,
    TextBlock,
)
from .channel import NotificationMessage


# 批量下载收尾汇总：成功/失败/跳过三计数 + 前 5 条非成功明细（信息不丢，又不至于长消息）。
def favorite_title(std_no: str, std_name: str) -> str:
    """收藏成功标题：必须带标准号/名称，回答“哪个标准收藏成功”。"""
    label = " ".join(part for part in (std_no, std_name) if part).strip()
    if not label:
        return t("notification.download.favorite_created.title")
    return t("notification.download.favorite_created.title_with_std").format(s=label)


def _build_batch_download_complete_message(data: dict) -> NotificationMessage:
    """批量下载完成（统计行 + 可选耗时行 + 非成功明细预览，正文 ≤6 行）。

    details：非成功项明细（收藏链运行汇总传入）。有耗时行时明细限 4 条、无耗时行时 5 条，
    保证"统计 1 行 + 耗时 1 行 + 明细 ≤4 行"不超 6 行（2026-11-29 通知颗粒度 P1）。
    total/elapsed_ms 缺省时回退旧版单统计行口径（兼容历史载荷）。
    """
    success = data.get("success", 0)
    failed = data.get("failed", 0)
    skipped = data.get("skipped", 0)
    total = int(data.get("total") or 0)
    elapsed_ms = int(data.get("elapsed_ms") or 0)
    if total > 0:
        stats = t("notification.download.batch_download_complete.body.total").format(
            total=total, success=success, failed=failed, skipped=skipped
        )
    else:
        stats = t("notification.download.batch_download_complete.body.stats").format(
            success=success, failed=failed, skipped=skipped
        )
    title_key = (
        "notification.download.batch_download_complete.title.success"
        if failed == 0
        else "notification.download.batch_download_complete.title.with_failure"
    )
    blocks: list[NotificationBlock] = [TextBlock(text=stats)]
    if elapsed_ms > 0:
        blocks.append(
            TextBlock(
                text=t("notification.download.batch_download_complete.body.elapsed").format(
                    seconds=round(elapsed_ms / 1000, 1)
                )
            )
        )
    # 推荐#6（2026-11-29）：失败分类汇总（reason 计数 + 样本标准号），**替代**逐条明细刷屏。
    # i18n 键命名约定与 `pilotstd/download/failures.py` 一致：notification.failure_reason.<reason>。
    groups = [g for g in (data.get("failure_groups") or []) if isinstance(g, dict) and g.get("reason")]
    if groups:
        parts = [f"{t('notification.failure_reason.' + str(g['reason']))}×{int(g.get('count') or 0)}" for g in groups]
        blocks.append(
            TextBlock(
                text=t("notification.download.batch_download_complete.body.failure_groups").format(
                    groups="；".join(parts)
                )
            )
        )
        samples = [str(s) for g in groups for s in (g.get("samples") or [])][:4]
        if samples:
            blocks.append(
                TextBlock(
                    text=t("notification.download.batch_download_complete.body.failure_samples").format(
                        samples=", ".join(samples)
                    )
                )
            )
    limit = 4 if elapsed_ms > 0 else 5
    details = [str(d) for d in (data.get("details") or []) if d][:limit]
    if details and not groups:
        # 有分类汇总时不再逐条列失败明细（避免同一失败重复刷屏）；`details` 保留给收藏链旧载荷
        blocks.append(TextBlock(text="\n".join(details)))
    return NotificationMessage(
        title=t(title_key),
        blocks=blocks,
        level="info" if failed == 0 else "warning",
        event_type="batch_download_complete",
        icon="pi pi-download",
    )


# 单条下载失败：带标准号与错误（错误经 `translate_error_message` 归一，便于用户按提示处理）。
def _build_download_failed_message(data: dict) -> NotificationMessage:
    """原 Mixin 方法，现为模块级纯函数。"""
    std_no = data.get("standard_number", "")
    blocks: list[NotificationBlock] = []
    if std_no:
        blocks.append(TextBlock(text=t("notification.common.std_no").format(s=std_no)))
    std_name = data.get("standard_name", "")
    if std_name:
        blocks.append(TextBlock(text=t("notification.common.std_name").format(s=std_name)))
    std_type_text = _std_type_text(data.get("standard_type", ""))
    if std_type_text:
        blocks.append(TextBlock(text=t("notification.common.std_type").format(t=std_type_text)))
    # 错误信息经翻译映射统一口径（业务消息映射），避免技术细节直出
    blocks.append(
        TextBlock(text=t("notification.common.error").format(e=translate_error_message(data.get("error", ""))))
    )
    return NotificationMessage(
        title=t("notification.download.download_failed.title"),
        blocks=blocks,
        level="error",
        standard_number=std_no or None,
        standard_name=std_name or None,
        event_type="download_failed",
        link=_make_link(std_no) if std_no else None,
        icon="pi pi-download",
    )


# 下载开始：给用户「流程已启动」的即时反馈（含预期下载日期）。
def _build_download_started_message(data: dict) -> NotificationMessage:
    """下载开始事件构建器：告知用户标准文件开始自动下载。

    cron 处理器扫描到待下载收藏并调用 download_to_inbox 时触发，
    表明下载流程已进入执行阶段（区别于收藏时的排队阶段）。
    """
    std_no = data.get("standard_number", "")
    std_name = data.get("standard_name", "")
    blocks: list[NotificationBlock] = [
        TextBlock(text=t("notification.common.std_no").format(s=_std_label(std_no, std_name)))
    ]
    # 下载开始仅告知执行阶段，不承诺成功结果（成败由完成/失败事件分别表达）
    return NotificationMessage(
        title=t("notification.download.download_started.title"),
        blocks=blocks,
        level="info",
        standard_number=std_no or None,
        standard_name=std_name or None,
        event_type="download_started",
        link=_make_link(std_no) if std_no else None,
        icon="pi pi-download",
    )


# 单条下载完成：附落库路径与标准信息，便于用户直接定位文件。
def _build_download_complete_message(data: dict) -> NotificationMessage:
    """下载完成事件构建器：告知用户标准文件已下载并归档。

    文件落盘并进入标准库 file_index 后触发；local_path 为归档后
    的实际存储路径，便于用户直接定位文件。
    """
    std_no = data.get("standard_number", "")
    local_path = data.get("local_path", "")
    blocks: list[NotificationBlock] = []
    if std_no:
        blocks.append(TextBlock(text=t("notification.common.std_no").format(s=std_no)))
    std_name = data.get("standard_name", "")
    if std_name:
        blocks.append(TextBlock(text=t("notification.common.std_name").format(s=std_name)))
    std_type_text = _std_type_text(data.get("standard_type", ""))
    if std_type_text:
        blocks.append(TextBlock(text=t("notification.common.std_type").format(t=std_type_text)))
    # 文件已归档到标准库，附上实际路径便于用户直接定位
    if local_path:
        blocks.append(TextBlock(text=t("notification.download.download_complete.body.file_path").format(p=local_path)))
    return NotificationMessage(
        title=t("notification.download.download_complete.title"),
        blocks=blocks,
        level="info",
        standard_number=std_no or None,
        standard_name=std_name or None,
        event_type="download_complete",
        link=_make_link(std_no) if std_no else None,
        icon="pi pi-check-circle",
    )
