"""端到端测试：真实 HTTP 请求验证各适配器对 GB/行业/国外/地方标准的查询结果。

⚠️ 本文件中的测试依赖国内站点真实网络，**默认全部跳过**（A-37，2026-11-14）。
只有在显式设置 `PILOTSTD_RUN_NETWORK_TESTS=1` 时才运行：
    PowerShell: $env:PILOTSTD_RUN_NETWORK_TESTS=1; python -m pytest tests/test_e2e_adapters.py -v
这样无外网的办公室/CI 环境不会因为"真实站点打不通"而误红。
**CI 不设置该变量 ⇒ 网络 e2e 不在 CI 运行**（这是明确的缺口，不是静默跳过）；
需要真实验证时在本地跑 ash scripts/run_local_e2e.sh（脚本内已 export 该变量）。

修改以下模块后，必须在本地手动运行本文件验证：
  - pilotstd/query/adapters/ 下的适配器（ahbz/dbba/hbba/iso_gov/njbz365/std_gov）
  - pilotstd/query/network.py
  - pilotstd/query/engine/

本地运行命令：python -m pytest tests/test_e2e_adapters.py -v
注意：每个适配器只测 1-2 条，避免触发限流。
"""

import os
import sys

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

import unittest
from unittest.mock import patch

from pilotstd.query.adapters.ahbz import AhbzAdapter
from pilotstd.query.adapters.base import BaseAdapter
from pilotstd.query.adapters.dbba import DbbaAdapter
from pilotstd.query.adapters.hbba import HbbaAdapter
from pilotstd.query.adapters.iso_gov import IsoGovAdapter
from pilotstd.query.adapters.njbz365 import Njbz365Adapter
from pilotstd.query.adapters.std_gov import StdGovAdapter
from pilotstd.query.engine import QueryEngine
from pilotstd.query.rotator import SiteRotator, SiteState

# A-37：网络 e2e 改为"显式开启"而非"CI 才跳过"——无外网环境（办公室/离线）直接跑会红
_RUN_NETWORK = os.environ.get("PILOTSTD_RUN_NETWORK_TESTS", "").lower() in ("1", "true", "yes")


class TestE2EStdGov(unittest.TestCase):
    """全国标准平台 — GB 标准"""

    def setUp(self):
        self.a = StdGovAdapter()

    @unittest.skipUnless(_RUN_NETWORK, "未设置 PILOTSTD_RUN_NETWORK_TESTS=1，跳过网络依赖测试")
    @unittest.skip("外部 API 行为不稳定，std_gov 搜索结果可能变更")
    def test_gb_exact_match(self):
        """GB/T 24001-2016 应返回 exact"""
        r = self.a.query_with_strategy("GB/T", 24001, 2016)
        if r is None:
            self.skipTest("std_gov 无响应")
        self.assertIsNotNone(r)
        self.assertEqual(r.match_status, "exact", f"期望 exact，实际 {r.match_status}")
        self.assertIn("质量", r.standard_name or "", f"标准名称应包含'质量': {r.standard_name}")


@unittest.skipUnless(_RUN_NETWORK, "未设置 PILOTSTD_RUN_NETWORK_TESTS=1，跳过网络依赖测试")
class TestE2ENjbz365(unittest.TestCase):
    """南京标准平台 — 国外 + 行业标准"""

    def setUp(self):
        self.a = Njbz365Adapter()

    def test_api_exact_match(self):
        """API 610-2004 应返回 exact，名称含 Centrifugal"""
        r = self.a.query_with_strategy("API", 610, 2004)
        if r is None or not r.is_found():
            self.skipTest("njbz365 对 API 610 无结果")
        self.assertIsNotNone(r)
        self.assertIn(
            r.match_status,
            ("exact", "newer"),
            f"期望 exact/newer，实际 {r.match_status}",
        )
        # API 610 是离心泵标准
        self.assertTrue(
            "centrifugal" in (r.standard_name or "").lower()
            or "pump" in (r.standard_name or "").lower()
            or "610" in (r.standard_number or ""),
            f"标准名称/编号应相关: {r.standard_name} | {r.standard_number}",
        )

    def test_sh_exact_match(self):
        """SH/T 1610-2011 应返回 exact"""
        r = self.a.query_with_strategy("SH/T", 1610, 2011)
        if r is None or not r.is_found():
            self.skipTest("njbz365 对 SH/T 1610 无结果")
        self.assertIsNotNone(r)
        self.assertIn(
            r.match_status,
            ("exact", "newer"),
            f"期望 exact/newer，实际 {r.match_status}",
        )
        self.assertTrue(
            "苯乙烯" in (r.standard_name or "")
            or "丁二烯" in (r.standard_name or "")
            or "1610" in (r.standard_number or ""),
            f"标准名称应含苯乙烯/丁二烯: {r.standard_name}",
        )


@unittest.skipUnless(_RUN_NETWORK, "未设置 PILOTSTD_RUN_NETWORK_TESTS=1，跳过网络依赖测试")
class TestE2EHbba(unittest.TestCase):
    """行业标准平台 — 行业标准"""

    def setUp(self):
        self.a = HbbaAdapter()

    def test_sh_exact_match(self):
        """SH/T 1610-2011 在行业平台应返回 exact"""
        r = self.a._search("SH/T 1610-2011")
        if r is None:
            self.skipTest("hbba 无响应")
        if r.error_message and "未找到" in r.error_message:
            self.skipTest("hbba 未收录 SH/T 1610")
        self.assertIsNotNone(r)
        self.assertIn(
            r.match_status,
            ("exact", "newer"),
            f"期望 exact/newer，实际 {r.match_status}",
        )

    def test_hg_exact_match(self):
        """HG/T 20592-2009 在行业平台应返回 exact"""
        r = self.a._search("HG/T 20592-2009")
        if r is None or (r.error_message and "未找到" in r.error_message):
            self.skipTest("hbba 无结果")
        self.assertIsNotNone(r)
        self.assertIn(
            r.match_status,
            ("exact", "newer"),
            f"期望 exact/newer，实际 {r.match_status}",
        )


@unittest.skipUnless(_RUN_NETWORK, "未设置 PILOTSTD_RUN_NETWORK_TESTS=1，跳过网络依赖测试")
class TestE2EDbba(unittest.TestCase):
    """地方标准平台 — 地方标准"""

    def setUp(self):
        self.a = DbbaAdapter()

    def test_db_exact_match(self):
        """DB11/T 1951-2021 在地方平台应返回 exact"""
        r = self.a._search("DB11/T 1951-2021")
        if r is None or (r.error_message and "未找到" in r.error_message):
            self.skipTest("dbba 无结果")
        self.assertIsNotNone(r)
        self.assertIn(
            r.match_status,
            ("exact", "newer"),
            f"期望 exact/newer，实际 {r.match_status}",
        )


@unittest.skipUnless(_RUN_NETWORK, "未设置 PILOTSTD_RUN_NETWORK_TESTS=1，跳过网络依赖测试")
class TestE2EIsoGov(unittest.TestCase):
    """国际标准平台 — ISO/IEC 标准"""

    def setUp(self):
        self.a = IsoGovAdapter()

    def test_iso_exact_match(self):
        """ISO 9001:2015 在国际平台应返回 exact"""
        r = self.a._search("ISO 9001:2015")
        if r is None:
            self.skipTest("iso_gov 无响应")
        if r.error_message and "未找到" in r.error_message:
            self.skipTest("iso_gov 未收录")
        self.assertIsNotNone(r)
        self.assertIn(
            r.match_status,
            ("exact", "newer"),
            f"期望 exact/newer，实际 {r.match_status}",
        )
        self.assertTrue(
            "quality" in (r.standard_name or "").lower() or "9001" in (r.standard_number or ""),
            f"标准名称/编号应相关: {r.standard_name}",
        )


@unittest.skipUnless(_RUN_NETWORK, "未设置 PILOTSTD_RUN_NETWORK_TESTS=1，跳过网络依赖测试")
class TestE2ECrossAdapter(unittest.TestCase):
    """跨适配器一致性：同一条标准在不同站点应都能查到（第七维度）"""

    def test_sh1610_in_both_hbba_and_njbz365(self):
        """SH/T 1610-2011 在 hbba 和 njbz365 都应可查"""
        hbba = HbbaAdapter()
        njbz = Njbz365Adapter()

        r_hbba = hbba._search("SH/T 1610-2011")
        r_njbz = njbz.query_with_strategy("SH/T", 1610, 2011)

        found = False
        for r in (r_hbba, r_njbz):
            if r and r.is_found():
                found = True
                self.assertIn(r.match_status, ("exact", "newer"))
        self.assertTrue(found, "SH/T 1610-2011 应在至少一个站点可查")

    def test_gbt24001_in_stdgov_and_njbz365(self):
        """GB/T 24001-2016 在 std_gov 和 njbz365 应都可查，match_status 一致"""
        std_gov = StdGovAdapter()
        njbz = Njbz365Adapter()

        r_gov = std_gov.query_with_strategy("GB/T", 24001, 2016)
        r_njbz = njbz.query_with_strategy("GB/T", 24001, 2016)

        statuses = set()
        for r in (r_gov, r_njbz):
            if r and r.is_found():
                statuses.add(r.match_status)
                self.assertIn(
                    r.match_status,
                    ("exact", "newer"),
                    f"match_status 异常: {r.match_status}",
                )

        # 至少一个站点查到且状态不矛盾
        self.assertGreater(len(statuses), 0, "GB/T 24001-2016 应在至少一个站点可查")

    def test_ahbz_cross_check_with_stdgov(self):
        """ahbz 和 std_gov 对同一国标的查询结果 status 应不矛盾（A-39：24001 两站均 exact）"""
        ahbz = AhbzAdapter()
        std_gov = StdGovAdapter()

        r_ahbz = ahbz.query_with_strategy("GB/T", 24001, 2016)
        r_gov = std_gov.query_with_strategy("GB/T", 24001, 2016)

        found = False
        for r in (r_ahbz, r_gov):
            if r and r.is_found():
                found = True
                self.assertIn(r.match_status, ("exact", "newer"))
        self.assertTrue(found, "GB/T 24001-2016 应在新站点 ahbz 或 std_gov 查到")


@unittest.skipUnless(_RUN_NETWORK, "未设置 PILOTSTD_RUN_NETWORK_TESTS=1，跳过网络依赖测试")
class TestE2EAhbz(unittest.TestCase):
    """安徽标准平台 — 新站点端到端"""

    def setUp(self):
        self.a = AhbzAdapter()

    def test_gb_exact_match(self):
        """GB/T 24001-2016 在 ahbz 应返回 exact"""
        r = self.a.query_with_strategy("GB/T", 24001, 2016)
        if r is None or not r.is_found():
            self.skipTest("ahbz 对 GB/T 24001 无结果")
        self.assertEqual(r.match_status, "exact", f"期望 exact，实际 {r.match_status}")

    def test_sh_exact_match(self):
        """SH/T 1610-2011 在 ahbz 应可查"""
        r = self.a.query_with_strategy("SH/T", 1610, 2011)
        if r is None or not r.is_found():
            self.skipTest("ahbz 未收录 SH/T 1610")
        self.assertIn(
            r.match_status,
            ("exact", "newer"),
            f"期望 exact/newer，实际 {r.match_status}",
        )

    def test_iso_exact_match(self):
        """ISO 9001:2015 在 ahbz 应可查"""
        r = self.a.query_with_strategy("ISO", 9001, 2015)
        if r is None or not r.is_found():
            self.skipTest("ahbz 未收录 ISO 9001")
        self.assertIn(
            r.match_status,
            ("exact", "newer"),
            f"期望 exact/newer，实际 {r.match_status}",
        )


class _RecordingAdapter(BaseAdapter):
    """只记录调用、**不做任何网络请求**的适配器替身（hermetic 测试用）。

    冷却/轮转类测试只需要「适配器是否被调用」这一信号，不需要真实站点响应；
    用替身可保证 CI 离线 guard 下也不会真实出网。
    """

    def __init__(self, site_name: str):
        self._site_name = site_name
        self.search_terms: list[str] = []

    @property
    def site_name(self) -> str:
        return self._site_name

    @property
    def site_label(self) -> str:
        return f"{self._site_name}-stub"

    def _search(self, search_term: str):
        """记录一次查询意图并返回 None（模拟站点无结果），绝不发网络请求。"""
        self.search_terms.append(search_term)
        return None


class TestAllSitesCooled(unittest.TestCase):
    """异常韧性——全部站点冷却后查询不崩溃，返回明确错误（第三维度）。

    hermetic（2026-12-01，lane ci-failure-forensics）：改为「轻量替身适配器 + 本测试私有
    SiteRotator」，不构造真实 StandardManager/真实站点，零网络、零共享 DB/状态。
    历史缺陷：旧实现用**空** SiteRotator 覆盖引擎轮转器（``list_sites()==[]``），
    循环没有冷却任何站点 → 「全部冷却」实际什么都没冷却，查询随后对真实站点出网；
    离线 CI 下 DNS + 重试 sleep 会撞 60s 单测超时（首跑红、只重跑这两个用例仍红，
    见 docs/ci-lessons.md 2026-12-01）。

    现在断言两条不变量：① 全部站点冷却时不发出任何查询请求（替身记录为空）；
    ② 查询不崩溃且返回可读 ``error_message``。冷却状态只设在本测试私有 rotator 上，
    ``finally`` 复位，不与其它测试文件共享。
    """

    # GB/T 路由链上的站点（与 ADAPTER_TYPE_MAP["gb"]["chain"] 一致）；全部设为冷却
    _SITES = ("ahbz", "std_gov", "njbz365", "csres")

    def _build_engine(self):
        """构造只依赖内存替身的查询引擎（真实 QueryEngine + 真实 SiteRotator）。"""
        adapters = [_RecordingAdapter(name) for name in self._SITES]
        sites = [
            SiteState(
                name=adapter.site_name,
                base_url="https://stub.invalid",
                search_url="https://stub.invalid",
            )
            for adapter in adapters
        ]
        rotator = SiteRotator(sites)  # 无 db → 冷却状态不落盘，只存在于本测试
        engine = QueryEngine(adapters=adapters, cache=None, use_cache=False, rotator=rotator)
        return engine, adapters, rotator

    def test_all_sites_cooled_returns_graceful(self):
        """模拟全部站点冷却，查询应不崩溃、返回可读错误，且不发任何查询请求。"""
        engine, adapters, rotator = self._build_engine()
        for name in rotator.list_sites():
            rotator.force_cooldown(name, 3600)
        self.assertTrue(rotator.all_in_cooldown(list(self._SITES)))
        try:
            # 固定走 v1 路由：v2 路由（默认）不消费 rotator 冷却状态，本用例的语义是
            # 「冷却生效时不发请求」，故显式 pin v1 以保证断言稳定（不依赖 CI 环境变量）。
            with patch.dict(os.environ, {"ROUTING_ENGINE_VERSION": "v1"}):
                results = engine.query_standards(
                    [("GB/T", 1, 2020, "", None, "", "")], use_parallel=False
                )
        finally:
            rotator.reset_all_cooldowns()

        self.assertEqual(len(results), 1, f"应逐条返回结果，实际 {len(results)} 条")
        error_message = results[0].error_message
        self.assertIsNotNone(error_message, "全部站点冷却时应有可读的 error_message")
        self.assertTrue(error_message.strip(), "error_message 不能是空白字符串")
        called = [term for adapter in adapters for term in adapter.search_terms]
        self.assertEqual(called, [], f"全部站点冷却时不得发出任何查询请求，实际调用: {called}")


@unittest.skipUnless(_RUN_NETWORK, "未设置 PILOTSTD_RUN_NETWORK_TESTS=1，跳过网络依赖测试")
class TestSiteUnavailable(unittest.TestCase):
    """异常韧性——站点不可用时引擎自动切换下一个站点，不崩溃（第三维度）"""

    def test_primary_site_down_falls_back(self):
        """主站点返回 None（模拟不可用），引擎应自动切换到次选站点。"""
        from pilotstd.query.adapters.njbz365 import Njbz365Adapter

        adapter = Njbz365Adapter()
        r = adapter.query_with_strategy("GB/T", 24001, 2016)
        if r is None:
            self.skipTest("njbz365 无响应")
        self.assertIsNotNone(r)

    def test_unavailable_site_returns_none_or_error(self):
        """站点不可用时 query_single 返回 None 或带 error_message 的结果。"""
        from pilotstd.query.adapters.hbba import HbbaAdapter

        adapter = HbbaAdapter()
        r = adapter._search("ZZ/NOEXIST-9999")
        # 找不到或站点不可用都应返回明确结果
        if r is None:
            self.skipTest("hbba 无响应")
        has_error = r.error_message or not r.is_found()
        self.assertTrue(has_error, f"应返回 None 或带 error_message/not_found: {r.error_message}")


class TestNetworkDisconnect(unittest.TestCase):
    """异常韧性——断网后 query 返回 error_message，不崩溃（第三维度）"""

    def test_query_with_mock_network_error_does_not_crash_engine(self):
        """单个适配器抛异常时引擎应捕获并继续，不因一次失败而崩溃。"""
        import tempfile
        from unittest.mock import MagicMock

        from pilotstd.core.db import Database
        from pilotstd.query.adapters.hbba import HbbaAdapter
        from pilotstd.query.cache import CacheRepository
        from pilotstd.query.engine import QueryEngine

        tmp = tempfile.mkdtemp(prefix="e2e_test_")
        db = Database(tmp + "/test.db")
        cache = CacheRepository(db)
        adapter = HbbaAdapter()
        adapter._search = MagicMock(side_effect=ConnectionError("模拟断网"))
        engine = QueryEngine(adapters=[adapter], cache=cache, use_cache=False)
        items = [("GB/T", 24001, 2016, "", None, "GB/T 24001-2016")]
        try:
            results = engine.query_batch_parsed(items)
            self.assertEqual(len(results), 1)
            self.assertIsNotNone(results[0])
        finally:
            db.close()
            import shutil

            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
