"""P5 真实浏览器 e2e 后端夹具：临时 PathSet/临时 DB/seed admin+法规/MockProvider；不接生产。"""

# 约定：仅本夹具注入动态 MockProvider/临时 control route；不改生产/P3/P4 语义源码。
# 约定：临时目录含 config/data/logs/backups；不写生产库/不联网采集；不外发密钥。
# 约定：真实 app 启动的既有调度仅跑在临时 DB；不注册任何 compliance 调度。
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_LLM_CONFIG = {
    "enabled": True,
    "provider": "mock",
    "base_url": "",
    "model": "",
    "api_key": "",
    "temperature": 0,
    "max_tokens": 64,
    "max_calls_per_day": 100,
    "max_tokens_per_day": 1000000,
}


def _prepare_env() -> tuple[Path, Path]:
    """配置临时 PathSet/config.json；返回临时根与 data 目录。"""
    root = Path(tempfile.mkdtemp(prefix="pilotstd-p5-e2e-"))
    data = root / "data"
    data.mkdir(parents=True, exist_ok=True)
    from pilotstd.core.config.host_paths import PathSet, configure_static

    configure_static(
        PathSet(
            config_dir=str(root / "config"),
            data_dir=str(data),
            log_dir=str(root / "logs"),
            backup_dir=str(root / "backups"),
            model_dir=str(root / "models"),
            source="p5-e2e-temp",
        )
    )
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "config.json").write_text(
        json.dumps(
            {
                "llm": _LLM_CONFIG,
                "legal": {"collector": {"enabled": False}},
                "tasks": {
                    "auto_scan": {"enabled": False},
                    "auto_announce": {"enabled": False},
                    "date_reminder": {"enabled": False},
                    "auto_health_check": {"enabled": False},
                    "auto_archive_retry": {"enabled": False},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return root, data


def _seed(db) -> None:
    """仅临时库 seed 未来见证的现行法规 + 测试账号；不写生产/日志。"""
    from docker.users import init_users_table
    from pilotstd.core.security import generate_salt, get_password_hash
    from tests.unit.compliance import helpers as h

    future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    h.seed_legal_basis(db, detail_until=future, list_until=future, coverage_annotation="partial_coverage_window")
    init_users_table()
    for username, password, role in (("admin", "Admin@123", "admin"), ("user", "User@123", "user")):
        db.execute(
            "INSERT INTO users (username,password_hash,salt,role) VALUES (?,?,?,?) "
            "ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash, "
            "salt=excluded.salt, role=excluded.role",
            (username, get_password_hash(password), generate_salt(), role),
        )


def _patch_e2e_llm() -> None:
    """仅 e2e 夹具把 mock 分支替换为动态 finding provider；disabled 仍走真实 disabled 路径。"""
    import pilotstd.compliance.service as comp_service_mod
    import pilotstd.llm.service as llm_service_mod

    real_llm = llm_service_mod.LlmService
    from tests.unit.compliance import helpers as h

    def _e2e_llm(database, cfg):
        # 仅 mock+enabled 分支注入，避免影响真实/disabled 配置语义。
        if isinstance(cfg, dict) and cfg.get("llm.enabled") and cfg.get("llm.provider") == "mock":
            return real_llm(database, cfg, provider=h.make_provider("potential_issue"))
        return real_llm(database, cfg)

    comp_service_mod.LlmService = _e2e_llm  # type: ignore[assignment]


def _make_service(db, data: Path, mode: str):
    """e2e 夹具：按 mode 构造 normal（动态 Mock findings）或 disabled 服务。"""
    from pilotstd.compliance.service import ComplianceService
    from pilotstd.llm.service import LlmService
    from tests.unit.compliance import helpers as h

    cfg = {
        "llm.enabled": mode == "normal",
        "llm.provider": "mock",
        "llm.base_url": "",
        "llm.model": "",
        "llm.api_key": "",
        "llm.temperature": 0,
        "llm.max_tokens": 64,
        "llm.max_calls_per_day": 100,
        "llm.max_tokens_per_day": 1000000,
    }
    provider = h.make_provider("potential_issue") if mode == "normal" else None
    llm = LlmService(db, cfg, provider=provider)
    return ComplianceService(db, storage_root=str(data / "compliance"), llm_service=llm, llm_config=cfg)


def main() -> None:
    """配置临时宿主路径后启动真实 docker.app:app（uvicorn 进程内 import）。"""
    root, data = _prepare_env()
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    db = Database(get_db_path())
    _seed(db)
    _patch_e2e_llm()
    import uvicorn

    from docker.app import app

    app.state.compliance_service = _make_service(db, data, "normal")

    async def _set_mode(request: Request):
        """仅 e2e 夹具：切换 normal/disabled 以便真实浏览器验证 incomplete 态。"""
        payload = await request.json() if request.method == "POST" else dict(request.query_params)
        mode = "disabled" if payload.get("mode") == "disabled" else "normal"
        app.state.compliance_service = _make_service(db, data, mode)
        return {"mode": mode}

    # 必须在 SPA catch-all 之前匹配；否则 /api/__e2e__ 会落到 SPA 404。
    app.add_api_route("/api/__e2e__/set-mode", _set_mode, methods=["GET", "POST"])
    app.router.routes.insert(0, app.router.routes.pop())
    port = int(os.environ.get("COMPLIANCE_E2E_PORT", "9031"))
    print(f"P5 e2e backend root={root} port={port}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
