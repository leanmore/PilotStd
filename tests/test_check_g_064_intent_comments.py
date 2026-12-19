"""G-064 意图注释门禁受控测试（Python 候选/why/行内豁免/基线只减不增）。"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_g_064_intent_comments.py"


def _load():
    spec = importlib.util.spec_from_file_location("check_g_064_intent_comments", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = _load()


def test_python_guard_without_comment_is_candidate_and_not_why(tmp_path):
    p = tmp_path / "x.py"
    p.write_text("def f(x):\n    if not x:\n        return 1\n    return 2\n", encoding="utf-8")
    cs = gate._python_candidates(tmp_path, ["x.py"])
    assert len(cs) == 1 and cs[0]["type"] == "guard"
    assert not gate.WHY.search(cs[0]["comment"])


def test_python_guard_preceding_or_inline_why_passes(tmp_path):
    p = tmp_path / "x.py"
    p.write_text(
        "def f(x):\n    # 缺输入无法算金额，提前返回 0，避免把空值当真实结果。\n    if not x:\n"
        "        return 0\n    if x is None:  # 兼容旧调用传 None：按未提供处理，避免读属性崩掉。\n"
        "        return 0\n    return x\n",
        encoding="utf-8",
    )
    for c in gate._python_candidates(tmp_path, ["x.py"]):
        assert gate.WHY.search(c["comment"]), c


def test_inline_exemption_requires_nonempty_reason():
    assert gate.EXEMPT.search("# 无需注释: 自明入参类型守卫")
    assert gate.EXEMPT.search("# 无需注释：空值边界立即返回")
    assert not gate.EXEMPT.search("# 无需注释: ")
    assert not gate.EXEMPT.search("# 无需注释")


def test_baseline_requires_reason_and_bc_only(tmp_path):
    p = tmp_path / "b.json"
    p.write_text(
        json.dumps(
            {
                "schema": 1,
                "entries": [
                    {"file": "a.py", "fingerprint": "0" * 16, "decision": "C", "reason": "类型检查"},
                    {"file": "b.py", "fingerprint": "1" * 16, "decision": "A", "reason": "应补 why"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    b, errors = gate._load_baseline(p)
    assert len(b) == 1 and any("B/C" in e for e in errors)


def test_fingerprint_is_file_plus_normalized_code_not_line(tmp_path):
    assert gate._fingerprint("a.py", "  if not x:   return 1 ") == gate._fingerprint(
        "a.py", "if not x: return 1"
    )
    assert gate._fingerprint("a.py", "if not x: return 1") != gate._fingerprint(
        "b.py", "if not x: return 1"
    )


def test_growth_only_decreases_and_added_needs_review(tmp_path, monkeypatch):
    base_file = tmp_path / "scripts" / "intent_comment_baseline.json"
    base_file.parent.mkdir()
    old = {"entries": [{"file": "old.py", "fingerprint": "0" * 16, "decision": "C", "reason": "旧无需"}]}
    monkeypatch.setattr(
        gate.subprocess,
        "check_output",
        lambda *a, **k: json.dumps(old).encode("utf-8"),
    )
    monkeypatch.delenv("INTENT_BASELINE_APPROVED", raising=False)
    old_key = "old.py:" + "0" * 16
    new_key = "new.py:" + "1" * 16
    # 只删旧 key：允许。
    assert gate._baseline_growth_errors(tmp_path, base_file, "origin/main", {}) == []
    # 新增 key 无评审标记：阻断。
    without_review = {old_key: old["entries"][0], new_key: {"review": ""}}
    assert gate._baseline_growth_errors(tmp_path, base_file, "origin/main", without_review)
    # 只有 approved 环境标记但条目无 review：仍阻断。
    monkeypatch.setenv("INTENT_BASELINE_APPROVED", "1")
    assert gate._baseline_growth_errors(tmp_path, base_file, "origin/main", without_review)
    # 维护者 approved + 新条目带评审记录：允许，且可同时删旧 key（只减不增）。
    reviewed = {new_key: {"review": "PR#999 review A/B"}}
    assert gate._baseline_growth_errors(tmp_path, base_file, "origin/main", reviewed) == []
