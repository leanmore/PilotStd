# tests/test_defense_probe.py
"""抗造防线探针单测（2026-11-29）。

覆盖范围（与任务验收口径一一对应）：
1. 探测结果分类：403 / 429 / 验证码页 / 空结果 / 正常 / 超时 / 网络错误 / 5xx；
2. 告警触发条件：抽样站点强信号必报、全站可达性仅状态跃迁报、已知指纹站点豁免；
3. 正常不告警（含首次巡检只记基线）；
4. cron 注册：默认开启 08:00、可关、可改时间、非法 cron 回退默认；
5. 脚本离线可跑：`--dry-run` 零网络（把 `httpx.get` 打成"一调就炸"也必须过）。

**零真实网络**：所有用例要么注入站点清单 + monkeypatch `httpx.get`，要么走 dry-run。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

import pilotstd.query.defense_probe as dp
import pilotstd.query.defense_probe_report as dpr
from pilotstd.core.notification.event_spec import spec_for

# 事件规格锁定的载荷键集（构建器 data.get 口径）；告警载荷必须与之一致
_ALERT_PAYLOAD_KEYS = {
    "alert_count",
    "checked_at",
    "sites",
    "summary",
    "total",
}


class _Cfg:
    """最小配置替身：点分键 get，缺省回退默认值。"""

    def __init__(self, data: dict | None = None) -> None:
        self._data = dict(data or {})

    def get(self, key: str, default=None):
        """按点分键读取配置值。"""
        return self._data.get(key, default)


def _site(name: str, probe_url: str = "https://example.test/search") -> SimpleNamespace:
    """构造一个与 SiteState 同形的站点替身。"""
    return SimpleNamespace(
        name=name,
        base_url="https://example.test",
        probe_url=probe_url,
        probe_params={},
    )


def _resp(status_code: int, text: str) -> httpx.Response:
    """构造一个不依赖真实网络的 httpx 响应。"""
    return httpx.Response(status_code, text=text)


@pytest.fixture(autouse=True)
def _isolate_files(monkeypatch, tmp_path):
    """把基线/报告落盘重定向到临时目录，避免污染仓库数据目录。"""
    monkeypatch.setenv("PILOTSTD_DEFENSE_PROBE_FILE", str(tmp_path / "baseline.json"))
    monkeypatch.setenv("PILOTSTD_DEFENSE_PROBE_REPORT", str(tmp_path / "report.json"))
    yield


# ── 1. 探测结果分类 ─────────────────────────────────────────────


class TestClassify:
    """`classify_response` / `count_results` 的分类口径。"""

    def test_403_is_blocked(self):
        """403 = 疑似反爬封禁。"""
        assert dp.classify_response(403, "CSSN HTTP 403")[0] == dp.CLASS_BLOCKED_403

    def test_429_is_rate_limited(self):
        """429 = 限流（也属于需即时感知的反爬信号）。"""
        assert dp.classify_response(429, "too many requests")[0] == dp.CLASS_BLOCKED_429

    def test_captcha_page_on_200(self):
        """验证码页可能返回 200，必须按正文特征词识别。"""
        assert dp.classify_response(200, "请输入验证码后继续访问")[0] == dp.CLASS_CAPTCHA
        assert dp.classify_response(200, "Please verify you are human")[0] == dp.CLASS_CAPTCHA

    def test_normal_200_is_ok(self):
        """正常 200 且正文无反爬特征 = ok。"""
        assert dp.classify_response(200, '{"data": [1, 2, 3]}')[0] == dp.CLASS_OK

    def test_server_error(self):
        """5xx = 服务端错误。"""
        assert dp.classify_response(503, "unavailable")[0] == dp.CLASS_SERVER_ERROR

    def test_other_4xx_is_http_error(self):
        """其余 4xx（如 400/404）归 http_error，不误判成封禁。"""
        assert dp.classify_response(404, "not found")[0] == dp.CLASS_HTTP_ERROR

    def test_count_results_json_list_and_total(self):
        """JSON 载荷按列表长度 / total 字段计数。"""
        assert dp.count_results('{"data": [{"a": 1}, {"a": 2}]}') == 2
        assert dp.count_results('{"total": 7, "rows": []}') == 7
        assert dp.count_results('{"data": []}') == 0

    def test_count_results_html_standard_numbers(self):
        """HTML 正文按标准号出现次数估算解析条数。"""
        assert dp.count_results("<td>GB/T 1.1-2020</td><td>JB/T 2-2019</td>") == 2
        assert dp.count_results("<html>no standards here</html>") == 0

    def test_count_results_unparsable_json_is_unknown(self):
        """半截 JSON 不能臆造 0 条，必须返回 None 交给 parse_error 分支。"""
        assert dp.count_results('{"data": [{"a": 1}') is None


# ── 2. 告警触发条件 / 正常不告警 ─────────────────────────────────


class TestAlertRules:
    """`compute_alerts` 与 `probe_query` 的告警判定。"""

    @staticmethod
    def _row(site: str, phase: str, error_class: str, ok: bool = False) -> dp.SiteRow:
        """构造一条探测结果行。"""
        return dp.SiteRow(site, phase, ok, 10, 200 if ok else 403, error_class)

    def test_query_strong_signal_alerts_even_on_first_run(self):
        """抽样站点 403/429/验证码/超时属强信号：首次巡检就告警。"""
        for error_class in (
            dp.CLASS_BLOCKED_403,
            dp.CLASS_BLOCKED_429,
            dp.CLASS_CAPTCHA,
            dp.CLASS_TIMEOUT,
        ):
            alerts = dp.compute_alerts([self._row("cssn", "query", error_class)], {})
            assert len(alerts) == 1, error_class
            assert alerts[0]["site"] == "cssn"

    def test_reachability_alerts_only_on_transition(self):
        """全站可达性只在「上次 ok → 本次封禁」跃迁时告警，持续不可达不重复告警。"""
        row = self._row("csres", "reachability", dp.CLASS_BLOCKED_403)
        assert dp.compute_alerts([row], {"csres": {"error_class": dp.CLASS_OK}}) != []
        # 首次巡检（baseline 无记录）只记基线，不告警
        assert dp.compute_alerts([row], {}) == []
        # 持续不可达（上次同为 403）不重复告警
        assert dp.compute_alerts([row], {"csres": {"error_class": dp.CLASS_BLOCKED_403}}) == []

    def test_known_quirk_site_403_not_alerted(self):
        """miit 的 TLS 指纹 403 是工具链怪癖，不告警（报告里仍保留分类）。"""
        row = self._row("miit", "reachability", dp.CLASS_BLOCKED_403)
        assert dp.compute_alerts([row], {"miit": {"error_class": dp.CLASS_OK}}) == []

    def test_normal_rows_never_alert(self):
        """全部 ok 时不产生任何告警。"""
        rows = [self._row("std_gov", "reachability", dp.CLASS_OK, True)]
        assert dp.compute_alerts(rows, {}) == []

    def test_count_drop_is_alerted(self, monkeypatch):
        """解析条数骤降（低于基线 × 比例）判 count_drop 并告警。"""
        monkeypatch.setattr(dp, "_fetch", lambda *a, **k: _resp(200, "GB/T 1.1-2020"))
        site = _site("std_gov")
        prev = {"error_class": dp.CLASS_OK, "count": 10}
        row = dp.probe_query(site, "GB/T 1.1-2020", 5.0, prev, 0.5)
        assert row.error_class == dp.CLASS_COUNT_DROP
        assert row.phase == "query"
        alerts = dp.compute_alerts([row], {"std_gov": prev})
        assert alerts and alerts[0]["error_class"] == dp.CLASS_COUNT_DROP

    def test_query_count_zero_from_nonzero_baseline_is_drop(self, monkeypatch):
        """条数从 N(>0) 直接归零是最强 schema 变化信号。"""
        monkeypatch.setattr(dp, "_fetch", lambda *a, **k: _resp(200, '{"data": []}'))
        row = dp.probe_query(_site("cssn"), "GB/T 1.1-2020", 5.0, {"count": 8}, 0.5)
        assert row.error_class == dp.CLASS_COUNT_DROP
        assert "0 from 8" in row.detail

    def test_first_run_zero_count_is_not_alerted(self, monkeypatch):
        """无基线时 0 条不告警（没有历史对比就谈不上骤降）。"""
        monkeypatch.setattr(dp, "_fetch", lambda *a, **k: _resp(200, '{"data": []}'))
        row = dp.probe_query(_site("cssn"), "GB/T 1.1-2020", 5.0, None, 0.5)
        assert row.ok is True
        assert row.count == 0


# ── 3. 网络异常分类（超时 / 连不上；httpx 被 mock，无真实请求）─────────


class TestTransportErrors:
    """`_probe_once` 对 httpx 异常的分类。"""

    def test_timeout_is_classified(self, monkeypatch):
        """读超时 → timeout 分类（实测 std_gov 超长关键词曾 21s 无响应）。"""

        def _boom(*_a, **_k):
            raise httpx.ReadTimeout("timed out")

        monkeypatch.setattr(dp, "_fetch", _boom)
        row = dp.probe_reachability(_site("std_gov"), 0.1)
        assert row.error_class == dp.CLASS_TIMEOUT
        assert row.ok is False

    def test_connect_error_is_network_error(self, monkeypatch):
        """连接失败 → network_error 分类。"""

        def _boom(*_a, **_k):
            raise httpx.ConnectError("dns failure")

        monkeypatch.setattr(dp, "_fetch", _boom)
        row = dp.probe_reachability(_site("jtst"), 0.1)
        assert row.error_class == dp.CLASS_NETWORK


# ── 4. 完整巡检：mock httpx、基线学习、通知投递 ─────────────────────


class TestRunProbe:
    """`run_probe` / `run_probe_and_notify` 的端到端行为（httpx 全 mock）。"""

    def test_normal_run_has_no_alert_and_is_silent(self, monkeypatch):
        """全部正常：报告无告警，通知管理器一次都不该被调用。"""
        monkeypatch.setattr(dp, "_fetch", lambda *a, **k: _resp(200, '{"data": [1, 2, 3]}'))

        class _Mgr:
            calls: list = []

            def send_event(self, *args, **kwargs):
                self.calls.append((args, kwargs))

        mgr = _Mgr()
        report = dp.run_probe(cfg=_Cfg(), sites=[_site("std_gov"), _site("cssn")])
        assert report["summary"]["alert_count"] == 0
        dp.run_probe_and_notify(notification_mgr=mgr, cfg=_Cfg())
        assert mgr.calls == []

    def test_blocked_run_sends_alert(self, monkeypatch):
        """cssn 403：报告含告警，通知走 `defense_probe_alert` 且载荷键与规格一致。"""
        monkeypatch.setattr(dp, "_fetch", lambda *a, **k: _resp(403, "CSSN HTTP 403"))

        class _Mgr:
            calls: list = []

            def send_event(self, event_type, data, **kwargs):
                self.calls.append((event_type, data, kwargs))

        mgr = _Mgr()
        report = dp.run_probe(cfg=_Cfg(), sites=[_site("cssn")])
        assert report["alerts"]
        # 直接把本次报告喂给通知（不重跑，避免两次巡检的基线差异干扰断言）
        dpr._notify(report, mgr, _Cfg())
        assert len(mgr.calls) == 1
        event_type, payload, kwargs = mgr.calls[0]
        assert event_type == "defense_probe_alert"
        assert kwargs.get("bypass_aggregation") is True
        assert set(payload) == _ALERT_PAYLOAD_KEYS
        # 事件规格声明的载荷键必须与运行期一致（防跨层漂移）
        assert set(payload) == set(spec_for("defense_probe_alert").payload_keys)

    def test_notify_on_ok_sends_summary(self, monkeypatch):
        """`notify_on_ok=True` 时正常也发 1 条汇总（默认静默）。"""
        monkeypatch.setattr(dp, "_fetch", lambda *a, **k: _resp(200, '{"data": []}'))

        class _Mgr:
            calls: list = []

            def send_event(self, event_type, data, **kwargs):
                self.calls.append(event_type)

        mgr = _Mgr()
        report = dp.run_probe(cfg=_Cfg(), sites=[_site("std_gov")])
        dpr._notify(report, mgr, _Cfg({"monitor.defense_probe.notify_on_ok": True}))
        assert mgr.calls == ["defense_probe_alert"]

    def test_runner_never_raises_to_scheduler(self, monkeypatch):
        """巡检/通知任一环节异常都不能冒泡（定时任务失败不得拖垮调度器）。"""

        def _boom(**_kwargs):
            raise RuntimeError("probe exploded")

        monkeypatch.setattr(dp, "run_probe", _boom)
        assert dp.run_probe_and_notify(notification_mgr=object(), cfg=_Cfg()) == {}

    def test_notify_failure_is_swallowed(self, monkeypatch):
        """通知渠道异常时巡检结果仍然返回（告警失败不影响报告落盘）。"""
        monkeypatch.setattr(dp, "_fetch", lambda *a, **k: _resp(403, "forbidden"))

        class _BadMgr:
            def send_event(self, *_a, **_k):
                raise RuntimeError("channel down")

        report = dp.run_probe_and_notify(notification_mgr=_BadMgr(), cfg=_Cfg())
        assert report.get("alerts")


# ── 5. dry-run：零网络 ──────────────────────────────────────────


class TestDryRun:
    """`--dry-run` 必须一包网络都不发。"""

    @staticmethod
    def _explode(*_args, **_kwargs):
        """任何网络调用都直接失败——dry-run 下不应被调用。"""
        raise AssertionError("dry-run must not touch the network")

    def test_run_probe_dry_run_zero_network(self, monkeypatch):
        """核心入口 dry-run：报告每站 skipped，且 httpx 一次都没被调用。"""
        monkeypatch.setattr("pilotstd.query.defense_probe.httpx.get", self._explode)
        report = dp.run_probe(dry_run=True, sites=[_site("std_gov"), _site("cssn")])
        assert report["dry_run"] is True
        assert report["alerts"] == []
        assert {row["error_class"] for row in report["sites"]} == {dp.CLASS_SKIPPED}

    def test_script_dry_run_offline(self, monkeypatch, capsys):
        """命令行 `--dry-run --json` 可在离线环境跑通并输出结构化报告。"""
        from scripts.ops import defense_probe as cli

        monkeypatch.setattr("pilotstd.query.defense_probe.httpx.get", self._explode)
        code = cli.main(["--dry-run", "--json"])
        assert code == cli.EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert payload["dry_run"] is True
        assert "sites" in payload


# ── 6. cron 注册与配置默认值 ─────────────────────────────────────


class TestCronRegistration:
    """`docker/defense_scheduler.schedule_defense_probe` 的注册行为与默认配置。"""

    @staticmethod
    def _patch_add_cron(monkeypatch):
        """记录 `_add_cron_job` 调用，并确保任务函数已注册。"""
        import docker.defense_scheduler as sched

        calls: list[tuple[str, str]] = []
        return sched, calls

    def test_default_enabled_and_0800(self, monkeypatch):
        """默认开启：每天 08:00 注册一次（配置键缺省时）。"""
        sched, calls = self._patch_add_cron(monkeypatch)
        assert sched.schedule_defense_probe(
            _Cfg(), lambda j, c: calls.append((j, c)), {"defense_probe": lambda: None}
        ) is True
        assert calls == [("defense_probe", "0 8 * * *")]

    def test_can_be_disabled(self, monkeypatch):
        """`monitor.defense_probe.enabled=false` 时不注册。"""
        sched, calls = self._patch_add_cron(monkeypatch)
        assert sched.schedule_defense_probe(
            _Cfg({"monitor.defense_probe.enabled": False}),
            lambda j, c: calls.append((j, c)),
            {"defense_probe": lambda: None},
        ) is False
        assert calls == []

    def test_custom_cron(self, monkeypatch):
        """`monitor.defense_probe.cron` 可改时间。"""
        sched, calls = self._patch_add_cron(monkeypatch)
        sched.schedule_defense_probe(
            _Cfg({"monitor.defense_probe.cron": "30 7 * * *"}),
            lambda j, c: calls.append((j, c)),
            {"defense_probe": lambda: None},
        )
        assert calls == [("defense_probe", "30 7 * * *")]

    def test_invalid_cron_falls_back(self, monkeypatch):
        """非法 cron 回退默认值，不阻断调度器启动。"""
        sched, calls = self._patch_add_cron(monkeypatch)

        def _add(job_id, cron):
            if cron == "not-a-cron":
                raise ValueError("bad cron")
            calls.append((job_id, cron))

        assert sched.schedule_defense_probe(
            _Cfg({"monitor.defense_probe.cron": "not-a-cron"}),
            _add,
            {"defense_probe": lambda: None},
        ) is True
        assert calls == [("defense_probe", "0 8 * * *")]

    def test_factory_defaults_registered(self):
        """出厂配置必须带 `monitor.defense_probe.*` 全套键（默认开启 / 08:00）。"""
        from pilotstd.core.config.defaults import FACTORY_DEFAULTS

        assert FACTORY_DEFAULTS["monitor.defense_probe.enabled"] is True
        assert FACTORY_DEFAULTS["monitor.defense_probe.cron"] == "0 8 * * *"
        sample = FACTORY_DEFAULTS["monitor.defense_probe.sample_sites"]
        assert 3 <= len(sample) <= 6
        assert "cssn" in sample


# ── 7. 通知构建器 ──────────────────────────────────────────────


class TestAlertBuilder:
    """`defense_probe_alert` 构建器：异常/正常两种语义与级别分档。"""

    @staticmethod
    def _payload(alert_count: int, sites: list[dict] | None = None) -> dict:
        """构造与告警载荷同形的构建器输入。"""
        return {
            "checked_at": "2026-11-29T00:00:00+00:00",
            "total": 24,
            "alert_count": alert_count,
            "sites": sites or [],
            "summary": "{}",
        }

    def test_builder_alert_levels_and_titles(self):
        """0 条=info 汇总；1~2 条=warning；>=3 条=error 告警。"""
        builder = spec_for("defense_probe_alert").builder
        assert builder(self._payload(0)).level == "info"
        payload = self._payload(1, [{"site": "cssn", "error_class": "blocked_403", "detail": ""}])
        assert builder(payload).level == "warning"
        assert builder(self._payload(3)).level == "error"

    def test_builder_message_is_not_empty(self):
        """构建器产出不得为空（G-046 空文本风险）。"""
        builder = spec_for("defense_probe_alert").builder
        message = builder(self._payload(1, [{"site": "cssn", "error_class": "blocked_403", "detail": "http 403"}]))
        assert message.title.strip()
        assert message.blocks
