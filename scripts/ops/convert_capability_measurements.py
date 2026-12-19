#!/usr/bin/env python3
"""DSH 能力实测原始 JSON → 能力书程序契约 JSON（**只转换，不手工改数据**）。

## 背景（2026-12-07 v0.272.0）

实测 lane 用 `scripts/ops/measure_adapter_capabilities.py --live` 产出 DSH 原始 JSON
（`site -> rows`，每站 3 条标准号 + 1 条名称查询）。能力书回写 op
（`capability_book_apply`）只接受程序契约 JSON（`run_id`/`started_at`/`finished_at`/
`inferred`/`sites`，每站 `exact/semi/miss/name_hit/name_miss/sample_size/measured_at`），
两者之间需要一条**可复现、可审计的转换链**，而不是人手抄表。本脚本即该链的唯一实现。

## 时间戳口径（主控 2026-12-07 定；**禁止使用文件 mtime**）

0. **P1 已闭环（2026-12-07）**：`measure_adapter_capabilities.py --live` 从本轮起把
   `started_at`/`finished_at` 直接写进 artifact 顶层（失败也尽量写），因此新数据走第 1 条、
   `inferred=false`；第 2 条只服务**历史 artifact**（无时间字段）。
1. raw 自带 `started_at`/`finished_at`（ISO 8601，带时区）→ 原样使用，`inferred=false`；
2. raw 缺时间字段 → 用 **DSH 运行记录**推导，`inferred=true`，`timestamp_source` 写明来源：
   - `started_at` 取 artifact 文件名里的启动时间（如 `..._20261207-121024.json` →
     `2026-12-07T12:10:24+08:00`；本机 Asia/Shanghai）或显式 `--started-at`；
   - `finished_at` = `started_at` + raw 各行 `elapsed_ms` 求和（串行实测，行耗时可累加）；
3. 若既无 raw 时间字段、又无运行记录可解析 → **失败**（不使用转换时刻兜底，避免伪造证据）；
4. 部分缺失（只有 raw `started_at` 或只有 `finished_at`）→ 缺失侧按上述推导，整体 `inferred=true`。

## 输入（DSH raw）

```json
{"started_at": "2026-12-07T12:10:24+08:00",
 "finished_at": "2026-12-07T12:12:13.445000+08:00",
 "hbba": [{"term": "JB/T 13964-2020", "kind": "number1", "ok": true, "count": 1,
           "first_number": "JB/T 13964-2020", "elapsed_ms": 2481}, ...]}
```

顶层 `started_at`/`finished_at`/`inferred`/`timestamp_source`/`run_id`/`generated_at` 是
**元数据键**（v0.272.0 早期 artifact 只有 `site -> rows`，两者都要能读）：站点计数只统计
其余键，元数据键**不得**当成站点。原生时间戳优先（见上），元数据键的存在/缺省不改变
站点数校验（仍要求恰好 24 站）。

## 输出（程序契约，落 `pilotstd/data/capability_measurements/<run_id>.json`）

```json
{"run_id": "r2-20261206-093041",
 "started_at": "2026-12-06T09:30:41+08:00",
 "finished_at": "2026-12-06T09:33:33.688000+08:00",
 "inferred": true,
 "timestamp_source": "artifact-filename+elapsed_ms: ...",
 "sites": {"hbba": {"exact": 3, "semi": 0, "miss": 0, "name_hit": 1, "name_miss": 0,
                    "sample_size": 4, "measured_at": "2026-12-06"}}}
```

## 判定口径（与 2026-12-05 第一轮报告表一致）

- 标准号行（`kind=number1/2/3`）：`count=0` → **miss**；`count>0` 且首条标准号与查询号
  **归一化后相等** → **exact**；否则 → **semi**（有结果但首条不同/近似）；
- 名称行（`kind=name`）：`count>0` → **name_hit**，否则 **name_miss**；
- 归一化 = 大写 + 只保留 ASCII 字母/数字（原始 stdout 采集会把 `-` 落成替换字符，
  故不按标点比较）；
- `ok=false`（网络/站点失败）不是「未命中」，**不计入** exact/semi/miss，但必须逐条
  **警告**（不静默丢样本）；`sample_size` = 该站原始行数（含失败行，如实反映探测次数）；
- `measured_at` 取 `finished_at` 的本地日期（带时区偏移按原偏移，不转 UTC）。

## 校验（违反即失败，不写输出）

24 站点、每站 4 行、`kind` 恰好 `number1/number2/number3/name`、计数非负整数、
`elapsed_ms` 非负整数、`first_number`/`term` 为字符串；输入/输出路径不得互相覆盖；
输出已存在且内容不同需显式 `--force`（同内容重算幂等）。

## 用法

```bash
python scripts/ops/convert_capability_measurements.py \
  --input C:/Temp/adapter_capability_r1b-20261207_20261207-121024.json \
  --run-id r1b-20261207-121024
```

退出码：0 = 已生成；1 = 输入数据/校验不合法；2 = 参数/文件不可用。
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = ROOT / "pilotstd" / "data" / "capability_measurements"
logger = logging.getLogger("convert_capability_measurements")

# 转换后的能力书必须恰好覆盖 EXPECTED_SITES=24 个生产站点，多一个少一个都抛 ConversionError（实测未覆盖全部生产适配器）
# 。
# 防漏测站点被写进能力书；新增/下线适配器时要同步此常量和实测产物，24 的来源与维护口径待作者确认。
EXPECTED_SITES = 24
ROWS_PER_SITE = 4
NUMBER_KINDS = ("number1", "number2", "number3")
NAME_KIND = "name"
ALL_KINDS = (*NUMBER_KINDS, NAME_KIND)
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
#: artifact 顶层**元数据键**（不是站点）：实测脚本 v2 起自带时间戳；旧 artifact 没有这些键。
#: 站点数校验与逐站分类都只看 `site_items()` 的结果，元数据键不得混入站点计数。
METADATA_KEYS = frozenset({"started_at", "finished_at", "generated_at", "inferred", "timestamp_source", "run_id"})
#: artifact 文件名里的启动时间：`..._20261207-121024.json`
_ARTIFACT_TS_RE = re.compile(r"(?<!\d)(\d{8})-(\d{6})(?!\d)")
_NON_ALNUM_RE = re.compile(r"[^0-9A-Za-z]+")
#: 本机实测时区（Asia/Shanghai）；artifact 文件名时间按本地时间解释
LOCAL_TZ = timezone(timedelta(hours=8))


class ConversionError(ValueError):
    """输入不满足转换契约（逐条说明，调用方 exit 1）。"""


def normalize_number(value: Any) -> str:
    """标准号归一化：大写 + 去除非 ASCII 字母/数字（容忍采集产生的替换字符/标点差异）。"""
    return _NON_ALNUM_RE.sub("", str(value or "").upper())


def site_items(raw: Any) -> list[tuple[str, Any]]:
    """返回 `(站点标识, 行列表)` 列表，跳过顶层**元数据键**（时间戳等不是站点）。

    对根节点非映射返回空列表（由 `convert()` 统一报 `ConversionError`，不在此抛）。
    """
    if not isinstance(raw, dict):
        return []
    return [(str(key), value) for key, value in raw.items() if key not in METADATA_KEYS]


def parse_iso(value: Any, label: str, *, source: str = "input") -> datetime:
    """解析带时区的 ISO 8601；无时区/非法 → `ConversionError`（不猜时区）。"""
    if not isinstance(value, str) or not value.strip():
        raise ConversionError(f"{label} 必须是非空 ISO 8601 字符串（{source}）")
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ConversionError(f"{label} 不是 ISO 8601: {value!r}") from exc
    if parsed.tzinfo is None:
        raise ConversionError(f"{label} 必须带时区偏移（{source}），否则先后/间隔判定歧义")
    return parsed


def started_at_from_filename(path: Path) -> datetime | None:
    """从 artifact 文件名解析启动时间（`..._YYYYMMDD-HHMMSS.json`，按本地 +08:00）。"""
    match = _ARTIFACT_TS_RE.search(path.stem)
    if not match:
        return None
    stamp = match.group(1) + match.group(2)
    try:
        return datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=LOCAL_TZ)
    except ValueError:
        # i18n-allow: 转换脚本内部诊断日志（非 UI 文案）
        logger.info("artifact 文件名时间戳非法（按无运行记录处理）: %s", path.name)
        return None


def total_elapsed_ms(raw: dict[str, Any]) -> int:
    """raw 各行 `elapsed_ms` 求和（串行探测耗时；缺失按 0，非法值报错）。"""
    total = 0
    for site_id, rows in site_items(raw):
        if not isinstance(rows, list):
            continue  # 行结构由 convert() 统一报错
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            elapsed = row.get("elapsed_ms", 0)
            if isinstance(elapsed, bool) or not isinstance(elapsed, int) or elapsed < 0:
                raise ConversionError(f"站点 {site_id!r} 第 {index + 1} 行 elapsed_ms={elapsed!r} 必须是非负整数")
            total += elapsed
    return total


def resolve_timestamps(
    raw: dict[str, Any],
    input_path: Path,
    explicit_started_at: str | None,
) -> tuple[datetime, datetime, bool, str]:
    """按主控口径确定 `(started_at, finished_at, inferred, timestamp_source)`。"""
    raw_started = raw.get("started_at")
    raw_finished = raw.get("finished_at")
    if raw_started is not None and raw_finished is not None:
        started = parse_iso(raw_started, "raw started_at", source="raw")
        finished = parse_iso(raw_finished, "raw finished_at", source="raw")
        return started, finished, False, "raw"

    elapsed_ms = total_elapsed_ms(raw)
    if explicit_started_at is not None:
        started = parse_iso(explicit_started_at, "--started-at", source="cli")
        started_source = "cli --started-at"
    elif raw_started is not None:
        started = parse_iso(raw_started, "raw started_at", source="raw")
        started_source = "raw started_at"
    else:
        started = started_at_from_filename(input_path)
        if started is None:
            raise ConversionError(
                "raw 无 started_at/finished_at，且 artifact 文件名无启动时间；"
                "禁止用文件 mtime，请用 --started-at 显式给出运行记录时间"
            )
        started_source = f"artifact-filename {input_path.name}"
    if raw_finished is not None:
        finished = parse_iso(raw_finished, "raw finished_at", source="raw")
        source = f"{started_source}（finished_at 来自 raw）"
    else:
        finished = started + timedelta(milliseconds=elapsed_ms)
        source = f"{started_source}；finished_at = started_at + sum(elapsed_ms)={elapsed_ms}ms（串行实测）"
    return started, finished, True, source


def classify_site(site_id: str, rows: Any, warn: list[str]) -> dict[str, Any]:
    """按行计算单站计数；失败行不计入命中计数但逐条记入警告。"""
    if not isinstance(rows, list):
        raise ConversionError(f"站点 {site_id!r} 的值必须是行列表")
    counts: dict[str, int] = {"exact": 0, "semi": 0, "miss": 0, "name_hit": 0, "name_miss": 0}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ConversionError(f"站点 {site_id!r} 第 {index + 1} 行不是映射")
        kind = row.get("kind")
        if kind not in ALL_KINDS:
            raise ConversionError(f"站点 {site_id!r} 第 {index + 1} 行 kind={kind!r} 不在 {ALL_KINDS}")
        count = row.get("count")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ConversionError(f"站点 {site_id!r} 第 {index + 1} 行 count={count!r} 必须是非负整数")
        if not row.get("ok"):
            warn.append(f"{site_id} {kind} term={row.get('term')!r} ok=false（不计入命中，见 error）")
            continue
        if kind == NAME_KIND:
            counts["name_hit" if count > 0 else "name_miss"] += 1
        elif count == 0:
            counts["miss"] += 1
        elif normalize_number(row.get("first_number")) == normalize_number(row.get("term")):
            counts["exact"] += 1
        else:
            counts["semi"] += 1
    counts["sample_size"] = len(rows)
    return counts


def convert(
    raw: Any,
    run_id: str,
    started_at: datetime,
    finished_at: datetime,
    *,
    inferred: bool,
    timestamp_source: str,
) -> dict[str, Any]:
    """DSH raw（site → rows）→ 程序契约 payload；校验站点数/行数/行类型。"""
    if not isinstance(raw, dict):
        raise ConversionError("输入 JSON 根节点必须是映射（site -> rows）")
    entries = site_items(raw)
    if len(entries) != EXPECTED_SITES:
        raise ConversionError(f"站点数 {len(entries)} != {EXPECTED_SITES}（实测未覆盖全部生产适配器）")
    if finished_at < started_at:
        raise ConversionError(f"finished_at {finished_at.isoformat()} 早于 started_at {started_at.isoformat()}")
    warn: list[str] = []
    sites: dict[str, dict[str, Any]] = {}
    for site_id, rows in entries:
        if not isinstance(site_id, str) or not site_id:
            raise ConversionError(f"非法站点标识: {site_id!r}")
        if not isinstance(rows, list) or len(rows) != ROWS_PER_SITE:
            actual = len(rows) if isinstance(rows, list) else "非列表"
            raise ConversionError(f"站点 {site_id!r} 行数 {actual} != {ROWS_PER_SITE}")
        kinds = [row.get("kind") if isinstance(row, dict) else None for row in rows]
        if sorted(str(kind) for kind in kinds) != sorted(ALL_KINDS):
            raise ConversionError(f"站点 {site_id!r} 行类型 {kinds} 必须恰好是 {list(ALL_KINDS)}")
        entry = classify_site(site_id, rows, warn)
        entry["measured_at"] = finished_at.date().isoformat()
        sites[site_id] = entry
    if warn:
        print(f"[WARN] {len(warn)} 行 ok=false（不计入命中计数，样本量仍计入）：", file=sys.stderr)
        for item in warn:
            print(f"  - {item}", file=sys.stderr)
    return {
        "run_id": run_id,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "inferred": inferred,
        "timestamp_source": timestamp_source,
        "sites": sites,
    }


def summarize(payload: dict[str, Any]) -> str:
    """生成一行计数摘要（stderr/日志用；便于与旧报告表对账）。"""
    totals = {key: 0 for key in ("exact", "semi", "miss", "name_hit", "name_miss", "sample_size")}
    for counts in payload["sites"].values():
        for key in totals:
            totals[key] += int(counts.get(key) or 0)
    return "，".join(f"{key}={value}" for key, value in totals.items())


def write_output(path: Path, payload: dict[str, Any], *, force: bool) -> None:
    """确定性序列化 + 原子写；已存在且内容不同必须 `--force`（防覆盖他人产物）。"""
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and not force:
        current = path.read_text(encoding="utf-8")
        if current != text:
            raise ConversionError(f"输出已存在且内容不同，拒绝覆盖（确认后加 --force）: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    temporary.replace(path)


def _build_parser() -> argparse.ArgumentParser:
    """CLI 参数（run_id 无默认：必须如实标注来源；时间戳按主控口径推导）。"""
    parser = argparse.ArgumentParser(description="DSH 能力实测原始 JSON → 能力书程序契约 JSON")
    parser.add_argument("--input", type=Path, required=True, help="DSH raw JSON（site -> rows）")
    parser.add_argument("--run-id", required=True, help="归一化 run_id（文件名白名单 [A-Za-z0-9._-]）")
    parser.add_argument(
        "--started-at",
        default=None,
        help="启动时刻 ISO 8601（带时区）；raw/文件名均无运行记录时显式给出",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="输出路径（默认 pilotstd/data/capability_measurements/<run_id>.json）",
    )
    parser.add_argument("--force", action="store_true", help="输出已存在且内容不同时允许覆盖")
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：读 raw → 推导时间戳/校验/分类 → 写契约 JSON；返回退出码。"""
    args = _build_parser().parse_args(argv)
    run_id = str(args.run_id).strip()
    if not RUN_ID_RE.match(run_id) or ".." in run_id:
        print(f"[FAIL] --run-id 非法（白名单 [A-Za-z0-9._-]）: {run_id!r}", file=sys.stderr)
        return 2
    if not args.input.is_file():
        print(f"[FAIL] 输入不存在: {args.input}", file=sys.stderr)
        return 2
    try:
        raw = json.loads(args.input.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"[FAIL] 输入无法解析: {exc}", file=sys.stderr)
        return 2
    if not isinstance(raw, dict):
        print("[FAIL] 输入 JSON 根节点必须是映射（site -> rows）", file=sys.stderr)
        return 1
    output = args.output or (DEFAULT_OUTPUT_DIR / f"{run_id}.json")
    if output.resolve() == args.input.resolve():
        print("[FAIL] --output 不得与 --input 相同（防止覆盖原始数据）", file=sys.stderr)
        return 2
    try:
        started_at, finished_at, inferred, timestamp_source = resolve_timestamps(
            raw, args.input, args.started_at
        )
        payload = convert(
            raw,
            run_id,
            started_at,
            finished_at,
            inferred=inferred,
            timestamp_source=timestamp_source,
        )
        write_output(output, payload, force=args.force)
    except ConversionError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    print(
        f"[OK] 已生成 {output}（{EXPECTED_SITES} 站点；{summarize(payload)}；"
        f"{started_at.isoformat()} → {finished_at.isoformat()}，inferred={inferred}）"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
