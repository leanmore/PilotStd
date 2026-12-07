"""G-060 适配器能力矩阵文档生成器的受控测试（真实仓 + 临时树判别力）。

背景：`docs/reference/adapter-capabilities.md` 由 `config/site_capabilities.yaml` 生成，
`--check` 与 YAML 不一致即失败（否则文档必然漂移，重演「实现摘要写 21 站、实际 24 站」）。

测试点：
1. 真实仓文档与 YAML 一致（`--check` 通过），且 24 行矩阵覆盖 24 个站点；
2. 生成幂等：同一 YAML 两次生成逐字节一致（`--check` 可依赖逐字节比较）；
3. 漂移可判：文档内容被改（多一行/改数值）→ `--check` exit 1；
4. `--output` 写入指定路径，内容 == `build_doc()`；
5. 能力书缺失 → exit 2；文档缺失 → exit 1（提示运行生成器）；
6. 文档含 v3 口径：`unknown 不是错误`、名称检索/路由差距、统计节。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "gen_adapter_capability_doc.py"
REAL_YAML = ROOT / "config" / "site_capabilities.yaml"
REAL_DOC = ROOT / "docs" / "reference" / "adapter-capabilities.md"


def _load_generator():
    """按文件路径加载生成器（scripts/ 不是包）。"""
    spec = importlib.util.spec_from_file_location("_gen_adapter_capability_doc", SCRIPT)
    assert spec and spec.loader, f"无法加载 {SCRIPT}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


GEN = _load_generator()


@pytest.fixture()
def payload() -> dict:
    """真实能力书数据（只读）。"""
    return yaml.safe_load(REAL_YAML.read_text(encoding="utf-8"))


class TestRealRepo:
    def test_doc_in_sync_with_yaml(self) -> None:
        assert GEN.main(["--check"]) == 0

    def test_matrix_covers_all_24_sites(self, payload: dict) -> None:
        content = GEN.build_doc(payload)
        site_ids = [s["site_id"] for s in payload["sites"]]
        assert len(site_ids) == 24
        for site_id in site_ids:
            assert f"| {site_id} |" in content, f"矩阵缺少站点行: {site_id}"

    def test_doc_contains_v3_semantics(self, payload: dict) -> None:
        content = GEN.build_doc(payload)
        assert "DO NOT EDIT MANUALLY" in content
        assert "unknown` 不是错误" in content
        assert "名称检索能力 vs 路由可达" in content
        assert "schema_version" in content
        assert "book_version" in content
        assert "measurement_a" in content and "measurement_b" in content
        assert "](../plans/2026-12-04-adapter-capability-measurement.md)" in content


class TestIdempotency:
    def test_build_doc_is_deterministic(self, payload: dict) -> None:
        assert GEN.build_doc(payload) == GEN.build_doc(payload)

    def test_generate_twice_is_byte_identical(self, payload: dict, tmp_path: Path) -> None:
        first = tmp_path / "first.md"
        second = tmp_path / "second.md"
        assert GEN.main(["--yaml", str(REAL_YAML), "--output", str(first)]) == 0
        assert GEN.main(["--yaml", str(REAL_YAML), "--output", str(second)]) == 0
        assert first.read_bytes() == second.read_bytes()

    def test_check_passes_after_generating_to_temp(self, tmp_path: Path) -> None:
        output = tmp_path / "matrix.md"
        assert GEN.main(["--yaml", str(REAL_YAML), "--output", str(output)]) == 0
        assert GEN.main(["--yaml", str(REAL_YAML), "--output", str(output), "--check"]) == 0


class TestDriftDetection:
    def test_modified_doc_is_detected(self, payload: dict, tmp_path: Path) -> None:
        output = tmp_path / "matrix.md"
        content = GEN.build_doc(payload)
        output.write_text(content + "\n（手改一行）\n", encoding="utf-8")
        assert GEN.main(["--yaml", str(REAL_YAML), "--output", str(output), "--check"]) == 1

    def test_missing_doc_is_detected(self, tmp_path: Path) -> None:
        assert GEN.main(["--yaml", str(REAL_YAML), "--output", str(tmp_path / "nope.md"), "--check"]) == 1


class TestFailureModes:
    def test_missing_yaml_returns_2(self, tmp_path: Path) -> None:
        assert GEN.main(["--yaml", str(tmp_path / "nope.yaml"), "--output", str(tmp_path / "x.md")]) == 2

    def test_unparsable_yaml_returns_2(self, tmp_path: Path) -> None:
        broken = tmp_path / "broken.yaml"
        broken.write_text("schema_version: [", encoding="utf-8")
        assert GEN.main(["--yaml", str(broken), "--output", str(tmp_path / "x.md")]) == 2

    def test_real_doc_starts_with_auto_marker(self) -> None:
        assert REAL_DOC.read_text(encoding="utf-8").startswith(GEN.AUTO_MARKER)
