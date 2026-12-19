# 模块：监控/库根归位—900 文件分目录规则（0.274.21，P2-17）
"""库根 900 文件归位的确定性规则（只按文件名/大小，不读内容、不查库）。

规则顺序即优先级：
1. 0 字节 → `_quarantine/retention/<日期>/`（retire）；
2. `45000CV*` 或 `.dwg` → `工程资料/图纸/`；
3. 图集号/文件名含“图集” → `标准图集/`；
4. 3503/3543 等交工表格编号 → `工程资料/`；
5. 征求意见稿/修订稿/报送稿/反馈意见 → `征求意见稿/`；
6. 吊车性能/性能表 → `吊车性能/`；
7. 其余可解析标准仍走 `get_folder_name()`（由 root_relocation）；解析失败但扩展名属
   资料扩展名的进入 `参考资料/`。
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

from pilotstd.organizer.industry_lookup import get_folder_name

#: 归位时视为“资料扩展名”的集合（用于解析失败回落 参考资料）
REFERENCE_EXTENSIONS = frozenset({".pdf", ".doc", ".docx", ".wps", ".xlsx", ".txt"})
RETIRE_FOLDER = "_quarantine/retention"
ATLAS_RE = re.compile(r"^(?:\d{2}[A-Za-z]{1,3}\d{3}|[A-Za-z]{1,2}\d{3}(?:-\d+)?)(?!\d)")
FORM_PREFIX_RE = re.compile(r"^(?:3503-|3543-)")
FORM_SHT_RE = re.compile(r"^SHT\s*(?:3503|3543)")
FORM_3903_RE = re.compile(r"^表SHT\s*3903")  # i18n-allow: 业务文件名关键词
APPENDIX_RE = re.compile(r"^附录[A-G]")  # i18n-allow: 业务文件名关键词
DRAFT_MARKERS = ("征求意见稿", "送审稿", "报送稿", "修订稿", "修订草案", "反馈意见")  # i18n-allow: 业务文件名关键词


def classify_root_file(name: str, size: int) -> tuple[str, str]:
    """返回 (目标相对目录, 动作)；不命中特殊规则返回 ("", "")。

    动作：`move` = 普通归位；`retire` = 0 字节文件移入隔离区并标记索引 missing。
    """
    # 规则按“最具体 → 最宽泛”排列；先命中的规则决定去向
    stem, ext = os.path.splitext(name)
    ext = ext.lower()
    if size == 0:
        return RETIRE_FOLDER, "retire"
    if name.startswith("45000CV") or ext == ".dwg":
        return "工程资料/图纸", "move"  # i18n-allow: 业务目录名（数据值）
    if "图集" in stem or ATLAS_RE.match(stem):  # i18n-allow: 业务目录名（数据值）
        return "标准图集", "move"  # i18n-allow: 业务目录名（数据值）
    if (
        FORM_PREFIX_RE.match(stem)
        or FORM_SHT_RE.match(stem)
        or FORM_3903_RE.match(stem)
        or APPENDIX_RE.match(stem)
    ):
        return "工程资料", "move"  # i18n-allow: 业务目录名（数据值）
    if any(marker in stem for marker in DRAFT_MARKERS):
        return "征求意见稿", "move"  # i18n-allow: 业务目录名（数据值）
    if "吊车性能" in stem or "性能表" in stem:  # i18n-allow: 业务目录名（数据值）
        return "吊车性能", "move"  # i18n-allow: 业务目录名（数据值）
    return "", ""


def is_reference_file(name: str) -> bool:
    """解析失败的文件是否按资料扩展名落到 参考资料（`readme.md` 等不支持扩展名不算）。"""
    return os.path.splitext(name)[1].lower() in REFERENCE_EXTENSIONS


def resolve_root_entry(
    name: str,
    size: int,
    *,
    base: Path,
    parser: object,
    excluded: bool,
    drawing_number: bool,
) -> tuple[str, str, str]:
    """归位决策：返回 (目标目录, 动作, 原因码)；原因码空串表示可执行。

    原因码：`exclude_pattern` / `parse_misclass` / `parse_failed` / `target_dir_missing`。
    `parser` 只在对特殊规则/排除词/图号都不命中时调用，避免无谓解析。
    """
    # 先跑确定性特殊规则（0 字节/图号/图集/表格/过程稿/吊车）
    folder, action = classify_root_file(name, size)
    if folder:
        if action == "retire":
            folder = f"{folder}/{datetime.now().strftime('%Y%m%d')}"
            return folder, action, ""  # 隔离区日期目录在 apply 时创建
        return folder, action, "" if (base / folder).is_dir() else "target_dir_missing"
    # 没有确定性规则的排除词资料仍按旧口径跳过
    if excluded:
        return "", "", "exclude_pattern"
    if drawing_number:
        return "", "", "parse_misclass"
    parsed_folder = parse_folder(parser, name)
    if parsed_folder is None:
        # 解析不出目标目录时只有参考资料扩展名才按资料移入“参考资料”，其它名称没有安全去处，不猜目录。
        # 后者标 parse_failed 归 undecidable、留在库根，避免把可能是标准或命名异常的文件误归档；需人工或后续处理。
        if not is_reference_file(name):
            return "", "", "parse_failed"
        folder, action = "参考资料", "move"  # i18n-allow: 业务目录名（数据值）
    else:
        folder, action = parsed_folder, "move"
    return folder, action, "" if (base / folder).is_dir() else "target_dir_missing"


def parse_folder(parser: object, name: str) -> str | None:
    """解析标准号并映射分类目录；解析失败返回 None。"""
    parsed = parser.parse(name)  # type: ignore[attr-defined]
    return get_folder_name(parsed.logical_code) if parsed is not None else None


def pick_root_ledger(
    source: str,
    file_rows: dict[str, dict],
    doc_rows: dict[str, dict],
    std_rows: dict[str, dict],
) -> dict | None:
    """选登记：标准侧优先 file_index + standards；否则 doc_index。"""
    row = file_rows.get(source)
    if row is not None:
        std = std_rows.get(source)
        return {
            "ledger": "file_index",
            "row_id": int(row["id"]),
            "standard_id": int(std["id"]) if std else 0,
        }
    doc = doc_rows.get(source)
    if doc is not None:
        return {"ledger": "doc_index", "row_id": int(doc["id"]), "standard_id": 0}
    return None


__all__ = [
    "classify_root_file",
    "is_reference_file",
    "parse_folder",
    "pick_root_ledger",
    "resolve_root_entry",
]
