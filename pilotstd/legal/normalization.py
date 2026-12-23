"""flk 行数据与状态规范化：法规状态映射唯一口径的实现。"""

# 规范化约定：
# 一、官方状态码只映射到既有状态枚举的中文字面量，不新增字面量。
# 二、缺失状态记待确认、未知编码记未知，任何异常都不得落入现行。
# 三、生效日晚于今天的有效法规按即将实施处理，日期不可读时保守待确认。
# 四、标题先剥离搜索高亮标签并还原实体，避免把标记写入法规题名。
# 五、版本当前版只按官方文档标识与详情自身一致判定，不依赖搜索高亮字段。

from __future__ import annotations

import html
import json
import logging
import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from pilotstd.core.status import Status

from .models import LegalDocumentRecord, LegalVersionRecord

_logger = logging.getLogger(__name__)
FLK_SOURCE_SITE = "flk"
FLK_DETAIL_API = "https://flk.npc.gov.cn/law-search/search/flfgDetails"
_TAG_RE = re.compile(r"<[^>]+>")
_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def strip_highlight(value: Any) -> str:
    """去掉标题中的搜索高亮标签并还原 HTML 实体。"""
    if value is None:
        return ""
    return html.unescape(_TAG_RE.sub("", str(value))).strip()


_QUOTE_WS_RE = re.compile(r"\s+")


def normalize_quote_text(value: Any) -> str:
    """引文/快照共用空白规范化：只折叠空白，不删标点、不做字符级或模糊替换。"""
    text = str(value or "").replace("\u3000", " ").replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    return _QUOTE_WS_RE.sub(" ", text).strip()


def parse_flk_date(value: Any) -> str:
    """把 flk 的日期值转成 `YYYY-MM-DD`；空值/非法值返回空串（不猜测）。"""
    if value is None:
        return ""
    match = _DATE_RE.match(str(value).strip())
    # 只接受以 ISO 日期开头的文本，匹配失败回空，避免把描述性文本误当日期。
    if not match:
        return ""
    try:
        return date.fromisoformat(match.group(1)).isoformat()
    except ValueError:
        # 官方字段偶见非 ISO 文本；日期无法证明时留空，后续按缺日期保守处理。
        _logger.warning("flk date value is not a valid calendar date: %r", value)
        return ""


def map_flk_status(raw_status: Any, effective_date: str = "", today: date | None = None) -> str:
    """把 flk `sxx` 映射到 PilotStd `Status` 既有字面量。

    `sxx=3` 但生效日晚于今天时按"尚未生效"处理；`sxx` 缺失记待确认，
    未知编码记未知。任何缺失/异常都不得落入现行。
    """
    ref = today or date.today()
    if raw_status is None or str(raw_status).strip() == "":
        return Status.PENDING.value
    try:
        code = int(raw_status)
    except (TypeError, ValueError):  # 未知编码解析失败归未知，避免猜测现行
        return Status.UNKNOWN.value
    if code == 1:
        return Status.WITHDRAWN.value
    if code == 2:
        return Status.SUPERSEDED.value
    if code == 4:
        return Status.UPCOMING.value
    if code == 3:
        if effective_date:
            try:
                if date.fromisoformat(effective_date) > ref:
                    return Status.UPCOMING.value
            except ValueError:
                # 状态编码明确为有效但生效日不可读：不能证明已生效，降为待确认。
                return Status.PENDING.value
        return Status.ACTIVE.value
    return Status.UNKNOWN.value


def flk_detail_url(bbbs: str) -> str:
    """该法规在官方详情接口的地址（依据 URL 的可复核入口）。"""
    return f"{FLK_DETAIL_API}?bbbs={bbbs}"


def document_from_list_row(row: Mapping[str, Any], *, today: date | None = None) -> LegalDocumentRecord:
    """把 flk `/search/list` 的 `rows[]` 一条转成 `LegalDocumentRecord`。"""
    bbbs = str(row.get("bbbs") or "").strip()
    publish_date = parse_flk_date(row.get("gbrq"))
    effective_date = parse_flk_date(row.get("sxrq"))
    raw_status = row.get("sxx")
    raw_code = "" if raw_status is None else str(raw_status)
    return LegalDocumentRecord(
        source_site=FLK_SOURCE_SITE,
        source_doc_id=bbbs,
        title=strip_highlight(row.get("title")),
        doc_type=strip_highlight(row.get("flxz")),
        issuing_authority=strip_highlight(row.get("zdjgName")),
        publish_date=publish_date,
        effective_date=effective_date,
        validity_status=map_flk_status(raw_status, effective_date, today),
        raw_status_code=raw_code,
        source_url=flk_detail_url(bbbs),
        flfg_code_id=str(row.get("flfgCodeId") or ""),
        meta_json=json.dumps(dict(row), ensure_ascii=False, sort_keys=True, default=str),
    )


def versions_from_detail(
    detail: Mapping[str, Any], document_bbbs: str, *, today: date | None = None
) -> list[LegalVersionRecord]:
    """从详情 `lsyg[]` 提取历史版本清单。

    `lsyg` 在实测样本中包含当前版自身（bbbs 与详情一致）及旧版；自身
    用 `is_current=True` 标记（不依赖仅用于搜索高亮的字段）。若列表为空
    但详情本身有身份，至少登记当前版。
    """
    versions: list[LegalVersionRecord] = []
    seen: set[str] = set()
    effective_date = parse_flk_date(detail.get("sxrq"))
    raw_list = detail.get("lsyg") or []
    if isinstance(raw_list, list):
        for item in raw_list:
            if not isinstance(item, Mapping):
                continue
            key = str(item.get("bbbs") or "").strip()
            if not key:
                key = f"{strip_highlight(item.get('title'))}|{parse_flk_date(item.get('gbrq'))}"
            if key in seen:
                continue
            seen.add(key)
            is_current = key == document_bbbs
            versions.append(
                LegalVersionRecord(
                    version_key=key,
                    title=strip_highlight(item.get("title")),
                    publish_date=parse_flk_date(item.get("gbrq")),
                    source_doc_id=str(item.get("bbbs") or ""),
                    is_current=is_current,
                    status=(map_flk_status(detail.get("sxx"), effective_date, today) if is_current else ""),
                )
            )
    if document_bbbs not in seen and document_bbbs:
        versions.insert(
            0,
            LegalVersionRecord(
                version_key=document_bbbs,
                title=strip_highlight(detail.get("title")),
                publish_date=parse_flk_date(detail.get("gbrq")),
                source_doc_id=document_bbbs,
                is_current=True,
                status=map_flk_status(detail.get("sxx"), effective_date, today),
            ),
        )
    return versions
