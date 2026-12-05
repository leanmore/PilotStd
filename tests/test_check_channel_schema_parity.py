"""A-3：渠道 schema 互证门禁的自测（G-062 改造后：纯 AST 静态互证）。

门禁本体不再 import 业务代码；测试仍可用业务事实作 oracle，并注入「静态解析结果」构造缺陷。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import check_channel_schema_parity as gate  # noqa: E402


def test_all_channels_are_consistent():
    """真实仓库：spec 派生 schema 与渠道类 get_config_schema() 静态互证 0 差异。"""
    assert gate.collect_mismatches() == []
    assert gate.main() == 0


def test_specs_match_runtime_declarations():
    """静态解析结果与运行期 CHANNEL_SPECS 完全一致（oracle：测试可 import 业务代码）。"""
    from pilotstd.core.notification.channel_spec import CHANNEL_SPECS

    specs = gate.parse_specs()
    assert [spec["name"] for spec in specs] == [spec.name for spec in CHANNEL_SPECS]
    by_name = {spec["name"]: spec for spec in specs}
    for runtime_spec in CHANNEL_SPECS:
        static_spec = by_name[runtime_spec.name]
        assert static_spec["module"] == runtime_spec.module
        assert static_spec["cls_name"] == runtime_spec.cls_name
        assert [(f["name"], f["required"], f["password"]) for f in static_spec["fields"]] == [
            (field.name, field.required, field.password) for field in runtime_spec.fields
        ]


def test_manager_classes_are_spec_derived():
    """manager._CHANNEL_CLASSES 仍由 CHANNEL_SPECS 派生（静态互证前提）。"""
    assert gate.check_manager_derivation(ROOT) is None


def test_missing_channel_class_is_reported():
    problems = gate.collect_mismatches(classes={})
    assert any("渠道类缺失" in problem for problem in problems)


def test_required_mismatch_is_reported():
    """注入一个字面量 schema 的渠道类，required 与 spec 不符 → 报「required 不一致」。"""
    spec = next(item for item in gate.parse_specs() if item["name"] == "telegram")
    broken = {
        "schema": {
            "bot_token": {"required": False, "secret": True},
            "chat_id": {"required": False, "secret": False},
        }
    }
    problems = gate.collect_mismatches(specs=[spec], classes={"telegram": broken})
    assert any("required 不一致" in problem for problem in problems)


def test_key_set_mismatch_is_reported():
    spec = next(item for item in gate.parse_specs() if item["name"] == "telegram")
    broken = {"schema": {"bot_token": {"required": True, "secret": True}}}
    problems = gate.collect_mismatches(specs=[spec], classes={"telegram": broken})
    assert any("键集合不一致" in problem for problem in problems)


def test_unverifiable_schema_return_is_reported():
    """渠道类 get_config_schema() 既不是 legacy_schema 派生也不是字面量字典 → 报无法判定。"""
    spec = next(item for item in gate.parse_specs() if item["name"] == "telegram")
    problems = gate.collect_mismatches(specs=[spec], classes={"telegram": {"missing": "无法静态判定"}})
    assert any("无法静态判定" in problem for problem in problems)
