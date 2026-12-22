"""flk 法规采集编排：列表行 → 文档/状态/版本 → 官方 DOCX 正文条款。"""

# 采集顺序与不变量：
# 一、列表行先落元数据与状态，状态按官方状态码口径映射，缺失/未知不判现行。
# 二、详情只补充版本沿革等元数据，正文绝不取详情的目录节点。
# 三、官方 DOCX 下载并解析成功后才替换条款；正文哈希未变不重复写。
# 四、网络/协议异常按类型显式失败或退避重试，不把失败记成“没这条法规”。
# 五、每次收到响应的留痕由 build_flk_collector 注入的钩子落库。
# 六、日配额按每个 HTTP 响应计数，达上限显式停止，不静默少抓。

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, TypeVar

from pilotstd.core.status import Status

from .docx_clauses import DocxParseError, clauses_text_hash, parse_docx_clauses
from .flk_client import (
    FlkClient,
    FlkDownload,
    FlkError,
    FlkPage,
    FlkTransientError,
    ResponseEvent,
)
from .models import LegalDocumentRecord
from .normalization import (
    FLK_SOURCE_SITE,
    document_from_list_row,
    map_flk_status,
    parse_flk_date,
    versions_from_detail,
)
from .repository import (
    mark_detail_at,
    now_iso,
    record_snapshot,
    replace_clauses,
    replace_versions,
    update_document_content,
    upsert_document,
    upsert_validity,
)

T = TypeVar("T")


class DailyCapReached(FlkError):
    """当日请求配额已用尽（显式停止，不静默跳过）。"""


@dataclass(frozen=True, slots=True)
class DocumentSyncResult:
    """单条法规一次采集的结果与去向。"""

    source_doc_id: str
    document_id: int | None
    status: str
    clause_count: int = 0
    validity_changed: bool = False
    content_changed: bool = False
    error: str = ""


class FlkCollector:
    """单线程顺序采集器；HTTP 客户端负责限速与每次响应留痕。"""

    def __init__(
        self,
        client: FlkClient,
        db: Any,
        *,
        daily_cap: int = 5000,
        today_provider: Callable[[], str] = lambda: date.today().isoformat(),
        now_provider: Callable[[], str] = now_iso,
        sleep: Callable[[float], None] = time.sleep,
        max_retries: int = 3,
        backoff_base: float = 5.0,
    ) -> None:
        self._client = client
        self._db = db
        self._daily_cap = daily_cap
        self._today = today_provider
        self._now = now_provider
        self._sleep = sleep
        self._max_retries = max(0, max_retries)
        self._backoff_base = backoff_base

    def _call(self, fn: Callable[[], T]) -> T:
        for attempt in range(self._max_retries + 1):
            try:
                return fn()
            except FlkTransientError:
                # 只有 307/空响应/5xx/网络类瞬态才重试；最后一轮仍失败原样抛出，不伪装成功。
                if attempt >= self._max_retries:
                    raise
                self._sleep(self._backoff_base * (2**attempt))
        raise AssertionError("unreachable")

    def list_page(
        self,
        page_num: int = 1,
        page_size: int = 50,
        *,
        search_content: str = "",
        search_type: int = 1,
        filters: Mapping[str, Any] | None = None,
    ) -> FlkPage:
        """取一页列表（经同一限速/留痕/重试管道）；空关键词即无过滤全量页。"""
        return self._call(
            lambda: self._client.list_page(
                page_num,
                page_size,
                search_content=search_content,
                search_type=search_type,
                filters=filters,
            )
        )

    @staticmethod
    def _expected_word_path(detail: Mapping[str, Any]) -> str | None:
        """取详情 ossFile 的 DOCX 对象路径用于下载一致性校验；缺失时不强拦。"""
        oss_file = detail.get("ossFile")
        if isinstance(oss_file, Mapping):
            word_path = oss_file.get("ossWordPath")
            if isinstance(word_path, str) and word_path:
                return word_path
        return None

    def collect_document(self, row: Mapping[str, Any]) -> DocumentSyncResult:
        """采集一条列表行：upsert 文档+状态，写版本，下载官方 DOCX 并落条款。"""
        rec: LegalDocumentRecord = document_from_list_row(row, today=date.fromisoformat(self._today()))
        # 缺 bbbs 无法定位详情与下载，直接拒绝，避免把空身份写入法规库。
        if not rec.source_doc_id:
            raise FlkError("list row missing bbbs")
        up = upsert_document(self._db, rec, now=self._now())
        validity_changed = upsert_validity(
            self._db,
            up.document_id,
            rec.validity_status,
            evidence=f"flk sxx={rec.raw_status_code}; source=list",
            evidence_level="L2",
            checked_at=self._now(),
            next_check_at=(
                f"{rec.effective_date}T00:00:00+08:00"
                if rec.validity_status == Status.UPCOMING.value and rec.effective_date
                else ""
            ),
        )
        detail = self._call(lambda: self._client.detail(rec.source_doc_id)).data
        versions = versions_from_detail(detail, rec.source_doc_id, today=date.fromisoformat(self._today()))
        replace_versions(self._db, up.document_id, versions)
        expected_path = self._expected_word_path(detail)
        download = self._call(
            lambda: self._client.download_document(rec.source_doc_id, "docx", expected_object_path=expected_path)
        )
        result = self._store_download(rec, up.document_id, up.previous_content_hash, validity_changed, download)
        # 仅完整下载成功才写 detail_at；坏档/空正文不得产出“新鲜”的 detail 见证。
        if result.status in ("ok", "unchanged"):
            mark_detail_at(self._db, up.document_id, self._now())
        return result

    def _detail_status(self, detail: Mapping[str, Any]) -> tuple[str, str, str]:
        """把 detail 官方 sxx/sxrq 映射为状态；sxx=4 已过生效日按到期转现行重判。"""
        raw = detail.get("sxx")
        raw_code = "" if raw is None else str(raw)
        effective = parse_flk_date(detail.get("sxrq"))
        today = date.fromisoformat(self._today())
        observed = map_flk_status(raw, effective, today)
        # 到期复检：sxx 仍为 4 但生效日已到，按重判转现行；在生效日前不改。
        if raw_code == "4" and effective:
            try:
                if date.fromisoformat(effective) <= today:
                    observed = Status.ACTIVE.value
            # 日期不可解析时不能误转现行；降为待确认并保留原始 sxx 证据。
            except ValueError:
                observed = Status.PENDING.value
        return observed, raw_code, effective

    def recheck_document(self, document_id: int) -> DocumentSyncResult:
        """统一 detail 复检：detail+官方 DOCX 成功后才写 status/evidence/detail_at。"""
        row = self._db.fetchone("SELECT * FROM legal_document WHERE id=?", (document_id,))
        # 本地文档不存在说明队列脏数据，显式失败，不凭空创建文档。
        if row is None:
            raise FlkError(f"document not found: {document_id}")
        bbbs = str(row["source_doc_id"] or "")
        detail = self._call(lambda: self._client.detail(bbbs)).data
        observed, raw_code, effective = self._detail_status(detail)
        rec = document_from_list_row(detail, today=date.fromisoformat(self._today()))
        expected_path = self._expected_word_path(detail)
        download = self._call(lambda: self._client.download_document(bbbs, "docx", expected_object_path=expected_path))
        result = self._store_download(rec, document_id, str(row["content_hash"] or ""), False, download)
        # 只有完整 detail+官方正文成功才写状态/证据/detail_at；坏档/空正文保持待核或旧值。
        if result.status in ("ok", "unchanged"):
            up = upsert_document(self._db, rec, now=self._now())
            versions = versions_from_detail(detail, bbbs, today=date.fromisoformat(self._today()))
            replace_versions(self._db, up.document_id, versions)
            next_check = f"{effective}T00:00:00+08:00" if observed == Status.UPCOMING.value and effective else ""
            upsert_validity(
                self._db,
                document_id,
                observed,
                evidence=f"flk detail sxx={raw_code}; source=detail",
                evidence_level="L2",
                checked_at=self._now(),
                next_check_at=next_check,
            )
            mark_detail_at(self._db, document_id, self._now())
        return result

    def sample_detail_status(self, document_id: int) -> dict[str, Any]:
        """校验性抽样：只读 detail 状态并写 last_sampled_at，绝不改 status/evidence/detail_at。"""
        from .detail_queue import mark_detail_sampled

        row = self._db.fetchone("SELECT * FROM legal_document WHERE id=?", (document_id,))
        # 无文档可抽样则显式报错，不能让调用方把缺失当一致。
        if row is None:
            raise FlkError(f"document not found: {document_id}")
        validity = self._db.fetchone("SELECT status FROM legal_validity WHERE legal_document_id=?", (document_id,))
        detail = self._call(lambda: self._client.detail(str(row["source_doc_id"]))).data
        observed, raw_code, _effective = self._detail_status(detail)
        stamp = self._now()
        mark_detail_sampled(self._db, document_id, at=stamp)
        local_status = str(validity["status"] or "") if validity else ""
        return {
            "document_id": document_id,
            "observed_status": observed,
            "raw_status_code": raw_code,
            "local_status": local_status,
            "inconsistent": observed != local_status,
            "at": stamp,
        }

    def _store_download(
        self,
        rec: LegalDocumentRecord,
        document_id: int,
        previous_content_hash: str,
        validity_changed: bool,
        download: FlkDownload,
    ) -> DocumentSyncResult:
        """解析已下载官方 DOCX 并落库；坏档/空正文显式记录状态，绝不伪造条款。"""
        try:
            clauses = parse_docx_clauses(download.content)
        except DocxParseError as exc:
            # 下载成功但文档坏档：保留原始哈希与失败状态，正文不入库，绝不用目录节点伪造。
            update_document_content(
                self._db,
                document_id,
                content_status="failed",
                raw_file_sha256=download.sha256,
                now=self._now(),
            )
            return DocumentSyncResult(
                rec.source_doc_id,
                document_id,
                "content_failed",
                validity_changed=validity_changed,
                error=str(exc),
            )
        # 无任何可辨识正文时只记 unparsed 并保留原始文件哈希，不能伪造成功条款。
        if not clauses:
            update_document_content(
                self._db,
                document_id,
                content_status="unparsed",
                raw_file_sha256=download.sha256,
                now=self._now(),
            )
            return DocumentSyncResult(
                rec.source_doc_id,
                document_id,
                "empty_content",
                validity_changed=validity_changed,
            )
        content_hash = clauses_text_hash(clauses)
        changed = content_hash != previous_content_hash
        if changed:
            replace_clauses(self._db, document_id, clauses, rec.source_url)
        update_document_content(
            self._db,
            document_id,
            content_status="parsed",
            content_hash=content_hash,
            raw_file_sha256=download.sha256,
            now=self._now(),
        )
        return DocumentSyncResult(
            rec.source_doc_id,
            document_id,
            "ok" if changed else "unchanged",
            clause_count=len(clauses),
            validity_changed=validity_changed,
            content_changed=changed,
        )

    def collect_rows(self, rows: Iterable[Mapping[str, Any]]) -> list[DocumentSyncResult]:
        """批量采集：单条失败记为 failed 并继续，不把失败当成功。"""
        results: list[DocumentSyncResult] = []
        for row in rows:
            bbbs = str(row.get("bbbs") or "")
            try:
                results.append(self.collect_document(row))
            # 单条采集失败不能拖垮整批；按类型记为 failed 并继续，保留原因供重试与审计。
            except (FlkError, ValueError, OSError) as exc:
                existing = self._db.fetchone(
                    "SELECT id FROM legal_document WHERE source_site=? AND source_doc_id=?",
                    (FLK_SOURCE_SITE, bbbs),
                )
                results.append(
                    DocumentSyncResult(
                        bbbs,
                        int(existing["id"]) if existing else None,
                        "failed",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )
        return results


def build_flk_collector(
    db: Any,
    *,
    qps: float = 1.0,
    daily_cap: int = 5000,
    http: Any | None = None,
    today_provider: Callable[[], str] = lambda: date.today().isoformat(),
    now_provider: Callable[[], str] = now_iso,
    sleep: Callable[[float], None] = time.sleep,
    max_retries: int = 3,
    backoff_base: float = 5.0,
    circuit_break_threshold: int = 5,
) -> FlkCollector:
    """组装带每日快照留痕与日配额守卫的 flk 采集器。"""

    def on_response(event: ResponseEvent) -> None:
        record_snapshot(db, event, fetched_at=now_provider())

    def before_request() -> None:
        from .budget import reserve_daily_request

        # 总请求池原子占用（增量/reconcile/复检/抽样共享）；不能各自先数后决定。
        if not reserve_daily_request(db, day=today_provider(), cap=daily_cap, scope="all", now=now_provider()):
            raise DailyCapReached(f"daily cap {daily_cap} reached for {today_provider()}")

    client = FlkClient(
        http,
        qps=qps,
        on_response=on_response,
        before_request=before_request,
        sleep=sleep,
        circuit_break_threshold=circuit_break_threshold,
    )
    return FlkCollector(
        client,
        db,
        daily_cap=daily_cap,
        today_provider=today_provider,
        now_provider=now_provider,
        sleep=sleep,
        max_retries=max_retries,
        backoff_base=backoff_base,
    )
