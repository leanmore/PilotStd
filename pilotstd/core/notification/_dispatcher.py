# 模块：项目/核心//发送编排脚本
"""发送编排（步 C B2：从 `manager.py` 拆出）。

**为什么是模块级函数而不是新类**：`tests/test_aggregate_buffer.py` 把
`NotificationManager._validate_message` 取出来**绑定到 `MagicMock(spec=…)` 上执行真实逻辑**
（`__get__(mgr)`），并以 `NotificationManager.send_event(mgr, …)` 直接调用类属性。若把这些
成员改为"转发到 `self._dispatcher.<同名>`"，`self` 是 Mock 时只会得到 Mock，**真实逻辑不再执行**
（04 §1.3.3 的硬规则："必须保持类属性是函数，且转发体不得访问实例独有属性"）。
故本模块以**宿主入参**的形式实现编排：`manager` 侧只剩一行同名委托，
对"绑定到 Mock 的类属性调用"与"实例级替换（`mgr._send_now = …`）"两种用法都保持原语义。

**调用约定**：能力一律经 `host.<名字>(…)` **动态取用**（不是构造期捕获的绑定方法），
因此测试里替换 `host._send_now` / `host._do_send` / `host._build_message` / `host.send_event`
仍然生效——这是 `tests/test_delivery_health.py`、`tests/test_aggregate_buffer.py` 的既有契约。
"""

from __future__ import annotations

import logging
import os
from typing import Any

from pilotstd.core.time_utils import iso_now
from pilotstd.i18n import t

from ._links import attach_web_actions
from ._redact import redact_secrets
from .channel import NotificationMessage
from .context import NotificationContext
from .delivery_health import classify_error
from .renderer_base import ensure_body

logger = logging.getLogger(__name__)


def _record_when_disabled() -> bool:
    """D 回滚开关：`NOTIFY_RECORD_WHEN_DISABLED`（默认开）。

    取值为 `v0` / `0` / `false` / `off`（忽略大小写）时回到旧行为"关闭即不写日志"。
    """
    raw = os.environ.get("NOTIFY_RECORD_WHEN_DISABLED", "")
    return raw.strip().lower() not in ("v0", "0", "false", "off")


def _log_skipped(host: Any, event_type: str, event_data: dict, user_id: int = 0, delivery: int = 0) -> None:
    """关闭投递时写"仅记录"行：每订阅渠道一行。

    无订阅渠道时不写（避免为"没有收件人"的事件凭空造行——那不是可观测性而是噪声）。
    只调用 `host._log`，**不碰渠道对象**，故 `send()` 不可能被调用。
    """
    try:
        channels = host._policy.get_channels_for_event(delivery, event_type, event_data)
    except Exception:  # noqa: BLE001 - 可见性记录不得影响主流程
        logger.debug(t("notification.manager.visibility_policy_failed"), exc_info=True)
        return
    if not channels:
        return
    # 未配置/未初始化的渠道不写 `skipped` 行，避免“没配置”被当成一次投递事件
    channels = [ch for ch in channels if ch in host._channels]
    if not channels:
        return
    msg = host._build_message(event_type, event_data)
    msg.user_id = user_id
    msg.delivery_user_id = delivery
    # B2：关闭投递时的行不是“pending”，而是明确的 skipped 终态
    msg.delivery_status = "skipped"
    reason = t("notification.manager.skipped_disabled")
    sent_at = iso_now()
    for ch_name in channels:
        host._log(event_type, ch_name, msg, "skipped", reason, sent_at)


def _deliver_local_sink(
    host: Any, event_type: str, event_data: dict[str, Any], log_user_id: int, delivery: int
) -> None:
    """通知启用时投本地托盘并记desktop日志；成功/失败均为实际投递尝试，关闭路径不会调用本函数。"""
    # 通知关闭已在上方只写 skipped；启用后托盘是独立本地渠道，成功/失败都记 desktop 日志。
    if host._local_sink is not None:
        local_msg = host._build_message(event_type, event_data)
        local_msg.user_id = log_user_id
        local_msg.delivery_user_id = delivery
        try:
            host._local_sink(local_msg)
        except Exception as exc:  # noqa: BLE001 — 本地托盘失败不得阻断渠道投递/业务
            # 失败落稳定原因码，供 Win 日志页/排障看到，而不是只留进程 warning。
            logger.warning("本地通知投递失败: %s", exc)  # i18n-allow: 内部运维日志
            try:
                host._log(
                    event_type,
                    "desktop",
                    local_msg,
                    "failed",
                    str(exc),
                    iso_now(),
                    reason_code=classify_error(str(exc)),
                )
            except Exception:
                logger.warning("本地通知失败日志写入失败", exc_info=True)  # i18n-allow: 内部日志
        else:
            try:
                host._log(event_type, "desktop", local_msg, "success", "", iso_now(), reason_code="")
            except Exception:
                logger.warning("本地通知成功日志写入失败", exc_info=True)  # i18n-allow: 内部日志


def send_event(
    host: Any,
    event_type: str,
    event_data: dict[str, Any],
    bypass_aggregation: bool = False,
    target_channels: list[str] | None = None,
    context: Any = None,
    delivery_user_id: int | None = None,
) -> None:
    """根据策略表分发通知到各渠道（经过聚合器缓冲）。

    优先从 notification_policy 表读取渠道事件订阅，
    若表为空则回退到 config.json 的 notification.rules 配置。
    bypass_aggregation=True 时跳过聚合缓冲，实时发送（供紧急告警事件使用）。
    target_channels 非空时**跳过策略查询**、改用调用方指定渠道——供"投递失败告警"
    使用：故障渠道很可能就是问题本身，必须能定向发给**旁路**渠道（策略表无法表达
    "除某渠道外的全部渠道"）。
    """
    ctx = context or NotificationContext(scope="system")
    log_user_id = ctx.log_user_id
    delivery = (
        delivery_user_id
        if delivery_user_id is not None
        else (ctx.user_id if ctx.user_id is not None else host._user_id)
    )
    if not host._enabled:
        # D（可见性解耦）：关闭投递 **不等于**"无事发生"——Web 端仍要能查到历史。
        # 只写库、**不调用渠道 send()**，且不参与投递健康统计（status="skipped"）。
        # 回滚：NOTIFY_RECORD_WHEN_DISABLED=v0（默认开）。
        if _record_when_disabled():
            _log_skipped(host, event_type, event_data, log_user_id, delivery)
        logger.debug(t("notification.manager.skip_disabled").format(event=event_type))
        return
    _deliver_local_sink(host, event_type, event_data, log_user_id, delivery)
    if target_channels is None:
        target_channels = host._policy.get_channels_for_event(delivery, event_type, event_data)
    if not target_channels:
        # 零渠道（含新装未配置）：不能只打日志——否则事件在站内完全不可见，等于静默丢弃。
        # 写一行“无渠道”的跳过记录，让“丢了什么”可查；可用配置关闭。
        cfg = getattr(host, "_cfg", None)
        if cfg is None or cfg.get("notification.record_unconfigured_events", True):
            msg = host._build_message(event_type, event_data)
            msg.user_id = log_user_id
            msg.delivery_user_id = delivery
            host._log(
                event_type,
                "none",
                msg,
                "skipped",
                t("notification.manager.skipped_no_channel"),
                iso_now(),
            )
        logger.info(t("notification.manager.skip_no_channels").format(event=event_type))
        return
    if _suppress_nochange(host, event_type, event_data):
        # 2026-11-29 通知颗粒度 P1：抑制必须**留痕**——否则"今天没收到扫描通知"无法区分
        # "任务没跑"与"无变化被抑制"。用户关掉 `notification.suppress_nochange` 即恢复逐条发送。
        logger.info("通知已按无变化策略抑制: event=%s", event_type)  # i18n-allow: 内部日志
        return

    msg = host._build_message(event_type, event_data)
    msg.user_id = log_user_id
    msg.delivery_user_id = delivery
    # 批次键透传（通知聚合 B1 · E2，2026-10-05）：构建器**不感知批次**（它是"单条消息长什么样"的出处），
    # 批次标识由**调用方在导入/批量入口生成**后经载荷传入，这里只做搬运——
    # 落在 `NotificationMessage.correlation_id` 上，供聚合器的①批次键（`correlation_id × notify_event`）
    # 把整批通知收敛成一条。空值语义＝"非批次路径" ⇒ 走 ②日常聚合键（`notify_event × target_id`）。
    if not msg.correlation_id:
        msg.correlation_id = str(event_data.get("correlation_id") or "")
    # 三层模型投影回填（阶段 2b-接入）：默认 `stage=1` → 不生效，行为零变化。
    # 实现在 _manager_ops（并入本模块会超 G-010 的 500 阻断线）。
    host.ops.apply_mapping(msg, event_type, event_data)
    # 构建器契约校验：空消息拦截（失败仅记错误日志，不中断主业务流程）
    try:
        host._validate_message(msg, event_type)
    except ValueError as e:
        logger.error(t("notification.manager.validate_failed").format(event=event_type, error=e))
        return
    host._do_send(msg, target_channels, bypass_aggregation=bypass_aggregation)


def _suppress_nochange(host: Any, event_type: str, data: dict[str, Any]) -> bool:
    """无变化事件默认抑制（`notification.suppress_nochange` 默认 True，2026-11-29 P1）。

    只对**明确的无变化事件**生效（`scan_empty` / 0 新增且 0 失败的公告检查 /
    0 新增公告的拉取完成）；有结果或有失败的事件一律照发。显式设 False 恢复旧口径。
    """
    cfg = getattr(host, "_cfg", None)
    raw = cfg.get("notification.suppress_nochange", False) if cfg is not None else False
    # 测试替身/旧配置可能给 MagicMock 或其他非布尔值；只有显式 True/1 才抑制
    if raw is not True and raw != 1:
        return False
    if event_type == "scan_empty":
        return True
    if event_type == "announcement_check_complete":
        return int(data.get("total_announcements", 0) or 0) == 0 and int(data.get("failures", 0) or 0) == 0
    if event_type == "announcement_fetch_complete":
        return int(data.get("count", 0) or 0) == 0
    return False


def validate_message(host: Any, msg: NotificationMessage, event_type: str) -> None:
    """构建器产出契约校验：确保任何路径下消息都不会为空。

    校验规则：
    - 结构块 / 正文 / 标题至少一项非空，否则抛出数值错误（表示构建器契约被破坏）；
    - 仅有结构块无正文时记录调试日志（聚合摘要依赖正文，提示开发者补全）。

    调用方（事件发送入口）捕获数值错误并记录错误日志，不向上抛——
    校验失败不得导致收藏/下载/抓取等主业务流程崩溃。
    """
    del host  # 纯函数：不依赖宿主状态（保留形参以统一调用约定）
    has_blocks = bool(msg.blocks)
    has_body = bool(msg.body and msg.body.strip())
    has_title = bool(msg.title and msg.title.strip())

    if not (has_blocks or has_body or has_title):
        raise ValueError(
            f"Builder for '{event_type}' produced an empty Message. "
            "At least one of blocks/body/title must be non-empty."
        )

    if has_blocks and not has_body:
        logger.debug("Builder for '%s' has blocks but no body", event_type)


def _throttled(host: Any, msg: NotificationMessage) -> bool:
    """分档节流判定：只有**长阶段**才可能被节流（短阶段一律放行）。"""
    from . import tiered

    if not tiered.is_enabled(getattr(host, "_cfg", None)):
        return False
    elapsed_ms = tiered.parse_elapsed_ms(getattr(msg, "task_context", None))
    tier = tiered.tier_of(elapsed_ms)
    if tier != "long":
        return False
    throttle = getattr(host, "_tiered_throttle", None)
    if throttle is None:
        throttle = tiered.TieredThrottle()
        host._tiered_throttle = throttle
    return not throttle.admit(msg.target_id or msg.event_type, True)


# N1 裁决（2026-10-24）：**警告及以上不受静音时段约束**。
# 静音的本意是"别拿普通事吵我"，而警告/错误恰恰是"必须现在知道"——延后等于没告警。
# 只影响静音分支；分档节流与聚合行为不变（警告的 `bypass` 由调用点的 bypass_aggregation 决定）。
_QUIET_BYPASS_LEVELS = frozenset({"warning", "error"})


def _quiet(host: Any) -> bool:
    """按宿主绑定的 user_id 判定静音（接口 B：显式传参）。"""
    return bool(host._is_quiet_hours(getattr(host, "_user_id", None)))


def do_send(
    host: Any,
    msg: NotificationMessage,
    target_channels: list[str],
    bypass_aggregation: bool = False,
) -> None:
    """逐渠道发送：分档节流 → 静音期暂存（警告/错误除外）→ 聚合器入队 → 合并后发送。"""
    # B3（Docker 分档节流）：**长阶段**按主题 60 秒一条，与 Windows 端 W3 同窗口、同语义。
    # 短阶段与警告不受影响（警告本就走 `bypass`）；节流是正常行为 ⇒ 只记调试，不写日志行
    # （写行会污染投递健康统计，且让"被节流"看起来像"投递失败"）。
    if not bypass_aggregation and _throttled(host, msg):
        logger.debug(t("notification.tiered.throttled").format(event=msg.event_type, topic=msg.target_id or "-"))
        return
    if _quiet(host) and msg.level not in _QUIET_BYPASS_LEVELS:
        host._enqueue_notification(msg, target_channels)
        return
    if host.aggregator is not None and not bypass_aggregation:
        # 仅做「是否聚合」的分支决策，实际聚合全部委托给 AggregateBuffer
        # （窗口累积、分组、摘要生成都在那边），管理器不重复实现合并逻辑。
        host.aggregator.enqueue(msg, target_channels, target_id=msg.target_id)
    else:
        host._send_now(msg, target_channels)


def _record_send_outcome(
    host: Any,
    log_id: int | None,
    event_type: str,
    channel: str,
    msg: Any,
    sent_at: str,
    ok: bool,
    err_msg: str,
) -> None:
    """回填一次渠道发送结果：状态、投递态、原因码与投递健康度（单出口）。"""
    reason_code = "" if ok else classify_error(err_msg)
    if log_id:
        host.ops.update_log_fields(
            log_id,
            status="success" if ok else "failed",
            error_msg=err_msg,
            delivery_status="sent" if ok else "failed",
            reason_code=reason_code,
        )
    else:
        host._log(
            event_type,
            channel,
            msg,
            "success" if ok else "failed",
            err_msg,
            sent_at,
            reason_code=reason_code,
        )
    host._record_delivery(channel, ok, reason_code)


def send_now(host: Any, msg: NotificationMessage, target_channels: list[str]) -> None:
    """实际执行发送（**先落库占位 → 铸按钮 token → 发送 → 回填结果**）。

    顺序依据（阶段 3 · P5b，用户裁定方案甲）：按钮 token 形如 `<log_id>:<user_id>`，
    而 `log_id` 只有 INSERT 之后才存在 ⇒ 必须先落库才能铸出可用的 token；
    又因为**发送是不可回滚的外部 IO**，故结果（status/error_msg）在发送后回填。

    **崩溃/回填失败时的口径**：占位状态用 `failed` + "无详情"文案（**最保守**——不会出现
    "实际没发出去却显示成功"）；回填失败只记 warning，**绝不重发/回滚**（用户裁定）。

    **正文契约**（2026-11-30，v0.240.0）：本函数是**发送出口**，任何绕过构建出口的消息
    （聚合摘要/静默补发/渠道重试）都在此统一 `ensure_body`——body 不得以标题/级别前缀开头。
    """
    ensure_body(msg)  # 发送出口统一正文契约（渠道渲染与落库读同一份 clean body）
    event_type = msg.event_type
    channels_for = getattr(host, "channels_for", None)
    host_uid = getattr(host, "_user_id", 0)
    if not isinstance(host_uid, int):
        host_uid = 0
    owner = getattr(msg, "delivery_user_id", 0)
    if not isinstance(owner, int) or owner <= 0:
        owner = host_uid
    available = channels_for(owner) if callable(channels_for) and owner != host_uid else host._channels
    if not isinstance(available, dict):
        available = host._channels
    for ch_name in target_channels:
        channel = available.get(ch_name)
        sent_at = iso_now()
        if channel is None:
            # 渠道未配置/未启用：策略层可能仍返回该渠道名，但不应伪造失败记录
            logger.debug("未配置渠道，跳过发送: %s", ch_name)  # i18n-allow: 内部日志
            continue
        # ① 两阶段写（真实宿主）／回退旧序（不支持 `ops.update_log_fields` 的宿主，如受限测试替身）
        #    能力探测放在**落库之前**：否则占位行会与旧序的日志行重复。
        two_phase = callable(getattr(getattr(host, "ops", None), "update_log_fields", None))
        log_id: int | None = None
        if two_phase:
            log_id = host._log(
                event_type,
                ch_name,
                msg,
                "failed",
                t("notification.manager.send_failed_no_detail"),
                sent_at,
            )
        # ② 铸令牌：仅在"消息带动作"时（无动作的通知保持 callback_data 为空，语义不变）
        # `owner` 必须用**解析出的投递用户**（delivery_user_id），不能用 host._user_id：
        # 后者恒为管理器的默认用户（1），非默认用户收到的按钮会拿别人的凭据验签。
        owner_id = owner if isinstance(owner, int) and owner > 0 else getattr(host, "_user_id", None)
        if two_phase and log_id and getattr(msg, "actions", None) and isinstance(owner_id, int):
            token = f"{log_id}:{owner_id}"
            msg.callback_data = token
            host.ops.update_log_fields(log_id, callback_data=token)
        # ③ 站内入口（阶段 3 · Step 1）：按系统配置的 Base URL 挂 `view_detail`（+有失败明细时
        #    `open_logs`）为**链接型动作**；地址不可用 ⇒ 自动降级为纯文本提示（绝不生成 `localhost`）。
        #    放在铸令牌 **之后**：令牌只服务于"回调型动作"，不因站内链接而铸发。
        attach_web_actions(msg, getattr(host, "_cfg", None))
        try:
            ok = channel.send(msg)
            # 读取渠道错误详情透传具体原因，无详情时回退默认文案
            # N-05（安全）：渠道 `last_error` 会被写入 `notification_log.error_msg` 与投递告警
            # 正文，此处统一脱敏（基座 `last_error` 属性已脱敏，这里是**防御性第二道**——
            # 测试替身/历史渠道可能绕过属性直接赋值）。
            if ok:
                err_msg = ""
            else:
                err_msg = redact_secrets(
                    getattr(channel, "last_error", "") or t("notification.manager.send_failed_no_detail")
                )
            # ③ 回填结果（失败只告警，不回滚/重发）
            _record_send_outcome(host, log_id, event_type, ch_name, msg, sent_at, ok, err_msg)
        except Exception as e:
            safe_error = redact_secrets(str(e))
            _record_send_outcome(host, log_id, event_type, ch_name, msg, sent_at, False, safe_error)


def record_delivery(host: Any, channel: str, ok: bool, error_type: str = "") -> None:
    """记录一次投递结果；越阈时发"通知投递失败"告警，恢复时发"已恢复"（P1 闭环）。

    **不回环**：告警/恢复通知投递期间置 `_sending_delivery_alert`，期间的结果**不再计入
    健康度**（否则告警失败又触发新告警，无限递归）。
    """
    if host.delivery_health is None or host._sending_delivery_alert:
        return
    host.delivery_health.record(channel, ok, error_type)
    if ok:
        # 2026-11-29 通知颗粒度 P1：渠道从告警态恢复 ⇒ 发一条恢复通知（一次告警配一条）
        recovery = host.delivery_health.take_recovery(channel)
        if recovery is not None:
            host._send_delivery_recovered(channel, *recovery)
        return
    verdict = host.delivery_health.evaluate(channel)
    if verdict is None:
        return
    reason, samples, failures = verdict
    host._send_delivery_alert(channel, reason, samples, failures)


def send_delivery_alert(host: Any, channel: str, reason: str, samples: int, failures: int) -> None:
    """投递"通知投递失败"告警。

    目标渠道：**除故障渠道外的所有已启用渠道**——故障渠道很可能是问题本身，
    优先走旁路。若无旁路可用，仍投向故障渠道（可能也失败，但会在通知日志
    留下"曾试图告警"的痕迹，好过完全静默）。

    `bypass_aggregation=True`：告警不能等 5 秒聚合窗口（也可能被静默时段压后），
    与安全告警同理——"通知已经坏了"这件事需要立刻说出来。
    """
    host._sending_delivery_alert = True
    try:
        targets = [c for c in host._channels if c != channel] or [channel]
        error_type = host.delivery_health.last_error_type(channel) if host.delivery_health else ""
        host.send_event(
            "notification_delivery_failed",
            {
                "channel": channel,
                "reason": reason,
                "samples": samples,
                "failures": failures,
                "consecutive": host.delivery_health.consecutive(channel) if host.delivery_health else 0,
                # 2026-11-29 P1：「渠道 + 错误类型」聚合维度进告警正文（网络/鉴权/限流/其他）
                "error_type": error_type,
            },
            bypass_aggregation=True,
            target_channels=targets,
        )
    except Exception as e:  # noqa: BLE001 — 告警失败不得影响正常发送链路
        logger.warning(t("notification.manager.delivery_alert_failed").format(error=e))
    finally:
        host._sending_delivery_alert = False


def send_delivery_recovered(host: Any, channel: str, failures: int, downtime_seconds: float) -> None:
    """投递"通知渠道已恢复"（2026-11-29 通知颗粒度 P1：告警闭环）。

    只在"告警后连续成功达阈值"时由 `record_delivery` 调用；载荷带**告警期失败数**与
    中断时长，让用户知道"坏了多久、丢了多少"，而不是只收到"好了"两个字。
    实时发送（`bypass_aggregation=True`）：恢复是状态变更，不宜被聚合窗口吞掉。
    """
    host._sending_delivery_alert = True
    try:
        targets = list(host._channels) or [channel]
        host.send_event(
            "notification_delivery_recovered",
            {
                "channel": channel,
                "failures": failures,
                "downtime_seconds": int(downtime_seconds),
            },
            bypass_aggregation=True,
            target_channels=targets,
        )
    except Exception as e:  # noqa: BLE001 — 恢复通知失败不得影响正常发送链路
        logger.warning(t("notification.manager.delivery_alert_failed").format(error=e))
    finally:
        host._sending_delivery_alert = False
