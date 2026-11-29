# 模块：项目/查询/抗造防线探针脚本
"""抗造防线探针（defense probe）——站点反爬 / 接口结构变化巡检 + 异常告警。

**职责（只读）**：不写业务库、不改配置、不触发下载/归档，只发 HTTP 探测请求。

1. 全站可达性巡检：24 个查询站点各一次轻量 HTTP 探测，记录状态码 / 延迟 / 异常类；
2. 抽样深度探测：3~6 个代表站点（含曾实测 403 的 cssn）做「标准号/关键词」查询，
   解析结果条数并与上次基线比较——条数骤降 = 页面结构或接口 schema 变化的信号；
3. 结构化报告（JSON / Markdown）+ 异常告警（复用 `NotificationManager`，企微 app 优先）。

**分类口径**（`error_class`，报告与告警共用；ASCII 枚举，不进 i18n）：
`ok` / `blocked_403` / `blocked_429` / `captcha` / `timeout` / `network_error` /
`http_error` / `server_error` / `no_result` / `count_drop` / `parse_error` / `skipped`

**告警策略**（避免"每天刷屏"导致告警被忽略）：
* 强信号（抽样站点的 403/429/验证码/超时/5xx/结果数骤降）每次巡检都告警；
* 全站可达性只在「健康 → 不健康」**状态跃迁**时告警（持续不可达只进报告，不重复告警）；
* 首次巡检只记基线、不告警（没有对比就没有"骤降"）；
* 正常时静默；`monitor.defense_probe.notify_on_ok=True` 时改发 1 条汇总。

**已知站点怪癖**：`miit` 的 TLS 指纹会被 WAF 拦截，requests/httpx 恒返回 403
（既有 `docker/health_check_service.py` 用 curl 探活绕开），故该站 403 **不告警**，
报告里保留 `blocked_403` 供人工判断。

**模块拆分**：基线/报告落盘与通知投递在 `defense_probe_report.py`（守 G-010 单文件上限）。
"""

from __future__ import annotations

import logging
import time
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

import httpx

from .defense_probe_classify import (
    _UA,
    CLASS_BLOCKED_403,
    CLASS_BLOCKED_429,
    CLASS_CAPTCHA,
    CLASS_COUNT_DROP,
    CLASS_HTTP_ERROR,
    CLASS_NETWORK,
    CLASS_NO_RESULT,
    CLASS_OK,
    CLASS_PARSE_ERROR,
    CLASS_SERVER_ERROR,
    CLASS_SKIPPED,
    CLASS_TIMEOUT,
    SiteRow,
    classify_response,
    count_results,
)

# 落盘/渲染/通知在独立模块实现；此处重导出以保持 `pilotstd.query.defense_probe` 单一入口
from .defense_probe_report import (
    load_baseline,
    run_probe_and_notify,
    save_baseline,
    save_report,
)

__all__ = [
    "CLASS_BLOCKED_403",
    "CLASS_BLOCKED_429",
    "CLASS_CAPTCHA",
    "CLASS_COUNT_DROP",
    "CLASS_HTTP_ERROR",
    "CLASS_NETWORK",
    "CLASS_NO_RESULT",
    "CLASS_OK",
    "CLASS_PARSE_ERROR",
    "CLASS_SERVER_ERROR",
    "CLASS_SKIPPED",
    "CLASS_TIMEOUT",
    "SiteRow",
    "classify_response",
    "count_results",
    "compute_alerts",
    "probe_query",
    "probe_reachability",
    "run_probe",
    "run_probe_and_notify",
]

logger = logging.getLogger(__name__)


# ── 异常分类（ASCII 枚举；报告字段与告警判定共用，唯一来源）─────────────────

# 抽样深度探测「每次都要告警」的强信号分类（巡检本就是每天一次，不做二次去重）
QUERY_ALERT_CLASSES: frozenset[str] = frozenset(
    {
        CLASS_BLOCKED_403,
        CLASS_BLOCKED_429,
        CLASS_CAPTCHA,
        CLASS_TIMEOUT,
        CLASS_NETWORK,
        CLASS_SERVER_ERROR,
        CLASS_COUNT_DROP,
        CLASS_PARSE_ERROR,
    }
)

# 全站可达性仅在状态跃迁时告警的分类（四叉分类的其余档位 其余分类可能是探活形态问题，不告警）
REACHABILITY_ALERT_CLASSES: frozenset[str] = frozenset(
    {
        CLASS_BLOCKED_403,
        CLASS_BLOCKED_429,
        CLASS_CAPTCHA,
        CLASS_TIMEOUT,
        CLASS_NETWORK,
        CLASS_SERVER_ERROR,
    }
)

# 已知指纹拦截站点：403 属工具链问题而非站点封禁，不告警（详见模块 docstring）
KNOWN_QUIRK_403_SITES: frozenset[str] = frozenset({"miit"})

# 抽样站点默认值（三至六个代表站；某新闻站为 2026-11-29 实测连续检索 403 的站点）
DEFAULT_SAMPLE_SITES: tuple[str, ...] = ("std_gov", "cssn", "csres", "hbba", "jjg", "ttbz")

# 深度探测用的标准号（各站真实收录过的号，作为"理论上应能查到"的探针）
DEFAULT_PROBE_QUERY = "GB/T 1.1-2020"



# ── 配置读取（容错：配置损坏时回退默认值，巡检不能因配置读失败而崩）──────────

def _cfg_get(cfg: Any, key: str, default: Any) -> Any:
    """读配置点分键；`cfg` 为空/读取异常时回退默认值。"""
    if cfg is None:
        return default
    value = default
    try:
        value = cfg.get(key, default)
    except Exception:  # noqa: BLE001 - 配置读取失败只降级，不阻断巡检
        logger.warning("defense_probe: config read failed for %s", key)
    return default if value is None else value


def _cfg_float(cfg: Any, key: str, default: float) -> float:
    """读浮点配置；类型错误时回退默认值。"""
    value = _cfg_get(cfg, key, default)
    try:
        return float(value)
    except (TypeError, ValueError):
        logger.warning("defense_probe: config %s is not a number, fallback %s", key, default)
        return default


# ── 报告数据结构 ──────────────────────────────────────────────



def _fetch(
    url: str,
    *,
    params: dict[str, Any] | None,
    timeout: float,
    verify: bool,
) -> httpx.Response:
    """发一次只读 GET；由调用方捕获 `httpx` 异常并归类。"""
    return httpx.get(
        url,
        params=params or None,
        timeout=timeout,
        verify=verify,
        follow_redirects=True,
        headers={"User-Agent": _UA},
    )


def _probe_url_of(site: Any) -> str:
    """取站点探测地址：probe_url 优先，绝不回退 search_url（避免污染检索统计）。"""
    return str(getattr(site, "probe_url", "") or getattr(site, "base_url", "") or "")


def _elapsed_ms(started: float) -> int:
    """从 monotonic 起点算毫秒延迟（超时/网络错误路径也要有延迟数据）。"""
    return int((time.monotonic() - started) * 1000)


def _probe_once(site: Any, params: dict[str, Any] | None, timeout: float) -> tuple[SiteRow, str]:
    """对单个站点发一次探测并归类；返回 `(结果行, 正文)`（正文供深度探测计数）。

    单站异常（超时/连不上/状态码异常）一律落成可分类的失败行，绝不向调用方抛。
    """
    name = str(getattr(site, "name", "") or "unknown")
    url = _probe_url_of(site)
    verify = name != "energy"  # energy 为自签名证书站点，与适配器口径一致跳过校验
    started = time.monotonic()
    if not url:
        return SiteRow(name, "reachability", False, 0, None, CLASS_PARSE_ERROR, detail="no probe url"), ""
    try:
        response = _fetch(url, params=params, timeout=timeout, verify=verify)
        text = response.text or ""
        error_class, detail = classify_response(int(response.status_code), text)
        ok = error_class == CLASS_OK
        return (
            SiteRow(
                name, "reachability", ok, _elapsed_ms(started), int(response.status_code), error_class, detail=detail
            ),
            text,
        )
    except httpx.TimeoutException:
        return SiteRow(
            name, "reachability", False, _elapsed_ms(started), None, CLASS_TIMEOUT, detail="request timeout"
        ), ""
    except httpx.HTTPError as exc:
        return SiteRow(
            name, "reachability", False, _elapsed_ms(started), None, CLASS_NETWORK, detail=str(exc)[:200]
        ), ""


def probe_reachability(site: Any, timeout: float) -> SiteRow:
    """全站可达性探测：按站点真实探活形态（方法/参数）发一次请求。"""
    params = dict(getattr(site, "probe_params", None) or {})
    row, _text = _probe_once(site, params, timeout)
    return row


def probe_query(site: Any, query: str, timeout: float, previous: dict[str, Any] | None, drop_ratio: float) -> SiteRow:
    """抽样深度探测：关键词/标准号查询 + 结果条数对比基线（骤降即 schema 信号）。"""
    params = dict(getattr(site, "probe_params", None) or {})
    params.setdefault("keyword", query)
    row, text = _probe_once(site, params, timeout)
    if not row.ok:
        # 单次探测的失败行固定标为可达性档位；深度探测失败必须改回查询阶段，
        # 否则告警判定会把它当"可达性状态跃迁"（强信号就漏了）。
        return replace(row, phase="query")
    count = count_results(text)
    if count is None:
        # JSON 解析失败：可能是半截响应/结构变化，归 parse_error 并标记为强信号
        return SiteRow(
            row.site, "query", False, row.latency_ms, row.http_status, CLASS_PARSE_ERROR, detail="unparsable body"
        )
    baseline_count = 0
    if previous:
        raw = previous.get("count")
        baseline_count = int(raw) if isinstance(raw, int) and raw >= 0 else 0
    if count == 0 and baseline_count > 0:
        return SiteRow(
            row.site,
            "query",
            False,
            row.latency_ms,
            row.http_status,
            CLASS_COUNT_DROP,
            count=0,
            detail=f"count dropped to 0 from {baseline_count}",
        )
    if baseline_count > 0 and count < baseline_count * drop_ratio:
        return SiteRow(
            row.site,
            "query",
            False,
            row.latency_ms,
            row.http_status,
            CLASS_COUNT_DROP,
            count=count,
            detail=f"count dropped to {count} from {baseline_count}",
        )
    return SiteRow(row.site, "query", True, row.latency_ms, row.http_status, CLASS_OK, count=count, detail="")


# ── 告警判定（纯函数：输入本次行 + 上次基线，输出告警列表）─────────────────


def _previous_class(previous: dict[str, Any], site: str) -> str:
    """取上次基线里某站的 error_class；无记录返回空串（首次巡检）。"""
    entry = previous.get(site)
    if not isinstance(entry, dict):
        return ""
    return str(entry.get("error_class", "") or "")


def _alert_entry(row: SiteRow, previous: dict[str, Any]) -> dict[str, Any]:
    """把一条失败行转成告警条目（供通知载荷与报告 `alerts` 共用）。"""
    return {
        "site": row.site,
        "phase": row.phase,
        "error_class": row.error_class,
        "detail": row.detail,
        "count": row.count,
        "previous_class": _previous_class(previous, row.site),
    }


def compute_alerts(rows: list[SiteRow], previous: dict[str, Any]) -> list[dict[str, Any]]:
    """按告警策略计算需要通知的条目；`previous` 为本次巡检**之前**的基线。

    * query 阶段强信号：每次都告警（含首次，403/验证码/超时本身就是硬失败）；
    * reachability 阶段：仅在「上次 ok → 本次强信号」的状态跃迁告警；
    * 已知怪癖站点（如 miit 的 TLS 指纹 403）不告警。
    """
    alerts: list[dict[str, Any]] = []
    for row in rows:
        if row.ok:
            continue
        if row.site in KNOWN_QUIRK_403_SITES and row.error_class == CLASS_BLOCKED_403:
            logger.info("defense_probe: %s 403 ignored (known TLS fingerprint quirk)", row.site)
            continue
        if row.phase == "query":
            if row.error_class in QUERY_ALERT_CLASSES:
                alerts.append(_alert_entry(row, previous))
        elif row.phase == "reachability" and row.error_class in REACHABILITY_ALERT_CLASSES:
            if _previous_class(previous, row.site) == CLASS_OK:
                alerts.append(_alert_entry(row, previous))
    return alerts


# ── 巡检主流程 ───────────────────────────────────────────────


def _summarize(rows: list[SiteRow], alerts: list[dict[str, Any]], dry_run: bool) -> dict[str, Any]:
    """汇总统计：总数 / ok 数 / 各分类计数 / 告警数（供报告与通知文案）。"""
    by_class: dict[str, int] = {}
    for row in rows:
        by_class[row.error_class] = by_class.get(row.error_class, 0) + 1
    return {
        "total": len(rows),
        "ok": sum(1 for row in rows if row.ok),
        "dry_run": dry_run,
        "by_class": by_class,
        "alert_count": len(alerts),
    }


def _site_registry(sites: list[Any] | None) -> list[Any]:
    """取待巡检站点清单；优先显式注入（测试），否则读站点配置的 24 站。"""
    if sites is not None:
        return list(sites)
    from pilotstd.query.site_config import create_default_sites

    return create_default_sites()


def _dry_run_rows(sites: list[Any]) -> list[SiteRow]:
    """dry-run：零网络，每站产出 skipped 行（证明脚本可离线运行）。"""
    return [
        SiteRow(
            site=str(getattr(site, "name", "") or "unknown"),
            phase="skipped",
            ok=True,
            latency_ms=0,
            http_status=None,
            error_class=CLASS_SKIPPED,
            detail="dry-run, no network",
        )
        for site in sites
    ]


def run_probe(
    *,
    cfg: Any = None,
    dry_run: bool = False,
    sites: list[Any] | None = None,
    baseline: dict[str, Any] | None = None,
    checked_at: str | None = None,
) -> dict[str, Any]:
    """执行一次完整巡检并返回结构化报告（`dry_run=True` 时零网络）。

    参数均可注入（cfg / sites / baseline / checked_at），便于单测与离线复跑；
    正常路径只读：网络请求 GET + 基线/报告文件写盘，不碰业务库。
    """
    now_iso = checked_at or datetime.now(timezone.utc).isoformat()
    try:
        site_list = _site_registry(sites)
    except Exception:  # noqa: BLE001 - 站点配置读失败也要给出可解释报告，而不是崩溃
        logger.exception("defense_probe: load site registry failed")
        site_list = []
    if dry_run:
        dry_rows = _dry_run_rows(site_list)
        alerts: list[dict[str, Any]] = []
        return {
            "checked_at": now_iso,
            "dry_run": True,
            "summary": _summarize(dry_rows, alerts, True),
            "sites": [row.to_dict() for row in dry_rows],
            "alerts": [],
        }

    timeout = _cfg_float(cfg, "monitor.defense_probe.timeout_seconds", 15.0)
    drop_ratio = _cfg_float(cfg, "monitor.defense_probe.count_drop_ratio", 0.5)
    query = str(_cfg_get(cfg, "monitor.defense_probe.query", DEFAULT_PROBE_QUERY) or DEFAULT_PROBE_QUERY)
    raw_sample = _cfg_get(cfg, "monitor.defense_probe.sample_sites", list(DEFAULT_SAMPLE_SITES))
    if isinstance(raw_sample, list | tuple):
        sample_sites = [str(name) for name in raw_sample]
    else:
        logger.warning("defense_probe: sample_sites config invalid, fallback default")
        sample_sites = list(DEFAULT_SAMPLE_SITES)
    previous = baseline if baseline is not None else load_baseline()

    rows: list[SiteRow] = []
    for site in site_list:
        name = str(getattr(site, "name", "") or "unknown")
        rows.append(probe_reachability(site, timeout))
        if name in sample_sites:
            raw_prev = previous.get(name)
            prev_entry = raw_prev if isinstance(raw_prev, dict) else None
            rows.append(probe_query(site, query, timeout, prev_entry, drop_ratio))
    alerts = compute_alerts(rows, previous)
    report: dict[str, Any] = {
        "checked_at": now_iso,
        "dry_run": False,
        "summary": _summarize(rows, alerts, False),
        "sites": [row.to_dict() for row in rows],
        "alerts": alerts,
    }
    save_baseline(rows, now_iso)
    save_report(report)
    logger.info(
        "defense_probe: checked=%d ok=%d alerts=%d",
        report["summary"]["total"],
        report["summary"]["ok"],
        len(alerts),
    )
    return report
