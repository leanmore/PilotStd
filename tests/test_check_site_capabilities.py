"""G-059 站点能力书一致性门禁的受控测试（真实能力书 + 临时树判别力 + 纯静态导入回归）。

背景：`config/site_capabilities.yaml` 从 v2 升 v3 后，能力书必须与
`pilotstd/query/adapters/registry.py::ALL_ADAPTERS`（24 站）和适配器类的
`supports_replaces_detail` 三方一致；字段值允许 `unknown`，但**不允许缺省**。

门禁实现口径（PR #155 修复后）：**只读源码 AST，不 import 任何 pilotstd/adapter/网络库**。
CI `repo-compliance` 作业没有 httpx/requests，初版 import 注册表导致门禁假红（exit 2），
故本测试额外覆盖「导入零依赖」与「AST 静态解析异常 → exit 2 不静默放行」。

测试点：
1. 真实仓能力书通过，期望值由 AST 静态读取（24 站）；
2. 反例：缺站点 / 多站点 / 重复 site_id / 缺 v3 必填字段 / schema_version 错；
3. 反例：`supports_replaces_detail` 与类属性不一致；枚举/体系/限流/测量一致性；
4. 临时源码树：字典字面量解析、基类默认值继承、类缺失/键重复/非字面量值 → 错误；
5. 无依赖回归：子进程阻断 `httpx`/`requests`/`pilotstd` import 后脚本仍 exit 0。
"""

from __future__ import annotations

import copy
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_site_capabilities.py"
REAL_YAML = ROOT / "config" / "site_capabilities.yaml"


def _load_gate():
    """按文件路径加载门禁脚本（scripts/ 不是包）。"""
    spec = importlib.util.spec_from_file_location("_chk_site_capabilities", SCRIPT)
    assert spec and spec.loader, f"无法加载 {SCRIPT}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


GATE = _load_gate()
EXPECTED, STATIC_ERRORS = GATE.load_expected()


def _payload() -> dict:
    """真实能力书数据的深拷贝（逐用例只改一处，保持其余合法）。"""
    return copy.deepcopy(yaml.safe_load(REAL_YAML.read_text(encoding="utf-8")))


def _site(data: dict, site_id: str) -> dict:
    """取指定站点条目（不存在直接断言失败，避免用例静默失效）。"""
    return next(s for s in data["sites"] if s["site_id"] == site_id)


def _validate(data: dict) -> list[str]:
    """跑校验并返回违规列表（期望值来自 AST 静态读取）。"""
    return GATE.validate(data, EXPECTED)


def _write_source_tree(
    tmp_path: Path,
    registry_body: str,
    modules: dict[str, str] | None = None,
    base_body: str = "class BaseAdapter:\n    supports_replaces_detail = False\n",
) -> Path:
    """在临时目录搭一个最小 adapters 源码树（base.py + registry.py + 模块）。"""
    adapters_dir = tmp_path / "adapters"
    adapters_dir.mkdir()
    (adapters_dir / "base.py").write_text(base_body, encoding="utf-8")
    (adapters_dir / "registry.py").write_text(registry_body, encoding="utf-8")
    for name, body in (modules or {}).items():
        (adapters_dir / f"{name}.py").write_text(body, encoding="utf-8")
    return adapters_dir


class TestRealRepo:
    def test_real_capability_book_passes(self) -> None:
        assert GATE.main([]) == 0

    def test_static_expected_matches_yaml_site_set(self) -> None:
        """AST 静态读出的站点集与真实能力书一致（门禁主断言的数据前置）。"""
        data = _payload()
        assert STATIC_ERRORS == []
        assert set(EXPECTED) == {s["site_id"] for s in data["sites"]}
        assert len(EXPECTED) == 24
        assert _validate(data) == []

    def test_expected_flags_match_known_adapters(self) -> None:
        """静态读取的类属性与已知事实一致（hbba/csres/njbz365 为 True，其余 False 或继承默认）。"""
        assert EXPECTED["hbba"] is True
        assert EXPECTED["csres"] is True
        assert EXPECTED["njbz365"] is True
        assert EXPECTED["std_gov"] is False


class TestNoHeavyImports:
    def test_script_has_no_pilotstd_or_network_import(self) -> None:
        """源码里不得出现 `import pilotstd/httpx/requests` 或 `from pilotstd ...`。"""
        text = SCRIPT.read_text(encoding="utf-8")
        forbidden = re.compile(r"^\s*(?:from|import)\s+(?:pilotstd|httpx|requests)\b", re.MULTILINE)
        assert forbidden.search(text) is None, "G-059 脚本不得 import pilotstd/adapter/网络库"

    def test_runs_with_heavy_imports_blocked(self) -> None:
        """子进程阻断 httpx/requests/pilotstd 后仍应 exit 0（复刻 repo-compliance 无依赖环境）。"""
        blocker = (
            "import runpy, sys;"
            "sys.modules['httpx'] = None;"
            "sys.modules['requests'] = None;"
            "sys.modules['pilotstd'] = None;"
            "sys.argv = [sys.argv[0]];"
            f"runpy.run_path({str(SCRIPT)!r}, run_name='__main__')"
        )
        result = subprocess.run(
            [sys.executable, "-c", blocker],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        assert result.returncode == 0, f"无依赖环境运行失败: {result.stderr[-500:]}"
        assert "[PASS]" in result.stdout


class TestSiteSetMismatch:
    def test_missing_site_is_reported(self) -> None:
        data = _payload()
        data["sites"] = [s for s in data["sites"] if s["site_id"] != "std_gov"]
        errors = _validate(data)
        assert any("缺站点" in e and "std_gov" in e for e in errors), errors

    def test_extra_site_is_reported(self) -> None:
        data = _payload()
        extra = copy.deepcopy(data["sites"][0])
        extra["site_id"] = "not_registered_site"
        data["sites"].append(extra)
        errors = _validate(data)
        assert any("多站点/未知站点" in e and "not_registered_site" in e for e in errors), errors

    def test_duplicate_site_id_is_reported(self) -> None:
        data = _payload()
        data["sites"].append(copy.deepcopy(data["sites"][0]))
        errors = _validate(data)
        assert any("site_id 重复" in e for e in errors), errors


class TestRequiredFields:
    def test_missing_capability_field_is_reported(self) -> None:
        data = _payload()
        del _site(data, "hbba")["capabilities"]["supports_download"]
        errors = _validate(data)
        assert any("capabilities.supports_download" in e for e in errors), errors

    def test_missing_rate_limit_subfield_is_reported(self) -> None:
        data = _payload()
        del _site(data, "csres")["constraints"]["rate_limit"]["daily_limit"]
        errors = _validate(data)
        assert any("rate_limit.daily_limit" in e for e in errors), errors

    def test_missing_status_measurement_field_is_reported(self) -> None:
        data = _payload()
        del _site(data, "mee")["status"]["measurement_status"]
        errors = _validate(data)
        assert any("status.measurement_status" in e for e in errors), errors

    def test_unknown_is_allowed(self) -> None:
        data = _payload()
        site = _site(data, "std_gov")
        site["capabilities"]["supports_download"] = "unknown"
        site["constraints"]["anti_crawl"] = "unknown"
        assert _validate(data) == []


class TestSchemaVersion:
    def test_old_schema_version_fails(self) -> None:
        data = _payload()
        data["schema_version"] = "2.0"
        errors = _validate(data)
        assert any("schema_version" in e for e in errors), errors

    def test_non_string_schema_version_fails(self) -> None:
        data = _payload()
        data["schema_version"] = 3.0
        errors = _validate(data)
        assert any("schema_version 必须是字符串" in e for e in errors), errors


class TestBookVersion:
    """v0.272.0：顶层 book_version 必填、YYYYMMDD.N、真实日期（N≥1）。"""

    def test_real_value_parses(self) -> None:
        assert GATE.parse_book_version("20261207.1") is not None

    def test_missing_is_reported(self) -> None:
        data = _payload()
        del data["book_version"]
        errors = _validate(data)
        assert any("book_version" in e and "必填" in e for e in errors), errors

    def test_non_string_is_reported(self) -> None:
        data = _payload()
        data["book_version"] = 20261207.1
        errors = _validate(data)
        assert any("book_version 必须是字符串" in e for e in errors), errors

    @pytest.mark.parametrize("bad", ["20261207", "20261207.", "20261207.0", "20260230.1", "2026-12-07.1", "abc"])
    def test_bad_format_is_reported(self, bad: str) -> None:
        data = _payload()
        data["book_version"] = bad
        errors = _validate(data)
        assert any("book_version=" in e and "非法" in e for e in errors), errors


class TestMeasurementBlocks:
    """v0.272.0：measurement_a/b（按时间排序）结构校验；旧 round1/2 字段视为未迁移。"""

    @staticmethod
    def _status(data: dict, site_id: str = "hbba") -> dict:
        return _site(data, site_id)["status"]

    def test_real_book_passes(self) -> None:
        assert _validate(_payload()) == []

    def test_legacy_field_names_are_reported(self) -> None:
        data = _payload()
        status = self._status(data)
        status["measurement_round1"] = {"exact": 1, "semi": 0, "miss": 0}
        errors = _validate(data)
        assert any("measurement_round1" in e and "迁移" in e for e in errors), errors

    def test_missing_block_when_measured_is_reported(self) -> None:
        data = _payload()
        status = self._status(data)
        status["measurement_status"] = "measured"
        status["measured_at"] = "2026-12-07"
        status["sample_size"] = 4
        del status["measurement_b"]
        errors = _validate(data)
        assert any("measurement_b" in e and "缺" in e for e in errors), errors

    def test_bad_inferred_type_is_reported(self) -> None:
        data = _payload()
        self._status(data)["measurement_a"]["inferred"] = "true"
        errors = _validate(data)
        assert any(".inferred" in e for e in errors), errors

    def test_bad_timestamp_is_reported(self) -> None:
        data = _payload()
        self._status(data)["measurement_b"]["finished_at"] = "2026-12-07 12:00"
        errors = _validate(data)
        assert any("measurement_b.finished_at" in e for e in errors), errors

    def test_negative_count_is_reported(self) -> None:
        data = _payload()
        self._status(data)["measurement_a"]["miss"] = -1
        errors = _validate(data)
        assert any("measurement_a.miss" in e for e in errors), errors

    def test_block_order_violation_is_reported(self) -> None:
        """a 必须早于 b（按 finished_at，而不是字段名/来源）：时间倒置即违规。"""
        data = _payload()
        status = self._status(data)
        status["measurement_a"]["finished_at"], status["measurement_b"]["finished_at"] = (
            status["measurement_b"]["finished_at"],
            status["measurement_a"]["finished_at"],
        )
        errors = _validate(data)
        assert any("measurement_a.finished_at 晚于 measurement_b" in e for e in errors), errors


class TestReplacesFlagConsistency:
    @pytest.mark.parametrize("site_id", ["hbba", "csres", "njbz365", "std_gov"])
    def test_flag_mismatch_with_class_attribute_is_reported(self, site_id: str) -> None:
        data = _payload()
        caps = _site(data, site_id)["capabilities"]
        caps["supports_replaces_detail"] = not caps["supports_replaces_detail"]
        errors = _validate(data)
        assert any("supports_replaces_detail" in e and site_id in e for e in errors), errors


class TestValueEnums:
    def test_invalid_auth_enum_is_reported(self) -> None:
        data = _payload()
        _site(data, "ahbz")["capabilities"]["auth"] = "oauth"
        errors = _validate(data)
        assert any("auth" in e for e in errors), errors

    def test_invalid_reliability_enum_is_reported(self) -> None:
        data = _payload()
        _site(data, "ahbz")["capabilities"]["search_reliability"] = "very-high"
        errors = _validate(data)
        assert any("search_reliability" in e for e in errors), errors

    def test_code_systems_must_cover_supported_types(self) -> None:
        data = _payload()
        _site(data, "std_gov")["capabilities"]["supported_code_systems"] = []
        errors = _validate(data)
        assert any("supported_code_systems 未覆盖" in e for e in errors), errors

    def test_invalid_timeout_is_reported(self) -> None:
        data = _payload()
        _site(data, "ahbz")["constraints"]["timeout_seconds"] = "15"
        errors = _validate(data)
        assert any("timeout_seconds" in e for e in errors), errors

    def test_query_modes_must_be_complete_bools(self) -> None:
        data = _payload()
        _site(data, "ahbz")["capabilities"]["query_modes"] = {"number": True}
        errors = _validate(data)
        assert any("query_modes.name" in e for e in errors), errors


class TestMeasurementConsistency:
    def test_measured_without_date_is_reported(self) -> None:
        data = _payload()
        status = _site(data, "std_gov")["status"]
        status["measurement_status"] = "measured"
        status["sample_size"] = 8
        status["measured_at"] = None
        errors = _validate(data)
        assert any("measured_at 为空" in e for e in errors), errors

    def test_measured_without_sample_is_reported(self) -> None:
        data = _payload()
        status = _site(data, "std_gov")["status"]
        status.update(measurement_status="measured", measured_at="2026-12-05", sample_size=0)
        errors = _validate(data)
        assert any("sample_size" in e for e in errors), errors

    def test_measured_with_full_evidence_passes(self) -> None:
        data = _payload()
        status = _site(data, "std_gov")["status"]
        status.update(measurement_status="measured", measured_at="2026-12-05", sample_size=8)
        assert _validate(data) == []


class TestStaticSourceParsing:
    """临时源码树：验证 AST 读取的判别力（不 import 被测模块）。"""

    def test_parses_registry_and_class_flags(self, tmp_path: Path) -> None:
        registry = 'ALL_ADAPTERS = {\n    "s1": A1,\n    "s2": A2,\n}\n'
        modules = {
            "a1": "class A1:\n    supports_replaces_detail = True\n",
            "a2": "class A2:\n    pass\n",
        }
        adapters_dir = _write_source_tree(tmp_path, registry, modules)
        expected, errors = GATE.load_expected(adapters_dir=adapters_dir)
        assert errors == []
        assert expected == {"s1": True, "s2": False}

    def test_base_default_is_inherited(self, tmp_path: Path) -> None:
        registry = 'ALL_ADAPTERS = {"s1": A1}\n'
        modules = {"a1": "class A1:\n    pass\n"}
        adapters_dir = _write_source_tree(
            tmp_path,
            registry,
            modules,
            base_body="class BaseAdapter:\n    supports_replaces_detail = True\n",
        )
        expected, errors = GATE.load_expected(adapters_dir=adapters_dir)
        assert errors == []
        assert expected == {"s1": True}

    def test_missing_class_is_reported(self, tmp_path: Path) -> None:
        registry = 'ALL_ADAPTERS = {"s1": Ghost}\n'
        adapters_dir = _write_source_tree(tmp_path, registry, {"a1": "class A1:\n    pass\n"})
        _, errors = GATE.load_expected(adapters_dir=adapters_dir)
        assert any("Ghost" in e and "未找到" in e for e in errors), errors

    def test_duplicate_registry_key_is_reported(self, tmp_path: Path) -> None:
        registry = 'ALL_ADAPTERS = {\n    "s1": A1,\n    "s1": A1,\n}\n'
        adapters_dir = _write_source_tree(tmp_path, registry, {"a1": "class A1:\n    pass\n"})
        _, errors = GATE.load_expected(adapters_dir=adapters_dir)
        assert any("键重复" in e for e in errors), errors

    def test_non_literal_class_flag_is_reported(self, tmp_path: Path) -> None:
        registry = 'ALL_ADAPTERS = {"s1": A1}\n'
        modules = {"a1": "FLAG = object()\n\n\nclass A1:\n    supports_replaces_detail = FLAG\n"}
        adapters_dir = _write_source_tree(tmp_path, registry, modules)
        _, errors = GATE.load_expected(adapters_dir=adapters_dir)
        assert any("不是字面量布尔" in e for e in errors), errors

    def test_missing_registry_returns_error(self, tmp_path: Path) -> None:
        adapters_dir = _write_source_tree(tmp_path, "ALL_ADAPTERS = {}\n")
        (adapters_dir / "registry.py").unlink()
        _, errors = GATE.load_expected(adapters_dir=adapters_dir)
        assert errors, "registry.py 缺失必须报「无法判定」而不是静默通过"


class TestFailureModes:
    def test_missing_yaml_returns_2(self, tmp_path: Path) -> None:
        assert GATE.main(["--yaml", str(tmp_path / "nope.yaml")]) == 2

    def test_unparsable_yaml_returns_2(self, tmp_path: Path) -> None:
        broken = tmp_path / "broken.yaml"
        broken.write_text("schema_version: [", encoding="utf-8")
        assert GATE.main(["--yaml", str(broken)]) == 2

    def test_bad_yaml_returns_1(self, tmp_path: Path) -> None:
        bad = tmp_path / "bad.yaml"
        bad.write_text('schema_version: "2.0"\nsites: []\n', encoding="utf-8")
        assert GATE.main(["--yaml", str(bad)]) == 1

    def test_broken_source_tree_returns_2(self, tmp_path: Path) -> None:
        broken_dir = _write_source_tree(tmp_path, "ALL_ADAPTERS = make_adapters()\n")
        assert GATE.main(["--adapters-dir", str(broken_dir)]) == 2
