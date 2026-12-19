#!/usr/bin/env python3
"""适配器解析契约 fixture 抓取脚本（**默认离线**，联网必须显式 `--live`）。

## 为什么有它

`tests/test_adapter_contract_<site>.py` 用「真实响应 fixture」回放 6 个代表站点的
搜索页解析。站点改版（DOM 结构 / JSON 字段名变化）时，契约测试会指出**哪个 selector
或哪个字段**缺失，而不是像线上那样静默返回 0 条。fixture 必须来自真实抓取，
因此提供本脚本一次性生成；生成后随契约测试一起提交，CI 全离线运行。

与抗造防线的分工见 `docs/plans/2026-11-29-adapter-contract-snapshots.md`：
`defense_probe` 的 `schema_drop` 是**第一道**在线信号（条数骤降），
本契约快照是**第二道**离线结构信号（字段/选择器级）。

## 安全与纪律（默认值即安全值）

- 默认离线：不带 `--live` 时只打印抓取计划，**不发起任何请求**（等价 `--dry-run`）。
- 限速 1 QPS：任意两次 HTTP 请求之间至少间隔 `--min-interval`（默认 1.0s，下限 1.0s）。
- UA 轮换：每次请求从 `UA_POOL` 轮流取下一个，避免单 UA 高频触发风控。
- 失败可读：逐用例 try/except，打印 `[FAIL] <site>/<case>: <类型>: <信息>` 后继续其它用例。
- 体积护栏：单个 fixture 超过 `MAX_FIXTURE_BYTES`（300KB）直接判失败，不写盘，
  提示改用更小的关键词样本（避免把整页 CSS/JS 塞进入库文件）。
- 抓取时间与来源写入同目录 `capture_meta.json`（供报告/复核，契约测试不依赖它）。

## 用法

```bash
python scripts/ops/capture_adapter_fixtures.py --dry-run                 # 只打印计划（默认行为）
python scripts/ops/capture_adapter_fixtures.py --site std_gov --dry-run
python scripts/ops/capture_adapter_fixtures.py --site std_gov,csres --live   # 真抓取
python scripts/ops/capture_adapter_fixtures.py --live                     # 抓全部 6 站
```
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import requests

# 仓库根目录：scripts/ops/capture_adapter_fixtures.py → parents[2]
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "tests" / "fixtures" / "adapters"

# 单个快照文件的体积上限（三十万字节；脚本自律护栏，超过即拒绝写盘）
MAX_FIXTURE_BYTES = 300 * 1024
DEFAULT_TIMEOUT = 20.0
MIN_INTERVAL_FLOOR = 1.0  # 限速下限：不允许把间隔调到 1s 以下
# 默认请求间隔 1 秒，且 --min-interval 低于下限 1 秒时也按 1 秒执行：降低高频采集触发源站限流/风控、影响线上抓取的概率；
# 下限依据待作者确认。
DEFAULT_MIN_INTERVAL = 1.0
GEN_FILE = "capture_meta.json"

# UA 轮换池：抓取时逐次轮换，降低被单 UA 风控的概率
UA_POOL = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36"
    ),
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
]

# 站点 API 常量（与适配器保持同一口径；适配器改动时本表需同步，见契约测试）
DBBA_SEARCH_URL = "https://dbba.sacinfo.org.cn/stdQueryList"
TTBZ_BOOTSTRAP_URL = "https://www.ttbz.org.cn/standard.html"
TTBZ_SEARCH_URL = "https://www.ttbz.org.cn/cms-proxy/ms/portal/standardInfo/getPortalStandardList"
API_WEBSTORE_URL = (
    "https://platform.cloud.coveo.com/rest/search/v2"
    "?organizationId=americanpetroleuminstituteproductionafn6944o"
)
# 接口公开检索令牌（与适配器同名常量同源；令牌轮换后响应 401，本脚本会给出可读错误）
API_WEBSTORE_TOKEN = "xx4ad653a7-23e9-4d24-9a39-b6a0742d799d"


class CaptureError(RuntimeError):
    """抓取失败（网络/状态码/JSON 解析/体积超限），消息直接面向运维人员。"""


@dataclass
class FetchResult:
    """一次成功抓取的结果（已解码为 str；JSON 已格式化）。"""

    text: str
    url: str
    status: int
    kind: str  # "html" | "json"


@dataclass
class CaseSpec:
    """一个 fixture 用例：站点 + 用例名 + 关键词 + 抓取函数 + 计划描述。"""

    site: str
    case: str
    keyword: str
    fetcher: Callable[[requests.Session, str], FetchResult]
    note: str
    plan: str  # 形如 "GET <url>?q={kw}"，dry-run 打印；{kw} 会被 URL 编码后的关键词替换


class RateLimiter:
    """进程内限速器：保证任意两次请求之间至少 `interval` 秒（单调时钟）。"""

    def __init__(self, interval: float) -> None:
        self.interval = interval
        self._last = 0.0

    def wait(self) -> None:
        """按配置间隔等待；首请求不等待。"""
        now = time.monotonic()
        if self._last:
            remain = self.interval - (now - self._last)
            if remain > 0:
                time.sleep(remain)
        self._last = time.monotonic()


class UaRotator:
    """UA 轮换器：每次请求返回池中下一个 UA。"""

    def __init__(self) -> None:
        self._index = 0

    def next(self) -> str:
        """取下一个 UA 并推进游标。"""
        ua = UA_POOL[self._index % len(UA_POOL)]
        self._index += 1
        return ua


def _json_result(resp: requests.Response) -> FetchResult:
    """把 JSON 响应规范化为「可回放」的文本；JSON 非法时抛可读错误。"""
    try:
        payload = resp.json()
    except ValueError as e:
        raise CaptureError(f"HTTP {resp.status_code} 但不是合法 JSON（站点可能返回错误页）: {e}") from e
    return FetchResult(
        text=json.dumps(payload, ensure_ascii=False, indent=1) + "\n",
        url=resp.url,
        status=resp.status_code,
        kind="json",
    )


def _html_result(resp: requests.Response, encoding: str) -> FetchResult:
    """把 HTML 响应按站点编码解码为 UTF-8 文本（入库统一 UTF-8）。"""
    resp.encoding = encoding
    if resp.status_code != 200:
        raise CaptureError(f"HTTP {resp.status_code}（期望 200）")
    return FetchResult(text=resp.text, url=resp.url, status=resp.status_code, kind="html")


# ── 各站点抓取实现 ───────────────────────────────────────────────────────
# 只负责取得「原始响应」，不解析业务字段（字段解析由适配器与契约测试负责）。
# 每个函数返回抓取结果（文本 / 地址 / 状态码 / 类型），失败时抛可读错误：
#   * 标准公开站：新版结果块布局，按网页声明编码解码；
#   * 工标网：旧式表格页，按站点声明编码解码；
#   * 中国标准服务网：检索接口，保存完整响应壳；
#   * 地方标准平台：表单提交检索，保存完整响应壳；
#   * 团体标准平台：先取会话再表单提交，保存完整响应壳；
#   * 国外石化标准商店：检索接口，业务字段在结果记录内层。


def _fetch_std_gov(session: requests.Session, keyword: str) -> FetchResult:
    """全国标准信息公共服务平台：GET 搜索页（UTF-8，Bootstrap panel 布局）。"""
    resp = session.get(
        "https://std.samr.gov.cn/search/stdPage", params={"q": keyword}, timeout=DEFAULT_TIMEOUT
    )
    result = _html_result(resp, "utf-8")
    if 'class="panel' not in result.text:
        raise CaptureError("响应里没有 panel 结果块（站点可能再次改版）")
    return result


def _fetch_csres(session: requests.Session, keyword: str) -> FetchResult:
    """工标网：GET 搜索页（GBK，表格布局，详情链接 /detail/<id>.html）。"""
    url = "http://www.csres.com/s.jsp?keyword={}".format(quote(keyword))
    resp = session.get(url, timeout=DEFAULT_TIMEOUT)
    result = _html_result(resp, "gbk")
    if "标准编号" not in result.text:
        raise CaptureError("响应里没有『标准编号』表头（站点可能改版，或被拒绝访问）")
    return result


def _fetch_cssn(session: requests.Session, keyword: str) -> FetchResult:
    """中国标准服务网：GET JSON API（results[] + next）。"""
    resp = session.get(
        "https://www.cssn.net.cn/api/standards/", params={"keyword": keyword}, timeout=DEFAULT_TIMEOUT
    )
    if resp.status_code != 200:
        raise CaptureError(f"HTTP {resp.status_code}（期望 200）")
    return _json_result(resp)


def _fetch_dbba(session: requests.Session, keyword: str) -> FetchResult:
    """地方标准平台：POST form（records[] + total）。"""
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Requested-With": "XMLHttpRequest",
        "Origin": "https://dbba.sacinfo.org.cn",
        "Referer": "https://dbba.sacinfo.org.cn/stdList",
    }
    resp = session.post(
        DBBA_SEARCH_URL,
        data={"current": 1, "size": 15, "key": keyword, "status": ""},
        headers=headers,
        timeout=DEFAULT_TIMEOUT,
    )
    if resp.status_code != 200:
        raise CaptureError(f"HTTP {resp.status_code}（期望 200）")
    return _json_result(resp)


def _fetch_ttbz(session: requests.Session, keyword: str) -> FetchResult:
    """全国团体标准信息平台：先 GET 标准页拿 JSESSIONID，再 POST 列表接口（data.rows[]）。"""
    session.get(TTBZ_BOOTSTRAP_URL, timeout=DEFAULT_TIMEOUT)
    # 本次用例有两次请求，显式补一秒间隔，保证整条链不超过每秒一次
    time.sleep(DEFAULT_MIN_INTERVAL)
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": TTBZ_BOOTSTRAP_URL,
    }
    resp = session.post(
        TTBZ_SEARCH_URL,
        data={"pageNo": 1, "pageSize": 20, "standardNo": keyword},
        headers=headers,
        timeout=DEFAULT_TIMEOUT,
    )
    if resp.status_code != 200:
        raise CaptureError(f"HTTP {resp.status_code}（期望 200，403 通常表示会话引导失败）")
    result = _json_result(resp)
    payload = json.loads(result.text)
    rows = (payload.get("data") or {}).get("rows") if isinstance(payload, dict) else None
    if not rows:
        raise CaptureError("响应 data.rows 为空（站点可能改版，或关键词无结果）")
    return result


def _fetch_api_webstore(session: requests.Session, keyword: str) -> FetchResult:
    """API Webstore：POST Coveo Search（results[].raw）。"""
    body = {
        "pipeline": "API Webstore",
        "searchHub": "Webstore",
        "tab": "default",
        "locale": "en-US",
        "numberOfResults": 10,
        "firstResult": 0,
        "fieldsToInclude": [
            "productcode",
            "edition",
            "status",
            "producttype",
            "publisheddate",
            "type",
            "title",
            "permanentid",
            "committee",
        ],
        "q": "",
        "aq": '@productcode=="610" @producttype=="Standard"',
    }
    resp = session.post(
        API_WEBSTORE_URL,
        json=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {API_WEBSTORE_TOKEN}",
            "Referer": "https://www.apiwebstore.org/",
        },
        timeout=DEFAULT_TIMEOUT,
    )
    if resp.status_code == 401:
        raise CaptureError("HTTP 401：Coveo token 已轮换，需从站点 bundle 取新 token 更新本脚本")
    return _json_result(resp)


def build_cases() -> list[CaseSpec]:
    """返回全部契约 fixture 用例（站点 × 用例）。新增受保护站点时在此登记。"""
    return [
        CaseSpec(
            "std_gov",
            "search_gbt_35081",
            "GB/T 35081",
            _fetch_std_gov,
            "搜索页（新版 Bootstrap panel / span.en-code / time.post-date）",
            "GET https://std.samr.gov.cn/search/stdPage?q={kw}",
        ),
        CaseSpec(
            "csres",
            "search_gbt_35081",
            "GB/T 35081",
            _fetch_csres,
            "搜索页（GBK 表格 / 详情链接 /detail/）",
            "GET http://www.csres.com/s.jsp?keyword={kw}",
        ),
        CaseSpec(
            "cssn",
            "search_gbt_35081",
            "GB/T 35081",
            _fetch_cssn,
            "搜索 API（JSON results[] / count / next）",
            "GET https://www.cssn.net.cn/api/standards/?keyword={kw}",
        ),
        CaseSpec(
            "dbba",
            "search_db11_1000",
            "DB11/T 1000",
            _fetch_dbba,
            "搜索 API（JSON records[] / total）",
            "POST https://dbba.sacinfo.org.cn/stdQueryList (key={kw})",
        ),
        CaseSpec(
            "ttbz",
            "search_tbsca",
            "T/BSCA",
            _fetch_ttbz,
            "搜索 API（JSON data.rows[] / data.total）",
            "POST https://www.ttbz.org.cn/cms-proxy/ms/portal/standardInfo/getPortalStandardList (standardNo={kw})",
        ),
        CaseSpec(
            "api_webstore",
            "search_api_610",
            "API STD 610",
            _fetch_api_webstore,
            "搜索 API（Coveo results[].raw）",
            "POST https://platform.cloud.coveo.com/rest/search/v2 (productcode=610)",
        ),
    ]


def fixture_path(out_root: Path, spec: CaseSpec, kind: str) -> Path:
    """fixture 落盘路径：`<out>/<site>/<case>.<html|json>`。"""
    suffix = ".html" if kind == "html" else ".json"
    return out_root / spec.site / (spec.case + suffix)


def _sha256(text: str) -> str:
    """fixture 内容（UTF-8）的 sha256，供捕获元数据复核。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_meta(path: Path) -> dict:
    """读取既有 capture_meta.json；缺失/损坏时返回空结构（不阻塞抓取）。"""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        print(f"[WARN] capture_meta.json 读取失败，按空元数据重建: {e}", file=sys.stderr)
        return {}
    return data if isinstance(data, dict) else {}


def write_fixture(out_root: Path, spec: CaseSpec, result: FetchResult) -> tuple[Path, int]:
    """写 fixture + 更新 capture_meta.json；返回 (路径, 字节数)。体积超限抛 CaptureError。"""
    payload = result.text.encode("utf-8")
    if len(payload) > MAX_FIXTURE_BYTES:
        raise CaptureError(
            f"fixture {len(payload)} 字节 > 上限 {MAX_FIXTURE_BYTES} 字节；"
            "请换更小的样本（如更精确的关键词）或精简页面后再抓"
        )
    path = fixture_path(out_root, spec, result.kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)

    meta_path = path.parent / GEN_FILE
    meta = _load_meta(meta_path)
    cases = meta.setdefault("cases", {})
    cases[spec.case] = {
        "file": path.name,
        "url": result.url,
        "http_status": result.status,
        "bytes": len(payload),
        "sha256": _sha256(result.text),
        "keyword": spec.keyword,
        "kind": result.kind,
        "note": spec.note,
        "captured_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    meta["site"] = spec.site
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path, len(payload)


def _print_plan(cases: list[CaseSpec], out_root: Path) -> None:
    """打印抓取计划（dry-run / 默认离线），不联网。"""
    print("[DRY-RUN] 离线模式：不发起任何请求；加 --live 才真正抓取。")
    print(f"[DRY-RUN] 输出目录: {out_root}")
    for spec in cases:
        suffix = ".html" if spec.site in ("std_gov", "csres") else ".json"
        target = out_root / spec.site / (spec.case + suffix)
        print(f"[DRY-RUN]   {spec.site}/{spec.case}")
        print(f"[DRY-RUN]     关键词: {spec.keyword}")
        print(f"[DRY-RUN]     请求: {spec.plan.format(kw=quote(spec.keyword))}")
        print(f"[DRY-RUN]     落盘: {target}")
        print(f"[DRY-RUN]     说明: {spec.note}")


def _select_sites(raw: str | None) -> set[str] | None:
    """解析 --site（逗号分隔）；None 表示全选。未知站点名直接报错。"""
    if not raw:
        return None
    names = {part.strip() for part in raw.split(",") if part.strip()}
    known = {spec.site for spec in build_cases()}
    unknown = names - known
    if unknown:
        raise SystemExit(f"[FAIL] 未知站点: {', '.join(sorted(unknown))}；可选: {', '.join(sorted(known))}")
    return names


def run_live(cases: list[CaseSpec], out_root: Path, min_interval: float) -> int:
    """联网抓取：限速 + UA 轮换 + 逐用例失败隔离；返回失败数。"""
    limiter = RateLimiter(min_interval)
    rotator = UaRotator()
    failures = 0
    shared_session = requests.Session()
    for spec in cases:
        session = requests.Session() if spec.site != "api_webstore" else shared_session
        try:
            limiter.wait()
            session.headers.update(
                {
                    "User-Agent": rotator.next(),
                    "Accept-Language": "zh-CN,zh;q=0.9",
                }
            )
            result = spec.fetcher(session, spec.keyword)
            path, size = write_fixture(out_root, spec, result)
            print(f"[OK] {spec.site}/{spec.case}: {size} 字节 → {path.relative_to(REPO_ROOT)}")
        except Exception as e:  # noqa: BLE001 - 单用例失败不影响其它站点
            failures += 1
            print(f"[FAIL] {spec.site}/{spec.case}: {type(e).__name__}: {e}", file=sys.stderr)
        finally:
            if session is not shared_session:
                session.close()
    shared_session.close()
    return failures


def main(argv: list[str] | None = None) -> int:
    """入口：默认离线打印计划；`--live` 才联网抓取。返回 0=成功 / 1=有失败。"""
    parser = argparse.ArgumentParser(description="抓取适配器解析契约 fixture（默认离线）")
    parser.add_argument("--site", help="只抓指定站点（逗号分隔，如 std_gov,csres）")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="fixture 输出根目录")
    parser.add_argument("--live", action="store_true", help="真正联网抓取（**默认不联网**）")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划（默认行为，显式写法）")
    parser.add_argument(
        "--min-interval",
        type=float,
        default=DEFAULT_MIN_INTERVAL,
        help=f"两次请求最小间隔秒数（默认 {DEFAULT_MIN_INTERVAL}，下限 {MIN_INTERVAL_FLOOR}）",
    )
    args = parser.parse_args(argv)

    out_root = Path(args.out).resolve()
    sites = _select_sites(args.site)
    cases = [spec for spec in build_cases() if sites is None or spec.site in sites]

    if args.dry_run or not args.live:
        _print_plan(cases, out_root)
        if not args.live:
            print("[DRY-RUN] 未指定 --live，未联网。")
        return 0

    interval = max(float(args.min_interval), MIN_INTERVAL_FLOOR)
    if interval != args.min_interval:
        print(f"[WARN] --min-interval 低于下限，按 {MIN_INTERVAL_FLOOR}s 执行", file=sys.stderr)
    print(f"[LIVE] 联网抓取 {len(cases)} 个用例，限速 {interval:.1f}s/请求，UA 轮换 {len(UA_POOL)} 个")
    failures = run_live(cases, out_root, interval)
    if failures:
        print(f"[FAIL] 共 {failures} 个用例失败（其余已写入）", file=sys.stderr)
        return 1
    print(f"[OK] 全部 {len(cases)} 个用例抓取完成；请复核 git diff 后再提交")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
