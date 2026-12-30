# 模块：项目/归档PDF/本地检索运行期指标
"""本地 PDF 全文检索的运行期埋点、汇总与 FTS 启动阈值判定（2026-12-30）。

## 落盘与隐私

- 仅记录查询特征与结果计数，**不接收、不落盘查询原文、分词、片段、标准号、
  文件路径或用户标识**；来源仅 `win`（Windows 聚合搜索）/`web`（Web 聚合入口）。
- JSONL 默认写入宿主 ``data_dir/metrics/local_pdf_search_metrics.jsonl``，与环境/用户
  数据库、``win_query_history``、``b_search`` 运行日志明确分离；可用环境变量
  ``PILOTSTD_LOCAL_PDF_SEARCH_METRICS_FILE`` 覆盖（测试/离线分析）。
- 单条记录采用同步 best-effort 追加（进程内线程锁 + 行写 + flush/fsync）；写失败只
  告警、不抛出，不影响检索结果。搜索耗时在写盘前完成计量，埋点自身耗时不计入。

## 阈值口径（2026-12-30；达到阈值启动 FTS/索引优化“评估”，不自动切换）

- **规模前导**：ACTIVE 当前版本文本行 ≥ 25,000 或字符 ≥ 20,000,000。
- **真实时延**：当前 7 天窗口内单字查询耗时的 p95 > 1000 ms 且样本 ≥ 20，并满足
  “连续两个 7 天窗口均如此”；或当前窗口任意单字查询耗时 > 1500 ms（硬上限）。
  时延样本包含 ok/timeout/cancelled/error 的实际耗时。
- **频率优先级**：`“命中页数大”` 的操作化定义为“成功单字查询的命中页数 p95 ≥ 1,000
  页且样本 ≥ 20”；在此前提下，单字查询占比 ≥ 10%（当前窗口全部检索 ≥ 20 条）或
  单字查询 ≥ 50 次/日（窗口内单字条数 / window_days）。占比/频次也包含非 ok 记录。
- 窗口为滚动窗口：当前 ``[now - N 天, now]``，上一窗口 ``[now - 2N 天, now - N 天)``；
  两者不重叠。p95 采用 nearest-rank（``ceil(0.95 * n)`` 对应升序位置）。

本模块只负责写入与读回；窗口汇总/阈值判定在 `b_search_thresholds`（纯计算）。
"""

from __future__ import annotations

import json
import logging
import math
import os
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence, TypeGuard

from pilotstd.core.time_utils import iso_now

logger = logging.getLogger(__name__)

# 指标记录 schema 版本，字段不兼容时递增，便于拒绝旧/坏记录。
SCHEMA_VERSION = 1
SOURCES = ("win", "web")
OUTCOMES = ("ok", "timeout", "cancelled", "error")
# 阈值默认按 7 天滚动窗口评估，与调研口径一致。
DEFAULT_WINDOW_DAYS = 7
# 单字时延 p95 至少 20 条样本才可判定，避免小样本误触发。
MIN_SINGLE_CHAR_SAMPLES = 20
# 频率占比至少 20 条总检索才可判定，避免偶发单字查询被放大。
MIN_FREQUENCY_QUERIES = 20
# 命中页数 p95 至少 20 条成功单字样本，避免小样本抬高命中页。
MIN_MATCHED_PAGE_SAMPLES = 20
# “命中页数大”的操作化阈值：1,000 页 p95；调整须显式记录。
LARGE_HIT_PAGES_P95 = 1000
# 单字 p95 软目标阈值 1,000ms；超过并连续两窗口才建议评估。
SINGLE_CHAR_P95_GT_MS = 1000.0
# 单字硬上限 1,500ms；任一超限即触发评估信号。
SINGLE_CHAR_HARD_LIMIT_MS = 1500.0
# 单字查询占比阈值 10%，用于频率优先评估。
SINGLE_CHAR_SHARE_THRESHOLD = 0.10
# 单字查询日均阈值 50 次/日（按窗口天数折算），用于频率优先评估。
SINGLE_CHAR_PER_DAY_THRESHOLD = 50.0
# 规模前导阈值：ACTIVE 文本行 25,000；与 50x 实测 80% 对齐。
SCALE_TEXT_ROWS_THRESHOLD = 25_000
# 规模前导阈值：ACTIVE 索引字符 20,000,000；避免只看行数漏判大页。
SCALE_INDEXED_CHARS_THRESHOLD = 20_000_000

METRICS_ENV = "PILOTSTD_LOCAL_PDF_SEARCH_METRICS_FILE"
METRICS_RELATIVE_PATH = ("metrics", "local_pdf_search_metrics.jsonl")
_WRITE_LOCK = threading.Lock()


# 读回结果载体；坏行只计数，不在日志中回显原始行（防止潜在敏感内容入日志）。
@dataclass(frozen=True)
class MetricLog:
    """一次指标文件读取结果（坏行只计数，不在日志中回显原始行）。"""

    records: list[dict[str, Any]]
    invalid_lines: int
    file_present: bool


def metrics_path(path: str | Path | None = None) -> Path:
    """返回指标 JSONL 路径：显式参数 > 环境变量 > 宿主 data_dir/metrics。"""
    # 显式路径优先，便于测试/离线分析，避免受宿主环境变量影响。
    if path is not None:
        return Path(path).expanduser()
    override = os.environ.get(METRICS_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    from pilotstd.core.config.host_paths import current

    return Path(current().data_dir).joinpath(*METRICS_RELATIVE_PATH)


# 查询特征只由词长派生：单字=整条查询仅一个 1 字符词；短词=任一词长度 <3（与 M3 回退口径一致）。
def _query_features(term_lengths: Sequence[int]) -> dict[str, Any]:
    """由词长计算查询特征；入参不含任何词面文本。"""
    lengths = list(term_lengths)
    return {
        "term_count": len(lengths),
        "term_lengths": lengths,
        "is_single_char": len(lengths) == 1 and lengths[0] == 1,
        "is_short_word": any(length < 3 for length in lengths),
    }


def _is_number(value: Any) -> TypeGuard[int | float]:
    """数值校验：拒绝 bool、NaN/Inf；用于写入与读回字段。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def parse_metric_ts(value: Any) -> datetime | None:
    """解析带时区的 ISO 8601 时间；无时区/非法值返回 None（不猜测时区）。"""
    # 空/非字符串时间戳直接判非法，避免猜测时区或写出坏记录。
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(text)
    # 解析失败不抛错，避免坏时间戳让整条记录读取失败。
    except ValueError:
        # 非法旧值按坏时间戳处理（读回时计入坏行），不猜测时区也不回显原文。
        parsed = None
    return parsed if parsed is not None and parsed.tzinfo is not None else None


def record_search_metric(
    *,
    source: str,
    query_chars: int,
    term_lengths: Sequence[int],
    duration_ms: float,
    matched_pages: int | None,
    returned_hits: int,
    limit: int,
    outcome: str,
    ts: str | None = None,
    path: str | Path | None = None,
) -> bool:
    """追加一条本地检索指标；入参只有词长特征/计数/耗时，不接收查询原文或词面。

    返回是否成功落盘；参数非法、目录创建、写盘或 fsync 失败均只告警并返回 False，
    调用方（检索主链路）不得因此失败。`ts` 缺省取当前时间（带偏移的秒级 ISO）。
    """
    # 先校验入参再拼装记录；所有异常收敛为告警 + False，由调用方忽略，不中断检索。
    written = False
    try:
        if source not in SOURCES:
            raise ValueError("unsupported search metric source")
        if outcome not in OUTCOMES:
            raise ValueError("unsupported search metric outcome")
        # 非法/负耗时直接拒绝，避免坏记录污染 p95 与阈值判断。
        if not _is_number(duration_ms) or float(duration_ms) < 0:
            raise ValueError("invalid duration")
        # 负字符数无意义，拒绝以防坏数据进入汇总。
        if not isinstance(query_chars, int) or isinstance(query_chars, bool) or query_chars < 0:
            raise ValueError("invalid query_chars")
        # 负结果数会扭曲规模分布，直接拒绝。
        if not isinstance(returned_hits, int) or isinstance(returned_hits, bool) or returned_hits < 0:
            raise ValueError("invalid returned_hits")
        # limit 必须为正整数，避免非法分页/上限统计。
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("invalid limit")
        # matched_pages 可为空（非 ok），但负命中页无意义，拒绝。
        if matched_pages is not None and (
            not isinstance(matched_pages, int) or isinstance(matched_pages, bool) or matched_pages < 0
        ):
            raise ValueError("invalid matched_pages")
        timestamp = ts if ts is not None else iso_now()
        if parse_metric_ts(timestamp) is None:
            raise ValueError("invalid timestamp")
        # 词长必须为非空正整数列表，避免非法特征污染单字/短词判定。
        if isinstance(term_lengths, str) or not term_lengths or any(
            not isinstance(length, int) or isinstance(length, bool) or length < 1 for length in term_lengths
        ):
            raise ValueError("invalid term_lengths")
        clean_lengths = list(term_lengths)
        # 最小维度字段集：来源/时间戳/词长与单字短词标记/耗时/命中页/返回规模/outcome；
        # 不接收也不写查询原文、词面、片段、路径或用户标识。
        record: dict[str, Any] = {
            "schema": SCHEMA_VERSION,
            "ts": timestamp,
            "source": source,
            "query_chars": query_chars,
            **_query_features(clean_lengths),
            "duration_ms": round(float(duration_ms), 3),
            "matched_pages": matched_pages,
            "returned_hits": returned_hits,
            "limit": limit,
            "outcome": outcome,
        }
        target = metrics_path(path)
        payload = (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        # 进程内锁串行化追加；每次落盘后 flush + fsync，避免进程异常退出丢最后一条。
        with _WRITE_LOCK:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("ab") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
        written = True
    except Exception as exc:  # noqa: BLE001 - 埋点失败不得影响检索主链路，只留告警
        logger.warning("local pdf search metric write failed: %s", exc)
    return written


def _valid_record(record: Any) -> bool:
    """校验读回的记录结构与一致性；坏行跳过，避免污染阈值统计。"""
    # schema/时间戳/来源/outcome 为必填枚举，数值字段拒绝 bool/NaN/Inf；特征位须与词长自洽。
    if not isinstance(record, dict) or record.get("schema") != SCHEMA_VERSION:
        return False
    if parse_metric_ts(record.get("ts")) is None:
        return False
    if record.get("source") not in SOURCES or record.get("outcome") not in OUTCOMES:
        return False
    duration = record.get("duration_ms")
    # 读回时拒绝非法/负耗时，坏行只计数并跳过，避免污染统计。
    if not _is_number(duration) or float(duration) < 0:
        return False
    for key in ("query_chars", "returned_hits"):
        value = record.get(key)
        # 读回时拒绝负/非整数计数，避免坏数据进入分布。
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return False
    limit = record.get("limit")
    # 读回时 limit 必须为正整数，避免坏记录参与汇总。
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        return False
    matched = record.get("matched_pages")
    # 读回时 matched_pages 允许空但拒绝负值，避免命中规模被拉低。
    if matched is not None and (not isinstance(matched, int) or isinstance(matched, bool) or matched < 0):
        return False
    term_count, term_lengths = record.get("term_count"), record.get("term_lengths")
    # 读回时 term_count 至少为 1，避免空特征记录混入。
    if not isinstance(term_count, int) or isinstance(term_count, bool) or term_count < 1:
        return False
    # 读回时词长列表必须与 term_count 一致，避免特征残缺。
    if not isinstance(term_lengths, list) or len(term_lengths) != term_count:
        return False
    # 读回时词长必须为正整数，避免单字/短词判定失真。
    if any(not isinstance(length, int) or isinstance(length, bool) or length < 1 for length in term_lengths):
        return False
    expected_features = _query_features(term_lengths)
    for key in ("is_single_char", "is_short_word"):
        # 特征位必须与词长自洽，拒绝被手工篡改/损坏的记录。
        if record.get(key) is not expected_features[key]:
            return False
    return True


def load_metrics(path: str | Path | None = None) -> MetricLog:
    """读取并校验 JSONL；逐行容忍坏行并计数，文件不存在视为空而非错误。

    读取失败（如权限/IO）向上抛出，由 CLI 转为非零退出；单行 JSON 错误或字段非法
    只记告警，不回显行内容，防止潜在敏感数据进入日志。
    """
    target = metrics_path(path)
    # 文件不存在视为空数据而非错误，避免首次运行就报错。
    if not target.is_file():
        return MetricLog(records=[], invalid_lines=0, file_present=False)
    records: list[dict[str, Any]] = []
    invalid = 0
    # 逐行解析；空行、坏 JSON、字段不合法都记为坏行，但不影响其余记录。
    with target.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                invalid += 1
                continue
            try:
                parsed = json.loads(text)
            # 坏 JSON 行仅计数并告警，跳过以保留其余记录且不回显原文。
            except json.JSONDecodeError:
                logger.warning("local pdf search metric line %d is not valid json", line_no)
                invalid += 1
                continue
            if not _valid_record(parsed):
                logger.warning("local pdf search metric line %d failed validation", line_no)
                invalid += 1
                continue
            records.append(parsed)
    return MetricLog(records=records, invalid_lines=invalid, file_present=True)
