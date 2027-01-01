# 模块：项目/核心//_构建器_脚本
# 通知消息构建器(有效性检查)—原_，现为模块级纯函数

from pilotstd.i18n import t
from pilotstd.i18n.datetime_format import format_datetime

from ._builders_common import _std_label
from ._format_utils import is_abolished_status, translate_error_message
from ._redact import redact_secrets
from .blocks import (
    ListBlock,
    NotificationBlock,
    StatusChangeBlock,
    TextBlock,
)
from .channel import NotificationMessage

# 首次登记正文/列表最多展示的标准数（正文 ≤6 行：统计 1 + 明细 N + 耗时 ≤1）
_FIRST_REGISTERED_BODY_ITEMS = 4


def _make_link(standard_number: str | None) -> str | None:
    """根据标准号生成跳转链接。"""
    return f"/standards/{standard_number}" if standard_number else None


def _build_standard_status_changed_message(data: dict) -> NotificationMessage:
    """原 Mixin 方法，现为模块级纯函数。

    Step 1（v1.1）：standard_expired 已合并入本事件——is_expired=True 时
    沿用原"标准已废止"模板语义（error 级别 + 变更时间行），替代原独立事件。
    """
    std_no = data.get("standard_number", "")
    std_name = data.get("standard_name", "")
    old_status = data.get("old_status", "")
    new_status = data.get("new_status", "")
    is_expired = data.get("is_expired", False)
    blocks: list[NotificationBlock] = [
        StatusChangeBlock(label=_std_label(std_no, std_name), old_value=old_status, new_value=new_status)
    ]
    # 废止类通知用级别+红色图标，强调紧急性；并保留原标准废止事件的变更时间行
    if is_expired:
        title = t("notification.validity.standard_status_changed.title.expired")
        level = "error"
        icon = "pi pi-times-circle"
        if data.get("changed_at"):
            changed_text = format_datetime(data["changed_at"])
            blocks.append(TextBlock(text=t("notification.common.changed_at").format(t=changed_text)))
    else:
        title = t("notification.validity.standard_status_changed.title.normal")
        # 新状态为废止类时降级为警告级别（按数据口径判定，不得比较展示文案）
        level = "warning" if is_abolished_status(new_status) else "info"
        icon = "pi pi-refresh"
    new_standard = data.get("new_standard", "")
    if new_standard:
        text = t("notification.validity.standard_status_changed.body.new_standard").format(s=new_standard)
        new_standard_name = data.get("new_standard_name", "")
        if new_standard_name:
            text += f" {new_standard_name}"
        blocks.append(TextBlock(text=text))
    return NotificationMessage(
        title=title,
        blocks=blocks,
        level=level,
        standard_number=std_no,
        standard_name=data.get("standard_name") or None,
        event_type="standard_status_changed",
        link=_make_link(std_no),
        icon=icon,
        changed_at=data.get("changed_at", ""),
    )


def _build_standard_first_registered_message(data: dict) -> NotificationMessage:
    """首次登记消息（单条/批量两模式；2026-11-29 P1：正文带 counts + 前 4 条明细 + 耗时，≤6 行）。

    批量登记由 `_organize_notify.register_moved_standards` 汇总为 **1 条**（本批新登记列表）。
    正文行数：统计行 + 明细 ≤4 行 + 耗时行 ≤1 → 上限 6 行；列表块同样只展示前 4 条
    （`total=n` 让"共 N 条"仍可见，超长由渠道分段兜底）。
    """
    standards = data.get("standards", [])
    # 兼容旧版单条调用：无列表时用_/构造
    if not standards:
        std_no = data.get("standard_number", "")
        name = data.get("name", "")
        if std_no:
            standards = [{"number": std_no, "name": name}]
    n = len(standards)
    display = standards[:_FIRST_REGISTERED_BODY_ITEMS]
    blocks: list[NotificationBlock] = [
        TextBlock(text=t("notification.validity.standard_first_registered.body.count").format(n=n))
    ]
    if standards:
        blocks.append(
            ListBlock(
                title=t("notification.validity.standard_first_registered.body.list_header"),
                items=[{"number": s["number"], "name": s.get("name", "")} for s in display],
                total=n,
                detail_url=data.get("detail_url"),
            )
        )
    if data.get("elapsed_ms"):
        blocks.append(
            TextBlock(
                text=t("notification.validity.standard_first_registered.body.elapsed").format(ms=data["elapsed_ms"])
            )
        )
    body_lines = [t("notification.validity.standard_first_registered.body.count").format(n=n)]
    body_lines.extend(
        t("notification.aggregated.body.item").format(line=s["number"]) for s in display
    )
    if data.get("elapsed_ms"):
        body_lines.append(
            t("notification.validity.standard_first_registered.body.elapsed").format(ms=data["elapsed_ms"])
        )
    return NotificationMessage(
        title=t("notification.validity.standard_first_registered.title"),
        blocks=blocks,
        body="\n".join(body_lines),
        level="info",
        standard_number=data.get("standard_number"),
        event_type="standard_first_registered",
        link=_make_link(data.get("standard_number")),
        icon="pi pi-star",
    )


# __和_查询_保留函数定义但不再注册到__用户界面
# 原因：定时任务由新版通知管道处理后，不再通过旧版构建器生成桌面

# ── 批量检查/公告事件 ──


def _dedupe_change_details(change_detail: list[dict]) -> list[dict]:
    """按标准号去重变更明细，保留首次出现顺序（幂等）。

    为什么构建器也要去重：上游一轮检查理论上每个标准号只记录一次，但历史/并发/重放
    数据仍可能让同一标准出现两次；通知是最终展示层，**同一标准一行**是用户可读契约。
    """
    seen: set[str] = set()
    deduped: list[dict] = []
    for item in change_detail:
        standard = str(item.get("standard", "") or "")
        if standard and standard in seen:
            continue
        if standard:
            seen.add(standard)
        deduped.append(item)
    return deduped


def _detail_label(item: dict) -> str:
    """明细行前缀：`标准号 名称`；名称缺失时追加显式兜底文案，**不得只给裸编号**。"""
    line = str(item.get("standard", "") or "")
    name = str(item.get("name", "") or "")
    line += f" {name}" if name else t("notification.validity.validity_batch_report.body.name_missing")
    return line


def _build_validity_batch_report_message(data: dict) -> NotificationMessage:
    """原 Mixin 方法，现为模块级纯函数。

    模板：本轮检查数 → 本轮变更/失败统计 → 变更详情 → 失败详情（逐行 "• 标准号 名称 — 原因"）。
    适配器状态行按 I-01 结论暂不展示（正确数据源为 adapter_mgr.get_all_status()，
    键名 adapter_status，模板不含该行）。

    级别遵循 N-02 失败语义（2026-12-02 **本轮**修订）：`failed==0 → info`、部分失败
    `→ warning`、全部失败 `→ error`；**`changed>0` 不再升级为 warning**（"有变更"是正常
    结果，不是失败；生产 id=5368/5370 把正常状态变化误标 ⚠️ 警告即此缺陷）。
    变更明细按标准号去重并保留顺序，防止重复检查/重复记录导致同一标准出现两行。
    """
    count = data.get("count", 0) or 0
    changed = data.get("changed", 0) or 0
    failed = data.get("failed", 0) or 0
    # 中间进度通知已删除（本函数保留兼容分支：无实际数据时显示"开始"）
    if count == 0 and changed == 0 and failed == 0:
        return NotificationMessage(
            title=t("notification.validity.validity_batch_report.title.start"),
            blocks=[TextBlock(text=t("notification.validity.validity_batch_report.body.start"))],
            level="info",
            event_type="validity_batch_report",
            icon="pi pi-chart-bar",
        )
    blocks: list[NotificationBlock] = [
        TextBlock(text=t("notification.validity.validity_batch_report.body.total").format(n=count)),
        TextBlock(
            text=t("notification.validity.validity_batch_report.body.changed_failed").format(c=changed, f=failed)
        ),
    ]
    raw_change_detail = data.get("change_detail") or []
    change_detail = _dedupe_change_details(raw_change_detail)
    if change_detail:
        blocks.append(TextBlock(text=t("notification.validity.validity_batch_report.body.change_header")))
        lines = []
        for cd in change_detail:
            line = _detail_label(cd)
            reason = cd.get("reason", "")
            if reason:
                line += t("notification.validity.validity_batch_report.body.change_reason").format(r=reason)
            new_standard = cd.get("new_standard", "")
            if new_standard:
                line += t("notification.validity.validity_batch_report.body.replacement").format(s=new_standard)
                new_standard_name = cd.get("new_standard_name", "")
                if new_standard_name:
                    line += f" {new_standard_name}"
            lines.append(t("notification.validity.validity_batch_report.body.item").format(s=line))
        blocks.append(TextBlock(text="\n".join(lines)))
    failed_detail = data.get("failed_detail") or []
    if failed_detail:
        blocks.append(TextBlock(text=t("notification.validity.validity_batch_report.body.failed_header")))
        lines = []
        for fd in failed_detail:
            line = _detail_label(fd)
            error = (fd.get("error") or "")[:100]
            if error:
                line += t("notification.validity.validity_batch_report.body.failed_error").format(e=error)
            lines.append(t("notification.validity.validity_batch_report.body.item").format(s=line))
        blocks.append(TextBlock(text="\n".join(lines)))
    # N-02 失败语义：全失败为错误级 / 部分失败为警告级 / 无失败为信息级（变更数不参与级别判定）
    all_failed = count > 0 and failed >= count and changed == 0
    level = "error" if all_failed else ("warning" if failed > 0 else "info")
    title_key = (
        "notification.validity.validity_batch_report.title.failed"
        if failed > 0
        else "notification.validity.validity_batch_report.title"
    )
    return NotificationMessage(
        title=t(title_key).format(failed=failed),
        blocks=blocks,
        level=level,
        event_type="validity_batch_report",
        icon="pi pi-chart-bar",
    )


def _build_validity_round_summary_message(data: dict) -> NotificationMessage:
    """轮次汇总（4 段式：标题 + 统计行（，分隔）+ 变更明细（≤5 条截断））。"""
    round_num = data.get("round", 0)
    total_checks = data.get("total_checks", 0)
    total_changes = data.get("total_changes", 0)
    total_failures = data.get("total_failures", 0)
    change_list = data.get("change_list", [])
    stats = "，".join(
        [
            "{}：{}".format(t("notification.validity.validity_round_summary.body.round"), round_num),
            "{}：{}".format(t("notification.validity.validity_round_summary.body.total_checks"), total_checks),
            "{}：{}".format(t("notification.validity.validity_round_summary.body.total_changes"), total_changes),
            "{}：{}".format(t("notification.validity.validity_round_summary.body.total_failures"), total_failures),
        ]
    )
    blocks: list[NotificationBlock] = [TextBlock(text=stats)]
    if change_list:
        # 4 段式明细截断：最多展示 5 条，总数保留全量计数
        items = [{"detail": c} for c in change_list[:5]]
        blocks.append(
            ListBlock(
                title=t("notification.validity.validity_round_summary.body.list_header"),
                items=items,
                total=total_changes,
            )
        )
    title = t("notification.validity.validity_round_summary.title").format(round=round_num)
    return NotificationMessage(
        title=title,
        blocks=blocks,
        level="info",
        event_type="validity_round_summary",
        icon="pi pi-list",
    )


def _build_validity_standard_failed_message(data: dict) -> NotificationMessage:
    """原 Mixin 方法，现为模块级纯函数。"""
    std_no = data.get("standard_number", "")
    std_name = data.get("standard_name", "")
    blocks: list[NotificationBlock] = [
        TextBlock(text=t("notification.common.std_no").format(s=_std_label(std_no, std_name)))
    ]
    if data.get("error"):
        blocks.append(TextBlock(text=t("notification.common.error").format(e=redact_secrets(data["error"]))))
    return NotificationMessage(
        title=t("notification.validity.validity_standard_failed.title"),
        blocks=blocks,
        level="error",
        standard_number=std_no,
        standard_name=data.get("standard_name") or None,
        event_type="validity_standard_failed",
        link=_make_link(std_no),
        icon="pi pi-exclamation-circle",
    )


def _build_validity_system_failed_message(data: dict) -> NotificationMessage:
    """有效性检查系统级失败（P1 修复：字段错位 + 异常直出）。

    仅展示翻译后的用户可读错误；详细堆栈由发送点写入系统日志，
    构建器不记录日志、不渲染 traceback（单一职责）。
    """
    friendly_error = translate_error_message(data.get("error", ""))
    blocks: list[NotificationBlock] = [
        TextBlock(text=t("notification.common.error").format(e=friendly_error)),
        TextBlock(text=t("notification.validity.validity_system_failed.body.hint")),
    ]
    return NotificationMessage(
        title=t("notification.validity.validity_system_failed.title"),
        blocks=blocks,
        level="error",
        event_type="validity_system_failed",
        icon="pi pi-times",
    )
