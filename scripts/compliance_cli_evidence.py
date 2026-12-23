"""P5 CLI 真实入口证据：临时 PathSet/临时 DB/seed 法规/配置 mock；不碰生产。"""

# 约定：仅证据夹具；不修改 CLI 服务/退出码语义，不写生产库。
# 约定：真实 main() 派发 + 临时 host_paths；输出只含报告/状态，不含密钥/内部路径。
# 约定：运行前把临时根设为当前进程唯一 host_paths，避免 CLI 读取默认数据目录。
# 约定：所有报告/状态 JSON 仅落临时根，证据文件由外层复制到 docs/audits/evidence。
# 约定：异常/退出码原样透传，不在证据脚本里改写业务结果。
from __future__ import annotations

import io
import json
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _prepare() -> Path:
    """配置临时 PathSet/config/DB + seed 法规，返回临时根。"""
    root = Path(tempfile.mkdtemp(prefix="pilotstd-p5-cli-"))
    from pilotstd.core.config.host_paths import PathSet, configure_static

    configure_static(
        PathSet(
            config_dir=str(root / "config"),
            data_dir=str(root / "data"),
            log_dir=str(root / "logs"),
            backup_dir=str(root / "backups"),
            model_dir=str(root / "models"),
            source="p5-cli-temp",
        )
    )
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "config.json").write_text(
        json.dumps(
            {
                "llm": {
                    "enabled": True,
                    "provider": "mock",
                    "base_url": "",
                    "model": "",
                    "api_key": "",
                    "temperature": 0,
                    "max_tokens": 64,
                    "max_calls_per_day": 100,
                    "max_tokens_per_day": 1000000,
                },
            }
        ),
        encoding="utf-8",
    )
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database
    from tests.unit.compliance import helpers as h

    db = Database(get_db_path())
    future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    h.seed_legal_basis(db, detail_until=future, list_until=future)
    db.close()
    return root


def _capture(argv: list[str]) -> tuple[int, str, str]:
    """以真实 CLI main() 派发 argv，捕获 stdout/stderr 与退出码。"""
    from pilotstd.cli.commands import main as cli_main

    sys.argv = argv
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli_main()
    return int(code), out.getvalue(), err.getvalue()


def main() -> int:
    """跑 review/report/status/annual-due 并写临时证据文件；不写生产。"""
    root = _prepare()
    scope = json.dumps({"industry": ["manufacturing"]})
    rc, raw, err = _capture(
        [
            "pilotstd",
            "compliance",
            "review",
            "--file",
            str(ROOT / "tests/fixtures/compliance/policies/sample_policy.docx"),
            "--title",
            "CLI evidence policy",
            "--scope-json",
            scope,
            "--format",
            "json",
        ]
    )
    (root / "cli-review.json").write_text(raw, encoding="utf-8")
    report = json.loads(raw)
    rid = report["review"]["id"]
    outputs: dict[str, object] = {"review_exit": rc, "review_id": rid, "root": str(root), "review_stderr": err[:200]}
    commands = {
        "report": ["pilotstd", "compliance", "report", "--review-id", str(rid), "--format", "json"],
        "status": ["pilotstd", "compliance", "status", "--format", "json"],
        "annual-due": ["pilotstd", "compliance", "annual-due", "--format", "json"],
    }
    for name, argv in commands.items():
        code, out, stderr = _capture(argv)
        (root / f"cli-{name}.json").write_text(out, encoding="utf-8")
        outputs[name] = {"exit": code, "stderr": stderr[:200]}
    text = "".join(
        (root / n).read_text(encoding="utf-8")
        for n in ("cli-review.json", "cli-report.json", "cli-status.json", "cli-annual-due.json")
    )
    outputs["contains_api_key"] = "api_key" in text
    outputs["contains_stored_path"] = "stored_path" in text
    print(json.dumps(outputs, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
