# 模块：项目/监控/能力书两轮实测输入契约（文件型维护 op 的输入层）
"""能力书回写 P0 的**实测输入契约 + 两轮聚合规则**（纯文件/纯函数，零 DB、零网络）。

输入口径（2026-12-07 v0.272.0：镜像随附 + 卷优先）
----------------------------------------------------
`rounds` = 两个 **measurement JSON 文件标识**，可出现在两处：

1. **数据卷**（优先）：`<data_dir>/capability_measurements/<run_id>.json`
   （`<data_dir>` = 数据卷，Docker 为 `/app/data`）；**不在 config/ 下**
   （config 是权威配置/人工可改，实测 JSON 属运行时数据）；
2. **镜像内置**（回退）：`pilotstd/data/capability_measurements/<run_id>.json`
   （Docker `/app/pilotstd/data/capability_measurements/`），随镜像发布、开机由
   `docker/bootstrap_capabilities.py` 只补不覆盖地播种到数据卷。

同名文件两处都有时：hash 相同 → 用卷；hash 不同 → `MeasurementError(code="measurement_conflict")`
（报两个路径，不猜哪份权威）。标识写法 `<run_id>` 或 `<run_id>.json`；不接受
`..`/路径分隔符。上传接口（`POST /api/maintenance/uploads/{run_id}`）写卷目录，
同样复用本模块的结构校验（`load_round_from_payload`）。

单轮文件结构（v0.272.0：显式时间戳契约；结构校验失败 → op 层 422 `measurement_invalid`）::

    {
      "run_id": "r2-20261206-093041",                          # 可缺省，缺省取文件标识
      "started_at":   "2026-12-06T09:30:41+08:00",             # 启动时刻（DSH 运行记录/实测脚本）
      "finished_at":  "2026-12-06T09:33:33.688000+08:00",      # 结束时刻（轮次间隔/先后判据）
      "inferred": true,                                        # 时间戳是否由运行记录+耗时推导
      "timestamp_source": "artifact-filename+elapsed_ms: ...", # 推导口径说明（可缺省）
      "sites": {                                               # 也可为 [{site_id, ...}, ...]
        "hbba": {"exact": 3, "semi": 0, "miss": 0,
                  "name_hit": 1, "name_miss": 0,
                  "sample_size": 4, "measured_at": "2026-12-06"}
      }
    }

- `started_at`/`finished_at` 为 ISO 8601（**带时区**）；`finished_at` 优先于旧字段
  `generated_at` 与文件名时间（旧文件兼容，按推导处理并标 `inferred=true`）；
- `exact/semi/miss` 必填非负整数；`name_hit/name_miss/sample_size` 可选非负整数；
- 两轮时间先后由 `finished_at` 比较决定（**字段名不暗示先后**），间隔 ≥ **6 小时**
  （否则 422 `rounds_interval_too_short`）；`rounds` 入参本身仍要求按时间先后传
  （`rounds[0]` 较早），便于人读/审计；聚合内部按时间排序，输出 `measurement_a`=较早一轮、
  `measurement_b`=较晚一轮。

聚合规则（用户拍板口径，`aggregate_status` 是唯一实现）
----------------------------------------------------------
单轮站点状态 = `miss`（miss>0）> `semi`（semi>0）> `exact`；两轮合并（**较早/较晚**由
`finished_at` 决定，不靠字段名）：

| 情况 | aggregate.status | unstable |
|------|------------------|----------|
| 两轮都 exact | exact | false |
| 一轮 exact、另一轮 semi | semi | true |
| 两轮都 semi（或任一轮含 semi 且无 miss） | semi | true |
| 任一 miss | miss | true |
| 任一轮缺失该站（或该轮样本数为 0） | **不写该站** | — |

写回字段（只动 `status.*` 测量口径，**不改路由字段/站点集**）：`measurement_status=measured`、
`measured_at`（**较晚一轮**的日期）、`sample_size`（较晚一轮的 `sample_size`，缺省 =
`exact+semi+miss`）、`measurement_a`/`measurement_b`（**按 `finished_at` 排序：a=较早，b=较晚**；
每块含 `run_id`/`started_at`/`finished_at`/`inferred`/`exact`/`semi`/`miss`/`name_hit`/
`name_miss`/`sample_size`/`measured_at`，字段名不暗示先后）、
`measurement_aggregate={status, unstable}`。`historical_hit_rate` 属路由排序字段，本 op 不写。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pilotstd.core.config import get_data_dir

#: 实测文件目录名（数据卷挂载目录 / 镜像内置目录同名）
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
    """一轮实测的只读快照（`sites` 为 site_id → 计数/可选元信息）。

    `finished_at` 是轮次先后/间隔的唯一判据；`started_at` 供审计展示（可缺省）；
    `inferred=True` 表示时间戳由运行记录（artifact 文件名/耗时求和）推导，不是 raw 自带。
    """

    run_id: str
    finished_at: datetime
    sites: dict[str, dict[str, Any]] = field(default_factory=dict)
    path: str = ""
    started_at: datetime | None = None
    inferred: bool = False
    timestamp_source: str = ""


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


def image_measurements_dir() -> Path:
    """返回**镜像内置**实测目录 `pilotstd/data/capability_measurements`（不创建）。

    Docker 内为 `/app/pilotstd/data/capability_measurements`（由 `COPY pilotstd/` 覆盖）；
    卷缺文件时作为只读回退源（bootstrap 会把它播种到数据卷）。
    """
    return Path(__file__).resolve().parent.parent / "data" / MEASUREMENTS_DIRNAME


def _sha256_file(path: Path) -> str:
    """文件内容 sha256（卷/镜像同名冲突判定用）。"""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
    """解析 ISO 8601 时间（无时区按 UTC；保留原始时区偏移供显示/审计，比较按瞬时）。"""
    if not isinstance(value, str) or not value.strip():
        raise MeasurementError("measurement_invalid", f"{path.name}: {field_name} must be a non-empty ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise MeasurementError("measurement_invalid", f"{path.name}: {field_name}={value!r} is not ISO 8601") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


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


def _measurement_filename(identifier: str) -> str:
    """校验单个实测标识并返回文件名（去 `.json` 后缀；非法 → `rounds_invalid`）。"""
    name = str(identifier or "").strip()
    if name.lower().endswith(".json"):
        name = name[:-5]
    if not name or not _ROUND_ID_RE.match(name) or ".." in name or "/" in name or "\\" in name:
        raise MeasurementError(
            "rounds_invalid",
            f"invalid measurement id: {identifier!r} (only <run_id> inside {MEASUREMENTS_DIRNAME}/)",
        )
    return f"{name}.json"


def _build_round(payload: Any, identifier: str, display_path: Path) -> RoundData:
    """把已解析的 payload 校验/归一化为 `RoundData`（文件读取与上传共用）。

    时间戳口径：`finished_at`（显式）→ `generated_at`（旧兼容）→ 文件名时间（推导，
    `inferred=true`）；`started_at` 可缺省；`inferred`/`timestamp_source` 原样透传供审计。
    """
    if not isinstance(payload, dict):
        raise MeasurementError("measurement_invalid", f"{display_path.name}: root must be a mapping")
    inferred = bool(payload.get("inferred", False))
    timestamp_source = str(payload.get("timestamp_source") or "")
    if payload.get("finished_at") is not None:
        finished_at = _parse_timestamp(payload["finished_at"], display_path, "finished_at")
    elif payload.get("generated_at") is not None:
        finished_at = _parse_timestamp(payload["generated_at"], display_path, "generated_at")
        inferred = True
        timestamp_source = timestamp_source or "generated_at"
    else:
        finished_at = _timestamp_from_filename(display_path)
        inferred = True
        timestamp_source = timestamp_source or "filename-timestamp"
    started_at = (
        _parse_timestamp(payload["started_at"], display_path, "started_at")
        if payload.get("started_at") is not None
        else None
    )
    run_id = str(payload.get("run_id") or identifier)
    return RoundData(
        run_id=run_id,
        finished_at=finished_at,
        sites=_normalize_sites(payload, display_path),
        path=str(display_path),
        started_at=started_at,
        inferred=inferred,
        timestamp_source=timestamp_source,
    )


def load_round(config_yaml_path: str, identifier: str) -> RoundData:
    """读取并校验一轮实测文件：**卷优先、镜像回退**；同名 hash 不同 → `measurement_conflict`。

    `config_yaml_path` 仅为兼容旧调用保留（目录由 `measurements_dir()` 决定）。
    """
    filename = _measurement_filename(identifier)
    volume_dir, image_dir = measurements_dir(config_yaml_path).resolve(), image_measurements_dir().resolve()
    volume_path, image_path = volume_dir / filename, image_dir / filename
    volume_exists, image_exists = volume_path.is_file(), image_path.is_file()
    if volume_exists and image_exists and _sha256_file(volume_path) != _sha256_file(image_path):
        raise MeasurementError(
            "measurement_conflict",
            f"measurement differs between volume and image (fix one side, do not guess): {volume_path} vs {image_path}",
        )
    if not volume_exists and not image_exists:
        raise MeasurementError(
            "measurement_missing",
            f"measurement file not found: {filename} (volume={volume_dir}, image={image_dir})",
        )
    path = volume_path if volume_exists else image_path
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise MeasurementError("measurement_invalid", f"{path.name}: cannot parse JSON: {exc}") from exc
    return _build_round(payload, filename[:-5], path)


def load_round_from_payload(payload: Any, identifier: str) -> RoundData:
    """校验内存中的单轮 payload（上传接口用）；`identifier` 为 run_id（可带 `.json`）。"""
    filename = _measurement_filename(identifier)
    return _build_round(payload, filename[:-5], Path(filename))


def load_round_from_bytes(data: bytes | str, identifier: str) -> RoundData:
    """解析 JSON 文本/字节后再走 `load_round_from_payload`（上传接口的结构校验入口）。"""
    try:
        payload = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except (UnicodeDecodeError, ValueError) as exc:
        raise MeasurementError("measurement_invalid", f"{identifier}: cannot parse JSON: {exc}") from exc
    return load_round_from_payload(payload, identifier)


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


def _round_block(counts: dict[str, Any], round_data: RoundData) -> dict[str, Any]:
    """单轮写回块（`measurement_a`/`measurement_b`）：时间戳 + 计数 + 样本量/实测日期。

    字段名不暗示先后——先后由 `finished_at` 决定；`run_id` 是实测来源标识。
    """
    block: dict[str, Any] = {
        "run_id": round_data.run_id,
        "started_at": round_data.started_at.isoformat() if round_data.started_at is not None else None,
        "finished_at": round_data.finished_at.isoformat(),
        "inferred": round_data.inferred,
    }
    for key in (*COUNT_KEYS, *OPTIONAL_COUNT_KEYS):
        if key in counts:
            block[key] = int(counts[key])
    sample_size = counts.get("sample_size")
    if sample_size is None:
        sample_size = sum(int(counts.get(key) or 0) for key in COUNT_KEYS)
    block["sample_size"] = int(sample_size)
    block["measured_at"] = str(counts.get("measured_at") or round_data.finished_at.date().isoformat())
    return block


def _target_fields(
    earlier: RoundData, later: RoundData, counts_earlier: dict[str, Any], counts_later: dict[str, Any]
) -> dict[str, Any]:
    """按聚合规则生成单个站点的 `status.*` 目标值（a=较早、b=较晚，由调用方按时间排好）。"""
    status, unstable = aggregate_status(round_status(counts_earlier), round_status(counts_later))
    sample_size = counts_later.get("sample_size")
    if sample_size is None:
        sample_size = sum(int(counts_later.get(key) or 0) for key in COUNT_KEYS)
    return {
        "measurement_status": "measured",
        "measured_at": str(counts_later.get("measured_at") or later.finished_at.date().isoformat()),
        "sample_size": int(sample_size),
        "measurement_a": _round_block(counts_earlier, earlier),
        "measurement_b": _round_block(counts_later, later),
        "measurement_aggregate": {"status": status, "unstable": unstable},
    }


def aggregate_rounds(round1: RoundData, round2: RoundData) -> AggregationResult:
    """两轮聚合：按 `finished_at` 排先后（a=较早、b=较晚）；两轮都有样本的站点才进 `targets`。"""
    earlier, later = (round1, round2) if round1.finished_at <= round2.finished_at else (round2, round1)
    targets: dict[str, dict[str, Any]] = {}
    unstable: list[str] = []
    missing: list[str] = []
    for site_id in sorted(set(earlier.sites) | set(later.sites)):
        counts_earlier = earlier.sites.get(site_id)
        counts_later = later.sites.get(site_id)
        if (
            not counts_earlier
            or not counts_later
            or not has_samples(counts_earlier)
            or not has_samples(counts_later)
        ):
            missing.append(site_id)
            continue
        fields = _target_fields(earlier, later, counts_earlier, counts_later)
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
    "image_measurements_dir",
    "load_round",
    "load_round_from_bytes",
    "load_round_from_payload",
    "measurements_dir",
    "normalize_round_identifiers",
    "round_status",
    "validate_round_pair",
]
