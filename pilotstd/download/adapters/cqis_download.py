# 模块：项目/下载/适配器/重庆标准平台下载脚本
"""重庆标准信息平台（`db.cqis.cn`）下载适配器 —— **首个非国标（DB50 地方标准）下载出口**。

背景（2026-12-07 未结事项 #11）：下载侧此前只有 `openstd_download`（GB 全文），
非 GB 标准一律"无下载适配器"。本适配器接入重庆 DB50 地方标准全文 PDF（官方免费公开），
形成第 2 个真实可复现的下载出口；GB/openstd 链路不受影响。

⚠️ 站点链路（2026-12-07 真实联网逐跳确认，禁止凭记忆改）：

  1. `POST {BASE}/LocalStandard/GetDB50ShareList`
     form-urlencoded：`queryJson={"FinishCode": "<标准号>", ...}` + `page=1` + `rows=20`
     （按标准号过滤必须用 `queryJson.FinishCode`；`BZName` 匹配的是标准名称）
  2. 响应 `rows[]` 每行含：`Project_FinishCODE` / `BZName` / `ReleaseStatus` /
     `AttachmentUrl`（站内相对路径，含中文与空格）
  3. `GET {BASE}{AttachmentUrl}` 即全文 PDF；站点仅 HTTP，无需登录/验证码/付费
     实测（2026-12-07）：`DB50/T 950-2026` → **218,475 B、文件头 `%PDF-1.7`**

⚠️ 与查询适配器 `pilotstd/query/adapters/cqis.py` 的分工（与 openstd 同款「下载侧自证」）：
查询结果 `QueryResult` 不承载附件地址（也不该承载——列表行字段随时可能变）：
本适配器**自己重查一次列表接口**，按 `Project_FinishCODE` 归一后精确匹配目标行再取
`AttachmentUrl`。这样"下载到哪个文件"不依赖上游查询路由落点/字段缓存，失败也能自证。

⚠️ 失败分类复用 `pilotstd/download/failures.py` 的关键词归一口径，错误文案必须含对应关键词：
- 未收录/未匹配/暂无全文 → `not_found`（终态，不重试）
- 请求失败/超时/连接 → `network`（可重试）
- 其余 → `other`（可重试；未知异常由引擎记录堆栈）
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional, cast
from urllib.parse import urljoin

import requests

from ..models import DownloadTask
from .base import BaseDownloadAdapter

logger = logging.getLogger(__name__)

# 附件响应可接受的最小体积：小于该值且非 PDF 头，视为错误页（与引擎落盘校验同口径）
_MIN_CONTENT_BYTES = 1000


def _norm_std_no(text: str) -> str:
    """标准号归一：去空白（含全角空格）、统一连字符/斜杠、大写。

    站点行内写法可能是 `DB50/T 950-2026`、`DB50_T 950-2019`（历史行用下划线）等，
    精确匹配前统一形态，避免"明明在库里却匹配不到"。
    """
    s = (text or "").strip().upper()
    for ch in (" ", "\u3000", "\t", "\n", "\r", "_"):
        s = s.replace(ch, "")
    for src, dst in (("—", "-"), ("－", "-"), ("／", "/")):
        s = s.replace(src, dst)
    return s


class CqisDownloadAdapter(BaseDownloadAdapter):
    """重庆标准信息平台下载适配器（DB50 地方标准全文 PDF）。

    `site_name` 刻意用 `cqis_download`（不是查询站 `cqis`）：查询站与下载出口是两套命名，
    引擎 `_find_adapter` 第 1 步按 `source_site` 精确匹配，混用会让查询结果被误当下载出口。
    """

    # 站点仅 HTTP（HTTPS 握手失败，见查询适配器同名常量）；纯 IP 场景由站点自身 Host 处理
    BASE_URL = "http://db.cqis.cn"
    SEARCH_PATH = "/LocalStandard/GetDB50ShareList"

    # 本适配器只接管重庆地方标准（DB50 强制标准 / DB50/T 推荐标准）；其它代号不抢
    HANDLED_CODES = frozenset({"DB50", "DB50/T"})

    def __init__(self, session: Optional[requests.Session] = None):
        self._session = session or requests.Session()
        self._session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/125.0.0.0 Safari/537.36"
                ),
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "X-Requested-With": "XMLHttpRequest",
                "Origin": self.BASE_URL,
                "Referer": self.BASE_URL + "/",
            }
        )

    @property
    def site_name(self) -> str:
        return "cqis_download"

    @staticmethod
    def _raw_code(standard_number: str) -> str:
        """取标准代号（`DB50/T`），解析不出返回空串。"""
        from ...core.std_utils import parse_std_number

        parsed = parse_std_number(standard_number or "")
        return str(parsed.get("raw_code") or "") if parsed else ""

    def can_handle(self, task: DownloadTask) -> bool:
        """只接管 DB50 / DB50/T；GB 与非重庆地方标准一律不接管（不破坏既有路由）。"""
        return self._raw_code(getattr(task, "standard_number", "")) in self.HANDLED_CODES

    # ════════════════════════════════════════════════════════════════
    # 检索 + 行匹配
    # ════════════════════════════════════════════════════════════════

    def _build_search_data(self, standard_number: str) -> dict[str, str]:
        """构造检索表单：标准号过滤字段是 `queryJson.FinishCode`。"""
        query = {
            "FinishCode": standard_number,
            "BZName": "",
            "SourceName": "",
            "ClassificationIndustry": "",
            "StandardCategory": "",
            "OtherCategory": "",
        }
        return {"queryJson": json.dumps(query, ensure_ascii=False), "page": "1", "rows": "20"}

    def _lookup_row(self, standard_number: str, task: DownloadTask) -> Optional[dict[str, Any]]:
        """按标准号检索并返回精确匹配的列表行；失败设 `task.error_message` 并返回 None。"""
        url = self.BASE_URL + self.SEARCH_PATH
        try:
            resp = self._session.post(
                url,
                data=self._build_search_data(standard_number),
                timeout=30,
            )
        except requests.RequestException as e:
            # 关键词「请求失败」→ failures.classify_message → network（可重试）
            task.error_message = f"重庆标准平台检索请求失败: {e}" # i18n-allow: 契约文案
            logger.warning("cqis 检索失败 (%s): %s", standard_number, e)  # i18n-allow: 日志
            return None

        if resp.status_code != 200:
            task.error_message = f"重庆标准平台检索 HTTP {resp.status_code}" # i18n-allow: 契约文案
            logger.warning("cqis 检索 HTTP %s (%s)", resp.status_code, standard_number)  # i18n-allow: 日志
            return None

        try:
            payload = resp.json()
        except ValueError:
            task.error_message = "重庆标准平台响应解析失败（站点可能改版）" # i18n-allow: 契约文案
            logger.warning("cqis 响应 JSON 解析失败（站点可能改版）: %s", standard_number)  # i18n-allow: 日志
            return None

        rows = payload.get("rows") if isinstance(payload, dict) else None
        # rows 缺失/为空/非列表时不写 error_message，由 download() 统一补“未收录/暂无全文”的 not_found 终态。
        # 代价是站点改版导致 rows 为空也会被当未收录、不再重试。
        if not isinstance(rows, list) or not rows:
            return None

        target = _norm_std_no(standard_number)
        for row in rows:
            if not isinstance(row, dict):
                continue
            if _norm_std_no(str(row.get("Project_FinishCODE") or "")) == target:
                return row
        logger.warning("cqis 检索结果未匹配到标准号 %s（返回 %d 行）", standard_number, len(rows))  # i18n-allow: 日志
        return None

    @staticmethod
    def _attachment_path(row: dict[str, Any]) -> str:
        """取行内附件相对路径；无附件返回空串。"""
        raw = row.get("AttachmentUrl")
        return str(raw).strip() if raw else ""

    # ════════════════════════════════════════════════════════════════
    # 下载主流程
    # ════════════════════════════════════════════════════════════════

    def download(self, task: DownloadTask) -> Optional[bytes]:
        """检索 → 行匹配 → 取附件 PDF；任何一步失败都写可分类的 `task.error_message`。"""
        row = self._lookup_row(task.standard_number, task)
        if row is None:
            if not task.error_message:
                # 关键词「未匹配」→ failures.classify_message → not_found（终态）
                task.error_message = (
                    f"重庆标准平台未收录/未匹配到标准 {task.standard_number}（暂无全文）"  # i18n-allow: 契约文案
                )
            return None

        attachment = self._attachment_path(row)
        if not attachment:
            # 关键词「暂无全文」→ failures.classify_message → not_found（终态）
            task.error_message = f"重庆标准平台未提供全文附件（暂无全文）: {task.standard_number}" # i18n-allow
            logger.warning("cqis 行无附件: %s", task.standard_number)  # i18n-allow: 日志
            return None

        url = urljoin(self.BASE_URL + "/", attachment)
        logger.debug("cqis 下载开始: %s attachment=%s", task.standard_number, url)  # i18n-allow: 日志
        return self._fetch_attachment(url, task)

    def _fetch_attachment(self, url: str, task: DownloadTask) -> Optional[bytes]:
        """GET 附件并校验内容；失败设 `task.error_message` 并返回 None。"""
        try:
            resp = self._session.get(url, timeout=120, stream=True)
        except requests.RequestException as e:
            # 关键词「请求失败」→ network（可重试）
            task.error_message = f"重庆标准平台附件请求失败: {e}" # i18n-allow: 契约文案
            logger.warning("cqis 附件下载失败 (%s): %s", task.standard_number, e)  # i18n-allow: 日志
            return None

        if resp.status_code != 200:
            task.error_message = f"重庆标准平台附件 HTTP {resp.status_code}" # i18n-allow: 契约文案
            logger.warning(
                "cqis 附件 HTTP %s (%s)", resp.status_code, task.standard_number  # i18n-allow: 日志
            )
            return None

        content = resp.content
        if not content:
            task.error_message = "重庆标准平台附件返回空内容（暂无全文）" # i18n-allow: 契约文案
            logger.warning("cqis 附件空内容: %s", task.standard_number)  # i18n-allow: 日志
            return None

        # 从响应头提取服务器建议的文件名（供归档命名参考；字段契约同 openstd 适配器）
        cd = resp.headers.get("Content-Disposition", "")
        if cd and "filename=" in cd:
            m = re.search(r'filename[^;=\n]*=(["\']?)([^"\';\n]+)\1', cd)
            if m:
                if task.extra is None:
                    task.extra = {}
                task.extra["filename_from_header"] = m.group(2)
                logger.debug("Content-Disposition 文件名: %s", m.group(2))  # i18n-allow: 日志

        if content[:5] == b"%PDF-":
            return cast("bytes | None", content)
        if len(content) > _MIN_CONTENT_BYTES and b"html" not in content[:50].lower():
            return cast("bytes | None", content)

        task.error_message = "重庆标准平台附件返回非 PDF 内容" # i18n-allow: 契约文案
        logger.warning(
            "cqis 附件非 PDF: %s | 前50字节=%r", task.standard_number, content[:50]  # i18n-allow: 日志
        )
        return None
