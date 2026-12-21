"""G-062 门禁改造等价性测试：5 个门禁改为 AST/文本解析后，行为与旧「import 版」一致。

旧实现是 oracle：测试侧**允许** import 业务代码（门禁本体禁止），因此：
- docs_drift 的三类事实源（配置键/事件/状态）与运行期常量逐一相等；
- 两个 schema 门禁的「迁移链最终结构」与真实 `Database` 跑出的结构逐表逐列相等；
- G-025 的适配器集合与运行期 `ADAPTER_TYPE_MAP` 派生结果相等；
- 每个改造后的门禁在「业务包 import 被硬阻断」的子进程里仍能 exit 0
  （证明没有隐藏的运行期依赖——这正是 G-059 缺 httpx 假红的病根）。
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import (
    _docs_drift_facts,  # noqa: E402
    _schema_static,  # noqa: E402
)
from scripts import check_docs_drift as docs_gate  # noqa: E402
from scripts import check_g_012_sql_schema as sql_gate  # noqa: E402
from scripts import check_g_025_adapters as adapters_gate  # noqa: E402
from scripts import check_schema_consistency as schema_gate  # noqa: E402

REFACTORED_GATES = [
    "check_docs_drift.py",
    "check_g_012_sql_schema.py",
    "check_schema_consistency.py",
    "check_g_025_adapters.py",
    "check_channel_schema_parity.py",
]

_BLOCK_BUSINESS_IMPORTS = """
import runpy
import sys


class _BlockBusinessPackages:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in ("pilotstd", "docker"):
            raise ImportError("G-062 test blocker: business package import is forbidden: " + fullname)
        return None


sys.meta_path.insert(0, _BlockBusinessPackages())
sys.argv = [sys.argv[1]]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


@pytest.fixture(scope="module")
def real_schema() -> dict[str, set[str]]:
    """oracle：真实迁移链跑出的最终 schema（测试侧 import Database 是允许的）。"""
    from pilotstd.core.db import Database

    tmpdir = tempfile.mkdtemp(prefix="gate_ast_oracle_")
    db_path = os.path.join(tmpdir, "oracle.db")
    db = Database(db_path)
    try:
        conn = db._get_conn()
        rows = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name != '_schema_version'"
        ).fetchall()
        return {
            str(table_name): {
                str(column[1]) for column in conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
            }
            for (table_name,) in rows
        }
    finally:
        db.close()


def test_static_schema_equals_migration_chain(real_schema):
    """静态复算 schema == 真实迁移链 schema（逐表逐列）。"""
    static = _schema_static.build_schema(ROOT)
    assert static == real_schema
    assert len(static) == len(real_schema) >= 40


def test_g012_gate_uses_static_schema(real_schema, capsys):
    """check_g_012 的 schema 来源改为静态复算，且门禁判定不回归（PASS）。"""
    assert sql_gate._build_schema() == real_schema
    assert sql_gate.main() == 0
    captured = capsys.readouterr()
    expected_shape = f"表: {len(real_schema)}, 列: {sum(len(cols) for cols in real_schema.values())}"
    assert expected_shape in captured.out
    assert "0 处不一致" in captured.out


def test_schema_consistency_gate_uses_static_schema(real_schema, capsys):
    """check_schema_consistency 的参考 schema 改为静态复算，且门禁判定不回归（PASS）。"""
    assert schema_gate._build_reference_schema() == real_schema
    assert schema_gate.main() == 0
    captured = capsys.readouterr()
    expected_shape = f"生产表: {len(real_schema)}, 列: {sum(len(cols) for cols in real_schema.values())}"
    assert expected_shape in captured.out
    assert "0 处不一致" in captured.out


def test_docs_drift_facts_match_runtime_oracle():
    """G-052 三类事实源（配置键/事件/状态）静态读取结果与运行期常量严格相等。"""
    from pilotstd.core.config.defaults import FACTORY_DEFAULTS
    from pilotstd.core.config.scope import SYSTEM_KEYS, SYSTEM_PREFIXES, USER_KEYS, USER_PREFIXES
    from pilotstd.core.notification.events import ALL_EVENTS
    from pilotstd.core.status import Status

    facts = docs_gate.load_facts()
    expected_config = {str(key) for key in FACTORY_DEFAULTS}
    expected_config |= set(SYSTEM_KEYS) | set(USER_KEYS)
    expected_config |= {f"{prefix}x" for prefix in SYSTEM_PREFIXES + USER_PREFIXES}
    expected_config |= _docs_drift_facts.monitor_default_keys()

    assert set(facts["config_keys"]) == expected_config
    assert set(facts["events"]) == {event.key for event in ALL_EVENTS}
    assert set(facts["statuses"]) == {member.value for member in Status}


def test_docs_drift_repo_is_clean():
    report = docs_gate.scan_docs(docs_gate.load_facts())
    assert report["violations"] == [], report["violations"]


def test_adapters_facts_match_runtime_oracle(capsys):
    """G-025 的适配器集合与运行期 ADAPTER_TYPE_MAP 派生结果严格相等。"""
    from pilotstd.query.search_strategy import ADAPTER_TYPE_MAP

    expected: set[str] = set()
    for route in ADAPTER_TYPE_MAP.values():
        if not isinstance(route, dict):
            continue
        chain = route.get("chain", [])
        if chain:
            expected.update(str(name) for name in chain)
        for field in ("primary", "fallback"):
            value = route.get(field, "")
            if value:
                expected.add(str(value))

    assert adapters_gate._get_all_query_adapters() == expected
    assert adapters_gate.check() == 0
    assert "24 个查询适配器" in capsys.readouterr().out


def test_adapters_missing_display_name_is_reported(tmp_path, monkeypatch):
    """受控树：适配器模块缺 DISPLAY_NAME → exit 1（保留原判定力）。"""
    strategy = tmp_path / "search_strategy.py"
    strategy.write_text('ADAPTER_TYPE_MAP = {"gb": {"chain": ["alpha"]}}\n', encoding="utf-8")
    adapters = tmp_path / "adapters"
    adapters.mkdir()
    (adapters / "alpha.py").write_text("class Alpha:\n    pass\n", encoding="utf-8")
    monkeypatch.setattr(adapters_gate, "_SEARCH_STRATEGY", strategy)
    monkeypatch.setattr(adapters_gate, "_ADAPTERS_DIR", adapters)

    assert adapters_gate.check() == 1


def test_adapters_clean_controlled_tree_passes(tmp_path, monkeypatch):
    strategy = tmp_path / "search_strategy.py"
    strategy.write_text('ADAPTER_TYPE_MAP = {"gb": {"chain": ["alpha", "beta"]}}\n', encoding="utf-8")
    adapters = tmp_path / "adapters"
    adapters.mkdir()
    (adapters / "alpha.py").write_text('DISPLAY_NAME = "Alpha"\n', encoding="utf-8")
    (adapters / "beta.py").write_text('DISPLAY_NAME = "Beta"\n', encoding="utf-8")
    monkeypatch.setattr(adapters_gate, "_SEARCH_STRATEGY", strategy)
    monkeypatch.setattr(adapters_gate, "_ADAPTERS_DIR", adapters)

    assert adapters_gate.check() == 0


def test_schema_static_missing_migrations_raises(tmp_path):
    """缺迁移源码 → 显式报错（不得静默返回空 schema 造成假绿）。"""
    with pytest.raises(_schema_static.SchemaStaticError):
        _schema_static.build_schema(tmp_path)


@pytest.mark.parametrize("filename", REFACTORED_GATES)
def test_gate_runs_with_business_imports_blocked(filename):
    """硬阻断 pilotstd/docker import 后，5 个门禁仍能 exit 0（无隐藏运行期依赖）。"""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    result = subprocess.run(
        [sys.executable, "-c", _BLOCK_BUSINESS_IMPORTS, str(ROOT / "scripts" / filename)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=180,
    )
    assert result.returncode == 0, f"{filename} 在阻断业务 import 后失败:\n{result.stdout}\n{result.stderr}"
