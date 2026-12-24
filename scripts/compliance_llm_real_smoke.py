"""P5/P3 真实 LLM 冒烟（准备）：临时库/合成制度/小额预算/调用留痕；默认不联网、不碰生产。"""

# 约定一：真实模式只发送合成 fixture；脚本不接受任意制度文件/文本参数，绝不发真实制度。
# 约定二：凭据只从进程环境读取（PILOTSTD_LLM_API_KEY/OPENAI_API_KEY）；不写配置、不打印、不落证据。
# 约定三：临时 PathSet/临时 DB/临时存储；不启动 app/调度/采集，不读写生产配置与数据库。
# 约定四：无凭据/缺配置时 run 模式直接 blocked（退出 2），绝不回退 mock 或伪造真实调用。
# 约定五：真实运行结果自动记录 llm_call_log 与预算；质量人工评只给模板，不自动判达标。

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse
from urllib.request import Request as UrlRequest
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
FIXTURE = ROOT / "tests" / "fixtures" / "compliance" / "policies" / "smoke_policy_synthetic.txt"
SCOPE: dict[str, Any] = {"industry": ["manufacturing"]}
KEY_ENV_NAMES = ("PILOTSTD_LLM_API_KEY", "OPENAI_API_KEY")
BASE_ENV = "LLM_SMOKE_BASE_URL"
MODEL_ENV = "LLM_SMOKE_MODEL"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
OLLAMA_TAGS_URL = "http://127.0.0.1:11434/api/tags"
LOG_COLUMNS = (
    "id",
    "review_id",
    "review_item_id",
    "attempt",
    "provider",
    "model",
    "cached",
    "input_tokens",
    "output_tokens",
    "usage_source",
    "latency_ms",
    "status",
    "error_code",
    "created_at",
)


def build_parser() -> argparse.ArgumentParser:
    """参数：三种模式；真实模式只允许 env/flags 提供端点与模型，不接受文件输入。"""
    parser = argparse.ArgumentParser(description="Compliance real-LLM smoke harness (synthetic-only, temp DB)")
    parser.add_argument("--mode", choices=("preflight", "mock_selfcheck", "run"), default="preflight")
    parser.add_argument("--base-url", default="", help=f"OpenAI-compatible base URL (or env {BASE_ENV})")
    parser.add_argument("--model", default="", help=f"Model name (or env {MODEL_ENV})")
    parser.add_argument("--probe-ollama", action="store_true", help="Only GET localhost:11434/api/tags; no policy sent")
    parser.add_argument("--max-calls", type=int, default=10, help="Small daily call budget (default 10)")
    parser.add_argument("--max-tokens-per-day", type=int, default=200000, help="Small daily token budget")
    parser.add_argument("--max-output-tokens", type=int, default=1024, help="Per-call max output tokens")
    parser.add_argument("--out", default="", help="Optional evidence JSON path (must not contain secrets)")
    return parser


def _credential_presence() -> bool:
    """只报告环境变量是否存在，绝不回显名字/值。"""
    for name in KEY_ENV_NAMES:
        if os.environ.get(name):
            return True
    return False


def _endpoint_info(base_url: str) -> dict[str, str]:
    """只输出 scheme/host/端口与类别，不把完整 URL 写进证据。"""
    parsed = urlparse(str(base_url or "").strip())
    host = parsed.hostname or ""
    kind = "local" if host in LOCAL_HOSTS else ("cloud" if host else "invalid")
    return {"kind": kind, "host": host, "port": str(parsed.port or "")}


def _probe_ollama() -> dict[str, Any]:
    """可选探测本地 Ollama：只 GET 模型列表，不发送任何制度/提示/密钥。"""
    try:
        with urlopen(UrlRequest(OLLAMA_TAGS_URL, method="GET"), timeout=2) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        models = [str(m.get("name", "")) for m in payload.get("models", []) if isinstance(m, dict)]
        return {"reachable": True, "models": [m for m in models if m]}
    # 本地未启动/超时均只是探测结果，不视为脚本错误。
    except Exception as exc:  # noqa: BLE001 - probe is optional and non-fatal
        return {"reachable": False, "error_type": type(exc).__name__}


def _budget(args: argparse.Namespace) -> dict[str, int]:
    """预算上限；仅本次临时 DB 生效，不写任何生产/设置键。"""
    return {
        "max_calls_per_day": int(args.max_calls),
        "max_tokens_per_day": int(args.max_tokens_per_day),
        "max_output_tokens": int(args.max_output_tokens),
    }


def build_preflight(args: argparse.Namespace) -> dict[str, Any]:
    """纯配置/凭据就绪检查；默认不做任何网络请求。"""
    base_url = str(args.base_url or os.environ.get(BASE_ENV, "") or "").strip()
    model = str(args.model or os.environ.get(MODEL_ENV, "") or "").strip()
    endpoint = _endpoint_info(base_url)
    key_present = _credential_presence()
    missing: list[str] = []
    # 缺地址/模型无法构造真实请求，不能自动填默认地址或模型。
    if not base_url or endpoint["kind"] == "invalid":
        missing.append("base_url")
    if not model:
        missing.append("model")
    # 云端点必须有凭据；本机 Ollama 允许无 key（仍是同一条 openai_compatible 代码路径）。
    if endpoint["kind"] == "cloud" and not key_present:
        missing.append("credential")
    result: dict[str, Any] = {
        "mode": "preflight",
        "synthetic_only": True,
        "real_call": False,
        "no_network": not bool(args.probe_ollama),
        "endpoint": endpoint,
        "model": model,
        "credential_present": key_present,
        "credential_source": "env" if key_present else "",
        "budget": _budget(args),
        "missing": missing,
        "status": "ready" if not missing else "blocked",
        "next": "ready to run synthetic-only real smoke"
        if not missing
        else "waiting for user endpoint/model/credential",
    }
    # 仅显式 --probe-ollama 才访问本机；未就绪时给出可复制命令提示。
    if args.probe_ollama:
        result["ollama_probe"] = _probe_ollama()
        if result["ollama_probe"].get("reachable") and not model:
            result["next"] = "Ollama reachable; pass --model (or LLM_SMOKE_MODEL) to continue"
    return result


def _policy_bytes() -> bytes:
    """固定合成样例；不接受调用方传入任何其他制度文件。"""
    return FIXTURE.read_bytes()


def _configure_temp_env(args: argparse.Namespace, *, provider: str, base_url: str, model: str):
    """配置临时 PathSet/config.json；返回临时根、DB、ConfigManager；不启动 app/调度。"""
    from pilotstd.core.config.host_paths import PathSet, configure_static

    root = Path(tempfile.mkdtemp(prefix="pilotstd-llm-smoke-"))
    data = root / "data"
    data.mkdir(parents=True, exist_ok=True)
    configure_static(
        PathSet(
            config_dir=str(root / "config"),
            data_dir=str(data),
            log_dir=str(root / "logs"),
            backup_dir=str(root / "backups"),
            model_dir=str(root / "models"),
            source="llm-smoke-temp",
        )
    )
    (root / "config").mkdir(parents=True, exist_ok=True)
    cfg_payload = {
        "llm": {
            "enabled": True,
            "provider": provider,
            "base_url": base_url,
            "model": model,
            "api_key": "",
            "temperature": 0,
            "max_tokens": int(args.max_output_tokens),
            "max_calls_per_day": int(args.max_calls),
            "max_tokens_per_day": int(args.max_tokens_per_day),
        }
    }
    (root / "config" / "config.json").write_text(json.dumps(cfg_payload, ensure_ascii=False), encoding="utf-8")
    return root


@contextmanager
def _temp_runtime(
    args: argparse.Namespace, *, provider: str, base_url: str, model: str
) -> Iterator[tuple[Any, Any, Any]]:
    """临时 DB + 临时存储的服务上下文；结束时关闭 DB、恢复 host_paths、清理临时目录。"""
    import shutil

    from pilotstd.core.config import ConfigManager, get_db_path
    from pilotstd.core.config.host_paths import reset
    from pilotstd.core.db import Database

    root = _configure_temp_env(args, provider=provider, base_url=base_url, model=model)
    db = None
    try:
        cfg = ConfigManager()
        db = Database(get_db_path())
        yield root, db, cfg
    finally:
        # 临时库必须关闭后再清理；host_paths 恢复避免污染同进程后续运行（测试/工具）。
        if db is not None:
            db.close()
        reset()
        shutil.rmtree(root, ignore_errors=True)


def _seed_legal(db: Any) -> None:
    """seed 合成 L2 现行法规与未来见证；只用测试 helper 的合成数据，不采集、不落生产。"""
    from tests.unit.compliance import helpers as h

    future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    h.seed_legal_basis(db, detail_until=future, list_until=future)


def _quality_template(review_id: Any, findings: list[dict[str, Any]]) -> dict[str, Any]:
    """人工质量评模板；真实质量结论必须由人填写，脚本不自动判达标。"""
    return {
        "status": "pending",
        "reviewer": "",
        "reviewed_at": "",
        "sample": "synthetic fixture only (not a real policy)",
        "review_id": review_id,
        "finding_refs": [{"finding_id": f.get("finding_id"), "issue_type": f.get("issue_type")} for f in findings],
        "checks": {
            "verdict_accuracy": {"pass": None, "notes": ""},
            "quote_support": {"pass": None, "notes": ""},
            "unsupported_claims": {"pass": None, "notes": ""},
            "usefulness": {"pass": None, "notes": ""},
        },
        "overall": {"pass": None, "notes": ""},
        "gate": "manual quality review is pending; completed only means the flow finished",
    }


def _collect_evidence(report: dict[str, Any], db: Any) -> dict[str, Any]:
    """收集结构化校验/调用日志/预算；日志仅短元数据，不含 prompt/响应/密钥。"""
    cols = ",".join(LOG_COLUMNS)
    logs = [dict(row) for row in db.fetchall(f"SELECT {cols} FROM llm_call_log ORDER BY id")]
    budget = [
        dict(row)
        for row in db.fetchall(
            "SELECT day,scope,calls_used,tokens_used,updated_at FROM llm_daily_budget ORDER BY day,scope"
        )
    ]
    coverage = report.get("coverage", {})
    review = report.get("review", {})
    items = [
        {
            "item_id": it.get("item_id"),
            "state": it.get("state"),
            "verdict": it.get("verdict"),
            "error_code": it.get("error_code"),
        }
        for it in report.get("items", [])
    ]
    return {
        "review_id": review.get("id"),
        "review_status": review.get("status"),
        "completed": bool(review.get("completed")),
        "incomplete_reasons": review.get("incomplete_reasons", []),
        "structured_validation": {
            "coverage": {
                k: coverage.get(k)
                for k in (
                    "total_items",
                    "reviewed_ok",
                    "finding",
                    "unverifiable",
                    "invalid_output",
                    "failed",
                    "pending",
                    "terminal",
                )
            },
            "items": items,
            "call_statuses": [{"status": r.get("status"), "error_code": r.get("error_code")} for r in logs],
            "any_invalid_output": any(r.get("status") == "invalid_output" for r in logs),
        },
        "llm_call_log_rows": logs,
        "budget_usage": budget,
        "findings": [
            {
                "finding_id": f.get("finding_id"),
                "issue_type": f.get("issue_type"),
                "severity": f.get("severity"),
                # 仅合成制度/合成法规文本的审查输出；记录用于人工质量评，不含密钥/真实制度。
                "quote_policy": f.get("quote_policy"),
                "quote_legal": f.get("quote_legal"),
                "reason": f.get("reason"),
                "suggestion": f.get("suggestion"),
                "source_url": f.get("source_url"),
                "confidence_raw": f.get("confidence_raw"),
                "confidence_effective": f.get("confidence_effective"),
                "partial_coverage": f.get("partial_coverage"),
                "review_status": f.get("review_status"),
            }
            for f in report.get("findings", [])
        ],
        "quality": report.get("quality", {}),
        "manual_quality_review": _quality_template(review.get("id"), report.get("findings", [])),
    }


def _run_review(args: argparse.Namespace, *, provider: str, base_url: str = "", model: str = "") -> dict[str, Any]:
    """在临时环境跑一次合成制度审查，返回证据（不含任何密钥）。"""
    from pilotstd.compliance.service import ComplianceService
    from pilotstd.core.config import get_db_path

    policy = _policy_bytes()
    sha = hashlib.sha256(policy).hexdigest()
    with _temp_runtime(args, provider=provider, base_url=base_url, model=model) as (root, db, cfg):
        _seed_legal(db)
        storage_root = Path(get_db_path()).parent / "compliance"
        svc = ComplianceService(db, storage_root=str(storage_root), llm_config=cfg)
        # 标题/文件名明确标注合成；上传走真实 P4 parse_policy 路径（fixture 已是合法合成文本）。
        up = svc.upload_policy(FIXTURE.name, policy, title="LLM smoke synthetic policy (not a real policy)")
        rid = svc.start_review(up["policy_document_id"], SCOPE, trigger_type="manual", run=True)
        report = svc.get_report(rid)
        evidence = _collect_evidence(report, db)
    return {
        "synthetic_policy": {
            "fixture": str(FIXTURE.relative_to(ROOT)).replace("\\", "/"),
            "sha256": sha,
            "clause_count": up.get("clause_count"),
            "parse_status": up.get("parse_status"),
        },
        **evidence,
        "temporary_env": True,
        "production_writes": False,
        "scheduler_started": False,
    }


def _write_out(path: str, payload: dict[str, Any]) -> None:
    """可选落证据 JSON；父目录不存在时先建，内容仅来自本脚本安全字段。"""
    # 未传 --out 时只打印 stdout，不创建任何文件，避免默认在工作区/生产目录落盘。
    if not path:
        return
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """入口：preflight 缺凭据退出 2；mock 自检退出 0/1；run 缺凭据 2、未完成 2、完成 0。"""
    args = build_parser().parse_args(argv)
    # 预算必须为正；非法参数显式报错，避免空预算被误读为“已限制”。
    if min(args.max_calls, args.max_tokens_per_day, args.max_output_tokens) < 1:
        print("error: budget arguments must be positive integers", file=sys.stderr)
        return 1
    if args.mode == "preflight":
        out = build_preflight(args)
        code = 0 if out["status"] == "ready" else 2
    elif args.mode == "mock_selfcheck":
        run = _run_review(args, provider="mock")
        out = {
            "mode": "mock_selfcheck",
            "real_call": False,
            "provider": "mock",
            **run,
            "status": "completed" if run["completed"] else "incomplete",
        }
        code = 0 if run["completed"] else 1
    else:
        pre = build_preflight(args)
        if pre["status"] != "ready":
            out = {"mode": "run", "real_call": False, "no_network": True, **pre}
            out.update({"mode": "run", "status": "blocked", "requested_mode": "run"})
            code = 2
        else:
            base_url = str(args.base_url or os.environ.get(BASE_ENV, "") or "").strip()
            model = str(args.model or os.environ.get(MODEL_ENV, "") or "").strip()
            run = _run_review(args, provider="openai_compatible", base_url=base_url, model=model)
            out = {
                "mode": "run",
                "real_call": True,
                "provider": "openai_compatible",
                "endpoint": pre["endpoint"],
                "model": model,
                **run,
                "status": "completed" if run["completed"] else "incomplete",
            }
            code = 0 if run["completed"] else 2
    _write_out(args.out, out)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
