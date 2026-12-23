"""国家市场监督管理总局来源适配器：官方规章栏目、行政规范性文件列表/详情/正文。"""

# Task 0 实测（2026-12-23）：
# 一、列表由官方 CMS unit API 返回 HTML；规章三分栏 + 行政规范性文件共四个栏目。
# 二、每栏精确 count、pageNo/pageSize 分页（pageSize=50 可用）；不依赖 cursor/未知 total。
# 三、详情为官方静态 HTML（gfxwjcontent 或规章正文段落），含 PubDate/文号/附件链接。
# 四、无机器可读现行状态：默认 validity=PENDING；不因页面仍在或发布日期推断现行。
# 五、正文以官方详情 HTML 段落为准；附件链接留 meta，不绕过验证码/登录。

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date
from typing import Any, Mapping
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup

from pilotstd.core.status import Status

from ..docx_clauses import clauses_text_hash, parse_text_clauses
from ..models import LegalDocumentRecord, ParsedClause
from ..repository import (
    mark_detail_at,
    replace_clauses,
    update_document_content,
    upsert_document,
    upsert_validity,
)
from .base import SourceError, SourcePage, SourceResult
from .http import SourceHttp
from .samr_local import collect_local

logger = logging.getLogger(__name__)

SAMR_ORIGIN = "https://www.samr.gov.cn"
SAMR_UNIT_API = f"{SAMR_ORIGIN}/api-gateway/jpaas-publish-server/front/page/build/unit"
SAMR_WEB_ID = "29e9522dc89d4e088a953d8cede72f4c"
SAMR_TPL_SET_ID = "5c30fb89ae5e48b9aefe3cdf49853830"

# 实测 pageId；每个栏目是独立 source_site，避免跨栏目游标混用。
SAMR_COLUMNS: dict[str, dict[str, str]] = {
    "samr_gz_zjh": {
        "page_id": "2d373319375346bcac7595202c75f9f8",
        "label": "总局组建后制定",  # i18n-allow: 官方栏目名称（来源事实标签）
        "kind": "rules",
        "referer": f"{SAMR_ORIGIN}/zw/zfxxgk/zc/gz/zjh/index.html",
    },
    "samr_gz_zjq": {
        "page_id": "8e50033366ea45da85de522ae76ac53b",
        "label": "总局组建前制定",  # i18n-allow: 官方栏目名称（来源事实标签）
        "kind": "rules",
        "referer": f"{SAMR_ORIGIN}/zw/zfxxgk/zc/gz/zjq/index.html",
    },
    "samr_gz_lhzd": {
        "page_id": "e43c3cf1470a4fa194ebaa6404382c5d",
        "label": "参与联合制定",  # i18n-allow: 官方栏目名称（来源事实标签）
        "kind": "rules",
        "referer": f"{SAMR_ORIGIN}/zw/zfxxgk/zc/gz/lhzd/index.html",
    },
    "samr_normative": {
        "page_id": "36b81d9f762e4de98b08284a80d473cc",
        "label": "行政规范性文件",  # i18n-allow: 官方栏目名称（来源事实标签）
        "kind": "normative",
        "referer": f"{SAMR_ORIGIN}/zw/zfxxgk/zc/xzgfxwj/index.html",
    },
}

_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_EFFECTIVE_RE = re.compile(
    r"自\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日起施行"  # i18n-allow: 中文法规施行日期语法正则，不是界面文案
)


class SamrAdapter:
    """SAMR 单栏目适配器；一个实例只负责一个 source_site（一个官方栏目）。"""

    supports_date_window = True

    def __init__(self, source_site: str, http: SourceHttp) -> None:
        """按官方栏目配置绑定 adapter；未知 source_site 直接拒绝。"""
        if source_site not in SAMR_COLUMNS:
            raise ValueError(f"unknown samr source: {source_site}")
        cfg = SAMR_COLUMNS[source_site]
        self.source_site = source_site
        self.display_name = f"国家市场监督管理总局·{cfg['label']}"  # i18n-allow: 来源展示标签
        self.kind = cfg["kind"]
        self._page_id = cfg["page_id"]
        self._label = cfg["label"]
        self._referer = cfg["referer"]
        self._http = http
        self._db = http.db

    def close(self) -> None:
        """关闭来源专用 HTTP 客户端。"""
        self._http.close()

    def _unit_params(self, page_num: int, page_size: int) -> dict[str, str]:
        """构造官方 CMS unit API 的 query；pageSize 上限由服务端约定 50。"""
        param = json.dumps(
            {"pageNo": page_num, "pageSize": page_size, "search": "{}"},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return {
            "parseType": "bulidstatic",
            "webId": SAMR_WEB_ID,
            "tplSetId": SAMR_TPL_SET_ID,
            "pageType": "column",
            "tagId": "当前内容",  # i18n-allow: 官方 CMS 栏目标签
            "editType": "null",
            "pageId": self._page_id,
            "paramJson": param,
        }

    def fetch_page(self, *, page_num: int, page_size: int, run: Mapping[str, Any] | None = None) -> SourcePage:
        """拉取官方 CMS 一页 HTML 并规范化为行；total 取官方 count。"""
        if page_num < 1 or page_size < 1:
            raise SourceError("page_num/page_size must be positive")
        # 实测 CMS 单页上限 50；无论调用方给多大，都按来源契约收口并回传真实分页。
        response = self._http.request(
            "GET",
            SAMR_UNIT_API,
            params=self._unit_params(page_num, min(int(page_size), 50)),
            headers={"Referer": self._referer},
            fetch_mode="list",
        )
        try:
            payload = response.json()
            html = payload["data"]["html"]
        except (ValueError, KeyError, TypeError) as exc:
            # 官方 CMS 壳结构变化必须显式失败，不能把空页当来源已抓完。
            raise SourceError(f"samr list payload invalid: {type(exc).__name__}") from exc
        soup = BeautifulSoup(html, "lxml")
        # 分页节点缺失/计数不可解析都当结构异常；否则会把来源截断误报成完整。
        pagination = soup.find("div", class_="pagination")
        if pagination is None:
            raise SourceError("samr list pagination missing")
        try:
            total = int(str(pagination.get("count") or "0"))
        except ValueError as exc:
            raise SourceError("samr list count invalid") from exc
        rows: list[dict[str, Any]] = []
        # 逐条解析列表项：标题与详情 URL 必填；文号/附件作为事实字段保留。
        for div in soup.select("div.gzbt"):
            anchor = div.find("a", href=True)
            if anchor is None:
                continue
            href = str(anchor.get("href") or "")
            title = anchor.get_text(" ", strip=True)
            if not href or not title:
                continue
            article = self._article_id(href)
            ul = div.find_parent("ul")
            gzzy = ul.find("div", class_="gzzy") if ul is not None else None
            doc_no = gzzy.get_text(" ", strip=True) if gzzy is not None else ""
            attachments = self._attachments(ul) if ul is not None else []
            rows.append(
                {
                    "source_doc_id": article,
                    "title": title,
                    "url": urljoin(SAMR_ORIGIN, href),
                    "doc_no": doc_no,
                    "kind": self.kind,
                    "column_key": self.source_site,
                    "column_label": self._label,
                    "attachments": attachments,
                }
            )
        has_more = bool(rows) and page_num * min(int(page_size), 50) < total
        return SourcePage(rows=tuple(rows), total=total, has_more=has_more)

    @staticmethod
    def _article_id(href: str) -> str:
        """从官方文章路径取稳定 ID（art_<hex>）；无 ID 时用路径哈希，绝不用标题。"""
        match = re.search(r"(art_[0-9a-fA-F]+)\.html", href)
        if match:
            return match.group(1)
        # 仅作路径稳定标识、非安全摘要；显式 usedforsecurity=False 避免 Bandit 误判 HIGH，不改变摘要值。
        return "path_" + hashlib.sha1(href.encode("utf-8"), usedforsecurity=False).hexdigest()[:24]

    @staticmethod
    def _attachments(scope: Any) -> list[dict[str, str]]:
        """从列表/详情 DOM 提取官方文字版/pdf 附件链接（仅留 URL 与标签）。"""
        result: list[dict[str, str]] = []
        # 只认官方下载链接文案；不把普通导航链接当附件，也不下载附件绕过正文。
        if scope is None:
            return result
        for anchor in scope.select("a[href]"):
            label = anchor.get_text(" ", strip=True)
            if (
                "下载" not in label  # i18n-allow: 官方附件链接文案
                and "pdf" not in label.lower()
                and "文字版" not in label  # i18n-allow: 官方附件链接文案
            ):
                continue
            href = str(anchor.get("href") or "")
            if not href:
                continue
            url = urljoin(SAMR_ORIGIN, href)
            filename = ""
            try:
                filename = (parse_qs(urlparse(url).query).get("fileName") or [""])[0]
            except ValueError:
                # 附件 query 只用于留档文件名；解析失败时保留空值，避免拖垮正文采集。
                filename = ""
            result.append({"label": label, "url": url, "filename": filename})
        return result

    def _detail(self, url: str) -> tuple[BeautifulSoup, bytes]:
        response = self._http.request("GET", url, headers={"Referer": self._referer}, fetch_mode="detail")
        return BeautifulSoup(response.text, "lxml"), response.content

    @staticmethod
    def _meta(soup: BeautifulSoup) -> dict[str, str]:
        """读取详情页 meta[name] 事实字段（PubDate/ArticleTitle 等）。"""
        meta: dict[str, str] = {}
        for tag in soup.find_all("meta"):
            name = tag.get("name")
            if name:
                meta[str(name)] = str(tag.get("content") or "")
        return meta

    def _content_lines(self, soup: BeautifulSoup) -> list[str]:
        """取官方详情正文段落；规章在 gztz 后的同容器段落，规范性文件在 gfxwjcontent。"""
        lines: list[str] = []
        # 两个栏目的正文容器不同；这里按 Task 0 实测逐个限定，避免把页脚/导航混进条款。
        if self.kind == "normative":
            container = soup.select_one("div.gfxwjcontent")
            nodes = container.find_all(["p", "li"]) if container is not None else []
        else:
            gztz = soup.select_one("p.gztz")
            parent = gztz.parent if gztz is not None else None
            if parent is None:
                nodes = []
            else:
                all_nodes = parent.find_all(["p", "li"])
                # 仅取 gztz 之后的正文段落；之前是下载区/标题，不能当条款。
                start = all_nodes.index(gztz) + 1 if gztz in all_nodes else 0
                nodes = all_nodes[start:]
        for node in nodes:
            text = node.get_text(" ", strip=True)
            # HTML 多空格归一，保留法律标点与条号原文。
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                lines.append(text)
        return lines

    @staticmethod
    def _issuer(gztz: str, kind: str) -> str:
        """从公布语/标题推导发文机关；推不出时保留市场监管总局，不编造联合机关。"""
        if kind == "rules":
            match = re.search(r"日\s*(.+?)\s*令第\s*\d+\s*号", gztz)  # i18n-allow: 中文规章公布令语法正则
            if match:
                return match.group(1).strip("（）() ")
        return "国家市场监督管理总局"  # i18n-allow: 发文机关官方名称

    @staticmethod
    def _effective(gztz: str, body: str) -> str:
        """从公布语/正文提取施行日期；不合法日期记 warning 并留空，不猜。"""
        for text in (gztz, body):
            match = _EFFECTIVE_RE.search(text)
            if match:
                try:
                    return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
                except ValueError:
                    # 非法日期只告警并留空，避免把不合法日期写进事实字段。
                    logger.warning("SAMR effective date invalid: %r", match.group(0))
                    return ""
        return ""

    def collect_row(
        self,
        row: Mapping[str, Any],
        *,
        window_start: str = "",
        window_end: str = "",
        now: str = "",
    ) -> SourceResult:
        """抓详情/解析正文入库；增量窗口不满足时只返回 skipped，不落库。"""
        source_doc_id = str(row.get("source_doc_id") or "")
        url = str(row.get("url") or "")
        # 缺稳定 ID 或官方 URL 时拒绝采集，避免写出不可追溯文档。
        if not source_doc_id or not url:
            raise SourceError("samr row missing source_doc_id/url")
        local_path = str(row.get("local_path") or "").strip()
        # 本地官方文件批次不走 HTTP 详情，但复用同一解析/入库/见证路径并额外校验凭证。
        if local_path:
            return collect_local(self, row, local_path, window_start=window_start, window_end=window_end, now=now)
        soup, raw_bytes = self._detail(url)
        meta = self._meta(soup)
        publish_date = self._publish_date(meta.get("PubDate", ""))
        # 增量窗口按详情 PubDate 后过滤；日期缺失不能猜进窗口，显式 skipped。
        if window_start or window_end:
            skipped = self._window_skip(source_doc_id, publish_date, window_start, window_end)
            # 窗口外/缺日期必须直接 skipped，不能把窗口外文档写进本次增量。
            if skipped is not None:
                return skipped
        stamp = now or _now()
        rec, clauses, content_hash, raw_hash = self._build_record(row, soup, meta, raw_bytes, url, publish_date)
        return self._persist_collected(rec, clauses, content_hash, raw_hash, stamp)

    @staticmethod
    def _publish_date(pub_raw: str) -> str:
        match = _DATE_RE.search(pub_raw)
        return "-".join(match.groups()) if match else ""

    @staticmethod
    def _window_skip(source_doc_id: str, publish_date: str, window_start: str, window_end: str) -> SourceResult | None:
        """增量窗口判定：缺日期或窗口外返回 skipped，窗口内返回 None 继续采集。"""
        # 缺日期不能猜进窗口，只能 skipped 并由告警/说明留痕。
        if not publish_date:
            return SourceResult(source_doc_id, None, "skipped", error="publish_date missing for window filter")
        if (window_start and publish_date < window_start) or (window_end and publish_date > window_end):
            return SourceResult(source_doc_id, None, "skipped", error="publish_date outside window")
        return None

    def _build_record(
        self,
        row: Mapping[str, Any],
        soup: BeautifulSoup,
        meta: Mapping[str, str],
        raw_bytes: bytes,
        url: str,
        publish_date: str,
    ) -> tuple[LegalDocumentRecord, list[ParsedClause], str, str]:
        """从已取详情构造待入库记录与条款；不在此写库，便于窗口/解析边界清晰。"""
        # 标题/文号/正文均来自官方详情；PubDate 已单独解析为 ISO 日期。
        gztitle = soup.select_one("p.gztitle")
        gztz_node = soup.select_one("p.gztz")
        gztz = gztz_node.get_text(" ", strip=True) if gztz_node is not None else ""
        title = meta.get("ArticleTitle") or (
            gztitle.get_text(" ", strip=True) if gztitle is not None else row.get("title", "")
        )
        title = re.sub(r"\s+", " ", str(title)).strip()
        lines = self._content_lines(soup)
        clauses = parse_text_clauses(lines)
        body_text = "\n".join(lines)
        effective_date = self._effective(gztz, body_text)
        detail_attachments = self._attachments(soup.select_one("div.gzdownload"))
        attachments = detail_attachments or list(row.get("attachments") or [])
        doc_no = gztz or str(row.get("doc_no") or "")
        authority = self._issuer(gztz, self.kind)
        doc_type = "部门规章" if self.kind == "rules" else "部门规范性文件"  # i18n-allow: 法规域 doc_type 规范值
        content_hash = clauses_text_hash(clauses) if clauses else ""
        raw_hash = hashlib.sha256(raw_bytes).hexdigest()
        # meta 保留栏目/原始文号/原始 PubDate/附件 URL，供日后复核与证据追溯。
        meta_payload = {
            "column_key": self.source_site,
            "column_label": self._label,
            "kind": self.kind,
            "doc_no_raw": gztz,
            "pub_date_raw": meta.get("PubDate", ""),
            "attachments": attachments,
            "raw_source": "official_html",
            "status_note": "SAMR detail has no machine-readable validity; pending until official evidence",
            "batch_id": str(row.get("batch_id") or ""),
            "operator": str(row.get("operator") or ""),
            "manifest_sha256": str(row.get("manifest_sha256") or ""),
        }
        rec = LegalDocumentRecord(
            source_site=self.source_site,
            source_doc_id=str(row.get("source_doc_id") or ""),
            title=title,
            doc_type=doc_type,
            issuing_authority=authority,
            publish_date=publish_date,
            effective_date=effective_date,
            validity_status=Status.PENDING.value,
            raw_status_code="",
            source_url=url,
            flfg_code_id="",
            doc_no=doc_no,
            jurisdiction="",
            applicability_tags_json="[]",
            content_hash=content_hash,
            raw_file_sha256=raw_hash,
            content_status="parsed" if clauses else "unparsed",
            evidence_level="L1",
            meta_json=json.dumps(meta_payload, ensure_ascii=False),
        )
        return rec, clauses, content_hash, raw_hash

    def _persist_collected(
        self,
        rec: LegalDocumentRecord,
        clauses: list[ParsedClause],
        content_hash: str,
        raw_hash: str,
        stamp: str,
        *,
        evidence: str = "",
        error: str = "",
    ) -> SourceResult:
        """落库文档/待确认有效性/条款，并写 detail_at/list_at 见证。"""
        # 先 upsert 文档再写 validity；正文为空时仍保留元数据但标 unparsed。
        source_doc_id = rec.source_doc_id
        up = upsert_document(self._db, rec, now=stamp)
        upsert_validity(
            self._db,
            up.document_id,
            Status.PENDING.value,
            evidence=evidence or f"samr official detail; column={self._label}; status not machine-readable",
            evidence_level="L1",
            checked_at=stamp,
            next_check_at="",
        )
        if clauses:
            changed = content_hash != up.previous_content_hash
            if changed:
                replace_clauses(self._db, up.document_id, clauses, rec.source_url)
            update_document_content(
                self._db,
                up.document_id,
                content_status="parsed",
                content_hash=content_hash,
                raw_file_sha256=raw_hash,
                now=stamp,
            )
            mark_detail_at(self._db, up.document_id, stamp)
            self._db.execute("UPDATE legal_validity SET list_at=? WHERE legal_document_id=?", (stamp, up.document_id))
            return SourceResult(
                source_doc_id,
                up.document_id,
                "unchanged" if not changed else "ok",
                clause_count=len(clauses),
            )
        update_document_content(
            self._db,
            up.document_id,
            content_status="unparsed",
            raw_file_sha256=raw_hash,
            now=stamp,
        )
        return SourceResult(
            source_doc_id,
            up.document_id,
            "content_failed" if error else "empty_content",
            error=error or "no clauses parsed from official HTML",
        )


def _now() -> str:
    from ..repository import now_iso

    return now_iso()
