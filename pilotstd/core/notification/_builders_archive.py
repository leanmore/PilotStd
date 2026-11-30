# 模块：项目/核心/通知/_归档构建器脚本
"""归档完成通知的构建器助手（`archive_complete`，从 `_builders_batch.py` 拆出守 G-049）。

**为什么单独成模块**：`_builders_batch.py` 已到 G-049 的 380 行上限，而"归档正文补
counts / 失败号 top3 / 耗时"（2026-11-29 通知颗粒度 P1）要继续长代码。把归档族
（失败明细 4 列表格 + 归档正文）独立成模块，既守住行数门禁，也让"归档通知长什么样"
只有一处定义。

**正文口径（≤6 行，Mp 风格纯文本）**：
1. 本批 {total} 个标准：成功 {success}，失败 {failed}，跳过（已存在）{skipped}
2. 失败标准号（前 3 条）：A、B、C（等 N 条）
3. 耗时：{seconds} 秒
4. 分类统计（国标：N 条，…）
5. 归档目录：…
"""

from __future__ import annotations

from pilotstd.i18n import t

from .blocks import ListBlock, TextBlock

# 失败明细的错误类型枚举 → i18n 键（**构建器侧先翻译再入块**）。
# 为什么在构建器侧翻译而不是渲染层：`error_type` 是**取值**（not_found/parse/…），
# 渲染层只负责把"字段名"翻译成列名（`renderer._LIST_FIELD_KEYS`）；取值不翻译就会把
# 内部枚举直接暴露给用户（渠道降级/G-040 场景同样要求中文可见文案）。
# 枚举口径（B1 裁定）：`not_found` / `parse` / `network` / `timeout` / `unknown`。
_ERROR_TYPE_KEYS: dict[str, str] = {
    "not_found": "notification.error_type.not_found",
    "parse": "notification.error_type.parse",
    "network": "notification.error_type.network",
    "timeout": "notification.error_type.timeout",
    "unknown": "notification.error_type.unknown",
}

# 正文里失败标准号最多列 3 条（P1 口径：失败明细 top N，保持正文 ≤6 行）
_FAILED_NUMBERS_TOP = 3


def build_failed_items_block(data: dict) -> "ListBlock | None":
    """把 payload 的 `failed_items` 渲染为 `ListBlock`；无明细时返回 None（调用方不追加块）。

    **按需求①原文口径分组计数**：「失败部分：按『失败类型 × 标准号 × 标准名 × **总数**』列明细」——
    因此这里先按 `(error_type, standard_number, standard_name)` **归并**，每组的条数作为"总数"列，
    而不是"一条失败一行"（后者在批量导入里会出现成百上千行，且同一组合重复出现）。
    `error_message` 不占列（需求只要 4 列）；它仍保留在 payload / 落库列里供排查，
    组内多条时取**首条**消息作为代表（同一组合的失败原因通常同类）。

    其他口径：
    · **不做行数截断**（`MAX_FAILED_ROWS` 作废）：条数由 payload 决定，超长交给渠道侧分段；
    · `total=len(items)` ＝ **失败条数总和**（不是组数），供"共 M 条失败"的口径使用。
    """
    items = data.get("failed_items") or []
    if not items:
        return None
    # 分组键 = (错误类型枚举, 标准号, 标准名)；值为 [条数, 首条消息]
    groups: dict[tuple[str, str, str], list] = {}
    for it in items:
        etype = str(it.get("error_type") or "unknown")
        key = (
            etype,
            str(it.get("standard_number") or "-"),
            str(it.get("standard_name") or "-"),
        )
        if key in groups:
            groups[key][0] += 1
        else:
            groups[key] = [1, str(it.get("error_message") or "-")[:120]]
    rows: list[dict[str, str]] = []
    # 稳定排序：失败条数多的组合在前（用户先看主要问题），同数量按类型/标准号字典序
    for (etype, std_no, std_name), (count, _msg) in sorted(
        groups.items(), key=lambda kv: (-kv[1][0], kv[0][0], kv[0][1])
    ):
        rows.append(
            {
                "standard_number": std_no,
                "standard_name": std_name,
                "error_type": t(_ERROR_TYPE_KEYS.get(etype, "notification.error_type.unknown")),
                "count": str(count),
            }
        )
    # `total` = **失败条数总和**（不是组数）：供"共 M 条失败"的口径；行数为组数（见 docstring）
    return ListBlock(title=t("notification.failed_items.title"), items=rows, total=len(items))


def build_archive_summary_line(data: dict) -> str:
    """归档统计行：本批总数 / 成功 / 失败 / 跳过（旧载荷无 `total` 时回退旧口径）。

    旧载荷（未同步升级的调用方/历史日志回放）只有 `count`；此时沿用
    "已归档 N 个文件" 原句，避免正文出现空白或 "None"。
    """
    total = int(data.get("total") or 0)
    if total <= 0:
        return t("notification.archive.archive_complete.body.count").format(n=data.get("count", 0))
    return t("notification.archive.archive_complete.body.summary").format(
        total=total,
        success=int(data.get("success", data.get("count", 0)) or 0),
        failed=int(data.get("failed") or 0),
        skipped=int(data.get("skipped_exists") or 0),
    )


def build_archive_failed_numbers_line(data: dict) -> str:
    """失败标准号 top3 行（无失败返回空串；构建器按"非空则加块"消费）。"""
    failed = int(data.get("failed") or 0)
    numbers = [
        str(it.get("standard_number") or "").strip()
        for it in (data.get("failed_items") or [])
        if isinstance(it, dict) and str(it.get("standard_number") or "").strip()
    ]
    if not failed or not numbers:
        return ""
    head = "、".join(numbers[:_FAILED_NUMBERS_TOP])
    line = t("notification.archive.archive_complete.body.failed_numbers").format(numbers=head)
    if failed > _FAILED_NUMBERS_TOP or len(numbers) > _FAILED_NUMBERS_TOP:
        line += t("notification.archive.archive_complete.body.and_more").format(
            n=max(failed, len(numbers)) - _FAILED_NUMBERS_TOP
        )
    return line


def build_archive_elapsed_line(data: dict) -> str:
    """耗时行（`elapsed_ms` 缺省/为 0 时返回空串）。"""
    elapsed_ms = int(data.get("elapsed_ms") or 0)
    if elapsed_ms <= 0:
        return ""
    seconds = round(elapsed_ms / 1000, 1)
    return t("notification.archive.archive_complete.body.elapsed").format(seconds=seconds)


def build_archive_complete_body(data: dict, category_stats: dict, directories: list[str]) -> str:
    """归档完成通知的日志正文（零搬移也必须有内容，不能只剩标题）。

    行数上限 6：统计行 / 失败号行 / 耗时行 / 分类行 / 目录行。
    """
    lines = [build_archive_summary_line(data)]
    # 旧载荷（无 total）时，跳过/失败信息仍按旧口径各占一行，保证信息不丢
    if not int(data.get("total") or 0):
        skipped = int(data.get("skipped_exists") or 0)
        failed = int(data.get("failed") or 0)
        if skipped > 0:
            lines.append(t("notification.archive.archive_complete.body.skipped").format(n=skipped))
        if failed > 0:
            lines.append(t("notification.archive.archive_complete.body.failed").format(n=failed))
    for extra in (build_archive_failed_numbers_line(data), build_archive_elapsed_line(data)):
        if extra:
            lines.append(extra)
    if category_stats:
        lines.append(
            "，".join(
                t("notification.archive.archive_complete.body.category_item").format(label=k, n=v)
                for k, v in category_stats.items()
            )
        )
    if directories:
        lines.append(
            t("notification.archive.archive_complete.body.dir_header") + " " + "，".join(directories)
        )
    return "\n".join(lines)


def build_archive_blocks(data: dict) -> list:
    """归档通知的结构块：统计行 +（失败号/耗时/分类行）+ 目录 + 失败明细表。

    与 `build_archive_complete_body` 同源口径（渠道渲染的内容 = 日志正文的语义）；
    失败明细表保留 4 列完整信息（正文只列标准号 top3，避免长消息）。
    """
    category_stats = data.get("category_stats") or {}
    directories = data.get("directories") or []
    blocks: list = [TextBlock(text=build_archive_summary_line(data))]
    for extra in (build_archive_failed_numbers_line(data), build_archive_elapsed_line(data)):
        if extra:
            blocks.append(TextBlock(text=extra))
    if category_stats:
        blocks.append(
            TextBlock(
                text="，".join(
                    t("notification.archive.archive_complete.body.category_item").format(label=k, n=v)
                    for k, v in category_stats.items()
                )
            )
        )
    if directories:
        blocks.append(TextBlock(text=t("notification.archive.archive_complete.body.dir_header")))
        blocks.append(
            TextBlock(
                text="\n".join(
                    t("notification.archive.archive_complete.body.dir_item").format(d=d)
                    for d in directories
                )
            )
        )
    failed_block = build_failed_items_block(data)
    if failed_block is not None:
        blocks.append(failed_block)
    return blocks

def build_archive_complete_title(data: dict) -> str:
    """归档完成标题（N-04）：带批次数量或单个对象，避免列表里 1242 行都叫"归档完成"。

    三档取值：单对象（`standard_number` 且 total<=1）→ 对象；有批次 → 本批数量
    （有失败时带失败数）；无批次（旧/零搬移载荷）→ 原固定标题兜底，保持可读。
    """
    total = int(data.get("total") or data.get("count") or 0)
    failed = int(data.get("failed") or 0)
    standard_number = str(data.get("standard_number") or "").strip()
    if standard_number and total <= 1:
        return t("notification.archive.archive_complete.title.with_object").format(
            obj=standard_number
        )
    if total > 0:
        if failed > 0:
            return t("notification.archive.archive_complete.title.with_failure").format(
                n=total, failed=failed
            )
        return t("notification.archive.archive_complete.title.with_count").format(n=total)
    return t("notification.archive.archive_complete.title")
