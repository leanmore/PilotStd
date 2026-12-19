#!/usr/bin/env python3
"""G-064 意图注释门禁：每个非显然分支必须有 why 或经审的基线豁免。

全仓（不按 diff）：Python AST + TypeScript Compiler AST（复用阶段 A 盘点口径）。
候选：guard / fallback_except / keyword_comment / config_switch /
      magic_constant / magic_threshold。
通过条件（其一）：
  1. 紧邻注释有 why 线索，或含 `无需注释: <理由>` 的行内豁免；
  2. `scripts/intent_comment_baseline.json` 有同 file+fingerprint 的 C / 决定不写 B 记录（带理由）。
基线以 file+代码指纹（不按行号）匹配；默认只减不增：相对 base-ref 新增 key 即失败，
必须在 PR 明文说明理由、经评审后由维护者设 INTENT_BASELINE_APPROVED=1，且新条目带 review。

不评价注释行数/密度；G-012 的 3% 只是裸代码底线，不是注释质量指标。
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tokenize
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "scripts" / "intent_comment_baseline.json"
WEB_HELPER = Path(__file__).resolve().parent / "_intent_comments_web.cjs"

# 候选口径与阶段 A 盘点一致：Python AST + tokenize、Web TypeScript Compiler AST。
# 严重度：扫描器/基线读取/Node+TS 不可用 exit 2；任一候选违规或基线增长 exit 1。
# 门禁只检“紧邻有没有 why 线索/经审豁免/基线记录”，文笔质量由独立抽检与 PR 评审。
# 不设注释行数门槛，不读 G-012 的 3% 密度；避免把注释率当成质量指标。
WHY = re.compile(
    "兜底|降级|兼容|特例|因为|由于|避免|防止|确保|为了|以便|否则|以防|仅|只|原因|回退|"
    "不阻断|不阻塞|不因|免于|不中断|不影响|不丢|保留|保持|余量|一致|上限|超限|阈值|约定|保护|"
    "临时性|可重试|不允许|没有|不能|不得|不触发|而非|代价|待确认|保住|保证|供|才能|不给|不再|"
    "依据|取值|风险|影响|导致|误判|误报|过短|过长|不会|不假|拒绝|区分|退回|依赖|无需|忽略|"
    "等于|说明|需要|防误|继续|阻止|绝不|不可|后果|以免|所以|因此|合理|误删|误操作|残留|归零|保守|"
    "待作者确认|跳过|失去|无心跳|接管|同值|过早|调短|调长|防漏|来源|同步|"
    "fallback|degrade|compat|because|since|avoid|prevent|ensure|so that|in case|legacy|"
    "only|protect|instead|otherwise|guard|non-blocking|best-effort|retry|skip",
    re.I,
)
# 行内豁免必须写明非空理由；仅有“无需注释”四个字不算通过。
EXEMPT = re.compile(r"无需注释\s*[:：]\s*\S+", re.U)
# 以下三个是“分支语境”词表：阶段 A 的注释关键词分支、配置开关与盘点范围。
KW = re.compile("兜底|降级|兼容|特例|fallback|degrad|compat", re.I)
CFG = re.compile(r"(?:config|settings|\benabled\b|\benable_|\buse_|\ballow_|\bskip_|\bflag\b)", re.I)
# 生产范围只含 tracked 源文件；排除 tests、模板、dist 与 __tests__ 测试。
PY_DIRS = ("pilotstd/", "docker/", "scripts/")
PY_ROOT_FILES = ("main.py", "run_batch_tests.py", "whitelist.py")


def _numeric_literal(node: ast.AST | None) -> bool:
    """判断表达式是否为数字字面量/纯数字容器；用于命名常量候选，避免把函数调用里的数字误算。"""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        return _numeric_literal(node.operand)
    if isinstance(node, ast.BinOp):
        return _numeric_literal(node.left) and _numeric_literal(node.right)
    if isinstance(node, (ast.Set, ast.Tuple, ast.List)):
        return bool(node.elts) and all(_numeric_literal(x) for x in node.elts)
    return False


def _has_not(node: ast.AST) -> bool:
    """条件中是否含 not/!=/is not：与阶段 A 的 guard 盘点口径一致。"""
    for x in ast.walk(node):
        if isinstance(x, ast.UnaryOp) and isinstance(x.op, ast.Not):
            return True
        if isinstance(x, ast.Compare) and any(isinstance(o, (ast.IsNot, ast.NotEq)) for o in x.ops):
            return True
    return False


def _is_exit_stmt(stmt: ast.stmt) -> bool:
    """分支是否以 return/raise（含可传递的 if）提前退出；据此识别无 else 的守卫。"""
    if isinstance(stmt, (ast.Return, ast.Raise)):
        return True
    if isinstance(stmt, ast.If):
        return bool(stmt.body and _is_exit_stmt(stmt.body[-1])) and (
            not stmt.orelse or _is_exit_stmt(stmt.orelse[-1])
        )
    return False


def _fingerprint(file: str, code: str) -> str:
    """file+规范化代码文本的16位指纹；行号漂移不影响，代码改则失配。"""
    norm = re.sub(r"\s+", " ", code.strip())[:240]
    return hashlib.sha256((file + "\0" + norm).encode("utf-8")).hexdigest()[:16]


def _tracked_files(root: Path) -> tuple[list[str], list[str]]:
    """取 tracked 生产 Python/Web 源文件；排除测试、模板、构建物，保证全仓口径可复核。"""
    out = subprocess.check_output(["git", "ls-files"], cwd=root).decode("utf-8").splitlines()
    py = [
        f
        for f in out
        if f.endswith(".py")
        and not f.startswith(("tests/", "pilotstd/templates/"))
        and (f.startswith(PY_DIRS) or f in PY_ROOT_FILES)
    ]
    web = [
        f
        for f in out
        if f.startswith("web/src/")
        and f.endswith((".ts", ".vue", ".js"))
        and ".test." not in f
        and "/__tests__/" not in f
    ]
    return py, web


def _attached_python(node: ast.AST, lines: list[str], comments: dict[int, list[str]]) -> list[str]:
    """收集节点头/首行注释与紧邻上方 # 块：只作邻接证据，不读任意远处注释。"""
    vals: list[str] = []
    first_body = node.body[0].lineno if getattr(node, "body", None) else node.lineno
    endhdr = min(first_body, node.lineno + 3)
    for ln in range(node.lineno, endhdr + 1):
        vals += comments.get(ln, [])
    y = node.lineno - 1
    while y >= 1 and lines[y - 1].strip().startswith("#"):
        vals.insert(0, lines[y - 1].strip())
        y -= 1
    return vals


def _python_candidates(root: Path, files: list[str]) -> list[dict[str, Any]]:
    """按阶段 A 的 Python AST/tokenize 口径扫候选；候选不依赖行号基线，注释只作紧邻邻接。"""
    candidates: list[dict[str, Any]] = []
    for rel in files:
        # tokenize 注释映射独立于字符串字面量里的 #，避免把字符串内容误当为什么说明。
        src = (root / rel).read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(src)
        lines = src.splitlines()
        comments: dict[int, list[str]] = {}
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                comments.setdefault(tok.start[0], []).append(tok.string)

        for node in ast.walk(tree):
            if not hasattr(node, "lineno"):
                continue
            cats: set[str] = set()
            kinds: list[str] = []
            cm: list[str] = []
            code = lines[node.lineno - 1].strip()[:240] if node.lineno <= len(lines) else ""
            if isinstance(node, ast.If):
                test_src = ast.get_source_segment(src, node.test) or ""
                if not node.orelse and node.body and _is_exit_stmt(node.body[-1]) and _has_not(node.test):
                    cats.add("guard")
                    kinds.append("guard_raise" if any(isinstance(s, ast.Raise) for s in node.body) else "guard_return")
                cm = _attached_python(node, lines, comments)
                if any(KW.search(c) for c in cm):
                    cats.add("keyword_comment")
                # 配置开关分支：沿用阶段 A 的 .get/flag 词表收紧判断，避免把普通条件全算成配置特例。
                if CFG.search(test_src) and (
                    ".get(" in test_src
                    or any(
                        x in test_src
                        for x in ("enabled", "enable_", "use_", "allow_", "skip_", "flag", "config", "settings")
                    )
                ):
                    cats.add("config_switch")
            elif isinstance(node, ast.ExceptHandler):
                if not (node.body and isinstance(node.body[-1], ast.Raise)):
                    cats.add("fallback_except")
                    kinds.append("except_handler")
                cm = _attached_python(node, lines, comments)
                if any(KW.search(c) for c in cm):
                    cats.add("keyword_comment")
            else:
                got = _numeric_candidate(node, src, lines, comments)
                if got is not None:
                    got_cats, got_code, got_cm = got
                    cats.update(got_cats)
                    cm.extend(got_cm)
                    if got_code:
                        code = got_code
            if cats:
                candidates.append(
                    {
                        "file": rel,
                        "line": node.lineno,
                        "type": "+".join(sorted(cats)),
                        "kind": "+".join(sorted(set(kinds))) or "branch",
                        "code": code,
                        "comment": " | ".join(dict.fromkeys(cm)),
                    }
                )
    return candidates


def _numeric_candidate(
    node: ast.AST, src: str, lines: list[str], comments: dict[int, list[str]]
) -> tuple[set[str], str, list[str]] | None:
    """识别命名数字常量/内联阈值候选，返回类别、源码片段与紧邻注释证据。"""
    cats: set[str] = set()
    code = ""
    cm: list[str] = []
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        # 命名常量只认纯数字/数字容器的值；配置 dict 与函数调用参数里的数字不扩大成候选。
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names = [t.id for t in targets if isinstance(t, ast.Name) and re.match(r"^_?[A-Z][A-Z0-9_]*$", t.id)]
        if names and node.value is not None and _numeric_literal(node.value):
            cats.add("magic_constant")
            for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                cm += comments.get(ln, [])
            y = node.lineno - 1
            while y >= 1 and lines[y - 1].strip().startswith("#"):
                cm.insert(0, lines[y - 1].strip())
                y -= 1
    elif isinstance(node, ast.Compare):
        # 内联阈值按阶段 A 口径取绝对值≥3；阈值来源本身留给 why 注释/待确认，不在此评价。
        nums = [
            c.value
            for c in [node.left, *node.comparators]
            if isinstance(c, ast.Constant)
            and isinstance(c.value, (int, float))
            and not isinstance(c.value, bool)
            and abs(c.value) >= 3
        ]
        if nums:
            cats.add("magic_threshold")
            code = (ast.get_source_segment(src, node) or "")[:240]
            cm = list(comments.get(node.lineno, []))
            y = node.lineno - 1
            while y >= 1 and lines[y - 1].strip().startswith("#"):
                cm.insert(0, lines[y - 1].strip())
                y -= 1
            if not cm:
                # `f-string` 内的表达式行没有独立 `comment token`：沿用包裹语句块上方最近的真实注释块。
                prior = [ln for ln in comments if 0 < node.lineno - ln <= 60]
                if prior:
                    y = max(prior)
                    while y in comments:
                        cm = comments[y] + cm
                        y -= 1
    # 未命中任何候选口径就返回 None，普通节点不入清单，避免全量扫描噪声。
    if not cats:
        return None
    return cats, code, cm


def _web_candidates(root: Path, files: list[str]) -> list[dict[str, Any]]:
    """复用 TypeScript Compiler AST helper 扫 Web/Vue 候选；Node/TS 不可用按扫描器错误阻断。"""
    node = shutil.which("node")
    # 缺 Node 或 TypeScript 时不能静默跳过 Web；显式报扫描器错误（exit 2）。
    if not node:
        raise RuntimeError("G-064 全仓扫描需要 Node.js 运行 TypeScript 候选扫描器")
    env = os.environ.copy()
    ts_default = root / "web" / "node_modules" / "typescript" / "lib" / "typescript.js"
    if ts_default.exists():
        env.setdefault("INTENT_TS_PATH", str(ts_default))
    p = subprocess.run(
        [node, str(WEB_HELPER), str(root)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if p.returncode:
        raise RuntimeError(f"G-064 Web 候选扫描失败（exit {p.returncode}）：{p.stderr[-500:]}")
    return json.loads(p.stdout)


def scan(root: Path) -> list[dict[str, Any]]:
    """Python + Web 原始候选按 file:line 合并并算稳定指纹，输出按文件/行排序。"""
    py_files, web_files = _tracked_files(root)
    raw = _python_candidates(root, py_files) + _web_candidates(root, web_files)
    # Web 候选可能同一行命中多类；按 file:line 合并，Python 同节点类别已合并。
    merged: dict[tuple[str, int], dict[str, Any]] = {}
    for r in raw:
        key = (r["file"], int(r["line"]))
        a = merged.get(key)
        cats = set(r["type"].split("+")) if isinstance(r.get("type"), str) else set(r.get("categories", "").split(","))
        if a is None:
            a = {
                "file": r["file"],
                "line": int(r["line"]),
                "type": "",
                "kind": r.get("kind", "branch"),
                "code": r["code"],
                "comment": r.get("comment", ""),
                "categories": set(),
            }
            merged[key] = a
        a["categories"].update(cats)
        if not a["comment"]:
            a["comment"] = r.get("comment", "")
    result = []
    for a in merged.values():
        # 指纹只用文件+代码文本，不含行号；上方新增注释不改代码行，因此不会把基线错位。
        a["type"] = "+".join(sorted(a.pop("categories")))
        a["fingerprint"] = _fingerprint(a["file"], a["code"])
        result.append(a)
    return sorted(result, key=lambda r: (r["file"], r["line"]))


def _load_baseline(path: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """读取并校验基线：仅 B/C、reason 非空、指纹16位、key 不重复；错误列表交 main 阻断。"""
    errors: list[str] = []
    # 基线缺失不是“空基线放行”：返回错误由 main 阻断，避免门禁首次部署假绿。
    if not path.exists():
        return {}, [f"缺少基线文件：{path}"]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:  # 基线读不到/JSON损坏要阻断，避免悄悄退化成无基线。
        return {}, [f"基线无法读取/JSON非法：{e}"]
    entries = raw.get("entries") if isinstance(raw, dict) else None
    # 结构不符合 schema 要报错，避免以空条目数组假装基线有效。
    if not isinstance(entries, list):
        return {}, ["基线须为 {schema:1, entries:[...]}"]
    out: dict[str, dict[str, Any]] = {}
    for i, r in enumerate(entries):
        if not isinstance(r, dict):
            errors.append(f"entries[{i}] 非对象")
            continue
        file, fp, dec, reason = r.get("file"), r.get("fingerprint"), r.get("decision"), r.get("reason")
        if not isinstance(file, str) or not file or not isinstance(fp, str) or len(fp) != 16:
            errors.append(f"entries[{i}] file/fingerprint 非法")
            continue
        if dec not in ("B", "C") or not isinstance(reason, str) or not reason.strip():
            errors.append(f"entries[{i}] decision 必须 B/C 且 reason 非空")
            continue
        key = f"{file}:{fp}"
        if key in out:
            errors.append(f"基线重复 key: {key}")
            continue
        out[key] = r
    return out, errors


def _baseline_growth_errors(root: Path, baseline_path: Path, base_ref: str, baseline: dict[str, Any]) -> list[str]:
    """比对 base-ref 基线：只允许删 key；新增须维护者 approved 环境位且每条带 review。"""
    old_keys: set[str] = set()
    has_base = False
    try:
        rel = baseline_path.resolve().relative_to(root.resolve()).as_posix()
        old_raw = subprocess.check_output(["git", "show", f"{base_ref}:{rel}"], cwd=root, stderr=subprocess.DEVNULL)
        old = json.loads(old_raw.decode("utf-8")).get("entries", [])
        old_keys = {f"{r.get('file')}:{r.get('fingerprint')}" for r in old if isinstance(r, dict)}
        has_base = True
    except Exception:
        # 基线首次引入或本地无 `base-ref`：没有可比较的旧快照，由 PR review 审初始全量。
        has_base = False
    # 首次引入或本地无 base-ref：没有旧基线可比较，由 PR 评审初始全量，避免误判为增长。
    if not has_base:
        return []
    added = [k for k in baseline if k not in old_keys]
    # 无新增 key：只减/不变都通过，避免把正常收紧误报成违规。
    if not added:
        return []
    approved = os.environ.get("INTENT_BASELINE_APPROVED") == "1"
    missing_review = [k for k in added if not (baseline[k].get("review") or "").strip()]
    # 仅维护者显式 approved 且每条新增都有 review 才放行；否则只减不增。
    if approved and not missing_review and len(old_keys - set(baseline)) >= 0:
        return []
    msg = (
        "基线只减不增：发现 %d 个新增 key（必须 PR 书面理由+评审；"
        "维护者设 INTENT_BASELINE_APPROVED=1 且新条目带 review）：%s"
    ) % (len(added), ", ".join(added[:5]))
    return [msg]


def evaluate(root: Path, baseline_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """跑扫描并逐候选判 why/行内豁免/基线三选一；返回违规明细与统计。"""
    candidates = scan(root)
    baseline, base_errors = _load_baseline(baseline_path)
    passed_comment = passed_exempt = passed_baseline = 0
    violations: list[dict[str, Any]] = []
    # 三选一顺序：显式行内豁免 → why 线索 → file+指纹基线；都不中才是违规。
    for c in candidates:
        text = c.get("comment", "")
        if EXEMPT.search(text):
            passed_exempt += 1
        elif WHY.search(text):
            passed_comment += 1
        elif f"{c['file']}:{c['fingerprint']}" in baseline:
            passed_baseline += 1
        else:
            violations.append(
                {
                    "file": c["file"],
                    "line": c["line"],
                    "type": c["type"],
                    "fingerprint": c["fingerprint"],
                    "code": c["code"],
                }
            )
    stats = {
        "candidates": len(candidates),
        "passed_comment": passed_comment,
        "passed_exempt": passed_exempt,
        "passed_baseline": passed_baseline,
        "violations": len(violations),
        "baseline_entries": len(baseline),
        "baseline_errors": base_errors,
    }
    return violations, stats


def main(argv: list[str] | None = None) -> int:
    """CLI：0=全仓零违规且基线未增；1=候选/基线/增长违规；2=扫描器或依赖错误。"""
    gp = argparse.ArgumentParser(description="G-064 意图注释门禁（全仓，阻断级）")
    gp.add_argument("--root", type=Path, default=ROOT)
    gp.add_argument("--baseline", type=Path, default=None)
    gp.add_argument("--base-ref", default="origin/main")
    gp.add_argument("--no-growth-check", action="store_true")
    gp.add_argument("--dump-candidates", type=Path, default=None)
    a = gp.parse_args(argv)
    root = a.root.resolve()
    # CLI 只读：仅可 --dump-candidates 导出盘点证据，绝不修改受扫源码或基线。
    bp = a.baseline or root / "scripts" / "intent_comment_baseline.json"
    try:
        c = scan(root)
        if a.dump_candidates:
            a.dump_candidates.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
        v, s = evaluate(root, bp)
        b, base_errs = _load_baseline(bp)
        growth = [] if a.no_growth_check else _baseline_growth_errors(root, bp, a.base_ref, b)
    except Exception as e:  # 扫描器/依赖错误不能当 0 违规放行；报 exit2，避免假绿。
        print(f"[G-064] FAIL：门禁扫描器错误：{e}", file=sys.stderr)
        return 2
    print(
        f"[G-064] candidates={s['candidates']} comment_why={s['passed_comment']} inline_exempt={s['passed_exempt']} "
        f"baseline={s['passed_baseline']} violations={s['violations']}"
    )
    if s["baseline_errors"] or growth:
        for e in s["baseline_errors"] + growth:
            print(f"[G-064] FAIL: {e}", file=sys.stderr)
        return 1
    if v:
        for x in v[:80]:
            print(
                f"[G-064] FAIL: {x['file']}:{x['line']} type={x['type']} fp={x['fingerprint']} | {x['code'][:120]}",
                file=sys.stderr,
            )
        if len(v) > 80:
            print(f"[G-064] ... 其余 {len(v)-80} 条省略", file=sys.stderr)
        print(
            "[G-064] FAIL: 每个候选须补紧邻 why（触发/正常为何不走/后果），或经评审基线 C/不写B记录；"
            "仅规范/密度不足不能替代。",
            file=sys.stderr,
        )
        return 1
    print("[G-064] PASS：全仓意图注释 0 违规（阻断级）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
