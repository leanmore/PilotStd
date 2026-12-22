"""漂移抽样判定（滚动 4 周、最小样本 200、连续 2 窗检出）；只产出建议，不直接改来源态。"""

# 约定：
# 一、只有累计样本≥200 才允许自动降级或恢复；池不足必须记样本代表性下降。
# 二、降级需累计不一致率≥5% 且最近至少 2 个窗口有检出；单次命中不得自动降级。
# 三、滚动 4 周 0 不一致且样本足量 → 建议 pending_healthy；仍由抓取层状态机同事务 bump。
# 四、返回值只作建议，调用方必须走 transition_source_state，不能绕过 generation 协议。

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Mapping

# 最少 200 样本才允许自动判定，避免小样本波动误伤来源可靠性。
MIN_SAMPLES = 200
# 滚动累计不一致率达到 5% 才建议降级，避免把个别采样偏差放大成停用。
DRIFT_RATE = 0.05
# 连续至少 2 个窗口有检出才降级，避免单次偶发不一致直接停用来源。
MIN_DETECTION_WINDOWS = 2
# 滚动评估 4 个周窗口，确保结论覆盖足够长的时间。
WINDOW_COUNT = 4


@dataclass(frozen=True, slots=True)
class DriftVerdict:
    """一次滚动窗口评估的建议与依据。"""

    suggestion: str
    sample_count: int
    inconsistent: int
    detection_windows: int
    representative: bool


def _window(row: Mapping[str, Any]) -> tuple[int, int, int]:
    samples = max(0, int(row.get("sample_count", 0) or 0))
    bad = min(samples, max(0, int(row.get("inconsistent", 0) or 0)))
    deep_shortfall = 1 if bool(row.get("deep_shortfall", False)) else 0
    return samples, bad, deep_shortfall


def evaluate_drift_windows(windows: Sequence[Mapping[str, Any]]) -> DriftVerdict:
    """评估最近 4 个窗口；返回 degraded/pending_healthy/keep，并标代表性。"""
    recent = list(windows)[-WINDOW_COUNT:]
    samples = sum(_window(row)[0] for row in recent)
    inconsistent = sum(_window(row)[1] for row in recent)
    detection_windows = sum(1 for row in recent if _window(row)[1] > 0)
    deep_shortfall = any(_window(row)[2] for row in recent)
    representative = not deep_shortfall and len(recent) >= WINDOW_COUNT
    # 样本不足 200 时无论命中率多高都不自动下结论，避免小样本误伤来源。
    if samples < MIN_SAMPLES:
        return DriftVerdict("keep", samples, inconsistent, detection_windows, representative)
    rate = inconsistent / samples
    # 连续 ≥2 个窗口有检出 + 累计不一致率≥5% 才建议降级；单次波动只继续观察。
    if rate >= DRIFT_RATE and detection_windows >= MIN_DETECTION_WINDOWS:
        return DriftVerdict("degraded", samples, inconsistent, detection_windows, representative)
    # 滚动 4 周 0 检出且代表性足够，才建议恢复；深页池不足不得当可靠证明。
    if inconsistent == 0 and representative:
        return DriftVerdict("pending_healthy", samples, 0, 0, True)
    return DriftVerdict("keep", samples, inconsistent, detection_windows, representative)
