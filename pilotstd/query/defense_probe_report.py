# 模块：项目/查询/抗造防线探针_落盘与告警
"""抗造防线探针的**副产物层**：基线/报告落盘、Markdown 渲染、异常告警投递。

拆分动机（G-010）：主探针模块已接近单文件有效行上限，落盘与通知投递是
"拿到报告之后"的独立关注点，拆出后两块都能单独测试。

**依赖方向**：本模块**不**在导入期 import 主模块（否则形成循环）；`run_probe_and_notify`
在函数内惰性 import `run_probe`。主模块反向 import 本模块的落盘函数，方向单一。
"""

# 报告模块职责：基线读写（相对上次巡检的对比）、结构化报告落盘、异常载荷组装。
# 通知发送委托事件体系（不在本模块直接拼渠道消息），保证告警可订阅、可聚合、可审计。

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


# ── 路径解析（测试/离线场景用环境变量注入，避免写生产数据目录）────────────────


def _default_data_dir() -> Path:
    """数据目录：与数据库同目录（生产 `/app/data`），可用环境变量覆盖基线文件。"""
    try:
        from pilotstd.core.config.paths import get_data_dir

        return Path(get_data_dir())
    except Exception:  # noqa: BLE001 - 取不到数据目录时回退当前目录，仍可运行
        logger.warning("defense_probe: resolve data dir failed, fallback to cwd")
        return Path(".")


def baseline_path() -> Path:
    """基线文件路径：`PILOTSTD_DEFENSE_PROBE_FILE` 优先（测试/离线场景注入）。"""
    override = os.environ.get("PILOTSTD_DEFENSE_PROBE_FILE", "").strip()
    if override:
        return Path(override)
    return _default_data_dir() / "defense_probe_baseline.json"


def report_path() -> Path:
    """最近一次巡检报告路径：`PILOTSTD_DEFENSE_PROBE_REPORT` 优先。"""
    override = os.environ.get("PILOTSTD_DEFENSE_PROBE_REPORT", "").strip()
    if override:
        return Path(override)
    return _default_data_dir() / "defense_probe.json"


def load_baseline(path: Path | str | None = None) -> dict[str, Any]:
    """读上次基线；文件缺失视为首次巡检（返回空字典），损坏则留痕并返回空字典。"""
    target = Path(path) if path is not None else baseline_path()
    try:
        if not target.exists():
            return {}
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("defense_probe: baseline unreadable (%s)", exc)
        return {}
    return data if isinstance(data, dict) else {}


def save_baseline(rows: list[Any], checked_at: str, path: Path | str | None = None) -> None:
    """把本次每站状态与条数写成新基线（原子替换）；失败只告警，不影响报告返回。"""
    target = Path(path) if path is not None else baseline_path()
    payload = {
        "updated_at": checked_at,
        "sites": {row.site: {"error_class": row.error_class, "count": row.count, "ok": row.ok} for row in rows},
    }
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(target)
    # 探测基线只是下一轮对比参考，写失败只告警不影响本轮报告返回；代价是落盘基线仍是旧值，下轮会继续与旧基线比较，
    # 可能重复告警或漏掉本应记录的跃迁，只能看 warning
    except OSError as exc:
        logger.warning("defense_probe: baseline write failed (%s)", exc)


def save_report(report: dict[str, Any], path: Path | str | None = None) -> None:
    """把最近一次报告落盘供运维/API 查看；失败只告警。"""
    target = Path(path) if path is not None else report_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    # 报告写盘失败只告警不影响探测返回与通知，避免存储问题阻断巡检；代价是本轮报告未落盘，运维/API
    # 读到的还是上次文件或没有，历史也缺这一期，只能看 warning
    except OSError as exc:
        logger.warning("defense_probe: report write failed (%s)", exc)


# ── 报告渲染（Markdown 表格，脚本/工单直接贴）──────────────────────────


def render_markdown(report: dict[str, Any]) -> str:
    """把报告渲染成人类可读的 Markdown 表格。"""
    summary = report.get("summary", {})
    lines = [
        f"# defense probe — {report.get('checked_at', '')}",
        "",
        f"- sites: {summary.get('total', 0)}",
        f"- ok: {summary.get('ok', 0)}",
        f"- alerts: {len(report.get('alerts', []))}",
        "",
        "| site | phase | ok | latency_ms | status | count | error_class | detail |",
        "|------|-------|----|-----------:|-------:|------:|-------------|--------|",
    ]
    for row in report.get("sites", []):
        lines.append(
            "| {site} | {phase} | {ok} | {latency_ms} | {http_status} | {count} | {error_class} | {detail} |".format(
                site=row.get("site", ""),
                phase=row.get("phase", ""),
                ok="yes" if row.get("ok") else "no",
                latency_ms=row.get("latency_ms", 0),
                http_status=row.get("http_status", ""),
                count=row.get("count", ""),
                error_class=row.get("error_class", ""),
                detail=str(row.get("detail", "")).replace("|", "/"),
            )
        )
    if report.get("alerts"):
        lines.extend(["", "## alerts", ""])
        for alert in report["alerts"]:
            lines.append(
                "- `{site}` [{phase}] {error_class}: {detail}".format(
                    site=alert.get("site", ""),
                    phase=alert.get("phase", ""),
                    error_class=alert.get("error_class", ""),
                    detail=alert.get("detail", ""),
                )
            )
    return "\n".join(lines)


# ── 告警投递（复用既有通知体系；任何失败都不得让巡检/调度器崩溃）───────────


def _alert_payload(report: dict[str, Any]) -> dict[str, Any]:
    """构造 `defense_probe_alert` 事件载荷；键集必须与事件规格的 `payload_keys` 一致。"""
    summary = report.get("summary", {})
    return {
        "checked_at": str(report.get("checked_at", "") or ""),
        "total": int(summary.get("total", 0) or 0),
        "alert_count": int(summary.get("alert_count", 0) or 0),
        "sites": [
            {
                "site": str(item.get("site", "") or ""),
                "phase": str(item.get("phase", "") or ""),
                "error_class": str(item.get("error_class", "") or ""),
                "detail": str(item.get("detail", "") or ""),
            }
            for item in report.get("alerts", [])
        ],
        "summary": json.dumps(summary.get("by_class", {}), ensure_ascii=False),
    }


def _notify_on_ok(cfg: Any) -> bool:
    """读 `monitor.defense_probe.notify_on_ok`（默认 False＝正常静默）。"""
    if cfg is None:
        return False
    value = False
    try:
        value = bool(cfg.get("monitor.defense_probe.notify_on_ok", False))
    except Exception:  # noqa: BLE001 - 配置读失败按默认静默处理
        logger.warning("defense_probe: read notify_on_ok failed, treat as False")
    return value


def _resolve_notification_mgr(notification_mgr: Any, manager_provider: Any = None) -> Any:
    """解析通知管理器；**不再反向 import `docker.manager`**（V2 架构越界修复）。

    依赖方向修正（架构矩阵 §六 V2）：`pilotstd/query/` 属 Core，不得 `import docker.*`
    （Server 宿主）；服务端把"取管理器"的能力作为 `manager_provider` 注入，
    桌面端/CLI 不注入即为离线场景（返回 None，只记日志，不阻断巡检与落盘）。

    Args:
        notification_mgr: 调用方直接传入的通知管理器（优先级最高，既有行为不变）。
        manager_provider: 可调用对象，返回带 `notification_mgr` 属性的管理器；
            Docker 侧传 `lambda: get_manager()`，Core 自身不认识 docker。
    """
    if notification_mgr is not None:
        return notification_mgr
    if manager_provider is None:
        logger.info("defense_probe: notification manager unavailable (no provider)")
        return None
    try:
        manager = manager_provider()
    except Exception:  # noqa: BLE001 - 管理器不可用属正常离线路径，巡检结果仍要返回
        logger.warning("defense_probe: manager provider failed")
        return None
    return getattr(manager, "notification_mgr", None)


def _notify(report: dict[str, Any], notification_mgr: Any, cfg: Any, manager_provider: Any = None) -> None:
    """按告警策略发通知：异常发告警；`notify_on_ok` 打开时正常也发 1 条汇总。"""
    alerts = report.get("alerts", [])
    if not alerts and not _notify_on_ok(cfg):
        return
    mgr = _resolve_notification_mgr(notification_mgr, manager_provider)
    if mgr is None:
        logger.warning("defense_probe: notification skipped, manager unavailable")
        return
    # 告警载荷走既有事件体系；绕过聚合等于不等聚合窗口（封禁/结构变化要立刻知道）
    mgr.send_event("defense_probe_alert", _alert_payload(report), bypass_aggregation=True)


def run_probe_and_notify(
    notification_mgr: Any = None,
    cfg: Any = None,
    manager_provider: Any = None,
) -> dict[str, Any]:
    """调度器入口：巡检 + 异常告警；整个流程兜底，绝不向调度器抛异常。

    Args:
        notification_mgr: 调用方直接传入的通知管理器（Docker 调度器既有传法）。
        cfg: 配置对象（读 `notify_on_ok` 等开关）。
        manager_provider: 注入的管理器提供者（Docker 侧传 `lambda: get_manager()`）；
            Core 不 import docker，未注入时视为离线场景（不阻断巡检）。
    """
    from .defense_probe import run_probe

    report: dict[str, Any] = {}
    try:
        report = run_probe(cfg=cfg)
    except Exception:  # noqa: BLE001 - 定时任务失败不得拖垮调度器/其它任务
        logger.exception("defense_probe: probe run failed")
        return report
    try:
        _notify(report, notification_mgr, cfg, manager_provider)
    except Exception:  # noqa: BLE001 - 通知失败不得影响报告落盘与返回
        logger.exception("defense_probe: notify failed")
    return report
