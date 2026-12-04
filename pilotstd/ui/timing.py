# 模块：项目/界面/定时常量
"""UI 定时/延迟常量（B 战役收口，2026-12-04，v0.264.0）。

集中理由：这些值此前散落在 `_network_ops.py` / `runtime/retry_drain.py`，排查
「启动慢 / 首探晚 / 离线误判」时要跨文件 grep，且没有单一出处。**非用户配置项**：

- 需要按机器调**网络探测本身**（目标/超时/周期）的，用配置键
  `network.probe_targets` / `network.probe_timeout_seconds` /
  `network.probe_interval_seconds`（见 `pilotstd/core/config/defaults.py`）；
- 本模块只放 UI 生命周期节奏（启动让路、失败队列消费频率），属代码常量，
  避免把「内部调度节奏」也暴露成配置面。

| 常量 | 值 | 来源 / 取舍 |
|---|---|---|
| `FIRST_NETWORK_PROBE_DELAY_MS` | 1500 | B0.6 网络底座设计 §四：启动后延迟首次探测，不与扫描/缓存预热抢启动阶段 |
| `RETRY_DRAIN_INTERVAL_MS` | 60000 | 与 Docker 调度器 `download_retry_drain` 同频（失败下载队列 60s 消费一次） |
| `STARTUP_FIRST_TICK_DELAY_MS` | 5000 | 启动即在线时首个 drain 延迟，避免占启动 IO |
| `ONLINE_TRIGGER_DELAY_MS` | 1000 | 网络恢复后补一次 drain 的延迟（design §四「5s 内消费积压」） |
"""

from __future__ import annotations

# 启动后首次联网探测延迟（毫秒）：避免与扫描/缓存预热抢启动阶段。
FIRST_NETWORK_PROBE_DELAY_MS = 1500
# 失败下载队列消费周期（毫秒）：与 Docker 调度器 `download_retry_drain` 同频（60s）。
RETRY_DRAIN_INTERVAL_MS = 60_000
# 启动即在线时首个 retry drain 的延迟（毫秒）：避免与启动阶段抢 IO。
STARTUP_FIRST_TICK_DELAY_MS = 5_000
# 网络恢复后补一次 retry drain 的延迟（毫秒）：对应设计 §四「5s 内消费积压」。
ONLINE_TRIGGER_DELAY_MS = 1_000
