# tests/unit/platform/test_offline_policy.py
"""B0.6 离线策略纯函数（`pilotstd/platform/offline_policy.py`）。

行为矩阵验收（设计 §四）：online 全放行；degraded 放行但查询提示缓存优先；
offline 查询只读缓存（无缓存则拒绝）、下载/公告/OCR 排队；未知动作/未知状态最保守处理。
"""

from __future__ import annotations

import pytest

from pilotstd.platform.network_state import NetworkSnapshot, NetworkState
from pilotstd.platform.offline_policy import Action, Decision, decide, has_usable_cache, should_attempt_network


def _snapshot(state: NetworkState) -> NetworkSnapshot:
    """构造指定状态的快照。"""
    return NetworkSnapshot(state=state)


class TestOnlineDecision:
    """online：全部放行。"""

    @pytest.mark.parametrize("action", list(Action))
    def test_all_actions_allowed(self, action: Action) -> None:
        """在线时所有动作 allow 且无特殊原因。"""
        decision, reason = decide(action, _snapshot(NetworkState.ONLINE))
        assert decision is Decision.ALLOW
        assert reason == ""

    def test_should_attempt_network(self) -> None:
        """在线时允许发起网络请求。"""
        assert should_attempt_network(Action.QUERY, _snapshot(NetworkState.ONLINE)) is True


class TestDegradedDecision:
    """degraded：不阻断业务，查询缓存优先。"""

    def test_query_degraded_cache_first(self) -> None:
        """降级查询放行，但原因码提示缓存优先。"""
        decision, reason = decide(Action.QUERY, _snapshot(NetworkState.DEGRADED))
        assert decision is Decision.ALLOW
        assert reason

    @pytest.mark.parametrize("action", [Action.DOWNLOAD, Action.ANNOUNCE, Action.OCR_DOWNLOAD])
    def test_non_query_actions_allowed(self, action: Action) -> None:
        """降级时下载/公告/OCR 仍正常（单站失败走失败队列）。"""
        decision, _reason = decide(action, _snapshot(NetworkState.DEGRADED))
        assert decision is Decision.ALLOW


class TestOfflineDecision:
    """offline：只读降级 / 排队，不发起网络写入。"""

    def test_query_read_cache_only(self) -> None:
        """离线查询走缓存只读（有缓存且缓存开启）。"""
        decision, reason = decide(Action.QUERY, _snapshot(NetworkState.OFFLINE), has_cache=True)
        assert decision is Decision.READ_CACHE_ONLY
        assert reason

    def test_query_rejected_without_cache(self) -> None:
        """离线且缓存关闭/无缓存：明确拒绝，不静默尝试网络。"""
        decision, _reason = decide(Action.QUERY, _snapshot(NetworkState.OFFLINE), has_cache=False, use_cache=True)
        assert decision is Decision.REJECT

    def test_query_rejected_when_cache_disabled(self) -> None:
        """缓存开关关闭时即便有本地行也不读（不改变既有 use_cache 语义）。"""
        decision, _reason = decide(Action.QUERY, _snapshot(NetworkState.OFFLINE), has_cache=True, use_cache=False)
        assert decision is Decision.REJECT

    @pytest.mark.parametrize("action", [Action.DOWNLOAD, Action.ANNOUNCE, Action.OCR_DOWNLOAD])
    def test_write_actions_queued(self, action: Action) -> None:
        """离线时写入/拉取型动作排队而不是失败。"""
        decision, _reason = decide(action, _snapshot(NetworkState.OFFLINE))
        assert decision is Decision.QUEUE

    def test_should_not_attempt_network(self) -> None:
        """离线时不允许发起网络请求。"""
        assert should_attempt_network(Action.DOWNLOAD, _snapshot(NetworkState.OFFLINE)) is False


class TestRobustness:
    """未知输入的最保守处理。"""

    def test_unknown_state_treated_as_offline(self) -> None:
        """未知状态按离线处理（绝不静默联网）。"""

        class _Weird:
            state = "maintenance"

        decision, _reason = decide(Action.DOWNLOAD, _Weird())
        assert decision is Decision.QUEUE

    def test_unknown_action_rejected(self) -> None:
        """未知动作拒绝，不猜行为。"""
        decision, _reason = decide("teleport", _snapshot(NetworkState.OFFLINE))
        assert decision is Decision.REJECT

    def test_missing_snapshot_treated_online(self) -> None:
        """快照缺失按在线处理（探测失败不阻断业务）。"""
        decision, _reason = decide(Action.QUERY, None)
        assert decision is Decision.ALLOW

    def test_string_action_accepted(self) -> None:
        """动作可传字符串值（UI 侧避免重复构造枚举）。"""
        decision, _reason = decide("download", _snapshot(NetworkState.OFFLINE))
        assert decision is Decision.QUEUE

    def test_has_usable_cache_helper(self) -> None:
        """缓存可用 = 有行且缓存开关开启。"""
        assert has_usable_cache(True, True) is True
        assert has_usable_cache(True, False) is False
        assert has_usable_cache(False, True) is False
