# 模块：项目/平台/网络探测配置
"""网络探测参数（Win 便携 B 战役收口，2026-12-04，v0.264.0）。

职责：把「探什么 / 超时多久 / 多久探一次」从 `network_state.py` 的硬编码常量收敛为
可配置项，并把解析/回退规则集中到一处纯函数模块（零 Qt、零 IO，便于单测）。

配置键（`pilotstd/core/config/defaults.py::FACTORY_DEFAULTS`）：

- `network.probe_targets`：目标列表，每项是 `"host:port"` 字符串，或
  `{"host": "...", "port": 443}` 对象；任一目标 TCP 连通即判在线。
- `network.probe_timeout_seconds`：单个目标的 TCP 连接超时（秒）。
- `network.probe_interval_seconds`：后台周期探测间隔（秒，UI 的 QTimer 使用）。

回退契约：**配置缺失 = 默认值（静默）；配置非法/空 = 默认值 + WARNING**。企业网封闭
`223.5.5.5:443` / `1.1.1.1:443` 时，改成内网可达的 `host:port` 即可恢复准确探测，
无需改代码（排障见 `docs/ops/2026-12-04-win-portable-config-runbook.md`）。

为什么单独成模块：`network_state.py` 已接近 G-010 的 400 行警告档，参数解析放这里让
状态机保持可读；`network_state` 只消费 `ProbeSettings`。
"""

from __future__ import annotations

import dataclasses
import logging
import math
from typing import Any

logger = logging.getLogger(__name__)

# 默认探测目标：与改造前 `SocketNetworkProbe` 的硬编码值逐字一致（223.5.5.5 / 1.1.1.1:443），
# 保证不配配置时行为不变；两个目标任一 TCP 连通即视为在线。
DEFAULT_PROBE_TARGETS: tuple[tuple[str, int], ...] = (("223.5.5.5", 443), ("1.1.1.1", 443))
# 单目标 TCP 连接超时（秒）：取很短值，避免拖慢 UI 线程（改造前 1.5s）。
DEFAULT_PROBE_TIMEOUT_SECONDS = 1.5
# 后台探测间隔（秒）：由宿主 UI 定时器驱动 `probe_now()`（改造前 5.0s）。
DEFAULT_PROBE_INTERVAL_SECONDS = 5.0
# 间隔下限：低于 1s 会变成高频探测（企业网/防火墙可能判定扫描），按 1s 夹紧并 WARNING。
MIN_PROBE_INTERVAL_SECONDS = 1.0

_MAX_PORT = 65535
# 配置键名（集中一处，避免读取处/文档/测试各写一遍字符串）
KEY_PROBE_TARGETS = "network.probe_targets"
KEY_PROBE_TIMEOUT = "network.probe_timeout_seconds"
KEY_PROBE_INTERVAL = "network.probe_interval_seconds"


@dataclasses.dataclass(frozen=True)
class ProbeSettings:
    """一次解析完成的探测参数快照（不可变；创建服务时取一次，运行期不热更新）。"""

    targets: tuple[tuple[str, int], ...] = DEFAULT_PROBE_TARGETS
    timeout_seconds: float = DEFAULT_PROBE_TIMEOUT_SECONDS
    interval_seconds: float = DEFAULT_PROBE_INTERVAL_SECONDS


def _parse_port(value: Any) -> int | None:
    """把端口值转成合法端口；非法返回 None（由调用方统一 WARNING）。

    只接受 int 或纯数字字符串（JSON 端口就该是整数；`True`/`443.0` 等一律视为非法），
    不用 `int()` + `except`：非法输入是解析常态，抛异常再吞掉会被 G-050 记成静默吞错。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        port = value
    elif isinstance(value, str) and value.strip().isdigit():
        port = int(value.strip())
    else:
        return None
    return port if 1 <= port <= _MAX_PORT else None


def _parse_target_entry(entry: Any) -> tuple[str, int] | None:
    """解析单个探测目标；非法返回 None。

    支持三种写法（全部来自 JSON 配置，宽松读取、严格校验）：
    - `"host:port"` 字符串（推荐，便于手改 config.json）；
    - `{"host": "...", "port": 443}` 对象（便于程序生成）；
    - `(host, port)` 二元组（内部默认值/测试直接构造）。
    """
    if isinstance(entry, str):
        text = entry.strip()
        host_text, sep, port_text = text.rpartition(":")
        if not sep or not host_text.strip():
            return None
        port = _parse_port(port_text)
        return (host_text.strip(), port) if port is not None else None
    if isinstance(entry, dict):
        raw_host = entry.get("host")
        if not isinstance(raw_host, str) or not raw_host.strip():
            return None
        port = _parse_port(entry.get("port"))
        return (raw_host.strip(), port) if port is not None else None
    if isinstance(entry, (tuple, list)) and len(entry) == 2:
        host, port_value = entry
        if not isinstance(host, str) or not host.strip():
            return None
        port = _parse_port(port_value)
        return (host.strip(), port) if port is not None else None
    return None


def parse_probe_targets(raw: Any) -> tuple[tuple[str, int], ...]:
    """解析 `network.probe_targets`；非法/空/全部条目坏掉时回退默认并 WARNING。"""
    if raw is None:
        # 配置缺失：静默用默认值（缺省是正常状态，不制造噪声）
        return DEFAULT_PROBE_TARGETS
    if isinstance(raw, (str, bytes)) or not isinstance(raw, (list, tuple)):
        logger.warning("network.probe_targets must be a list, fallback to default targets")
        return DEFAULT_PROBE_TARGETS
    parsed: list[tuple[str, int]] = []
    for entry in raw:
        target = _parse_target_entry(entry)
        if target is None:
            logger.warning("network.probe_targets entry ignored (expect 'host:port' or {host,port}): %r", entry)
            continue
        parsed.append(target)
    if not parsed:
        logger.warning("network.probe_targets is empty after parsing, fallback to default targets")
        return DEFAULT_PROBE_TARGETS
    # 去重保序：重复目标只会重复拨号，不改变语义
    return tuple(dict.fromkeys(parsed))


def _parse_positive_seconds(raw: Any, key: str, default: float, *, minimum: float = 0.0) -> float:
    """解析正数秒配置；非法（非数字/NaN/inf/<=0）回退默认并 WARNING。"""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        logger.warning("%s invalid (%r), fallback to %.3fs", key, raw, default)
        return default
    if not math.isfinite(value) or value <= 0:
        logger.warning("%s must be a positive finite number (%r), fallback to %.3fs", key, raw, default)
        return default
    if value < minimum:
        logger.warning("%s too small (%.3fs), clamp to %.3fs", key, value, minimum)
        return minimum
    return value


def parse_probe_timeout(raw: Any) -> float:
    """解析 `network.probe_timeout_seconds`（非法/<=0 → 默认 1.5s）。"""
    return _parse_positive_seconds(raw, KEY_PROBE_TIMEOUT, DEFAULT_PROBE_TIMEOUT_SECONDS)


def parse_probe_interval(raw: Any) -> float:
    """解析 `network.probe_interval_seconds`（非法/<=0 → 默认 5s；低于 1s 夹紧）。"""
    return _parse_positive_seconds(
        raw,
        KEY_PROBE_INTERVAL,
        DEFAULT_PROBE_INTERVAL_SECONDS,
        minimum=MIN_PROBE_INTERVAL_SECONDS,
    )


def _config_value(config: Any, key: str, default: Any) -> Any:
    """从配置对象安全读取点分键；读取异常回退默认并 WARNING（不得拖垮网络底座）。"""
    getter = getattr(config, "get", None)
    if not callable(getter):
        logger.warning("config object has no get(), %s uses default", key)
        return default
    try:
        return getter(key, default)
    except Exception:  # noqa: BLE001 - 配置实现异常不得让网络底座不可用
        logger.warning("read %s failed, use default", key, exc_info=True)
        return default


def probe_settings_from_config(config: Any | None) -> ProbeSettings:
    """从配置读取探测参数（`config=None` 表示无配置，直接默认值）。

    调用点：`MainWindow._setup_network()` 把解析结果注入 `NetworkStateService`；
    测试可传任何带 `get(key, default)` 的替身。
    """
    if config is None:
        return ProbeSettings()
    return ProbeSettings(
        targets=parse_probe_targets(_config_value(config, KEY_PROBE_TARGETS, list(DEFAULT_PROBE_TARGETS))),
        timeout_seconds=parse_probe_timeout(
            _config_value(config, KEY_PROBE_TIMEOUT, DEFAULT_PROBE_TIMEOUT_SECONDS)
        ),
        interval_seconds=parse_probe_interval(
            _config_value(config, KEY_PROBE_INTERVAL, DEFAULT_PROBE_INTERVAL_SECONDS)
        ),
    )
