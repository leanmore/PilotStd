# tests/gui/helpers/aggregate_local_pdf_evidence.py
"""本地正文命中证据采集辅助：合成 PDF、真实 DB 播种、UI 快照与脱敏 JSONL 输出。

仅供 tests/gui/test_aggregate_local_pdf_states.py / test_aggregate_local_pdf_i18n_a11y.py 使用。
证据写入由环境变量 ``PILOTSTD_EVIDENCE_RAW_DIR`` 控制；未设置时测试照常运行但不落盘。
证据只记录标签/列/行/状态/页码/tooltip/可访问名/按钮可见可用；**片段列只记长度**，
不记录正文；也不记录临时库/PDF 的绝对路径。
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable, Iterable

from pypdf import PdfReader, PdfWriter
from PyQt6.QtWidgets import QAbstractButton, QApplication, QLabel, QTableWidget, QTabWidget, QWidget

from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_settings import config_from_settings
from pilotstd.query.aggregation_input import build_stats
from pilotstd.query.aggregation_models import AggregateItem, AggregateResult, SiteOutcome

#: 仓库根（tests/gui/helpers/ → 上溯 3 层）；不依赖测试进程 cwd。
ROOT = Path(__file__).resolve().parents[3]
#: 合成 1 页英文 PDF（Article 1 / Article 2）；不是真实用户文件。
SAMPLE_PDF = ROOT / "tests" / "fixtures" / "compliance" / "policies" / "sample_policy.pdf"
QUERY = "Article 1"
#: 无元数据长文件名：Windows 路径预算内（< 260），仍远宽于名称/文件名列宽。
LONG_FILE_NAME = (
    "GB_T_99999-2026_超长文件名用于验证无元数据回退与完整工具提示_归档副本_最终版_可读.pdf"
)
#: 有元数据但名称/文件名都很长的样本（用于 tooltip 完整值断言）。
LONG_STD_NAME = (
    "超长标准名称用于验证名称列截断时工具提示仍可完整读取且不含任何截断或原始键值测试样本"
)
LONG_NAMED_FILE_NAME = (
    "GB_T_12345-2026_超长文件名用于验证名称与文件名列完整工具提示_归档副本_最终版_可读.pdf"
)
#: 超时/错误的合成详情文本（不含真实 OCR 正文）。
SYNTHETIC_ERROR = "synthetic local failure"
SYNTHETIC_TIMEOUT = "SearchTimeoutError: timeout"

_RAW_LOCK = threading.Lock()
#: 原始 key 兜底检测（tr() 缺键时原样返回 key；btn_close 等无点号也覆盖）。
_RAW_KEY_RE = re.compile(
    r"\b(?:aggregate_search\.[a-z0-9_.]+|aggregate_local\.[a-z0-9_.]+|btn_[a-z0-9_]+|query\.[a-z0-9_.]+)\b"
)
#: P2-04 简体原始状态集合：en/zh_TW 状态列不得出现这些原文。
SIMPLIFIED_STATUS_RAWS = (
    "现行",
    "即将实施",
    "废止",
    "已废止",
    "被代替",
    "作废",
    "过期",
    "待确认",
    "未知",
)


class EvidenceConfig:
    """配置桩：本地检索参数 + 库根；其余键回退 default（与现有测试 _Cfg 同形）。"""

    def __init__(self, *, enabled: bool = True, limit: int = 20, snippet: int = 120, root: str = "") -> None:
        self.enabled = enabled
        self.limit = limit
        self.snippet = snippet
        self.root = root

    def get(self, key: str, default: object = None) -> object:
        values = {
            "archive_pdf.search.enabled": self.enabled,
            "archive_pdf.search.limit": self.limit,
            "archive_pdf.search.snippet_chars": self.snippet,
            "storage.root_dir": self.root,
        }
        return values.get(key, default)


class FakeExternalService:
    """外部聚合替身：只隔离网络；返回预设结果或抛错/禁用。"""

    def __init__(self, result: Any = None, *, enabled: bool = True, error: BaseException | None = None) -> None:
        self.enabled = enabled
        self.result = result
        self.error = error
        self.calls: list[str] = []

    def search(self, query: str, max_sites: Any = None) -> Any:
        self.calls.append(query)
        if self.error is not None:
            raise self.error
        return self.result


def ok_external_result() -> AggregateResult:
    """最小外部聚合结果（1 条命中、1 个成功站点）；全部为合成数据。"""
    item = AggregateItem(
        standard_number="GB/T 1-2020",
        standard_name="标准化导则",
        status="现行",
        status_key="active",
        confidence="exact",
        sources=["std_gov"],
        rank_score=0.9,
        rank_reason="active/1sites",
    )
    outcome = SiteOutcome(site="std_gov", ok=True, elapsed_ms=10, count=1)
    return AggregateResult(
        query=QUERY,
        enabled=True,
        items=[item],
        sites=[outcome],
        elapsed_ms=20,
        stats=build_stats([outcome], 1, [], []),
        query_kind="keyword",
        normalized_query=QUERY,
        reason="",
    )


def empty_external_result() -> AggregateResult:
    """外部聚合「站点正常但无匹配」的空结果（用于验证本地空/失败时外部占位仍正常）。"""
    outcome = SiteOutcome(site="std_gov", ok=True, elapsed_ms=10, count=0)
    return AggregateResult(
        query=QUERY,
        enabled=True,
        items=[],
        sites=[outcome],
        elapsed_ms=20,
        stats=build_stats([outcome], 0, [], []),
        query_kind="keyword",
        normalized_query=QUERY,
        reason="",
    )


# ── 合成 PDF / 真实 DB ────────────────────────────────────────────────


def make_pdf(dest: Path, pages: int) -> None:
    """把合成 1 页 PDF 合并/复制为 ``pages`` 页（每页文字相同；仅用于不同页码场景）。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if pages <= 1:
        dest.write_bytes(SAMPLE_PDF.read_bytes())
        return
    reader = PdfReader(str(SAMPLE_PDF))
    writer = PdfWriter()
    for _ in range(pages):
        for page in reader.pages:
            writer.add_page(page)
    with dest.open("wb") as handle:
        writer.write(handle)


def insert_file_index(
    db: Any,
    path: Path | str,
    *,
    logical_code: str = "",
    number: int = 0,
    year: int = 0,
    part: int = -1,
    std_name: str = "",
    status: str = "现行",
    file_hash: str = "legacy",
    scanned_at: str = "2026-12-28T00:00:00+08:00",
    file_status: str | None = None,
) -> None:
    """写入真实 ``file_index`` 行；``file_status=None`` 用表默认 active。"""
    columns = [
        "file_path",
        "logical_code",
        "number",
        "year",
        "part",
        "std_name",
        "file_hash",
        "status",
        "scanned_at",
    ]
    values: list[Any] = [
        str(path),
        logical_code,
        number,
        year,
        part,
        std_name,
        file_hash,
        status,
        scanned_at,
    ]
    if file_status is not None:
        columns.append("file_status")
        values.append(file_status)
    placeholders = ",".join("?" for _ in columns)
    db.execute(f"INSERT INTO file_index ({','.join(columns)}) VALUES ({placeholders})", tuple(values))


def index_document(db: Any, path: Path | str) -> Any:
    """真实 ``index_pdf``：建 lineage/作业/文本索引；返回 BIndexResult。"""
    return index_pdf(db, path, config_from_settings(None))


def insert_archive_job(db: Any, *, lineage_id: str, seq: int, status: str) -> str:
    """插入满足 archive_pdf_job CHECK 约束的受控作业行；返回 job_id。

    仅用于 P2-05/P2-07(d) 的受控覆盖（非 p2-06 真实回填数据）；COMPLETED 由 index_pdf 产生。
    """
    status = status.upper()
    if status not in ("PENDING", "PROCESSING", "PARTIAL", "FAILED", "SKIPPED"):
        raise ValueError(f"unsupported synthetic job status: {status}")
    now = "2026-12-29T00:00:00+08:00"
    job_id = ("01TESTJOB" + f"{seq:04d}").ljust(26, "0")
    spec: dict[str, Any] = {
        "result_type": None,
        "index_state": "NOT_INDEXED",
        "skip_reason": None,
        "failure_code": None,
        "failure_kind": None,
        "finished_at": None,
    }
    if status == "PARTIAL":
        spec.update(result_type="B", index_state="PARTIALLY_INDEXED", finished_at=now)
    elif status == "FAILED":
        spec.update(
            result_type="NA",
            index_state="FAILED",
            failure_code="TEST_FAULT",
            failure_kind="PERMANENT",
            finished_at=now,
        )
    elif status == "SKIPPED":
        spec.update(result_type="NA", index_state="NOT_NEEDED", skip_reason="test-encrypted", finished_at=now)
    db.execute(
        "INSERT INTO archive_pdf_job (job_id,lineage_id,job_key,pipeline_version,config_snapshot_hash,"
        "config_snapshot,status,result_type,index_state,skip_reason,failure_code,failure_kind,"
        "attempt_count,created_at,updated_at,finished_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            job_id,
            lineage_id,
            f"TEST-JOB-{seq:04d}-{status}",
            "test-v1",
            "a" * 64,
            '{"test":true}',
            status,
            spec["result_type"],
            spec["index_state"],
            spec["skip_reason"],
            spec["failure_code"],
            spec["failure_kind"],
            0,
            now,
            now,
            spec["finished_at"],
        ),
    )
    return job_id


def sql_counts(db: Any) -> dict[str, Any]:
    """独立 SQL 计算覆盖率口径（用于与 local_pdf_coverage/UI 标签核对，不调用被测实现）。"""
    active_pdf = "COALESCE(lower(file_status), 'active') = 'active' AND lower(file_path) LIKE '%.pdf'"
    total = int((db.fetchone(f"SELECT COUNT(*) AS n FROM file_index WHERE {active_pdf}") or {}).get("n") or 0)
    indexed = int(
        (
            db.fetchone(
                "SELECT COUNT(DISTINCT l.lineage_id) AS n FROM archive_pdf_lineage l "
                "JOIN file_index fi ON fi.file_path = l.current_path "
                "JOIN archive_pdf_text_index ti ON ti.lineage_id = l.lineage_id "
                "AND ti.current_sha256 = l.current_sha256 "
                "WHERE l.file_status = 'ACTIVE' AND COALESCE(lower(fi.file_status), 'active') = 'active' "
                "AND lower(fi.file_path) LIKE '%.pdf'"
            )
            or {}
        ).get("n")
        or 0
    )
    pages_row = (
        db.fetchone(
            "SELECT COUNT(DISTINCT ti.lineage_id || ':' || ti.page_no) AS pages, "
            "COALESCE(SUM(LENGTH(ti.text)), 0) AS chars FROM archive_pdf_text_index ti "
            "JOIN archive_pdf_lineage l ON l.lineage_id = ti.lineage_id "
            "AND l.current_sha256 = ti.current_sha256 "
            "JOIN file_index fi ON fi.file_path = l.current_path "
            "WHERE l.file_status = 'ACTIVE' AND COALESCE(lower(fi.file_status), 'active') = 'active' "
            "AND lower(fi.file_path) LIKE '%.pdf'"
        )
        or {}
    )
    jobs = {key: 0 for key in ("pending", "processing", "completed", "partial", "skipped", "failed")}
    for row in db.fetchall("SELECT status, COUNT(*) AS n FROM archive_pdf_job GROUP BY status"):
        key = str(row.get("status") or "").lower()
        if key in jobs:
            jobs[key] = int(row.get("n") or 0)
    return {
        "total_active_pdfs": total,
        "indexed_active_pdfs": indexed,
        "unindexed_active_pdfs": max(0, total - indexed),
        "indexed_pages": int(pages_row.get("pages") or 0),
        "indexed_chars": int(pages_row.get("chars") or 0),
        "jobs": jobs,
    }


# ── UI 快照（脱敏：片段只记长度）────────────────────────────────────


def button_snapshot(button: QAbstractButton) -> dict[str, Any]:
    """按钮可见/可用/文案/tooltip/可访问名。"""
    return {
        "text": button.text(),
        "visible": button.isVisible(),
        "hidden": button.isHidden(),
        "enabled": button.isEnabled(),
        "tooltip": button.toolTip(),
        "object_name": button.objectName(),
        "accessible_name": button.accessibleName(),
    }


def table_snapshot(table: QTableWidget, *, snippet_cols: Iterable[int] = ()) -> dict[str, Any]:
    """表格列/行/单元格文案与 tooltip；片段列只输出长度，不输出正文。"""
    snippet = set(snippet_cols)
    headers = [
        table.horizontalHeaderItem(col).text() if table.horizontalHeaderItem(col) is not None else ""
        for col in range(table.columnCount())
    ]
    rows: list[list[dict[str, Any]]] = []
    for row in range(table.rowCount()):
        cells: list[dict[str, Any]] = []
        for col in range(table.columnCount()):
            item = table.item(row, col)
            text = item.text() if item is not None else ""
            tooltip = item.toolTip() if item is not None else ""
            if col in snippet:
                cells.append(
                    {
                        "len": len(text),
                        "text_empty": text == "",
                        "tooltip_len": len(tooltip),
                        "tooltip_equals_text": tooltip == text,
                    }
                )
            else:
                cells.append(
                    {
                        "text": text,
                        "tooltip": tooltip,
                        "empty": text == "",
                        "tooltip_equals_text": tooltip == text,
                    }
                )
        rows.append(cells)
    return {
        "columns": headers,
        "column_count": table.columnCount(),
        "row_count": table.rowCount(),
        "current_row": table.currentRow(),
        "snippet_columns": sorted(snippet),
        "rows": rows,
    }


def panel_snapshot(panel: Any) -> dict[str, Any]:
    """本地命中面板完整快照（标签/覆盖率/状态/表/按钮/可访问名）。"""
    return {
        "title": {"text": panel.title_label.text(), "visible": panel.title_label.isVisible()},
        "count": {"text": panel.count_label.text(), "visible": panel.count_label.isVisible()},
        "scope_hint": {"text": panel.scope_label.text(), "visible": panel.scope_label.isVisible()},
        "coverage": {"text": panel.coverage_label.text(), "visible": panel.coverage_label.isVisible()},
        "status": {"text": panel.status_label.text(), "visible": panel.status_label.isVisible()},
        "hint": {"text": panel.hint_label.text(), "visible": panel.hint_label.isVisible()},
        "table": table_snapshot(panel.table, snippet_cols=(4,)),
        "buttons": {
            "retry": button_snapshot(panel.btn_retry),
            "cancel_local": button_snapshot(panel.btn_cancel_local),
            "refresh": button_snapshot(panel.btn_refresh),
            "open": button_snapshot(panel.btn_open),
        },
        "searching": bool(panel._searching),
        "worker_active": panel._worker is not None,
        "accessible": {
            "table": panel.table.accessibleName(),
            "title_label": panel.title_label.accessibleName(),
            "status_label": panel.status_label.accessibleName(),
        },
    }


def dialog_snapshot(dialog: Any) -> dict[str, Any]:
    """真实 AggregateSearchDialog 快照：页签/外部区/本地区/可访问名/主题。"""
    panel = dialog.local_panel
    return {
        "window_title": dialog.windowTitle(),
        "tabs": {
            "main": [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())],
            "main_count": dialog.tabs.count(),
            "main_current": dialog.tabs.currentIndex(),
            "external_sub": [dialog.external_tabs.tabText(i) for i in range(dialog.external_tabs.count())],
            "external_sub_count": dialog.external_tabs.count(),
            "external_sub_current": dialog.external_tabs.currentIndex(),
        },
        "search": {
            "placeholder": dialog.input.placeholderText(),
            "input_text": dialog.input.text(),
            "input_enabled": dialog.input.isEnabled(),
            "btn_search": button_snapshot(dialog.btn_search),
            "btn_cancel": button_snapshot(dialog.btn_cancel),
        },
        "footer": {"btn_close": button_snapshot(dialog.btn_close)},
        "external": {
            "status": {"text": dialog.status_label.text(), "visible": dialog.status_label.isVisible()},
            "shape": {"text": dialog.shape_label.text(), "visible": dialog.shape_label.isVisible()},
            "partial_warning": {
                "text": dialog.partial_warning.text(),
                "visible": dialog.partial_warning.isVisible(),
            },
            "state": {
                "visible": dialog.state_panel.isVisible(),
                "title": dialog.state_title.text(),
                "hint": dialog.state_hint.text(),
                "detail": dialog.state_detail.text(),
            },
            "result_table": table_snapshot(dialog.result_table),
            "site_table": table_snapshot(dialog.site_table),
            "searching": bool(dialog._searching),
            "worker_active": dialog._worker is not None,
        },
        "local": panel_snapshot(panel),
        "accessible": {
            "input_name": dialog.input.accessibleName(),
            "input_description": dialog.input.accessibleDescription(),
            "main_tabs": dialog.tabs.accessibleName(),
            "external_tabs": dialog.external_tabs.accessibleName(),
            "result_table": dialog.result_table.accessibleName(),
            "site_table": dialog.site_table.accessibleName(),
            "local_table": panel.table.accessibleName(),
        },
        "theme": {
            "dialog": getattr(dialog, "theme_name", None),
            "input": getattr(dialog.input, "theme_name", None),
            "result_table": dialog.result_table.theme_name,
            "site_table": dialog.site_table.theme_name,
            "local_table": panel.table.theme_name,
            "btn_search": dialog.btn_search.theme_name,
            "btn_close": dialog.btn_close.theme_name,
            "local_buttons": {
                "retry": panel.btn_retry.theme_name,
                "cancel_local": panel.btn_cancel_local.theme_name,
                "refresh": panel.btn_refresh.theme_name,
                "open": panel.btn_open.theme_name,
            },
        },
    }


def raw_key_hits(root: QWidget) -> list[dict[str, str]]:
    """扫描可见文本/tooltip/可访问名/表格单元格中的 i18n 原始 key；只回 key，不带全文。"""
    hits: list[dict[str, str]] = []

    def _scan(kind: str, name: str, text: str) -> None:
        if not text:
            return
        for match in _RAW_KEY_RE.findall(text):
            hits.append({"kind": kind, "widget": name, "key": match})

    for label in root.findChildren(QLabel):
        if label.isVisible():
            _scan("label", label.objectName(), label.text())
            _scan("label.tooltip", label.objectName(), label.toolTip())
        _scan("label.accessible", label.objectName(), label.accessibleName())
    for button in root.findChildren(QAbstractButton):
        if button.isVisible():
            _scan("button", button.objectName(), button.text())
            _scan("button.tooltip", button.objectName(), button.toolTip())
        _scan("button.accessible", button.objectName(), button.accessibleName())
    for tabs in root.findChildren(QTabWidget):
        for index in range(tabs.count()):
            _scan("tab", tabs.objectName() or "tabs", tabs.tabText(index))
            _scan("tab.tooltip", tabs.objectName() or "tabs", tabs.tabToolTip(index))
    for table in root.findChildren(QTableWidget):
        for col in range(table.columnCount()):
            header = table.horizontalHeaderItem(col)
            if header is not None:
                _scan("header", table.objectName(), header.text())
        for row in range(table.rowCount()):
            for col in range(table.columnCount()):
                item = table.item(row, col)
                if item is not None:
                    _scan("cell", table.objectName(), item.text())
                    _scan("cell.tooltip", table.objectName(), item.toolTip())
    _scan("window", "windowTitle", root.windowTitle())
    return hits


def _table_cells(table: QTableWidget) -> list[tuple[int, int, str, str]]:
    """(row, col, text, tooltip) 列表；供 tooltip 断言（调用方不记录片段正文）。"""
    cells: list[tuple[int, int, str, str]] = []
    for row in range(table.rowCount()):
        for col in range(table.columnCount()):
            item = table.item(row, col)
            text = item.text() if item is not None else ""
            tooltip = item.toolTip() if item is not None else ""
            cells.append((row, col, text, tooltip))
    return cells


def tooltip_mismatches(table: QTableWidget, *, snippet_cols: Iterable[int] = ()) -> list[str]:
    """返回「非空单元格 tooltip 不等于完整值 / 空单元格残留 tooltip」的描述（不含正文）。"""
    snippet = set(snippet_cols)
    problems: list[str] = []
    for row, col, text, tooltip in _table_cells(table):
        if text:
            if tooltip != text:
                if col in snippet:
                    problems.append(f"r{row}c{col}:len={len(text)},tip_len={len(tooltip)}")
                else:
                    problems.append(f"r{row}c{col}:tooltip!=text")
        elif tooltip:
            problems.append(f"r{row}c{col}:empty_cell_has_tooltip")
    return problems


def cell_texts(table: QTableWidget, col: int) -> list[str]:
    """取某列全部文本（状态列等非敏感列用）。"""
    return [table.item(row, col).text() if table.item(row, col) is not None else "" for row in range(table.rowCount())]


# ── 证据写入 / 记录 ─────────────────────────────────────────────────


def raw_dir() -> Path | None:
    """证据原始 JSONL 目录；未配置时返回 None（普通测试运行不写仓库）。"""
    value = os.environ.get("PILOTSTD_EVIDENCE_RAW_DIR", "").strip()
    return Path(value) if value else None


def emit(record_type: str, payload: dict[str, Any]) -> None:
    """按 record_type 追加一行 JSON 到 raw 目录；未配置目录时不落盘。"""
    directory = raw_dir()
    if directory is None:
        return
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record_type}.jsonl"
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    with _RAW_LOCK:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def now_iso() -> str:
    """本地时区 ISO 时间（秒）。"""
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def nodeid() -> str:
    """当前 pytest nodeid（去掉阶段后缀），供证据与日志交叉引用。"""
    raw = os.environ.get("PYTEST_CURRENT_TEST", "")
    return raw.split(" (")[0] if raw else ""


def scale_snapshot(widget: QWidget) -> dict[str, Any]:
    """记录 DPI 缩放来源与实测 devicePixelRatio（不推断视觉对比度）。"""
    screen = QApplication.primaryScreen()
    return {
        "QT_SCALE_FACTOR": os.environ.get("QT_SCALE_FACTOR", "") or None,
        "QT_SCREEN_SCALE_FACTORS": os.environ.get("QT_SCREEN_SCALE_FACTORS", "") or None,
        "QT_QPA_PLATFORM": os.environ.get("QT_QPA_PLATFORM", "") or None,
        "device_pixel_ratio": float(widget.devicePixelRatioF()),
        "primary_screen_dpr": float(screen.devicePixelRatio()) if screen is not None else None,
    }


def _short_error(exc: BaseException, limit: int = 700) -> str:
    """异常摘要（截断）；调用方的错误消息均不含片段正文。"""
    text = f"{type(exc).__name__}: {exc}"
    return text if len(text) <= limit else text[:limit] + "…"


def record_checks(
    record_type: str,
    base: dict[str, Any],
    checks: Iterable[tuple[str, Callable[[], None]]],
    *,
    id_key: str = "id",
) -> dict[str, Any]:
    """执行断言要点 → 写入 JSONL 记录 → 若有失败则抛 AssertionError（不以 skip 掩盖）。"""
    results: list[dict[str, Any]] = []
    for point, fn in checks:
        try:
            fn()
            results.append({"point": point, "passed": True})
        except Exception as exc:  # noqa: BLE001 - 证据记录：逐条记录失败原因后统一失败
            results.append({"point": point, "passed": False, "error": _short_error(exc)})
    passed = all(item["passed"] for item in results)
    payload = dict(base)
    payload["checks"] = results
    payload["assertion_points"] = [point for point, _fn in checks]
    payload["passed"] = passed
    payload["recorded_at"] = now_iso()
    payload["pytest_nodeid"] = nodeid()
    if id_key:
        payload.setdefault(id_key, payload.get("state_id") or payload.get("combo_id") or "unknown")
    emit(record_type, payload)
    if not passed:
        failures = [f"{item['point']}: {item['error']}" for item in results if not item["passed"]]
        raise AssertionError(f"{record_type} checks failed: " + " | ".join(failures))
    return payload
