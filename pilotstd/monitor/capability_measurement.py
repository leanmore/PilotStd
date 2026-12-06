# 模块：项目/监控/能力书两轮实测输入契约（文件型维护 op 的输入层）
"""能力书回写 P0 的**实测输入契约 + 两轮聚合规则**（纯文件/纯函数，零 DB、零网络）。

输入口径（2026-12-06 主控确认；仓库不提交生产原始数据）
------------------------------------------------------------
`rounds` = 两个 **measurement JSON 文件标识**，限定目录
`<data_dir>/capability_measurements/<run_id>.json`（`<data_dir>` = 数据卷，Docker 为 `/app/data`）；
**不在 config/ 下**（config 是权威配置/人工可改，实测 JSON 属运行时数据）。
标识写法 `<run_id>` 或 `<run_id>.json`；不接受 `..`/路径分隔符（防越界读）。
仓库只提交说明文档与测试夹具，生产原始文件由实测 lane 投放到数据卷。

单轮文件结构（结构校验失败 → op 层 422 `measurement_invalid`）::

    {
      "run_id": "adapter_capability_full_r2_20261206-093041",   # 可缺省，缺省取文件标识
      "round": "round2",                                       # 仅元信息
      "generated_at": "2026-12-06T09:30:41+08:00",             # 与 finished_at 二选一
      "finished_at":  "2026-12-06T09:45:00+08:00",             # 优先取本字段（轮次间隔判据）
      "sites": {                                               # 也可为 [{site_id, ...}, ...]
        "hbba": {"exact": 3, "semi": 0, "miss": 0,
                  "name_hit": 1, "name_miss": 0,
                  "sample_size": 8, "measured_at": "2026-12-06"}
      }
    }

- `exact/semi/miss` 必填非负整数；`name_hit/name_miss/sample_size` 可选非负整数；
- 时间取 `finished_at` → `generated_at` → 文件名里的 `YYYYMMDD-HHMMSS` / `YYYY-MM-DD`
  （ISO 8601；无时区按 UTC；仅有日期按 UTC 当日 00:00）；
- **两轮要求**：`rounds[0]` 必须不晚于 `rounds[1]`（否则 422 `rounds_order_invalid`），
  且结束时间间隔 ≥ **6 小时**（否则 422 `rounds_interval_too_short`）。

聚合规则（用户拍板口径，`aggregate_status` 是唯一实现）
----------------------------------------------------------
单轮站点状态 = `miss`（miss>0）> `semi`（semi>0）> `exact`；两轮合并：

| 情况 | aggregate.status | unstable |
|------|------------------|----------|
| 两轮都 exact | exact | false |
| 一轮 exact、另一轮 semi | semi | true |
| 两轮都 semi（或任一轮含 semi 且无 miss） | semi | true |
| 任一 miss | miss | true |
| 任一轮缺失该站（或该轮样本数为 0） | **不写该站** | — |

写回字段（只动 `status.*` 测量口径，**不改路由字段/站点集**）：`measurement_status=measured`、
`measured_at`（较晚一轮的日期）、`sample_size`（较晚一轮的 `sample_size`，缺省 =
`exact+semi+miss`）、`measurement_round1`/`measurement_round2`（原始计数 + `source=run_id`）、
`measurement_aggregate={status, unstable}`。`historical_hit_rate` 属路由排序字段，本 op 不写。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pilotstd.core.config import get_data_dir

#: 实测文件目录名（数据卷挂载目录；仓库只放说明文档）
MEASUREMENTS_DIRNAME = "capability_measurements"
#: 两轮最小间隔（秒）：6 小时——同日连测无法覆盖站点波动，用户明确要求
ROUND_MIN_INTERVAL_SECONDS = 6 * 60 * 60

STATUS_EXACT = "exact"
STATUS_SEMI = "semi"
STATUS_MISS = "miss"
ROUND_STATUSES = (STATUS_EXACT, STATUS_SEMI, STATUS_MISS)
#: 每轮原始的必填计数（聚合只看这三项）
COUNT_KEYS = ("exact", "semi", "miss")
#: 可选计数（名称检索命中/未命中；有则原样保留，无则不写）
OPTIONAL_COUNT_KEYS = ("name_hit", "name_miss")
#: 标识合法字符：run_id 形态（含旧报告 `report-2026-12-05-1554`）
_ROUND_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
#: 文件名时间兜底：`..._20261206-093041...` / `...2026-12-06...`
_FILENAME_TS_RE = re.compile(r"(?<!\d)(\d{4})-?(\d{2})-?(\d{2})[-_]?(\d{2})(\d{2})(\d{2})(?!\d)")
_FILENAME_DATE_RE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")


class MeasurementError(ValueError):
    """实测输入不合契约：`code` 由 op 层映射为 422（`measurement_invalid` 等）。"""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail or code)
        self.code = code
        self.detail = detail or code


@dataclass(frozen=True)
class RoundData:
    """一轮实测的只读快照（`sites` 为 site_id → 计数/可选元信息）。"""

    run_id: str
    finished_at: datetime
    sites: dict[str, dict[str, Any]] = field(default_factory=dict)
    path: str = ""


@dataclass(frozen=True)
class AggregationResult:
    """两轮聚合结果：`targets` 只含两轮都有数据的站点（其余进 `missing`）。"""

    targets: dict[str, dict[str, Any]] = field(default_factory=dict)
    unstable: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def measurements_dir(config_yaml_path: str | None = None) -> Path:
    """返回**数据卷**下的 `capability_measurements/` 目录（不创建）。

    路径固定为 `<data_dir>/capability_measurements`；`config_yaml_path` 仅为兼容旧调用保留，
    不参与定位——实测文件属运行时数据，禁止放 `config/`（主控 2026-12-06 决策）。
    """
    return Path(get_data_dir()).resolve() / MEASUREMENTS_DIRNAME


def normalize_round_identifiers(rounds: Any) -> tuple[str, str]:
    """校验 `rounds=[id1,id2]` 并归一化标识（去 `.json` 后缀）；非法 → `MeasurementError`。"""
    if not isinstance(rounds, (list, tuple)) or len(rounds) != 2:
        raise MeasurementError("rounds_required", "rounds must be a list of exactly two measurement ids")
    identifiers: list[str] = []
    for raw in rounds:
        identifier = str(raw or "").strip()
        if identifier.lower().endswith(".json"):
            identifier = identifier[:-5]
        if not identifier or not _ROUND_ID_RE.match(identifier) or ".." in identifier:
            raise MeasurementError(
                "rounds_invalid",
                f"invalid measurement id: {raw!r} (only <run_id> inside {MEASUREMENTS_DIRNAME}/)",
            )
        identifiers.append(identifier)
    if identifiers[0] == identifiers[1]:
        raise MeasurementError("rounds_invalid", "rounds must reference two different measurement files")
    return identifiers[0], identifiers[1]


def _parse_timestamp(value: Any, path: Path, field_name: str) -> datetime:
    """解析 ISO 8601 时间（无时区按 UTC；仅日期按当日 00:00 UTC）。"""
    if not isinstance(value, str) or not value.strip():
        raise MeasurementError("measurement_invalid", f"{path.name}: {field_name} must be a non-empty ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise MeasurementError("measurement_invalid", f"{path.name}: {field_name}={value!r} is not ISO 8601") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _timestamp_from_filename(path: Path) -> datetime:
    """从文件名兜底解析轮次结束时间（`finished_at`/`generated_at` 都缺省时使用）。"""
    stem = path.stem
    match = _FILENAME_TS_RE.search(stem)
    if match:
        year, month, day, hour, minute, second = (int(part) for part in match.groups())
        return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    date_match = _FILENAME_DATE_RE.search(stem)
    if date_match:
        year, month, day = (int(part) for part in date_match.groups())
        return datetime(year, month, day, tzinfo=timezone.utc)
    raise MeasurementError(
        "measurement_invalid",
        f"{path.name}: missing finished_at/generated_at and no timestamp in filename",
    )


def _count(value: Any, path: Path, site_id: str, key: str, *, required: bool) -> int | None:
    """校验单个计数字段（非负整数；可选字段缺省返回 None）。"""
    if value is None:
        if required:
            raise MeasurementError("measurement_invalid", f"{path.name}: site {site_id!r} missing {key}")
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise MeasurementError(
            "measurement_invalid", f"{path.name}: site {site_id!r}.{key} must be a non-negative int, got {value!r}"
        )
    return value


def _normalize_site_entry(site_id: str, entry: Any, path: Path) -> dict[str, Any]:
    """校验一个站点的单轮计数，返回只含白名单字段的映射。"""
    if not isinstance(entry, dict):
        raise MeasurementError("measurement_invalid", f"{path.name}: site {site_id!r} must be a mapping")
    counts: dict[str, Any] = {}
    for key in COUNT_KEYS:
        counts[key] = _count(entry.get(key), path, site_id, key, required=True)
    for key in OPTIONAL_COUNT_KEYS:
        value = _count(entry.get(key), path, site_id, key, required=False)
        if value is not None:
            counts[key] = value
    sample_size = _count(entry.get("sample_size"), path, site_id, "sample_size", required=False)
    if sample_size is not None:
        counts["sample_size"] = sample_size
    measured_at = entry.get("measured_at")
    if measured_at is not None:
        counts["measured_at"] = _parse_timestamp(measured_at, path, f"site {site_id!r}.measured_at").date().isoformat()
    return counts


def _normalize_sites(payload: Any, path: Path) -> dict[str, dict[str, Any]]:
    """把 `sites`（映射或 `[{site_id,...}]` 列表）归一化为 site_id → 白名单计数映射。"""
    raw_sites = payload.get("sites") if isinstance(payload, dict) else None
    if isinstance(raw_sites, dict):
        items: list[tuple[str, Any]] = [(str(site_id), entry) for site_id, entry in raw_sites.items()]
    elif isinstance(raw_sites, list):
        items = []
        for entry in raw_sites:
            if not isinstance(entry, dict) or not entry.get("site_id"):
                raise MeasurementError("measurement_invalid", f"{path.name}: sites[] item missing site_id")
            items.append((str(entry["site_id"]), entry))
    else:
        raise MeasurementError("measurement_invalid", f"{path.name}: sites must be a mapping or a list")
    sites: dict[str, dict[str, Any]] = {}
    for site_id, entry in items:
        if not site_id:
            raise MeasurementError("measurement_invalid", f"{path.name}: empty site_id")
        if site_id in sites:
            raise MeasurementError("measurement_invalid", f"{path.name}: duplicated site_id {site_id!r}")
        sites[site_id] = _normalize_site_entry(site_id, entry, path)
    return sites


def load_round(config_yaml_path: str, identifier: str) -> RoundData:
    """读取并校验一轮实测文件；文件缺失/JSON/结构不合法 → `MeasurementError`。"""
    directory = measurements_dir(config_yaml_path).resolve()
    path = (directory / f"{identifier}.json").resolve()
    if path.parent != directory:
        raise MeasurementError("rounds_invalid", f"measurement id escapes {MEASUREMENTS_DIRNAME}/: {identifier!r}")
    if not path.is_file():
        raise MeasurementError("measurement_missing", f"measurement file not found: {path.name}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise MeasurementError("measurement_invalid", f"{path.name}: cannot parse JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise MeasurementError("measurement_invalid", f"{path.name}: root must be a mapping")
    finished_at = (
        _parse_timestamp(payload["finished_at"], path, "finished_at")
        if payload.get("finished_at") is not None
        else _parse_timestamp(payload["generated_at"], path, "generated_at")
        if payload.get("generated_at") is not None
        else _timestamp_from_filename(path)
    )
    run_id = str(payload.get("run_id") or identifier)
    return RoundData(run_id=run_id, finished_at=finished_at, sites=_normalize_sites(payload, path), path=str(path))


def has_samples(counts: dict[str, Any]) -> bool:
    """该站该轮是否有实测样本（三项计数全 0 视为「未测」，按缺失处理）。"""
    # 「站点键存在但样本为 0」不等于测过：实测 lane 的文件可能包含未命中样本的占位行，
    # 若把它当有效数据会产出 exact/miss 误判；按缺失处理（不写该站）是保守口径。
    return sum(int(counts.get(key) or 0) for key in COUNT_KEYS) > 0


def round_status(counts: dict[str, Any]) -> str:
    """单轮站点状态：miss > semi > exact（无样本返回空串）。"""
    # 生产基线口径（njbz365：exact=2,semi=1）聚合为 semi：单轮存在 semi 即不视为「全 exact」，
    # 因此 semi 优先级高于 exact；miss 最高。
    if int(counts.get("miss") or 0) > 0:
        return STATUS_MISS
    if int(counts.get("semi") or 0) > 0:
        return STATUS_SEMI
    if int(counts.get("exact") or 0) > 0:
        return STATUS_EXACT
    return ""


def aggregate_status(status1: str, status2: str) -> tuple[str, bool]:
    """两轮状态合并（用户规则唯一实现）：返回 `(status, unstable)`。"""
    if status1 == STATUS_MISS or status2 == STATUS_MISS:
        return STATUS_MISS, True
    if status1 == STATUS_EXACT and status2 == STATUS_EXACT:
        return STATUS_EXACT, False
    return STATUS_SEMI, True


def validate_round_pair(round1: RoundData, round2: RoundData) -> float:
    """校验两轮顺序（round1 不晚于 round2）与最小间隔（≥6h）；返回间隔秒数。"""
    # 顺序与间隔是两个独立失败码：顺序反了是「用户把参数传反」，间隔不足是「实测不够分离」，
    # 前端/重跑口径不同，不合并成一条错误。
    delta_seconds = (round2.finished_at - round1.finished_at).total_seconds()
    if delta_seconds < 0:
        raise MeasurementError(
            "rounds_order_invalid",
            f"rounds[0] finished later than rounds[1] ({round1.run_id} > {round2.run_id}); run1 must be earlier",
        )
    if delta_seconds < ROUND_MIN_INTERVAL_SECONDS:
        raise MeasurementError(
            "rounds_interval_too_short",
            f"rounds interval {delta_seconds / 3600:.2f}h < required 6h "
            f"({round1.finished_at.isoformat()} → {round2.finished_at.isoformat()})",
        )
    return delta_seconds


def _raw_round(counts: dict[str, Any], round_data: RoundData) -> dict[str, Any]:
    """原始轮次写回值：计数白名单 + `source`（run_id），用于 measurement_roundN。"""
    raw: dict[str, Any] = {}
    for key in (*COUNT_KEYS, *OPTIONAL_COUNT_KEYS):
        if key in counts:
            raw[key] = int(counts[key])
    raw["source"] = round_data.run_id
    return raw


def _target_fields(
    round1: RoundData, round2: RoundData, counts1: dict[str, Any], counts2: dict[str, Any]
) -> dict[str, Any]:
    """按聚合规则生成单个站点的 `status.*` 目标值（只含测量口径字段）。"""
    status, unstable = aggregate_status(round_status(counts1), round_status(counts2))
    measured_at = counts2.get("measured_at") or round2.finished_at.date().isoformat()
    sample_size = counts2.get("sample_size")
    if sample_size is None:
        sample_size = sum(int(counts2.get(key) or 0) for key in COUNT_KEYS)
    return {
        "measurement_status": "measured",
        "measured_at": str(measured_at),
        "sample_size": int(sample_size),
        "measurement_round1": _raw_round(counts1, round1),
        "measurement_round2": _raw_round(counts2, round2),
        "measurement_aggregate": {"status": status, "unstable": unstable},
    }


def aggregate_rounds(round1: RoundData, round2: RoundData) -> AggregationResult:
    """两轮聚合：两轮都有样本的站点进 `targets`，其余进 `missing`（op 层不写该站）。"""
    targets: dict[str, dict[str, Any]] = {}
    unstable: list[str] = []
    missing: list[str] = []
    for site_id in sorted(set(round1.sites) | set(round2.sites)):
        counts1 = round1.sites.get(site_id)
        counts2 = round2.sites.get(site_id)
        if not counts1 or not counts2 or not has_samples(counts1) or not has_samples(counts2):
            missing.append(site_id)
            continue
        fields = _target_fields(round1, round2, counts1, counts2)
        targets[site_id] = fields
        if fields["measurement_aggregate"]["unstable"]:
            unstable.append(site_id)
    return AggregationResult(targets=targets, unstable=unstable, missing=missing)


__all__ = [
    "AggregationResult",
    "COUNT_KEYS",
    "MEASUREMENTS_DIRNAME",
    "MeasurementError",
    "OPTIONAL_COUNT_KEYS",
    "ROUND_MIN_INTERVAL_SECONDS",
    "ROUND_STATUSES",
    "RoundData",
    "STATUS_EXACT",
    "STATUS_MISS",
    "STATUS_SEMI",
    "aggregate_rounds",
    "aggregate_status",
    "has_samples",
    "load_round",
    "measurements_dir",
    "normalize_round_identifiers",
    "round_status",
    "validate_round_pair",
]
