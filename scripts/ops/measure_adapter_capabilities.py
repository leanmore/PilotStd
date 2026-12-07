#!/usr/bin/env python3
"""适配器能力实测工具（**非门禁**，默认零网络）：24 站点 × 3 已知标准号 + 1 名称查询。

## 为什么单独一个脚本

能力书 v3（`config/site_capabilities.yaml`）里 `unknown` 的字段（反爬/下载/命中率/名称检索）
只能靠**真实网络**测量，而 CI 与 `check_all.sh` 默认禁网。本脚本把「测什么、怎么记、怎么回填」
固化成可执行计划：

- 默认（不带 `--live`）：只打印 24×4 实测计划表，零网络，CI/本地可随时跑；
- `--live`：逐站调用 `adapter._search_candidates()` 发 4 条查询，记录命中/耗时/异常，
  结果写 JSON。**由人工在维护窗口执行**，本仓库不把它接入任何自动化流水线。

## 运行时间（2026-12-07 起：artifact 自带，不再靠文件名推算）

`--live` 产物 JSON **顶层**写 `started_at`/`finished_at`（ISO 8601，本机 +08:00），站点行
（`site -> rows`）原样保留：

```json
{"started_at": "2026-12-07T12:10:24+08:00", "finished_at": "2026-12-07T12:12:13+08:00",
 "hbba": [{"term": "...", "kind": "number1", "ok": true, "count": 1, "elapsed_ms": 2481}, ...]}
```

`try/finally` 保证**中途失败也尽量落盘**（已有站点行 + 时间戳照写，异常继续向上抛）。
转换脚本（`convert_capability_measurements.py`）优先原样使用这两个字段（`inferred=false`），
只有缺字段的旧 artifact 才回退 `artifact-filename+elapsed_ms` 推导。

## 样本口径（单一事实源：本文件 `SAMPLES`）

每条样本都标注来源，避免「编造标准号」：
- `probe`：`pilotstd/query/health_probe.py::PROBES` 已校准探针（生产 exact 缓存）；
- `fixture`：`tests/fixtures/` 冻结真实响应里的标准号；
- `e2e`：`tests/test_e2e_adapters.py` 的联网断言用例；
- `doc`：适配器 docstring/注释里的示例；
- `real`：公开可查的通用标准号（人工确认存在），仅用于「站点是否收录」探测。

## 用法

```bash
python scripts/ops/measure_adapter_capabilities.py                 # 打印计划（零网络）
python scripts/ops/measure_adapter_capabilities.py --live          # 真跑（人工，联网）
python scripts/ops/measure_adapter_capabilities.py --live --sites std_gov,csres
python scripts/ops/measure_adapter_capabilities.py --live --json C:/Temp/cap_measure.json
```

退出码：0 = 正常；2 = 参数/环境不可用（如站点名不存在）；`--live` 下单条失败不影响整体退出码
（测量结果如实记录，失败本身就是待回填的实测数据）。

实测完成后按 `docs/plans/2026-12-04-adapter-capability-measurement.md` 的回填流程更新能力书
（`status.historical_hit_rate` / `measurement_status` / `measured_at` / `sample_size`、
`constraints.anti_crawl`、`capabilities.supports_download`、`capabilities.name_search`）。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

#: 本机实测时区（Asia/Shanghai）；artifact 顶层时间戳带 +08:00 偏移，转换脚本原样信任
LOCAL_TZ = timezone(timedelta(hours=8))

#: 24 站点 ×（3 个已知标准号 + 1 个名称查询）；`source` 标注样本出处（见模块 docstring 口径）
SAMPLES: dict[str, dict[str, Any]] = {
    "hbba": {"numbers": ["JB/T 13964-2020", "SH/T 1610-2011", "SH/T 1752-2006"],
             "name": "石油化工", "source": "probe+e2e+doc"},
    "api_webstore": {"numbers": ["API 610-2004", "API SPEC 6D-2021", "API 579-1/ASME FFS-1"],
                     "name": "centrifugal pump", "source": "e2e+doc"},
    "asme": {"numbers": ["ASME B16.5-2020", "ASME PTC 4-2013", "ASME BPVC Section VIII Div.1-2021"],
             "name": "pressure vessel", "source": "e2e+fixture"},
    "ahbz": {"numbers": ["NB/T 47016-2023", "GB/T 1.1-2020", "GB 50974-2014"],
             "name": "压力容器", "source": "probe+real"},
    "gongbiaoku": {"numbers": ["GB 50974-2014", "GB 50352-2019", "GB 50015-2019"],
                   "name": "消防给水", "source": "fixture"},
    "njbz365": {"numbers": ["NB/T 47033-2013", "API 610-2004", "SH/T 1610-2011"],
                "name": "离心泵", "source": "probe+e2e"},
    "std_gov": {"numbers": ["GB/T 10827.6-2023", "GB/T 1.1-2020", "GB/T 24001-2016"],
                "name": "压力容器", "source": "probe+real+e2e"},
    "csres": {"numbers": ["GB/T 17395-2024", "GB/T 8165-2008", "GB 50974-2014"],
              "name": "压力容器", "source": "probe+fixture"},
    "cssn": {"numbers": ["GB/T 8165-2008", "GB/T 35081-2018", "GB/T 16855.1-2018"],
             "name": "机械安全", "source": "probe+fixture"},
    "jjg": {"numbers": ["JJG 141-2013", "JJG 2099-2026", "JJG 806-2026"],
            "name": "计量", "source": "probe+fixture"},
    "dbba": {"numbers": ["DB50/T 1982-2026", "DB11/T 1951-2021", "DB50/T 950-2026"],
             "name": "地方标准", "source": "probe+e2e+fixture"},
    "ttbz": {"numbers": ["T/BSCA 0006-2026", "T/CECS 1998-2025", "T/CAS 123-2024"],
             "name": "团体标准", "source": "fixture+doc"},
    "cqis": {"numbers": ["DB50/T 950-2026", "DB50/T 1982-2026", "DB50/T 1234-2021"],
             "name": "地方标准", "source": "fixture+probe+e2e"},
    "iso_gov": {"numbers": ["ISO 16852:2016", "ISO 9001:2015", "ISO 8068:2006"],
                "name": "质量管理体系", "source": "probe+e2e+fixture"},
    "miit": {"numbers": ["SH/T 3167-2012", "SJ/T 11364-2014", "YD/T 1591-2009"],
             "name": "通信", "source": "fixture+real"},
    "jtst": {"numbers": ["JT/T 1601-2026", "JT/T 1600-2026", "JTG B01-2014"],
             "name": "公路", "source": "fixture+real"},
    "mee": {"numbers": ["GB 37822-2019", "HJ 164-2020", "HJ 700-2014"],
            "name": "排放", "source": "probe+fixture"},
    "nrsis": {"numbers": ["GB/T 958-2015", "GB/T 9151-2023", "GB/T 7931-2008"],
              "name": "地质", "source": "fixture"},
    "sppt": {"numbers": ["GB 2760-2024", "GB 7718-2011", "GB 28050-2011"],
             "name": "食品添加剂", "source": "fixture+real"},
    "sppt_local": {"numbers": ["DB S32/003-2025", "DB 31/2009-2026", "DB S45/053-2024"],
                   "name": "食品安全地方标准", "source": "fixture"},
    "tdpress": {"numbers": ["TB 10621-2014", "TB 10623-2014", "TB 10001-2016"],
                "name": "铁路", "source": "fixture+real"},
    "ncha": {"numbers": ["WW/T 0118-2023", "GB/T 33290.21-2024", "WW/T 0001-2007"],
             "name": "文物保护", "source": "fixture+real"},
    "energy": {"numbers": ["NB/T 47016-2023", "DL/T 1189-2026", "NB/T 47033-2013"],
               "name": "能源", "source": "fixture+probe"},
    "ccsn": {"numbers": ["T/CECS 1998-2025", "T/CECS 1995-2025", "CECS 220-2007"],
             "name": "工程建设", "source": "fixture+real"},
}

#: 每条查询要记录的结果字段（回填能力书时逐项对齐）
RESULT_FIELDS = ("term", "kind", "ok", "count", "elapsed_ms", "first_number", "error")


def artifact_path(stem: str, run_id: str, directory: Path = Path("C:/Temp")) -> Path:
    """按 `<name>_<run_id>_<YYYYMMDD-HHMMSS>.json` 生成**只追加不覆盖**的产物路径。

    同一秒内重复运行追加 `-2`/`-3`；已存在文件绝不覆盖。
    """
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    directory = Path(directory)
    base = f"{stem}_{run_id}_{timestamp}"
    path = directory / f"{base}.json"
    suffix = 2
    while path.exists():
        path = directory / f"{base}-{suffix}.json"
        suffix += 1
    return path

#: 反爬/限流信号词（异常文本命中即提示人工确认 anti_crawl）
ANTI_CRAWL_HINTS = ("403", "429", "captcha", "验证码", "forbidden", "too many requests")


def plan_rows() -> list[dict[str, Any]]:
    """展开 24×4 实测计划为逐行记录（离线，零网络）。"""
    rows: list[dict[str, Any]] = []
    for site, sample in SAMPLES.items():
        for index, number in enumerate(sample["numbers"], start=1):
            rows.append({"site": site, "kind": f"number{index}", "term": number, "source": sample["source"]})
        rows.append({"site": site, "kind": "name", "term": sample["name"], "source": sample["source"]})
    return rows


def print_plan() -> None:
    """打印计划表（Markdown 风格，便于贴进实测记录）。"""
    rows = plan_rows()
    print("| 站点 | 查询类型 | 用例 | 样本出处 |")
    print("|---|---|---|---|")
    for row in rows:
        print(f"| {row['site']} | {row['kind']} | `{row['term']}` | {row['source']} |")
    print(f"\n合计 {len(SAMPLES)} 站 × 4 查询 = {len(rows)} 次探测；加 `--live` 真实联网执行。")


def _hint_anti_crawl(error: str) -> str:
    """从异常文本提取反爬信号（无命中返回空串）。"""
    lowered = (error or "").lower()
    for hint in ANTI_CRAWL_HINTS:
        if hint in lowered:
            return hint
    return ""


def _build_adapters(sites: list[str]) -> dict[str, Any]:
    """按站点名实例化适配器；实例化失败如实记录，不中断其余站点。"""
    from pilotstd.query.adapters.registry import ALL_ADAPTERS

    adapters: dict[str, Any] = {}
    for site in sites:
        cls = ALL_ADAPTERS.get(site)
        if cls is None:
            print(f"[WARN] 未注册站点: {site}", file=sys.stderr)
            continue
        try:
            adapters[site] = cls()
        except Exception as exc:  # noqa: BLE001 - 实测脚本需如实报告实例化失败
            print(f"[WARN] {site} 实例化失败: {type(exc).__name__}: {exc}", file=sys.stderr)
    return adapters


def run_live(sites: list[str], json_path: Path) -> int:
    """真实联网跑 4 条查询/站，打印结果并写 JSON（人工执行，非自动化门禁）。

    产物顶层写 `started_at`/`finished_at`（ISO 8601 带 +08:00）；**失败也尽量写**：
    循环在 `try/finally` 内，中途抛异常时仍把已测站点行与时间戳落盘，再把异常向上抛
    （测量失败本身是待回填的实测数据，不能因崩溃丢证据）。
    """
    started_at = datetime.now(LOCAL_TZ)
    results: dict[str, list[dict[str, Any]]] = {}
    try:
        adapters = _build_adapters(sites)
        for site in sites:
            adapter = adapters.get(site)
            if adapter is None:
                continue
            sample = SAMPLES.get(site, {"numbers": [], "name": ""})
            terms = [(f"number{i}", t) for i, t in enumerate(sample["numbers"], start=1)]
            terms.append(("name", sample["name"]))
            results[site] = []
            for kind, term in terms:
                started = time.monotonic()
                record: dict[str, Any] = {"term": term, "kind": kind, "ok": False, "count": 0}
                try:
                    rows = adapter._search_candidates(term) or []
                    record.update(ok=True, count=len(rows))
                    record["first_number"] = getattr(rows[0], "standard_number", "") if rows else ""
                except Exception as exc:  # noqa: BLE001 - 单条失败即实测记录
                    record["error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
                    record["anti_crawl_hint"] = _hint_anti_crawl(record["error"])
                record["elapsed_ms"] = int((time.monotonic() - started) * 1000)
                results[site].append(record)
                tail = record.get("first_number") or record.get("error", "")
                print(
                    f"| {site} | {kind} | `{term}` | {'OK' if record['ok'] else 'FAIL'} | "
                    f"{record['count']} | {record['elapsed_ms']} | {tail} |"
                )
    finally:
        finished_at = datetime.now(LOCAL_TZ)
        payload: dict[str, Any] = {
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
        }
        payload.update(results)
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"\n[OK] 实测结果写入: {json_path}"
            f"（顶层 started_at/finished_at + 站点行；字段：{', '.join(RESULT_FIELDS)}）"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    """入口：默认打印计划；`--live` 才联网。"""
    parser = argparse.ArgumentParser(description="适配器能力实测（默认零网络，--live 人工联网）")
    parser.add_argument("--live", action="store_true", help="真实联网执行（人工维护窗口内使用）")
    parser.add_argument("--sites", default="all", help="逗号分隔站点名，默认 all")
    parser.add_argument("--run-id", default="r1", help="产物 run_id（默认 r1）")
    parser.add_argument(
        "--diagnostic",
        action="store_true",
        help="诊断重放：产物前缀 replay_，不得用正式 run 文件名",
    )
    parser.add_argument(
        "--json",
        default=None,
        help="显式结果路径（仅调试；必须不存在，绝不覆盖）；默认按规范产物名生成",
    )
    args = parser.parse_args(argv)

    if args.sites.strip().lower() == "all":
        sites = list(SAMPLES)
    else:
        sites = [s.strip() for s in args.sites.split(",") if s.strip()]
        unknown_sites = [s for s in sites if s not in SAMPLES]
        if unknown_sites:
            print(f"[FAIL] 未知站点（无实测样本）: {unknown_sites}", file=sys.stderr)
            return 2

    if not args.live:
        print_plan()
        return 0

    if args.json:
        json_path = Path(args.json)
        if json_path.exists():
            print(f"[FAIL] 结果文件已存在，拒绝覆盖（只追加不覆盖）: {json_path}", file=sys.stderr)
            return 2
    else:
        stem = "replay_adapter_capability" if args.diagnostic else "adapter_capability"
        json_path = artifact_path(stem, args.run_id)
    return run_live(sites, json_path)


if __name__ == "__main__":
    sys.exit(main())
