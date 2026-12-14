"""G-052 文档漂移门禁：能识别死路由、未知配置键、未知表名，且当前仓库为 0 违规。"""

from scripts import check_docs_drift as gate


def test_repo_docs_are_clean():
    report = gate.scan_docs(gate.load_facts())
    assert report["violations"] == [], report["violations"]


def test_detects_injected_drift(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "bad.md").write_text(
        "# 坏文档\n\n"
        "调用 `GET /api/definitely-not-a-route`。\n"
        "配置项 `storage.not_a_real_key` 控制行为。\n"
        "数据表 `totally_fake_log` 保存记录。\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(gate, "DOCS", docs)
    report = gate.scan_docs(gate.load_facts())
    kinds = {item["kind"] for item in report["violations"]}
    assert {"dead_api", "unknown_config", "unknown_table"} <= kinds


def test_code_symbol_with_config_namespace_not_flagged(tmp_path, monkeypatch):
    """P2-32：`audit.*` 既是配置命名空间也是模块名，函数引用不能按配置键误判。"""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "code.md").write_text(
        "# 代码引用\n\n调用 `audit.write_audit()` 写审计；`scan.parse_std_number()` 解析标准号。\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(gate, "DOCS", docs)
    report = gate.scan_docs(gate.load_facts())
    assert [v for v in report["violations"] if v["kind"] == "unknown_config"] == []


def test_unknown_config_in_config_table_is_flagged(tmp_path, monkeypatch):
    """P2-32：配置表语境里的未知键仍然要报（表头写“默认值”也算配置表）。"""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "table.md").write_text(
        "# 配置表\n\n"
        "| 参数 | 默认值 | 说明 |\n"
        "|---|---|---|\n"
        "| `scan.skip_folders` | `[]` | 已知键 |\n"
        "| `scan.not_a_real_key` | `[]` | 未知键 |\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(gate, "DOCS", docs)
    report = gate.scan_docs(gate.load_facts())
    tokens = [v["token"] for v in report["violations"] if v["kind"] == "unknown_config"]
    assert tokens == ["scan.not_a_real_key"]


def test_known_config_key_still_allowed_in_prose(tmp_path, monkeypatch):
    """已知配置键无论是否配置语境都放行（避免把正常配置说明挡掉）。"""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "known.md").write_text("`storage.root_dir` 决定库根。\n", encoding="utf-8")
    monkeypatch.setattr(gate, "DOCS", docs)
    report = gate.scan_docs(gate.load_facts())
    assert report["violations"] == []


def test_main_returns_nonzero_on_drift(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "bad.md").write_text("`GET /api/nope-nope`\n", encoding="utf-8")
    monkeypatch.setattr(gate, "DOCS", docs)
    assert gate.main([]) == 1

def test_fix_count_claims_rewrites_numbers_only(tmp_path):
    """--fix 只改数字与句式无关：capture 组按 expected 重写，其余文本原样。"""
    from scripts.check_docs_drift import fix_count_claims

    doc = tmp_path / "doc.md"
    doc.write_text("共 **41 个 router 模块、124 个唯一路径** 与正文。", encoding="utf-8")
    claim = {
        "doc": "doc.md",
        "pattern": r"\*\*(\d+) 个 router 模块、(\d+) 个唯一路径\*\*",
        "label": "test",
        "expected": lambda f: (f["m"], f["n"]),
        "reason": "test",
    }
    fixed = fix_count_claims({"m": 46, "n": 137}, claims=(claim,), root=tmp_path)
    assert fixed == ["doc.md"]
    assert "46 个 router 模块、137 个唯一路径" in doc.read_text(encoding="utf-8")

def test_fix_count_claims_does_not_duplicate_document(tmp_path):
    """--fix 绝不能膨胀文档：修复前把全文返回给 re.sub 会把整篇再插一遍。

    2026-11-29 实测事故：03-architecture.md 从 380 行膨胀到 6065 行（main 的 03/19/20
    都被污染）。本测试锁「只替换匹配片段、输出长度不变、二次 --fix 幂等」。
    """
    from scripts.check_docs_drift import fix_count_claims

    prefix = "前言\n" * 200
    suffix = "\n后记\n" * 200
    doc = tmp_path / "doc.md"
    original = prefix + "共 **41 个 router 模块、124 个唯一路径** 与正文。" + suffix
    doc.write_text(original, encoding="utf-8")
    claim = {
        "doc": "doc.md",
        "pattern": r"\*\*(\d+) 个 router 模块、(\d+) 个唯一路径\*\*",
        "label": "test",
        "expected": lambda f: (f["m"], f["n"]),
        "reason": "test",
    }
    facts = {"m": 46, "n": 144}
    fixed = fix_count_claims(facts, claims=(claim,), root=tmp_path)
    assert fixed == ["doc.md"]
    got = doc.read_text(encoding="utf-8")
    expected = original.replace("41 个 router 模块、124 个唯一路径", "46 个 router 模块、144 个唯一路径")
    assert got == expected, "文档内容被改写/复制（--fix 必须只替换数字）"
    assert len(got.splitlines()) == len(original.splitlines()), "文档行数不得变化"

    # 幂等：第二次 --fix 不应再改文件
    fixed2 = fix_count_claims(facts, claims=(claim,), root=tmp_path)
    assert fixed2 == []
    assert doc.read_text(encoding="utf-8") == expected


def test_docs_tree_has_no_duplicated_title_bloat():
    """守卫：docs/ 下任何 md 的首行（标题）重复 >2 次即视为膨胀污染。"""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "docs"
    bad: list[str] = []
    for path in root.rglob("*.md"):
        text = path.read_text(encoding="utf-8", errors="replace")
        first = text.split("\n")[0]
        if first and text.count(first) > 2:
            bad.append(f"{path.relative_to(root.parent)}（{text.count(first)} 次）")
    assert not bad, f"发现文档重复膨胀: {bad[:5]}"
