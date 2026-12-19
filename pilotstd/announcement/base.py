# 模块：项目//脚本
# 公告抓取适配器抽象基类

import concurrent.futures
import logging
import re
import threading
import unicodedata
from abc import ABC, abstractmethod
from typing import Any, Callable, Optional, cast

import requests

from ..query.network import CHROME_UA, safe_raw_get, safe_request
from ._circuit_breaker import AdapterFrozenError, CircuitBreaker  # noqa: F401 — 重导出
from ._raw_store import _store_raw_content

logger = logging.getLogger(__name__)

# 逐条详情抓取间隔（秒），多线程模式下仅在线程间抖动
FETCH_DELAY_RANGE = (0.5, 1.0)
# 详情获取最大并发数
# 详情抓取线程池同时最多跑 3 条任务，调大就会提高对公告源站的并发；取 3 是否为了避免源站限流/封禁待作者确认，
# 调大前应先评估源站承受能力。
_MAX_DETAIL_WORKERS = 3


class BaseAnnounceCrawler(ABC):
    """公告抓取适配器基类。每个站点/公告类型一个子类。"""

    def __init__(self, config: Any = None, _http: Any = None):
        # 熔断状态以标准类型为键写入适配器状态表，与状态接口读取口径一致
        self._cb = CircuitBreaker(lambda: self.standard_type)  # 组合，非继承
        self._http = _http
        # 详情抓取失败的公告发布日期：用于 `checkpoint` 回退（不跨过失败项）
        self._failed_notice_dates: list[str] = []
        self._failed_lock = threading.Lock()

    def reset_failed_details(self) -> None:
        """开始新一轮抓取前清空失败记录。"""
        with self._failed_lock:
            self._failed_notice_dates = []

    @property
    def failed_notice_dates(self) -> list[str]:
        """本轮详情抓取失败的公告发布日期（去重后的快照）。"""
        with self._failed_lock:
            return list(dict.fromkeys(self._failed_notice_dates))

    def _record_failed_detail(self, notice_date: str) -> None:
        if not notice_date:
            return
        with self._failed_lock:
            self._failed_notice_dates.append(notice_date)

    # ──熔断委托（→）──

    def _cb_load_health(self) -> None:
        self._cb.load_health()

    def _cb_save_health(self) -> None:
        self._cb.save_health()

    def _cb_check_frozen(self) -> None:
        self._cb.check_frozen()

    def _cb_record_success(self) -> None:
        self._cb.record_success()

    def _cb_record_failure(self) -> bool:
        return bool(self._cb.record_failure())

    # ── 子类必须定义 ──

    @property
    @abstractmethod
    def site_name(self) -> str:
        """适配器标识，如 'samr_gb'。"""
        ...

    @property
    @abstractmethod
    def standard_type(self) -> str:
        """公告类型: 'gb' / 'hb' / 'db'。"""
        ...

    @property
    def standard_category(self) -> str:
        """收藏分类语义化枚举（批次7）：NationalStd/IndustryStd/LocalStd，默认 Unknown。

        子类按公告类型覆盖；写入 announcement_record.standard_type 用。
        与 standard_type（内部标识 gb/hb/db，供熔断键/engine 映射）分离，避免破坏既有契约。
        """
        return "Unknown"

    @property
    @abstractmethod
    def _list_url(self) -> str:
        """公告列表 API 地址。"""
        ...

    @property
    @abstractmethod
    def _detail_url(self) -> str:
        """公告详情页基础 URL。"""
        ...

    @property
    def source_site(self) -> str:
        """写入 announcement_match 的 source_site 值。"""
        return f"announcement_{self.standard_type}"

    # ──列表拉取（通用实现，子类只需提供__和_）

    def _fetch_list(self, since_date: str, page_size: int) -> list[dict[str, Any]]:
        """分页拉取公告列表，按日期降序排列。
        当遇到早于 since_date 的记录时提前终止。
        """
        announcements: list[Any] = []
        # NEW-37：只有「本方法自己创建」的 Session 才由本方法关闭；
        # self._http 是外部注入的共享实例，关闭它会破坏调用方的连接复用。
        owns_session = self._http is None
        session = self._http if self._http is not None else requests.Session()
        try:
            session.headers["User-Agent"] = CHROME_UA
            page = 1
            while True:
                params = {
                    "pageNumber": page,
                    "pageSize": page_size,
                    "sortName": "NOTICE_DATE",
                    "sortOrder": "desc",
                }
                resp = safe_request(
                    session,
                    "GET",
                    self._list_url,
                    self.site_name,
                    timeout=120,
                    params=params,
                )
                if resp is None:
                    break
                try:
                    data = resp.json()
                # 响应不是合法 JSON（错误页/截断/改版）时这里只记 error 就 break，未翻的后续页不再抓。
                # 已抓到的前几页仍作为本轮结果返回，调用方看不到部分失败，检查点还可能按其中的最新日期继续推进。
                except Exception as e:
                    logger.error("%s公告响应解析失败: %s", self.standard_type.upper(), e)
                    break
                rows = data.get("rows", [])
                if not rows:
                    break
                for row in rows:
                    if since_date and row.get("NOTICE_DATE", "") < since_date:
                        return announcements
                    announcements.append(
                        {
                            "pid": str(row.get("PID", "")).strip(),
                            "code": str(row.get("CODE", "")).strip(),
                            "title": str(row.get("TITLE", row.get("C_TITLE", ""))).strip(),
                            "notice_date": str(row.get("NOTICE_DATE", "")).strip(),
                            "std_count": row.get("STD_COUNT", ""),
                        }
                    )
                total = data.get("total", 0)
                if page * page_size >= total:
                    break
                page += 1
            return announcements
        finally:
            # 只关自己创建的 Session（共享实例由调用方管）
            if owns_session:
                session.close()

    # ──详情获取（通用实现，子类只需提供__和_）──

    # __提供默认实现（页面结构路由），子类可重写
    # _下载_提供默认实现，子类可重写

    def _download_attachment(self, url: str) -> Optional[bytes]:
        """下载附件，子类可重写。"""
        from ..query.network import safe_raw_get

        resp = safe_raw_get(url, self.site_name, timeout=180)
        if resp and resp.status_code == 200:
            return cast("bytes | None", resp.content)
        return None

    # ── 详情获取（通用实现）──

    def _fetch_detail(self, pid: str) -> Optional[str]:
        """获取公告详情页 HTML，失败返回 None。"""
        url = f"{self._detail_url}?id={pid}"
        resp = safe_raw_get(url, self.site_name, timeout=120)
        if resp is None:
            logger.warning("公告详情请求失败: type=%s url=%s", self.standard_type, url[:100])
            return None
        if resp.status_code != 200:
            logger.warning(
                "公告详情HTTP错误: type=%s status=%d url=%s",
                self.standard_type,
                resp.status_code,
                url[:100],
            )
            return None
        resp.encoding = "utf-8"
        return cast("str | None", resp.text)

    # ── 公共解析入口（页面结构路由）──

    def _parse_items(
        self, raw_detail: str, ocr_provider: Any = None, announce_no: str = ""
    ) -> list[dict[str, Any]]:
        """子类可重写。默认实现：HTML 表格优先，无数据时回退附件。

        `announce_no` 仅用于附件归档命名（2026-11-20 起附件落盘到 data/announcements）。
        """
        from ._raw_archive import archive_attachment
        from .parser import find_attachment_url, parse_announcement_detail

        html_items, meta = parse_announcement_detail(raw_detail, None, "", ocr_provider=ocr_provider)
        attachment_url = find_attachment_url(raw_detail) or ""

        # 纯网页：网页已拿到数据
        if html_items and not attachment_url:
            return self._finalize_items(html_items, attachment_url)

        # 纯附件：网页无表格
        if not html_items and attachment_url:
            att_bytes = self._download_attachment(attachment_url)
            if att_bytes:
                att_path = archive_attachment(self.standard_type, announce_no, attachment_url, att_bytes)
                att_items, _meta = parse_announcement_detail(
                    raw_detail, att_bytes, attachment_url, ocr_provider=ocr_provider
                )
                return self._finalize_items(att_items, attachment_url, "附件解析", att_path or "")
            return self._finalize_items(html_items, attachment_url)

        # 混合：网页有数据+有附件。附件可能比网页首屏更完整（DB 2014 第4号：
        # 网页 52 行、`.doc` 附件 223 行），因此附件解析更多时以附件为准。
        if html_items and attachment_url:
            att_bytes = self._download_attachment(attachment_url)
            if att_bytes:
                att_path = archive_attachment(self.standard_type, announce_no, attachment_url, att_bytes)
                att_items, _meta = parse_announcement_detail(
                    raw_detail, att_bytes, attachment_url, ocr_provider=ocr_provider
                )
                if len(att_items) > len(html_items):
                    return self._finalize_items(att_items, attachment_url, "附件解析", att_path or "")
            return self._finalize_items(html_items, attachment_url)

        return self._finalize_items(html_items, attachment_url)

    @staticmethod
    def _finalize_items(
        items: list[dict[str, Any]],
        attachment_url: str,
        source_type: str = "网页解析",
        attachment_path: str = "",
    ) -> list[dict[str, Any]]:
        """为每条标准补默认字段。"""
        for item in items:
            item.setdefault("attachment_url", attachment_url)
            item.setdefault("attachment_path", attachment_path)
            item.setdefault("source_type", source_type)
        return items

    def _is_amendment(self, ann: dict[str, Any]) -> bool:
        """修改单公告：**整份公告**就是一份修改单，正文附件是修改内容而非标准清单。

        不能只看标题里有没有「修改单」——混合型公告的标题是
        「…等 508 项推荐性国家标准和 1 项推荐性国家标准修改单的公告」，
        按子串判断会把 508 条标准整份误判成修改单（reparse 直接返回 0 条）。
        判据：标题带「N 项…标准 / N 项…修改单」的批量计数 ⇒ 是正常清单公告。
        """
        title = str(ann.get("title", "") or "")
        if "修改单" not in title:
            return False
        if re.search(r"\d+\s*项[^，。]{0,20}(标准|修改单)", title):  # i18n-allow: 正则匹配标题中文关键词
            return False
        return True

    def _parse_amendment(self, ann: dict[str, Any]) -> list[dict[str, Any]]:
        """从修改单公告标题提取被修改标准，不解析附件里的修改内容表格。

        标题里可能用全角分隔符（`GB／T 27967－2011`），先按 NFKC 归一化再匹配，
        否则正则只认半角 `/`，整份公告会解析成 0 条。
        """
        raw_title = str(ann.get("title", "") or "")
        title = unicodedata.normalize("NFKC", raw_title)
        code_match = re.search(
            r"GB\s*(?:/\s*[TZ])?\s*\d+(?:\.\d+)*\s*[-–—]\s*\d{4}",
            title,
            re.IGNORECASE,
        )
        if not code_match:
            logger.warning(
                "amendment announcement has no standard code: code=%s title=%s",
                ann.get("code", ""),
                title[:80],
            )
            return []
        code = re.sub(r"\s*/\s*", "/", code_match.group(0))
        code = re.sub(r"\s*[—－–−]\s*", "-", code)
        code = re.sub(r"\s+", " ", code).strip()
        name_match = re.search(r"《([^》]+)》", title)
        name = name_match.group(1).strip() if name_match else title
        return [
            {
                "std_code": code,
                "std_name": name,
                "replaces_code": "",
                "publish_date": ann.get("notice_date", ""),
                "implementation_date": "",
                "expiry_date": "",
            }
        ]

    def _warn_if_count_mismatch(self, ann: dict[str, Any], parsed_count: int) -> None:
        """源站 STD_COUNT 与解析条目数不一致时告警，避免静默漏抓。"""
        raw = str(ann.get("std_count", "") or "").strip()
        if not raw:
            return
        try:
            declared = int(raw)
        except ValueError:
            logger.warning(
                "announcement std_count invalid: type=%s code=%s std_count=%r",
                self.standard_type,
                ann.get("code", ""),
                raw,
            )
            return
        if declared and parsed_count != declared:
            logger.warning(
                "announcement count mismatch: type=%s code=%s source=%d parsed=%d diff=%+d",
                self.standard_type,
                ann.get("code", ""),
                declared,
                parsed_count,
                parsed_count - declared,
            )

    def _process_one_detail(
        self,
        ann: dict[str, Any],
        ocr_provider: Any,
        _bump: Callable[[str], None],
    ) -> list[dict[str, Any]]:
        """处理单条公告：取详情 → 解析。线程安全。"""
        raw = self._fetch_detail(ann["pid"])
        # 详情拿不到时除告警外还把该公告的发布日期记入 failed_notice_dates。
        # 引擎在 items 非空时会据此把下轮检查点强制回退到最早失败日前一天以便重试，避免失败公告被增量窗口永久跳过。
        if not raw:
            logger.warning(
                "公告详情获取失败: type=%s pid=%s code=%s",
                self.standard_type,
                ann.get("pid", "")[:32],
                ann.get("code", ""),
            )
            self._record_failed_detail(ann.get("notice_date", ""))
            _bump(ann.get("pid", "?"))
            return []
        # 提取公告正文写入._
        _store_raw_content(
            ann.get("code", ""),
            ann.get("pid", ""),
            ann.get("title", ""),
            ann.get("notice_date", ""),
            self.source_site,
            raw,
        )
        # 原文落盘（2026-11-20 补）：此前只写 DB，data/announcements 目录一直是空的
        from ._raw_archive import archive_html

        archive_html(self.standard_type, ann.get("code", "") or ann.get("pid", ""), raw)
        is_amendment = self._is_amendment(ann)
        parsed = self._parse_amendment(ann) if is_amendment else self._parse_items(
            raw, ocr_provider=ocr_provider, announce_no=ann.get("code", "") or ann.get("pid", "")
        )
        # 回退：标题是修改单、但被判成清单公告又解析不出条目（`…等3项…修改单` 这类混合措辞）
        if not parsed and not is_amendment and "修改单" in str(ann.get("title", "") or ""):
            parsed = self._parse_amendment(ann)
        if not is_amendment:
            self._warn_if_count_mismatch(ann, len(parsed))
        if not parsed:
            logger.warning(
                "公告解析为空: type=%s pid=%s code=%s html_size=%d title=%s",
                self.standard_type,
                ann.get("pid", "")[:32],
                ann.get("code", ""),
                len(raw),
                ann.get("title", "")[:60],
            )
        else:
            logger.debug(
                "公告解析成功: type=%s code=%s items=%d",
                self.standard_type,
                ann.get("code", ""),
                len(parsed),
            )
        notice_date = ann.get("notice_date", "")
        for item in parsed:
            item.setdefault("announcement_title", ann.get("title", ann.get("code", "")))
            item["_pid"] = ann.get("pid", "")
            item["announce_no"] = ann.get("code", "")
            raw_std_count = ann.get("std_count", "")
            if self._is_amendment(ann):
                item["standard_count"] = len(parsed)
            else:
                declared = int(raw_std_count) if raw_std_count else len(parsed)
                # 附件比列表声明的行数更完整时，以解析到的实际行数为准
                # （DB 2014年第4号：列表写215，`.doc` 附件实有223行）
                if item.get("_attachment_primary") and len(parsed) > declared:
                    declared = len(parsed)
                item["standard_count"] = declared
            # 列表接口的_是公告权威发布日期，覆盖所有条目
            # 网页表格和附件解析可能产生不同的_（甚至为空），
            # 不一致会导致查询返回重复行
            if notice_date:
                item["publish_date"] = notice_date
            item["notice_date"] = notice_date
        _bump(ann.get("code", "?")[:20])
        return parsed

    def _fetch_details_parallel(
        self,
        ann_list: list[dict[str, Any]],
        ocr_provider: Any,
        progress_callback: Callable[[int, int, str], None] | None,
    ) -> list[dict[str, Any]]:
        """并行拉取公告详情并解析，返回标准条目列表。"""
        total = len(ann_list)
        items: list[dict[str, Any]] = []
        completed: list[int] = [0]
        lock = __import__("threading").Lock()
        _ann_t0 = __import__("time").monotonic()

        def _bump(pid: str) -> None:
            """进度推进：计数+1并输出日志，可选回调通知调用方。"""
            with lock:
                completed[0] += 1
                _elapsed = __import__("time").monotonic() - _ann_t0
                _pct = int(completed[0] / total * 100) if total > 0 else 0
                logger.info(
                    "公告进度: pid=%s (%d/%d %d%%) 已耗时 %.0fs",  # i18n-allow: 内部进度日志
                    pid,
                    completed[0],
                    total,
                    _pct,
                    _elapsed,
                )
                if progress_callback:
                    progress_callback(completed[0], total, pid)

        with concurrent.futures.ThreadPoolExecutor(max_workers=_MAX_DETAIL_WORKERS) as executor:
            futures = {executor.submit(self._process_one_detail, ann, ocr_provider, _bump): ann for ann in ann_list}
            for future in concurrent.futures.as_completed(futures):
                try:
                    items.extend(future.result())
                # 某条详情任务抛未预期异常时只 logger.exception 并继续收其它 future，不让单条故障拖垮整批。
                # 但这条不进 failed_notice_dates，checkpoint 可能越过它而漏抓，补偿待作者确认。
                except Exception:
                    logger.exception("公告处理异常")  # i18n-allow: 既有日志文案
        return items

    def fetch_announcements(
        self,
        since_date: str = "",
        page_size: int = 20,
        ocr_provider: Any = None,
        progress_callback: Callable[[int, int, str], None] | None = None,
        complete_pids: set[Any] | None = None,
    ) -> list[dict[str, Any]]:
        """一站式：列表 → 去重过滤 → 并行详情+解析 → 标准清单。

        Args:
            progress_callback: 每条完成回调 (current, total, label)
            complete_pids: 已完全解析的公告 PID 集合，跳过这些公告的阶段2抓取
        """
        self._cb_check_frozen()
        self.reset_failed_details()

        try:
            ann_list = self._fetch_list(since_date, page_size)
            # 空列表也记一次成功清零 fail_streak，避免“本期没有新公告”这种健康结果把旧的连续失败计数带下去、
            # 让下一次失败更早触发熔断。
            # 但 _fetch_list 首屏请求或 JSON 解析失败同样返回空列表，此时也会被记成成功。
            if not ann_list:
                self._cb_record_success()
                return []

            # 过滤已完全解析的公告
            if complete_pids:
                remaining = [a for a in ann_list if a["pid"] not in complete_pids]
                skipped = len(ann_list) - len(remaining)
                if skipped > 0:
                    logger.info(
                        "announcement %s: skip fully parsed %d, remaining %d",
                        self.standard_type,
                        skipped,
                        len(remaining),
                    )
                ann_list = remaining

            # 列表非空但全部被 complete_pids 过滤也要记成功清零 fail_streak：这些公告已完全解析、不是抓取失败，
            # 本轮只是跳过详情请求。
            # 漏记会保留之前的连续失败计数，下一次失败可能提前触发熔断。
            if not ann_list:
                self._cb_record_success()
                return []

            items = self._fetch_details_parallel(ann_list, ocr_provider, progress_callback)

            if items:
                self._cb_record_success()
            else:
                self._cb_record_failure()
            return items
        except AdapterFrozenError:
            raise
        except Exception:
            self._cb_record_failure()
            raise
