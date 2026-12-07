# 模块：测试/下载引擎能力接入脚本
"""engine 走 capability_service 后行为不变：GB 按标准性质可路由、非国标无适配器、
显式 source_site 优先、能力表缺失时兜底、能力判定与旧代码分支等价。

等价性判据：对同一组任务，「无 DB（代码兜底）」与「有 DB（v77 能力表 seed）」的
`_find_adapter` 结果必须完全一致 —— 表只是把旧规则数据化，不是新规则。
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from pilotstd.core.db import Database
from pilotstd.download import capability_service as svc
from pilotstd.download.adapters.openstd_download import OpenstdDownloadAdapter
from pilotstd.download.engine import DownloadEngine
from pilotstd.download.models import DownloadTask


def _engine(db=None, adapters=None) -> DownloadEngine:
    """最小引擎：只有 openstd 适配器（与生产默认装配一致）。"""
    return DownloadEngine(
        adapters=adapters or [OpenstdDownloadAdapter()],
        session_manager=MagicMock(),
        db=db,
    )


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("engine_cap") / "cap.db"
    database = Database(str(path))
    try:
        yield database
    finally:
        database.close_all()


@pytest.fixture(autouse=True)
def _clear_cache():
    svc.invalidate_cache()
    yield
    svc.invalidate_cache()


def test_mapping_reexport_is_single_source() -> None:
    """engine 的映射表是 capability_service 的再导出（唯一真相源）。"""
    assert DownloadEngine._QUERY_TO_DOWNLOAD_SITE is svc.QUERY_TO_DOWNLOAD_SITE


@pytest.mark.parametrize("source_site", ["std_gov", "cssn", "ahbz", ""])
def test_gb_routable_from_any_source_site(source_site: str) -> None:
    """国标（含 GB/T、GB/Z）无论哪个查询站点答出都可路由到 openstd。"""
    engine = _engine()
    for number in ("GB 2894-2025", "GB/T 1-2020", "GB/Z 184.1-2026"):
        adapter = engine._find_adapter(DownloadTask(standard_number=number, source_site=source_site))
        assert adapter is not None, f"{number} @ {source_site} 应可路由"
        assert adapter.site_name == "openstd_download"


@pytest.mark.parametrize(
    ("number", "source_site"),
    [
        ("AQ/T 9007-2019", "hbba"),
        ("API 610-2004", "njbz365"),
        ("HJ 1234-2020", "csres"),
        ("ASME B16.5-2020", "iso_gov"),
    ],
)
def test_non_gb_still_has_no_adapter(number: str, source_site: str) -> None:
    """非国标不得因为能力表接入而变成可下载。"""
    assert _engine()._find_adapter(DownloadTask(standard_number=number, source_site=source_site)) is None


def test_explicit_site_wins_over_capability() -> None:
    """显式 source_site 精确匹配优先（手工/GUI 指定下载出口的既有口径）。"""
    adapter = _engine()._find_adapter(DownloadTask(standard_number="ASME B16.5-2020", source_site="openstd_download"))
    assert adapter is not None
    assert adapter.site_name == "openstd_download"


def test_mapped_query_site_no_longer_misroutes_non_gb() -> None:
    """`std_gov` + 非国标：能力判定按 unsupported 收口 → 无适配器。

    旧实现先命中 `_QUERY_TO_DOWNLOAD_SITE` 映射把 openstd 返回，随后必然以缺 hcno 失败；
    能力表接入后与 §7.1「不要把国外标准路由到 openstd」的既定意图一致。
    """
    assert _engine()._find_adapter(DownloadTask(standard_number="AQ/T 9007-2019", source_site="std_gov")) is None


def test_unregistered_openstd_falls_through_to_can_handle() -> None:
    """openstd 未注册时，GB 仍走 can_handle 兜底（不能短路成 None）。"""

    class _AnyAdapter(OpenstdDownloadAdapter):
        @property
        def site_name(self) -> str:
            return "other_download"

        def can_handle(self, task) -> bool:
            return True

    engine = _engine(adapters=[_AnyAdapter()])
    adapter = engine._find_adapter(DownloadTask(standard_number="GB 2894-2025", source_site="cssn"))
    assert adapter is not None
    assert adapter.site_name == "other_download"


def test_db_backed_engine_matches_fallback_engine(db: Database) -> None:
    """有 DB（表命中）与无 DB（代码兜底）的适配器选择完全一致。"""
    cases = [
        ("GB 2894-2025", "cssn"),
        ("GB/T 19001-2016", "std_gov"),
        ("GB/Z 184.1-2026", ""),
        ("AQ/T 9007-2019", "hbba"),
        ("API 610-2004", "njbz365"),
        ("ASME B16.5-2020", "iso_gov"),
    ]
    with_db = _engine(db=db)
    without_db = _engine()
    for number, site in cases:
        task = DownloadTask(standard_number=number, source_site=site)
        from_db = with_db._find_adapter(task)
        from_code = without_db._find_adapter(task)
        assert (from_db.site_name if from_db else None) == (from_code.site_name if from_code else None)


def test_broken_capability_db_does_not_break_engine() -> None:
    """能力表异常（旧库未迁移）时 engine 仍按标准性质路由（安全网）。"""

    class _BrokenDb:
        path = "engine-broken.db"

        def fetchall(self, *_args, **_kwargs):
            raise RuntimeError("no such table: site_download_capability")

    engine = _engine(db=_BrokenDb())
    adapter = engine._find_adapter(DownloadTask(standard_number="GB 2894-2025", source_site="cssn"))
    assert adapter is not None
    assert adapter.site_name == "openstd_download"
    # 非国标在表异常时同样保持"无适配器"
    assert engine._find_adapter(DownloadTask(standard_number="AQ/T 9007-2019", source_site="hbba")) is None


# ── 第 2 下载出口：DB50 → cqis_download（2026-12-07，#11）──────────────


def _engine_with_cqis(db=None) -> DownloadEngine:
    from pilotstd.download.adapters.cqis_download import CqisDownloadAdapter

    return _engine(db=db, adapters=[OpenstdDownloadAdapter(), CqisDownloadAdapter()])


@pytest.mark.parametrize("source_site", ["cqis", "dbba", "std_gov", ""])
@pytest.mark.parametrize("number", ["DB50/T 950-2026", "DB50 1-2020"])
def test_db50_routable_to_cqis_from_any_source_site(number: str, source_site: str) -> None:
    """DB50 全文只在重庆平台 ⇒ 按标准代号路由，与查询站点无关（含未查到 source_site 的手工下载）。"""
    adapter = _engine_with_cqis()._find_adapter(DownloadTask(standard_number=number, source_site=source_site))
    assert adapter is not None, f"{number} @ {source_site} 应路由到 cqis_download"
    assert adapter.site_name == "cqis_download"


def test_db50_routable_with_capability_table(db: Database) -> None:
    """能力表存在但未含新出口行时，仍走代码兜底路由（不因表未 seed 而失效）。"""
    adapter = _engine_with_cqis(db=db)._find_adapter(DownloadTask(standard_number="DB50/T 950-2026"))
    assert adapter is not None
    assert adapter.site_name == "cqis_download"


def test_cqis_capability_marks_downloadable() -> None:
    """`GET /api/download/capabilities` 同源判定：DB50 可下载、非重庆 DB 仍无适配器。"""
    cap = svc.resolve("DB50/T 950-2026")
    assert cap.downloadable is True
    assert cap.adapter == svc.CQIS_DOWNLOAD_SITE
    assert cap.download_type == svc.TYPE_FULL_TEXT
    assert cap.requires_hcno is False
    # 其它非 GB 族不受影响
    assert svc.resolve("AQ/T 9007-2019", "hbba").downloadable is False
    assert svc.resolve("DB11/T 1000-2020", "dbba").downloadable is False
    assert svc.resolve("API 610-2004", "njbz365").downloadable is False


def test_cqis_capability_matches_adapter_site_name() -> None:
    """能力服务里的下载站常量必须等于适配器 `site_name`（否则路由到未注册名字）。"""
    from pilotstd.download.adapters.cqis_download import CqisDownloadAdapter

    assert CqisDownloadAdapter(session=MagicMock()).site_name == svc.CQIS_DOWNLOAD_SITE
