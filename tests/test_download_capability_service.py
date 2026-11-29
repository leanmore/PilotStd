# 模块：测试/下载能力服务脚本
"""capability_service 判定矩阵：GB 全文可下、非国标无适配器、未知站点按标准性质兜底、
能力表命中优先于代码兜底、表缺失/异常时安全网不影响下载链。
"""

from __future__ import annotations

import pytest

from pilotstd.core.db import Database
from pilotstd.download import capability_service as svc


@pytest.fixture(autouse=True)
def _clear_cache():
    """每个用例前后清空矩阵缓存，避免跨用例的 DB 快照互相污染。"""
    svc.invalidate_cache()
    yield
    svc.invalidate_cache()


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    """真实迁移链建库（含 v77 seed）。"""
    path = tmp_path_factory.mktemp("cap_svc") / "cap.db"
    database = Database(str(path))
    try:
        yield database
    finally:
        database.close_all()


@pytest.mark.parametrize("number", ["GB 2894-2025", "GB/T 1.1-2020", "GB/Z 184.1-2026"])
def test_gb_family_is_downloadable_full_text(number: str) -> None:
    """GB/GB/T/GB/Z → openstd 全文，且需要 hcno（A-46 能力边界）。"""
    cap = svc.resolve(number, "cssn")
    assert cap.downloadable is True
    assert cap.download_type == svc.TYPE_FULL_TEXT
    assert cap.adapter == svc.OPENSTD_DOWNLOAD_SITE
    assert cap.requires_hcno is True
    assert cap.reason == svc.REASON_FULL_TEXT
    assert cap.source == "fallback"  # 无 db 时走代码兜底


@pytest.mark.parametrize(
    "number",
    ["HJ 1234-2020", "SH/T 3001-2020", "AQ/T 9007-2019", "NB/SH/T 0001-2020", "JJG 1-2020", "ASME B16.5-2020"],
)
def test_non_gb_codes_are_unsupported(number: str) -> None:
    """非国标代号（行标/国外/计量…）→ unsupported、无适配器、不需 hcno。"""
    cap = svc.resolve(number, "hbba")
    assert cap.downloadable is False
    assert cap.download_type == svc.TYPE_UNSUPPORTED
    assert cap.adapter == ""
    assert cap.requires_hcno is False
    assert cap.reason == svc.REASON_NO_ADAPTER


def test_unparseable_number_is_unsupported() -> None:
    """解析不出标准类型 → 按 unsupported 处理（不猜、不路由）。"""
    cap = svc.resolve("这不是标准号", "")
    assert cap.downloadable is False
    assert cap.download_type == svc.TYPE_UNSUPPORTED


@pytest.mark.parametrize("source_site", ["std_gov", "cssn", "ahbz", "", "unknown_site"])
def test_unknown_source_site_falls_back_to_standard_nature(source_site: str) -> None:
    """未知/任意来源站都按标准性质判定：GB 仍可下（source_site 只是查询路由产物）。"""
    cap = svc.resolve("GB 2894-2025", source_site)
    assert cap.downloadable is True
    assert cap.adapter == svc.OPENSTD_DOWNLOAD_SITE


def test_table_backed_resolution_marks_source(db: Database) -> None:
    """有 DB 时能力矩阵命中：source=table，字段与 seed 一致。"""
    cap = svc.resolve("GB 2894-2025", "std_gov", db=db)
    assert cap.downloadable is True
    assert cap.download_type == svc.TYPE_FULL_TEXT
    assert cap.adapter == svc.OPENSTD_DOWNLOAD_SITE
    assert cap.requires_hcno is True
    assert cap.source == "table"


def test_table_says_unsupported_for_non_gb(db: Database) -> None:
    """非国标从表里读到 unsupported（source=table），与代码兜底结论一致。"""
    cap = svc.resolve("AQ/T 9007-2019", "std_gov", db=db)
    assert cap.downloadable is False
    assert cap.download_type == svc.TYPE_UNSUPPORTED
    assert cap.source == "table"


def test_table_override_is_honored(db: Database) -> None:
    """表中把 GB 能力改成 metadata_only → resolve 必须服从表（运行时可运营的证明）。"""
    try:
        db.execute(
            "UPDATE site_download_capability SET download_type_id = "
            "(SELECT id FROM download_type WHERE type_key = 'metadata_only') "
            "WHERE std_type = 'GB' AND site_id = (SELECT id FROM download_site WHERE site_key = 'openstd_download')"
        )
        svc.invalidate_cache()
        cap = svc.resolve("GB 2894-2025", "cssn", db=db)
        assert cap.downloadable is False
        assert cap.download_type == svc.TYPE_METADATA_ONLY
        assert cap.source == "table"
    finally:
        db.execute(
            "UPDATE site_download_capability SET download_type_id = "
            "(SELECT id FROM download_type WHERE type_key = 'full_text') "
            "WHERE std_type = 'GB' AND site_id = (SELECT id FROM download_site WHERE site_key = 'openstd_download')"
        )
        svc.invalidate_cache()


def test_missing_table_uses_safe_fallback() -> None:
    """能力表缺失/查询异常 → 回退代码规则，结果与无 DB 时一致（安全网）。"""

    class _BrokenDb:
        """模拟旧库：能力表还没建，fetchall 抛异常。"""

        path = "broken.db"

        def fetchall(self, *_args, **_kwargs):
            raise RuntimeError("no such table: site_download_capability")

    cap = svc.resolve("GB 2894-2025", "cssn", db=_BrokenDb())
    assert cap.downloadable is True
    assert cap.adapter == svc.OPENSTD_DOWNLOAD_SITE
    assert cap.source == "fallback"

    non_gb = svc.resolve("AQ/T 9007-2019", "hbba", db=_BrokenDb())
    assert non_gb.downloadable is False
    assert non_gb.download_type == svc.TYPE_UNSUPPORTED


def test_matrix_cache_reuses_snapshot(db: Database) -> None:
    """同一 DB 连续 resolve 只查一次表（TTL 内命中缓存）。"""
    calls = {"n": 0}
    real_fetchall = db.fetchall

    def _counting_fetchall(sql, params=()):
        if "site_download_capability" in sql:
            calls["n"] += 1
        return real_fetchall(sql, params)

    db.fetchall = _counting_fetchall  # type: ignore[method-assign]
    try:
        svc.invalidate_cache()
        svc.resolve("GB 1-2020", "std_gov", db=db)
        svc.resolve("GB/T 2-2020", "cssn", db=db)
        svc.resolve("AQ/T 3-2020", "hbba", db=db)
        assert calls["n"] == 1
    finally:
        db.fetchall = real_fetchall  # type: ignore[method-assign]


def test_batch_resolve_keys_and_alignment(db: Database) -> None:
    """批量解析：按标准号返回、去重、source_sites 按下标对齐、空号跳过。"""
    result = svc.batch_resolve(
        ["GB 2894-2025", "AQ/T 9007-2019", "GB 2894-2025", "", "  "],
        ["std_gov", "hbba", "cssn", "", ""],
        db=db,
    )
    assert list(result) == ["GB 2894-2025", "AQ/T 9007-2019"]
    assert result["GB 2894-2025"].downloadable is True
    assert result["AQ/T 9007-2019"].downloadable is False


def test_batch_resolve_without_sites() -> None:
    """source_sites 可省略：全部按空来源站判定。"""
    result = svc.batch_resolve(["GB 2894-2025", "ASME B16.5-2020"])
    assert result["GB 2894-2025"].downloadable is True
    assert result["ASME B16.5-2020"].downloadable is False


def test_to_api_contract() -> None:
    """to_api() 输出 API 契约字段（type 而非 download_type；source 不对外）。"""
    payload = svc.resolve("GB 2894-2025").to_api()
    assert payload == {
        "downloadable": True,
        "type": "full_text",
        "adapter": "openstd_download",
        "reason": "full_text_available",
        "requires_hcno": True,
    }
