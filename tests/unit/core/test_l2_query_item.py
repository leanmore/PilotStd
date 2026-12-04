# tests/unit/core/test_l2_query_item.py
"""L2 查询入参口径（v0.262.0 名称回填 found=0 根因修复）。

生产实证：v0.261.0 名称回填轮转已生效但连续多轮 `found=0 / missing=50`；同一批标准号经
正常查询 API 都能拿到名称（`GB/T 5293-1999`、`TSG Z 001-2020` 等），说明不是网络/站点问题，
而是回填把 `parse_std_number` 的去斜杠 `code`（`GBT`/`NBT`）当 logical_code 传给引擎，
适配器拼出的检索词 `GBT 5293-1999` 匹配不到站点上的 `GB/T 5293-1999`。

本文件锁定唯一实现 `validity_checker_support.build_l2_query_item()` 的契约，并断言
`ValidityChecker._check_l2` 实际传给 `query_standards` 的条目是 raw_code + 7 元组。
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from pilotstd.core.status import Status
from pilotstd.core.std_utils import parse_std_number
from pilotstd.core.validity_checker import ValidityChecker
from pilotstd.core.validity_checker_support import build_l2_query_item


@pytest.fixture()
def db() -> MagicMock:
    """最小 DB 替身：列探测/名称缓存都返回空，L2 路径不碰真实库。"""
    fake = MagicMock()
    fake.fetchone.return_value = None
    fake.fetchall.return_value = []
    return fake


@pytest.fixture()
def checker(db: MagicMock) -> ValidityChecker:
    return ValidityChecker(db)


# ════════════════════════════════════════════════════════════
# build_l2_query_item — 唯一实现的契约
# ════════════════════════════════════════════════════════════


def _item(standard_number: str) -> tuple[str, int, int, str, int | None, str, str]:
    parsed = parse_std_number(standard_number)
    assert parsed is not None, standard_number
    return build_l2_query_item(parsed)


def test_gb_slash_code_uses_raw_code_not_normalized() -> None:
    """核心回归：`GB/T` 必须原样传，不能变成去斜杠的 `GBT`。"""
    assert _item("GB/T 5293-1999") == ("GB/T", 5293, 1999, "", None, "", "")


def test_gb_slash_code_group_standard_keeps_part() -> None:
    assert _item("GB/T 1.1-2020") == ("GB/T", 1, 2020, "", 1, "", "")


def test_db_slash_code_keeps_raw_prefix() -> None:
    assert _item("DB35/T 500-2020") == ("DB35/T", 500, 2020, "", None, "", "")


def test_tsg_code_keeps_num_prefix() -> None:
    """`TSG Z 001-2020` 的分类字母 `Z` 必须透传，否则检索词拼不出原始编号。"""
    assert _item("TSG Z 001-2020") == ("TSG", 1, 2020, "", None, "Z", "")


def test_plain_code_without_slash_unchanged() -> None:
    assert _item("GB 50017-2017") == ("GB", 50017, 2017, "", None, "", "")


def test_raw_code_missing_falls_back_to_code() -> None:
    """兼容旧解析结果/测试替身：没有 raw_code 时回退 code，不得抛 KeyError。"""
    parsed = {"code": "GBT", "number": 5293, "year": 1999}
    assert build_l2_query_item(parsed) == ("GBT", 5293, 1999, "", None, "", "")


def test_raw_code_empty_falls_back_to_code() -> None:
    parsed = {"raw_code": "", "code": "NBT", "number": 47014, "year": 2011}
    assert build_l2_query_item(parsed) == ("NBT", 47014, 2011, "", None, "", "")


def test_raw_code_none_falls_back_to_code() -> None:
    parsed = {"raw_code": None, "code": "TSG", "number": 1, "year": 2020, "num_prefix": "Z"}
    assert build_l2_query_item(parsed) == ("TSG", 1, 2020, "", None, "Z", "")


def test_missing_code_everywhere_yields_empty_but_no_crash() -> None:
    parsed: dict[str, Any] = {"number": 1, "year": 2020}
    assert build_l2_query_item(parsed) == ("", 1, 2020, "", None, "", "")


def test_part_non_int_is_normalized_to_none() -> None:
    """引擎契约 `Optional[int]`：字符串/缺失分册号一律 None（不把字符串塞进 int 位）。"""
    assert build_l2_query_item({"raw_code": "GB/T", "number": 1, "year": 2020, "part": "1"})[4] is None
    assert build_l2_query_item({"raw_code": "GB/T", "number": 1, "year": 2020, "part": True})[4] is None
    assert build_l2_query_item({"raw_code": "GB/T", "number": 1, "year": 2020})[4] is None


# ════════════════════════════════════════════════════════════
# _check_l2 — 实际调用引擎的条目（mock 捕获入参）
# ════════════════════════════════════════════════════════════


def _found_engine() -> MagicMock:
    engine = MagicMock()
    result = MagicMock()
    result.is_found.return_value = True
    result.status = Status.ACTIVE.value
    result.standard_name = "标准名称"
    engine.query_standards.return_value = [result]
    return engine


def test_check_l2_passes_gb_slash_raw_code(checker: ValidityChecker) -> None:
    engine = _found_engine()
    info = checker._check_l2("GB/T 5293-1999", engine)

    assert info is not None
    assert info["evidence"] == "L2"
    engine.query_standards.assert_called_once_with([("GB/T", 5293, 1999, "", None, "", "")])


def test_check_l2_passes_tsg_num_prefix(checker: ValidityChecker) -> None:
    engine = _found_engine()
    checker._check_l2("TSG Z 001-2020", engine)
    engine.query_standards.assert_called_once_with([("TSG", 1, 2020, "", None, "Z", "")])


def test_check_l2_passes_db_slash_raw_code(checker: ValidityChecker) -> None:
    engine = _found_engine()
    checker._check_l2("DB35/T 500-2020", engine)
    engine.query_standards.assert_called_once_with([("DB35/T", 500, 2020, "", None, "", "")])


def test_check_l2_keeps_standard_name_in_result(checker: ValidityChecker) -> None:
    """口径修复不得丢掉已有的 L2 名称回传（Defect-4 既有契约）。"""
    info = checker._check_l2("GB/T 5293-1999", _found_engine())
    assert info is not None
    assert info["standard_name"] == "标准名称"
