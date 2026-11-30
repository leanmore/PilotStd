"""渲染器共享基座（T-41/3 从 `renderer.py` 拆出，守 G-010）。

**为什么单独成模块**：`renderer.py` 同时承载“共享基座（块渲染/分段/尺寸/标签）”与四家渠道渲染器，
体积越过 G-010 的 400 有效行警戒线；基座是**被多渠道复用**的部分，拆出后既降体积、又让渠道渲染器
只依赖基座（单向依赖，无循环）。

**导入方向**：`renderer.py`（外观）与各渠道渲染器模块都从这里取基座；本模块不反向依赖它们。
"""

from __future__ import annotations

import logging

from pilotstd.i18n import t

from .blocks import (
    KeyValueBlock,
    ListBlock,
    NotificationBlock,
    StatusChangeBlock,
    TextBlock,
)
from .channel import NotificationMessage

# 各渠道文本上限（T-41/3 从 `renderer.py` 迁入基座；主模块再导出以保持既有导入方兼容）
CHANNEL_TEXT_LIMITS: dict[str, tuple[int, str]] = {
    "telegram": (4096, "chars"),
    "wecom": (2048, "bytes"),
    "feishu": (4096, "chars"),
    "dingtalk": (4000, "chars"),
}

logger = logging.getLogger(__name__)

_LIST_FIELD_KEYS = {
    "number": "notification.renderer.field.number",
    "name": "notification.renderer.field.name",
    "status": "notification.renderer.field.status",
    "detail": "notification.renderer.field.detail",
    "path": "notification.renderer.field.path",
    "reason": "notification.renderer.field.reason",
    # 2026-10-05 通知聚合 B1：失败明细的 4 列（**必须登记**，否则渲染为「字段」占位——
    # `_field_label` 的兜底策略是绝不回退原始键名，见其 docstring）
    "standard_number": "notification.renderer.field.standard_number",
    "standard_name": "notification.renderer.field.standard_name",
    "error_type": "notification.renderer.field.error_type",
    "error_message": "notification.renderer.field.error_message",
    # 需求①的第四列＝"总数"（按 类型 × 标准号 × 标准名 归并后的条数）
    "count": "notification.renderer.field.count",
}

_SEGMENT_SUFFIX_KEY = "notification.segment.continued"

def _fallback_text() -> str:
    """渲染兜底占位文案（消息无结构块、无正文、无标题时用）。

    调用期取 t()：模块级常量会把语言固化在 import 时刻。
    """
    return t("notification.renderer.empty")

def _field_label(key: str) -> str:
    """把 ListBlock 条目的数据字段名翻译为可展示的表头/前缀文本。

    兜底：未登记或翻译缺失时返回通用占位「字段」（`_field_label_unknown`），
    **不回退为原始键名**——暴露 number/name 这类内部字段名正是本函数要消除的问题。
    """
    i18n_key = _LIST_FIELD_KEYS.get(key)
    if not i18n_key:
        return t("notification.renderer.field.unknown")
    resolved = t(i18n_key)
    # t() 缺键时 fail-loud 返回键本身；此处不能把键名当表头，故再兜一层
    if not resolved or resolved == i18n_key:
        return t("notification.renderer.field.unknown")
    return resolved

def _text_size(text: str, unit: str) -> int:
    """按渠道口径计算"文本长度"：字符数或 UTF-8 字节数（企微是字节口径）。"""
    return len(text.encode("utf-8")) if unit == "bytes" else len(text)

def split_for_channel(text: str, channel: str) -> list[str]:
    """把渲染后的文本按**渠道上限**切分为若干段（不丢信息；段间标「续 N/M」）。

    设计取舍（为什么这样切）：
    · **优先在换行处切**（参考 MoviePilot `telegram._split_plain_text` 的做法）：消息由"块/行"组成，
      在行间断开不会把一行拆成两半，用户看到的是完整条目；
      找不到换行（超长单行）才硬切，保证**每段都不超限**（宁可难看，不能超限被渠道拒收）。
    · **不做行数截断**（`MAX_FAILED_ROWS` 已作废）：条数由 payload 决定，长度由本函数负责。
    · 追加「续 N/M」只加在**第 2 段起**的末尾：不占用第 1 段的长度预算，且明确告知用户这是续段。
    · 若单段预算小于后缀本身（极端小上限），退化为"不加上限校验的硬切"会超限 ⇒ 此处直接返回原文本，
      由调用方按渠道错误处理（不静默丢弃信息）。
    """
    limit, unit = CHANNEL_TEXT_LIMITS.get(channel, (4096, "chars"))
    if _text_size(text, unit) <= limit:
        return [text]

    suffix_probe = _size_probe_suffix(limit, unit)
    budget = limit - _text_size(suffix_probe, unit)
    if budget <= 0:
        return [text]

    segments: list[str] = []
    remaining = text
    while remaining and _text_size(remaining, unit) > budget:
        cut = _find_cut(remaining, budget, unit)
        segments.append(remaining[:cut].rstrip("\n"))
        remaining = remaining[cut:].lstrip("\n")
    if remaining:
        segments.append(remaining)

    total = len(segments)
    if total > 1:
        # 「续 N/M」：第 2 段起标注，保证读者知道还有后续
        segments = [segments[0]] + [
            f"{seg}\n{suffix}" for seg, suffix in zip(segments[1:], _suffixes(total))
        ]
    return segments

def _size_probe_suffix(limit: int, unit: str) -> str:
    """预留后缀长度用的探针（取最长的「续 M/M」形态，避免最后一段超限）。"""
    probe = t(_SEGMENT_SUFFIX_KEY).format(n=99, total=99)
    del limit, unit  # 仅为签名对称，预留值由调用方按同一口径计算
    return probe

def _suffixes(total: int) -> list[str]:
    """生成第 2..M 段的后缀文案（i18n：notification.segment.continued）。"""
    return [t(_SEGMENT_SUFFIX_KEY).format(n=i, total=total) for i in range(2, total + 1)]

def _find_cut(text: str, budget: int, unit: str) -> int:
    """在 `budget` 内寻找切点：优先换行；否则硬切（返回字符下标）。"""
    if unit == "bytes":
        # 字节口径：逐字符累加，避免把多字节字符切坏
        used = 0
        best_newline = -1
        for idx, ch in enumerate(text):
            used += len(ch.encode("utf-8"))
            if used > budget:
                return best_newline if best_newline > 0 else max(idx, 1)
            if ch == "\n":
                best_newline = idx + 1
        return len(text)
    window = text[:budget]
    pos = window.rfind("\n")
    return pos + 1 if pos > 0 else max(budget, 1)

_LEVEL_PREFIX_KEYS = {
    "warning": "notification.renderer.level.warning",
    "error": "notification.renderer.level.error",
}


def level_prefix(level: str) -> str:
    """级别前缀（warning/error 才有；info 保持空白，避免所有消息都加噪声）。"""
    key = _LEVEL_PREFIX_KEYS.get((level or "").strip().lower())
    return t(key) if key else ""


# ── 正文（body）契约：不得以标题 / 级别前缀开头 ────────────────────────────────
# 背景（2026-11-30 生产审计，近 30 天 `notification_log`）：body 首行以 title 开头的条数
# `batch_summary` 1238、`security_alert` 253、`daily` 39、`task_result` 24、`anomaly_alert` 14、
# `favorite_created` 2、`scan_empty` 2。实例 `batch_query_summary` 的 body ==
# `⚠️ 警告\n标准查询完成\n\n查询完成，共 367 条结果`（级别前缀行 + 标题都进了 body）。
#
# 0.237.0 只修了「聚合单条摘要用 render() 含标题」与「企微 app 文本去重」两个**产生点**；
# 但 body 契约本身仍允许标题/级别前缀进入 body ⇒ 日志「内容摘要」列重复、markdown 渠道重复、
# 历史脏数据继续被补发。本批把契约收敛到**唯一出口 `ensure_body`**：构建/发送/落库三处都过闸，
# 不要求 30+ 个构建器各自记得"别把标题写进正文"。
_TITLE_ONLY_FALLBACK_KEY = "notification.body.title_only_fallback"


def plain_heading(line: str) -> str:
    """去掉 markdown 标题 / 粗体 / 斜体装饰后的行文本（只用于「这行是不是标题」判定）。

    与渲染器标题形态对齐：`MarkdownRenderer._render_title` 输出 `## {title}`，
    Telegram 的标题渲染是 `*{title}*`（转义后）；`**` 先于 `*` 匹配，避免把 `**x**`
    剥成 `*x*`（那样会漏判）。
    """
    text = str(line or "").strip()
    if text.startswith("#"):
        text = text.lstrip("#").strip()
    for mark in ("**", "*"):
        if len(text) > 2 * len(mark) and text.startswith(mark) and text.endswith(mark):
            return text[len(mark) : -len(mark)].strip()
    return text


def strip_duplicate_lead(body: str, title: str, prefix: str) -> str:
    """剥掉正文首部与标题 / 级别前缀重复的行，并删除整行级别前缀。

    口径（为什么这样判）：
    · **可连续多行**：生产形态是 `⚠️ 警告` + `标题` + 空行 + `## 标题`，逐行剥离直到业务内容；
    · **标题按 `plain_heading()` 归一化比较**：`## 标题` / `# 标题` / `**标题**` / `*标题*`
      都是渲染器的标题等价形式；
    · **只剥整行相同的内容**，不做子串匹配——标题是正文前缀（如标题「扫描完成」、正文首行
      「扫描完成，共 3 个文件」）时必须保留，否则会吞掉业务正文；
    · 级别前缀行（`level_prefix()`）**行首、行中一律删除**：级别由渲染层在标题之后补且只补
      一次（0.237.0 真机裁定），body 里再留一份会在纯文本/markdown 路径显示两遍。
    """
    norm_title = plain_heading(title) if title else ""
    lines = str(body or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start = 0
    while start < len(lines):
        current = lines[start].strip()
        if not current:
            start += 1
            continue
        if norm_title and plain_heading(current) == norm_title:
            start += 1
            continue
        if prefix and current == prefix:
            start += 1
            continue
        break
    kept = [line for line in lines[start:] if not (prefix and line.strip() == prefix)]
    return "\n".join(kept).strip()


def detail_link_line(message: NotificationMessage) -> str:
    """详情链接行（`message.link` 非空时）；渲染层统一追加，避免四渠道各写一套。

    **D2 注意**：该行拼接发生在**逐块转义之后**，故只适用于"正文无需转义"的渠道
    （`MarkdownRenderer`/飞书/钉钉/桌面）。Telegram 走 `BlockRenderer._render_detail_line()`
    钩子做 MarkdownV2 合法转义，避免裸 URL 里的保留字符让整条消息 400 丢失。
    """
    link = str(getattr(message, "link", "") or "").strip()
    if not link:
        return ""
    return f"{t('notification.renderer.detail')}：{link}"


class BlockRenderer:
    """Block 渲染器基类——将结构化 Block 列表渲染为纯文本。

    子类实现: _render_text, _render_key_value, _render_status_change, _render_list。
    可选覆盖: _escape 渠道转义, _render_title 标题, _block_separator 块分隔符。
    """

    # ──公开接口──

    def render(self, message: NotificationMessage) -> str:
        """将通知消息渲染为渠道文本。

        消息若带结构块则逐块渲染；
        若仅有正文则回退为纯文本输出。

        最终兜底：任何路径下渲染结果都不为空字符串——
        空结果回退标题，标题也空则使用固定占位文案。
        """
        blocks: list[NotificationBlock] = getattr(message, "blocks", [])
        if not blocks:
            # 回退：降级为纯文本（各渠道可覆盖钩子做转义/补标题）
            text = self._render_plain_text(message)
        else:
            parts: list[str] = []
            title_part = self._render_title(message.title)
            if title_part:
                parts.append(title_part)

            for block in blocks:
                rendered = self._render_block(block)
                if rendered:
                    parts.append(rendered)

            text = self._block_separator().join(parts)

        # 最终防线：永不返回空字符串（聚合消息 blocks 丢失等历史缺陷的兜底）
        text = text.strip()
        if not text:
            text = message.title or _fallback_text()
        # D-2 缺口③：级别前缀（warning/error）——企微/Telegram/桌面此前完全看不出紧急度
        # D-2 缺口②：详情链接——此前四渠道都不渲染 message.link
        # **D2 修复**：两段 meta 改走**可覆盖钩子**——它们在逐块转义**之后**拼接，
        # 需要转义的渠道（MarkdownV2）必须能接管，否则裸 URL 会让整条消息被渠道拒收。
        prefix = self._render_level_line(getattr(message, "level", ""))
        link_line = self._render_detail_line(str(getattr(message, "link", "") or "").strip())
        if prefix:
            text = f"{prefix}\n{text}"
        if link_line:
            text = f"{text}\n\n{link_line}"
        return text

    def _render_plain_text(self, message: NotificationMessage) -> str:
        """无结构块时的纯文本兜底；默认**逐字**返回正文（不转义、不加标题）。

        渠道可覆盖：如 Telegram 需做 MarkdownV2 转义并补标题。
        """
        return message.body if message.body else ""

    # ── 渲染调度 ──

    def _render_block(self, block: NotificationBlock) -> str:
        """按类型分发渲染。"""
        if isinstance(block, TextBlock):
            return self._render_text(block)
        if isinstance(block, KeyValueBlock):
            return self._render_key_value(block)
        if isinstance(block, StatusChangeBlock):
            return self._render_status_change(block)
        if isinstance(block, ListBlock):
            return self._render_list(block)
        return str(block)

    # ── 子类需实现的方法 ──

    def _render_text(self, block: TextBlock) -> str:
        """渲染纯文本块。"""
        return self._escape(block.text)

    def _render_key_value(self, block: KeyValueBlock) -> str:
        """渲染键值对块，默认格式 'key: value'。"""
        return f"{self._escape(block.key)}: {self._escape(block.value)}"

    def _render_status_change(self, block: StatusChangeBlock) -> str:
        """渲染状态变更块，默认格式 'label: old → new'。"""
        return f"{self._escape(block.label)}: {self._escape(block.old_value)} → {self._escape(block.new_value)}"

    def _render_list(self, block: ListBlock) -> str:
        """渲染列表块——标题 + 逐行条目的默认格式。"""
        total = block.total if block.total is not None else len(block.items)
        lines: list[str] = [
            f"{self._escape(block.title)}{t('notification.renderer.list_count').format(total=total)}"
        ]

        for item in block.items:
            parts: list[str] = []
            for key, value in item.items():
                # 字段名经 i18n 翻译（原实现直接暴露 number: 这类数据键）
                parts.append(f"{_field_label(key)}: {value}")
            lines.append("  - " + " | ".join(self._escape(p) for p in parts))

        if block.detail_url:
            lines.append(self._escape(block.detail_url))

        return "\n".join(lines)

    # ── 可选覆盖的方法 ──

    def _render_title(self, title: str) -> str:
        """渲染消息标题。"""
        return self._escape(title) if title else ""

    def _block_separator(self) -> str:
        """Block 之间的分隔符。"""
        return "\n\n"

    def _render_level_line(self, level: str) -> str:
        """级别前缀行（warning/error 才有）；渠道可覆盖做转义。

        默认实现与 `level_prefix()` 等价：无 Markdown 约束的渠道（企微/飞书/钉钉/桌面）
        保持既有输出；Telegram 覆盖后对前缀做 MarkdownV2 转义（当前文案无保留字符，
        但翻译可扩充 ⇒ 由渠道自行兜底，避免"基座替所有渠道假设无需转义"）。
        """
        return level_prefix(level)

    def _render_detail_line(self, link: str) -> str:
        """详情链接段（`link` 非空时）；渠道可覆盖做转义/语法化。

        默认返回「详情：URL」纯文本（`MarkdownRenderer`/桌面等渠道的既有形态）。
        调用点在**块渲染之后**，故需要转义的渠道必须覆盖本方法（D2：Telegram 的
        MarkdownV2 裸 URL 会导致整条消息解析失败）。
        """
        if not link:
            return ""
        return f"{t('notification.renderer.detail')}：{link}"

    def _escape(self, text: str) -> str:
        """转义渠道特殊字符。基类默认不做转义，子类按需覆盖。"""
        return text


# ── 纯文本正文（body）统一生成 ───────────────────────────────────────────────
# 背景（2026-11-29 生产审计）：`notification_log` 近 7 天实测 10 类高价值事件 `body=''`
# （announce_fetch_summary 16/16、announcement_fetch_complete 16/16、scan_empty 14/14、
# scan_complete 2/2、auto_backup 2/2 …），原因是构建器把细节放在 blocks，而
# 「通知日志 / 导出 / 仅正文的渠道」读的是 `NotificationMessage.body` ⇒ 用户只看到标题。
#
# 用户裁定（2026-11-29，见 docs/reference/notification-user-guide.md「颗粒度 vs 防打扰」）：
# **颗粒度＝正文信息量**，每条高价值通知的 body 必须带「对象 + 计数 + 结果/失败原因 +
# 时间窗口」等可操作信息；长列表由 blocks/渠道分段兜底，body 只给「摘要 + 前几条明细」，
# 上限 6 行 / 2000 字符（避免日志列与 body-fallback 渠道被超长文本撑爆）。
#
# 实现口径：在**构建出口**（`manager._build_message`）与**落库出口**（`NotificationOps.log`）
# 统一兜底，而不是让 30+ 个构建器各写一遍——类内潜在同类一次覆盖（G-013 的"同类复核"）。
MAX_BODY_LINES = 6
MAX_BODY_CHARS = 2000
# body 里列表块最多展示的条目数：完整明细仍由 blocks 承载（渠道分段不丢信息）。
_BODY_LIST_ITEMS = 4


class _BodyRenderer(BlockRenderer):
    """只把结构块渲染成纯文本：不含标题/级别/链接，列表块只取前 N 条。"""

    def _render_title(self, title: str) -> str:
        return ""

    def _render_level_line(self, level: str) -> str:
        return ""

    def _render_detail_line(self, link: str) -> str:
        return ""

    def _render_list(self, block: ListBlock) -> str:
        """列表块只渲染前 N 条（body 是摘要，完整明细仍由 blocks/渠道承载）。"""
        total = block.total if block.total is not None else len(block.items)
        lines: list[str] = [
            f"{block.title}{t('notification.renderer.list_count').format(total=total)}"
        ]
        for item in block.items[:_BODY_LIST_ITEMS]:
            parts = [f"{_field_label(key)}: {value}" for key, value in item.items()]
            lines.append("  - " + " | ".join(parts))
        return "\n".join(lines)


def truncate_body(
    text: str, max_lines: int = MAX_BODY_LINES, max_chars: int = MAX_BODY_CHARS
) -> str:
    """把正文收敛到「≤ max_lines 行 / ≤ max_chars 字符」。

    行数超限时保留前 N-1 行并追加「另有 N 行明细」提示行（i18n
    `notification.body.truncated`），**不静默丢信息**：完整内容仍在 blocks/渠道消息里，
    日志侧也能从原始事件数据追溯。**空白行一律剔除**：body 是日志/摘要用的紧凑正文，
    blocks 渲染时块间用空行分段，若把空行计入 6 行预算，真正的明细行会被挤掉
    （实测 announcement_fetch_complete 会丢掉新增公告标题）。
    """
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in raw.split("\n") if line.strip()]
    if len(lines) > max_lines:
        omitted = len(lines) - (max_lines - 1)
        lines = lines[: max_lines - 1] + [
            t("notification.body.truncated").format(n=omitted)
        ]
    body = "\n".join(lines)
    if len(body) > max_chars:
        body = body[: max_chars - 1].rstrip() + "…"
    return body


def text_body(message: NotificationMessage) -> str:
    """从结构块生成纯文本正文（≤6 行）；无块时回退标题，**永不返回空串**。"""
    blocks = getattr(message, "blocks", None) or []
    text = ""
    if blocks:
        text = _BodyRenderer().render(message).strip()
    if not text:
        text = str(getattr(message, "title", "") or "").strip() or _fallback_text()
    return truncate_body(text)


def ensure_body(message: NotificationMessage) -> NotificationMessage:
    """保证 `message.body` 非空、满足上限，且**不以标题 / 级别前缀开头**（统一正文契约）。

    调用点（三处统一出口，任何路径都过同一道闸）：
    ① 构建出口 `manager._build_message`；② 发送出口 `_dispatcher.send_now`
    （聚合摘要/静默补发/重试等绕过构建出口的消息也覆盖）；③ 落库出口 `NotificationOps.log`。

    构建器已显式设置 body 时**保留其业务口径**，只做契约剥离与长度收敛；剥离见
    `strip_duplicate_lead()`。剥净后为空（body 只有标题/级别前缀）时用标题之外的兜底文案，
    **绝不为空、绝不回退成标题**（否则日志「内容摘要」列仍会重复标题）。
    """
    body = str(getattr(message, "body", "") or "").strip()
    if not body:
        body = text_body(message)
    title = str(getattr(message, "title", "") or "").strip()
    prefix = level_prefix(str(getattr(message, "level", "") or ""))
    before = body
    body = strip_duplicate_lead(body, title, prefix)
    if not body:
        body = t(_TITLE_ONLY_FALLBACK_KEY)
        if not body or body == _TITLE_ONLY_FALLBACK_KEY:
            body = _fallback_text()
        logger.debug("通知正文仅含标题/级别前缀，已回退兜底文案")  # i18n-allow: 内部排查日志
    elif body != before:
        logger.debug("通知正文剥离重复标题/级别前缀")  # i18n-allow: 内部排查日志
    message.body = truncate_body(body)
    return message
