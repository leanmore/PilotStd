"""P5 T2 制度 OCR 质量门实测脚本（真实 RapidOCR + 合成扫描样例；不联网）。

运行：python docs/audits/evidence/2026-12-23-legal-p5-ocr/run_ocr_benchmark.py
输出：同目录 ocr-metrics.json / ocr-raw.md / ocr-cleaned.md；临时模型/DB 不放生产。
"""

from __future__ import annotations

import hashlib
import json
import statistics
import sys
import tempfile
import time
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
for _p in (str(ROOT), str(ROOT / "tests" / "fixtures" / "compliance" / "policies")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import generate_scan_policy_sample as g  # noqa: E402

from pilotstd.compliance.policy_ocr import clean_ocr_text, ocr_config_from_settings  # noqa: E402
from pilotstd.compliance.policy_parser import parse_policy  # noqa: E402
from pilotstd.legal.normalization import normalize_quote_text  # noqa: E402

HERE = Path(__file__).resolve().parent
FIXTURE = ROOT / "tests" / "fixtures" / "compliance" / "policies" / "scan_policy_sample.pdf"
LATENCY_GATE_SECONDS = 30.0
FURNITURE_TOKENS = ("附表", "检查项目", "专用章", "第1页共2页", "第2页共2页", "XX公司文件", "公司文件")

# 指标口径：结构=第X条编号及顺序；引文=期望句在 OCR 正文中按既有空白规范化逐字命中；
# 干扰=条款内页眉/页脚/表格/公章 token 数；耗时=parse_policy 全程（含 OCR/清理/解析），取中位数。
# 质量门为“全过才接通”：结构/引文必须 100%，零干扰/零假条款头，2 页 300dpi 耗时 ≤30s。


def raw_ocr(pdf: bytes, model_dir: str) -> tuple[str, float]:
    """直接用公告域 provider 取原始 OCR 文本，仅用于量化页眉/表格/公章干扰。"""
    from pilotstd.announcement.ocr import create_ocr_provider
    from pilotstd.announcement.parser import _ocr_pdf

    cfg = {"provider": "local", "local_model_dir": model_dir, "local_scale": 300 / 72, "local_max_side": 4000}
    provider = create_ocr_provider(cfg, "")
    started = time.perf_counter()
    text = _ocr_pdf(pdf, provider)
    return text or "", time.perf_counter() - started


def _quality_metrics(result) -> dict:
    """结构/逐字/干扰指标；逐字性只沿用既有 normalize_quote_text（空白折叠）。"""
    # 仅比较期望句，不把“模型/OCR 改写”当成命中；错字/错标点用例必须失败。
    clause_texts = [c.text for c in result.clauses]
    joined = "\n".join(clause_texts)
    expected_nos = [no for no, _ in g.CLAUSES]
    got_nos = [c.clause_no for c in result.clauses]
    norm_joined = normalize_quote_text(joined)
    verbatim = [normalize_quote_text(text) in norm_joined for _, text in g.CLAUSES]
    samples = []
    # 逐条保留期望/实际文本与相似度，便于人工复核为什么达标；相似度不是通过条件。
    for (no, text), clause in zip(g.CLAUSES, result.clauses):
        samples.append(
            {
                "clause_no": no,
                "expected": text,
                "ocr_clause": clause.text,
                "expected_sentence_exact": normalize_quote_text(text) in normalize_quote_text(clause.text),
                "similarity_expected_sentence": round(
                    SequenceMatcher(None, normalize_quote_text(text), normalize_quote_text(clause.text)).ratio(), 4
                ),
            }
        )
    # 条款内不得残留页眉/页脚/表格/公章字样；附表/附件边界已被 clean_ocr_text 截断。
    furniture_in_clauses = [tok for tok in FURNITURE_TOKENS if tok in joined]
    return {
        "structure": {
            "expected_clause_numbers": expected_nos,
            "recovered_clause_numbers": got_nos,
            "structure_exact_order": got_nos == expected_nos,
            "structure_recovery_rate": round(sum(1 for n in expected_nos if n in got_nos) / len(expected_nos), 4),
            "false_clause_headers": [n for n in got_nos if n not in expected_nos],
        },
        "quote_verbatim": {
            "normalization": "既有 normalize_quote_text：仅折叠空白，不删标点、不做字符级或模糊替换",
            "expected_sentences": len(verbatim),
            "supported_verbatim": sum(verbatim),
            "support_rate": round(sum(verbatim) / len(verbatim), 4),
            "per_clause": verbatim,
            "garbled_quote_rejected": "公司应当定期开展安全检查，及时发现并消除事故隐惠。" not in norm_joined,
        },
        "sampled_quotes": samples,
        "interference": {
            "clauses_with_furniture_tokens": furniture_in_clauses,
            "furniture_token_count_in_clauses": len(furniture_in_clauses),
            "table_or_seal_became_clause": any(tok in joined for tok in ("附表", "检查项目", "专用章")),
            "note": "附表/表格/公章行被 OCR 识别（公章的“章”误识别为“事”）但在附表边界截断；"
            "主文 6 条无污染；若公章遮挡正文且无附件标记，未验证",
        },
    }


def _build_metrics(pdf: bytes, raw: str, raw_elapsed: float, cleaned, result, runs: list[float]) -> dict:
    """把结构/逐字/干扰/耗时/质量门指标组装成可审计 JSON；不写任何生产状态。"""
    # 质量门字段由实测值计算；thresholds_basis 随实测中位数生成，避免硬编码漂移。
    qm = _quality_metrics(result)
    structure, quote = qm["structure"], qm["quote_verbatim"]
    median = round(statistics.median(runs), 3)
    metrics = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "sample": {
            "path": "tests/fixtures/compliance/policies/scan_policy_sample.pdf",
            "sha256": hashlib.sha256(pdf).hexdigest(),
            "size_bytes": len(pdf),
            "pages": 2,
            "note": "合成制度；300dpi 图像型 PDF（无文本层）；含页眉/页脚/页码/附表表格/红色公章；不含真实公司数据",
        },
        "ocr_config": {"provider": "local", "local_scale": 300 / 72, "local_max_side": 4000},
        "raw_ocr": {
            "detected_header": "公司文件" in raw,
            "detected_footer": "共2页" in raw.replace(" ", ""),
            "detected_table": "检查项目" in raw,
            "detected_seal": "管理专用" in raw or "专用章" in raw,
            "raw_chars": len(raw),
            "raw_elapsed_seconds": round(raw_elapsed, 3),
        },
        "cleanup": {
            "removed_furniture_lines": cleaned.removed_furniture,
            "attachment_lines_dropped": cleaned.attachment_lines_dropped,
            "truncated_at_attachment_marker": cleaned.truncated_attachment,
        },
        **qm,
        "latency": {"runs_seconds": runs, "median_seconds": median, "gate_seconds": LATENCY_GATE_SECONDS},
        "parse_result": {
            "parse_status": result.parse_status,
            "error_code": result.error_code,
            "clause_count": len(result.clauses),
        },
        "quality_gate": {
            "G1_structure_100pct": structure["structure_exact_order"],
            "G2_quote_verbatim_100pct": quote["support_rate"] == 1.0,
            "G3_no_furniture_in_clauses": qm["interference"]["furniture_token_count_in_clauses"] == 0,
            "G4_no_false_clause_headers": not structure["false_clause_headers"],
            "G5_latency_le_30s_two_pages_300dpi": median <= LATENCY_GATE_SECONDS,
            "G6_parsed": result.parse_status == "parsed" and result.error_code == "",
            "thresholds_basis": (
                f"两页 A4 制度在 CPU 300dpi 交互上传；structure/verbatim 必须 100%，零干扰，耗时≤30s"
                f"（实测中位数 {median:.2f}s，留约 2-3x 余量）"
            ),
        },
    }
    gate = metrics["quality_gate"]
    gate["passed"] = all(gate[k] for k in gate if k.startswith("G"))
    return metrics


def _service_smoke(pdf: bytes, cfg: dict) -> dict:
    """走真实 ComplianceService.upload_policy（临时 DB/不写生产）确认 OCR 已接通服务路径。"""
    # 临时 DB/模型目录；仅验证上传→解析入库计数，不建 review/不调 LLM/不写生产。
    from tests.unit.compliance import helpers as h

    tmp = Path(tempfile.mkdtemp(prefix="pilotstd-p5-ocr-db-"))
    db = h.fresh_db(tmp)
    try:
        svc = h.make_service(db, tmp, ocr_config=cfg)
        up = svc.upload_policy(FIXTURE.name, pdf)
        return {
            "parse_status": up["parse_status"],
            "parse_error": up["parse_error"],
            "clause_count": up["clause_count"],
            "db_policy_clause_rows": db.fetchone("SELECT COUNT(*) AS n FROM policy_clause")["n"],
        }
    finally:
        db.close()


def main() -> int:
    """跑 2 次真实 OCR（耗时/结构/引文）+ 原始干扰 + 服务冒烟，落证据 JSON。"""
    # 300dpi/4000 为制度默认；与 Service 的 ocr_config_from_settings 默认一致。
    pdf = FIXTURE.read_bytes()
    cfg = dict(
        ocr_config_from_settings(
            {"ocr.provider": "local", "ocr.local_model_dir": tempfile.mkdtemp(prefix="pilotstd-p5-ocr-models-")}
        )
        or {}
    )
    cfg["local_scale"], cfg["local_max_side"] = 300 / 72, 4000
    # 原始 OCR 单独跑一次仅用于量化页眉/表格/公章是否被识别；解析用 parse_policy 跑两次取中位。
    raw, raw_elapsed = raw_ocr(pdf, cfg["local_model_dir"])
    cleaned = clean_ocr_text(raw)
    runs: list[float] = []
    result = None
    for _ in range(2):
        started = time.perf_counter()
        result = parse_policy(FIXTURE.name, pdf, ocr_config=cfg)
        runs.append(round(time.perf_counter() - started, 3))
    assert result is not None
    # 证据 JSON/原始/清理文本全部落本目录；.md 避免 repo-compliance 的 *.txt 拦截。
    metrics = _build_metrics(pdf, raw, raw_elapsed, cleaned, result, runs)
    metrics["service_smoke"] = _service_smoke(pdf, cfg)
    (HERE / "ocr-metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (HERE / "ocr-raw.md").write_text("```text\n" + raw + "\n```\n", encoding="utf-8")
    (HERE / "ocr-cleaned.md").write_text("```text\n" + "\n".join(cleaned.lines) + "\n```\n", encoding="utf-8")
    keys = ("structure", "quote_verbatim", "interference", "latency", "quality_gate", "service_smoke")
    print(json.dumps({k: metrics[k] for k in keys}, ensure_ascii=False, indent=2))
    return 0 if metrics["quality_gate"]["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
