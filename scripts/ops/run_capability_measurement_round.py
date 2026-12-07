#!/usr/bin/env python3
"""能力书「下一轮测量」全链路 runner：测量 → 转换 → upload → dry-run →（显式模式）apply。

## 为什么需要它（2026-12-07 起）

此前下一轮测量要人工串 4~5 条命令（`measure --live` → `convert` → `curl upload` →
`curl dry-run` → `curl apply`），时间戳/run_id/rounds 靠人抄，`apply` 前没有统一的
「确认」闸门。本脚本是**唯一入口**：把链路固定下来，并把审批边界写成三档：

| 档 | 参数 | 行为 |
|---|---|---|
| ① 自动 dry-run（默认） | 不传 `--apply` | 测量（若 `--live`）/验证 raw → 转换 → upload → dry-run，**绝不 apply** |
| ② 人工 confirm | `--apply`（**不带** `--confirm`） | 打印"需人工确认"与下一步命令，**exit 2**；不存在静默 apply 路径 |
| ③ 自动 apply | `--apply --confirm` | 复用同一 dry-run 的 `plan_token` 调 apply；成功后查
`/api/health` 校验 `book_version` |

`--dry-run-only` 是显式写法（= 默认档），与 `--apply` 互斥。

## 安全 / 数据边界

- **默认零写回**：不传 `--apply` 时只做 upload（append-only 实测证据）+ dry-run（只读）；
- **admin 凭证只从环境变量读取**（`PILOTSTD_ADMIN_USER` / `PILOTSTD_ADMIN_PASSWORD`），
  **不回显、不落盘、不写日志**；登录失败只报 HTTP 状态码；
- upload 走 `POST /api/maintenance/uploads/{run_id}`（admin + CSRF，同名同 hash 幂等 /
  不同 hash 409）；apply 走 `POST /api/maintenance/ops/capability_book_apply/apply`
  （op 负责文件备份、失败回滚、域审计、热加载）；
- 不写生产库、不重启服务、不改 schema；产物（转换 JSON）默认写
  `pilotstd/data/capability_measurements/<run_id>.json`（可用 `--output-dir` 覆盖）。

## 用法（下一轮一条命令）

```bash
# 默认档（人工先审 dry-run）
PILOTSTD_ADMIN_USER=admin PILOTSTD_ADMIN_PASSWORD=*** \
python scripts/ops/run_capability_measurement_round.py \
  --base-url http://127.0.0.1:8000 \
  --live --sites all --run-id r3-20261208-093000 \
  --pair-with r1b-20261207-121024 \
  --artifact-dir C:/Temp

# 批准后第二遍：同样的输入 + --apply --confirm（apply 由 op 备份/回滚/审计）
... --apply --confirm
```

`--raw <已有 raw JSON>` 可跳过测量（重放/补跑）：与 `--live` 二选一。
`--pair-with` 是**较早一轮**的 run_id（op 要求两轮间隔 ≥ 6h，顺序反了会 422
`rounds_order_invalid`，不猜）。

退出码：0 = 链路成功（默认档含 dry-run 成功；apply 档含 health 校验通过）；
1 = 链路失败（HTTP/数据/health 不一致）；2 = 参数/环境不可用（缺凭证、模式互斥等）。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Protocol

ROOT = Path(__file__).resolve().parents[2]
OPS_DIR = Path(__file__).resolve().parent
#: 默认转换产物目录（与 convert 脚本一致：随镜像发布并提交仓库）
DEFAULT_OUTPUT_DIR = ROOT / "pilotstd" / "data" / "capability_measurements"
#: `run_id` 白名单（与 upload 接口/convert 脚本同一契约）
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
UPLOAD_PATH = "/api/maintenance/uploads/{run_id}"
DRY_RUN_PATH = "/api/maintenance/ops/capability_book_apply/dry-run"
APPLY_PATH = "/api/maintenance/ops/capability_book_apply/apply"
HEALTH_PATH = "/api/health"
#: admin 凭证环境变量（只读；绝不打印）
ENV_ADMIN_USER = "PILOTSTD_ADMIN_USER"
ENV_ADMIN_PASSWORD = "PILOTSTD_ADMIN_PASSWORD"
#: 显式 dry-run 模式参数名（= 默认档，供文档/脚本自解释）
MODE_DRY_RUN_ONLY = "--dry-run-only"


class ChainError(RuntimeError):
    """链路失败（HTTP 非 2xx / 数据不一致）：CLI exit 1。"""


class UsageError(RuntimeError):
    """参数/环境不可用：CLI exit 2（不调用任何写接口）。"""


class Transport(Protocol):
    """最小 HTTP 传输抽象（受控测试注入 FastAPI TestClient 适配器）。"""

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
        """发请求并返回 `(status_code, 已解析 JSON/文本)`。"""
        ...


def _require(condition: bool, message: str) -> None:
    """断言式前置检查：不满足即 `ChainError`（不静默跳过）。"""
    if not condition:
        raise ChainError(message)


def _load_module(name: str, path: Path) -> Any:
    """按文件路径加载 `scripts/ops/` 下的同目录脚本（scripts 不是包）。"""
    spec = importlib.util.spec_from_file_location(name, path)
    _require(spec is not None and spec.loader is not None, f"cannot load module from {path}")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


# ── ①② 测量与转换（本地文件操作，零网络）──────────────────────
def run_measurement(run_id: str, sites: list[str] | None, artifact_dir: Path) -> Path:
    """`--live`：调用实测脚本跑一轮并把 artifact（自带原生时间戳）写入 `artifact_dir`。"""
    measure = _load_module("_measure_adapter_capabilities", OPS_DIR / "measure_adapter_capabilities.py")
    selected = list(measure.SAMPLES) if not sites else sites
    unknown = [site for site in selected if site not in measure.SAMPLES]
    if unknown:
        raise UsageError(f"unknown sites for measurement: {unknown}")
    artifact_dir.mkdir(parents=True, exist_ok=True)
    target = measure.artifact_path("adapter_capability", run_id, directory=artifact_dir)
    measure.run_live(selected, target)
    return target


def convert_raw(raw_path: Path, run_id: str, output_dir: Path, *, force: bool = False) -> tuple[Path, dict[str, Any]]:
    """把 DSH raw 转成能力书程序契约 JSON，返回 `(输出路径, payload)`（原生时间戳优先）。"""
    converter = _load_module("_convert_capability_measurements", OPS_DIR / "convert_capability_measurements.py")
    if not raw_path.is_file():
        raise UsageError(f"raw artifact not found: {raw_path}")
    try:
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ChainError(f"raw artifact is not readable JSON: {exc}") from exc
    try:
        started_at, finished_at, inferred, source = converter.resolve_timestamps(raw, raw_path, None)
        payload = converter.convert(
            raw, run_id, started_at, finished_at, inferred=inferred, timestamp_source=source
        )
        output = output_dir / f"{run_id}.json"
        converter.write_output(output, payload, force=force)
    except converter.ConversionError as exc:
        raise ChainError(f"conversion failed: {exc}") from exc
    return output, payload


# ── ③④⑤ upload / dry-run / apply（HTTP）───────────────────────
def _call(transport: Transport, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
    """发一次请求；非 2xx 统一转 `ChainError`（带状态码与服务端 detail，不吞）。"""
    status, body = transport.request(method, path, payload)
    if not 200 <= status < 300:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        raise ChainError(f"{method} {path} -> HTTP {status}: {detail}")
    return body


def upload_round(transport: Transport, run_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """上报一轮实测 JSON（admin + CSRF；同名同 hash 幂等，不同 hash 409）。"""
    body = _call(transport, "POST", UPLOAD_PATH.format(run_id=run_id), payload)
    _require(isinstance(body, dict), f"upload response is not a mapping: {body!r}")
    return body


def dry_run(transport: Transport, rounds: list[str]) -> dict[str, Any]:
    """执行只读 dry-run，返回计划（含 `plan_token`/`plan_hash`/`sites_changed`/diff）。"""
    body = _call(transport, "POST", DRY_RUN_PATH, {"rounds": rounds})
    _require(isinstance(body, dict) and body.get("plan_token"), "dry-run response missing plan_token")
    return body


def apply_plan(transport: Transport, plan_token: str) -> dict[str, Any]:
    """用 dry-run 的令牌执行 apply（op 负责备份/回滚/审计/热加载）。"""
    body = _call(transport, "POST", APPLY_PATH, {"plan_token": plan_token, "confirm": True})
    _require(isinstance(body, dict), f"apply response is not a mapping: {body!r}")
    return body


def read_health(transport: Transport) -> dict[str, Any]:
    """读取 `/api/health` 的能力书快照（apply 后核对 `book_version` 可查）。"""
    status, body = transport.request("GET", HEALTH_PATH)
    if not 200 <= status < 300:
        raise ChainError(f"GET {HEALTH_PATH} -> HTTP {status}: {body}")
    _require(isinstance(body, dict), f"health response is not a mapping: {body!r}")
    return body


def verify_health_book_changed(transport: Transport, before_version: str | None) -> dict[str, Any]:
    """apply 后核对 health 的 `capability_book.version` 确实变化（热加载/卷生效的独立证据）。

    注意：`POST .../apply` 的公开响应模型（`MaintenanceApplyResponse`）**不含**
    `book_version_before/after`，因此不能从 apply 响应取新版本；唯一可信证据是
    apply 后重新 `GET /api/health`。版本未变化即失败（不允许把"接口 200"当成功）。
    """
    health = read_health(transport)
    snapshot = health.get("capability_book") if isinstance(health, dict) else None
    actual = snapshot.get("version") if isinstance(snapshot, dict) else None
    _require(
        isinstance(actual, str) and actual != before_version,
        f"apply 后 health capability_book.version={actual!r} 未变化（before={before_version!r}），写回未生效",
    )
    return health


# ── 链路编排 ─────────────────────────────────────────────────
def _plan_summary(plan: dict[str, Any]) -> dict[str, Any]:
    """dry-run 计划的人类可读摘要（不含完整 diff，避免刷屏；token 保留供人工档使用）。"""
    return {
        "plan_hash": plan.get("plan_hash"),
        "plan_token": plan.get("plan_token"),
        "sites_changed": plan.get("sites_changed"),
        "sites_unchanged": plan.get("sites_unchanged"),
        "unstable": plan.get("unstable"),
        "missing": plan.get("missing"),
        "unknown": plan.get("unknown"),
        "rounds": plan.get("rounds"),
        "diff": plan.get("diff", [])[:20],
    }


def run_chain(
    transport: Transport,
    *,
    run_id: str,
    pair_with: str,
    raw_path: Path | None = None,
    live: bool = False,
    sites: list[str] | None = None,
    output_dir: Path | None = None,
    artifact_dir: Path | None = None,
    force: bool = False,
    apply: bool = False,
    confirm: bool = False,
) -> dict[str, Any]:
    """执行全链路并返回结构化结果；`apply=False`（默认）绝不调用 apply 接口。"""
    _require(RUN_ID_RE.match(run_id) is not None and ".." not in run_id, f"invalid run_id: {run_id!r}")
    _require(RUN_ID_RE.match(pair_with) is not None and ".." not in pair_with, f"invalid pair_with: {pair_with!r}")
    _require(live != (raw_path is not None), "exactly one of live/raw_path must be provided")
    if apply and not confirm:
        raise UsageError("--apply requires --confirm（人工确认档：先看 dry-run 再带 --apply --confirm 重跑）")

    result: dict[str, Any] = {"run_id": run_id, "pair_with": pair_with, "applied": False, "already_clean": False}
    if live:
        raw_path = run_measurement(run_id, sites, artifact_dir or Path(tempfile.gettempdir()))
        result["raw_path"] = str(raw_path)
    _require(raw_path is not None, "raw_path is required when live=False")
    output, payload = convert_raw(raw_path, run_id, output_dir or DEFAULT_OUTPUT_DIR, force=force)
    result["measurement_path"] = str(output)

    result["upload"] = upload_round(transport, run_id, payload)
    plan = dry_run(transport, [pair_with, run_id])
    result["dry_run"] = _plan_summary(plan)
    if not apply:
        result["mode"] = "dry_run_only"
        return result

    if int(plan.get("sites_changed") or 0) == 0:
        # 无变化：不消费令牌、不调用 apply（apply 只会返回 already_clean；避免无意义写路径）。
        result.update(mode="apply", already_clean=True, health=read_health(transport))
        return result

    before_health = read_health(transport)
    snapshot = before_health.get("capability_book") if isinstance(before_health, dict) else None
    before_version = snapshot.get("version") if isinstance(snapshot, dict) else None
    result["health_before"] = before_health
    applied = apply_plan(transport, str(plan["plan_token"]))
    result["apply"] = applied
    result["applied"] = bool(applied.get("applied"))
    _require(result["applied"] is True, f"apply returned applied=false: {applied}")
    result["health"] = verify_health_book_changed(transport, before_version)
    expected = applied.get("book_version_after")
    if isinstance(expected, str) and expected:
        # 直接调用 op（不经 API 响应模型）时可交叉校验具体版本号。
        _require(
            result["health"]["capability_book"]["version"] == expected,
            f"health version != book_version_after={expected!r}",
        )
    result["mode"] = "apply"
    return result


# ── CLI（凭证 / 传输）─────────────────────────────────────────
class RequestsTransport:
    """`requests.Session` 传输（Cookie 会话 + CSRF Header 由 `_login_session` 装好）。"""

    def __init__(self, session: Any, base_url: str, timeout: float = 30.0) -> None:
        self.session = session
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
        """转发到真实服务；非 JSON 响应按文本返回（由调用方统一判错）。"""
        response = self.session.request(method, self.base_url + path, json=payload, timeout=self.timeout)
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, {"text": response.text[:500]}


def _login_session(base_url: str, timeout: float = 30.0) -> Any:
    """用环境变量里的 admin 用户名/密码登录，返回带 Cookie + `X-CSRF-Token` 的 Session。

    **凭证不回显**：用户名/密码只进请求体；失败只报 HTTP 状态码（不打印响应体）。
    """
    username = os.environ.get(ENV_ADMIN_USER, "")
    password = os.environ.get(ENV_ADMIN_PASSWORD, "")
    if not username or not password:
        raise UsageError(f"set {ENV_ADMIN_USER} and {ENV_ADMIN_PASSWORD} in the environment first")
    import requests

    session = requests.Session()
    response = session.post(
        base_url.rstrip("/") + "/api/login",
        data={"username": username, "password": password},
        timeout=timeout,
    )
    if response.status_code != 200:
        raise UsageError(f"admin login failed: HTTP {response.status_code}")
    csrf = session.cookies.get("csrf_token")
    if not csrf:
        raise UsageError("admin login succeeded but csrf_token cookie missing")
    session.headers["X-CSRF-Token"] = csrf
    return session


def _build_parser() -> argparse.ArgumentParser:
    """CLI 参数（默认档 = 自动 dry-run；`--apply` 必须配 `--confirm`）。"""
    parser = argparse.ArgumentParser(description="能力书下一轮测量全链路（默认只 dry-run，不静默 apply）")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="PilotStd 服务地址")
    parser.add_argument("--run-id", required=True, help="本轮 run_id（[A-Za-z0-9._-]，作为 upload 文件名）")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--raw", type=Path, default=None, help="已有 DSH raw JSON（跳过测量）")
    source.add_argument("--live", action="store_true", help="真跑适配器测量（联网）")
    parser.add_argument("--sites", default="all", help="--live 时逗号分隔站点名，默认 all")
    parser.add_argument("--pair-with", required=True, help="较早一轮 run_id（op 要求两轮间隔 ≥6h）")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="转换产物目录")
    parser.add_argument(
        "--artifact-dir", type=Path, default=Path(tempfile.gettempdir()), help="--live 的 raw artifact 目录"
    )
    parser.add_argument("--force", action="store_true", help="转换输出已存在且内容不同时允许覆盖")
    parser.add_argument("--apply", action="store_true", help="执行写回（必须同时 --confirm）")
    parser.add_argument("--confirm", action="store_true", help="人工确认（仅与 --apply 连用）")
    parser.add_argument(MODE_DRY_RUN_ONLY, action="store_true", help="显式默认档：只 dry-run（与 --apply 互斥）")
    parser.add_argument("--timeout", type=float, default=30.0, help="HTTP 超时秒数")
    return parser


def _parse_sites(raw: str) -> list[str] | None:
    """解析 `--sites`：`all` → None（全站）；否则逗号分隔并去空。"""
    value = str(raw or "").strip()
    if not value or value.lower() == "all":
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def _validate_args(args: argparse.Namespace) -> None:
    """参数互斥/确认边界（UsageError → exit 2，绝不半途调用写接口）。"""
    if not RUN_ID_RE.match(str(args.run_id).strip()) or ".." in str(args.run_id):
        raise UsageError(f"invalid --run-id: {args.run_id!r}")
    if args.apply and not args.confirm:
        raise UsageError("--apply requires --confirm（人工确认档：先 dry-run，再带 --apply --confirm 重跑）")
    if args.confirm and not args.apply:
        raise UsageError("--confirm is only meaningful with --apply")
    if args.dry_run_only and args.apply:
        raise UsageError(f"{MODE_DRY_RUN_ONLY} and --apply are mutually exclusive")


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：参数校验 → 登录 → 全链路 → 打印 JSON 结果（失败返回 1/2）。"""
    args = _build_parser().parse_args(argv)
    try:
        _validate_args(args)
        session = _login_session(args.base_url, args.timeout)
        result = run_chain(
            RequestsTransport(session, args.base_url, args.timeout),
            run_id=str(args.run_id).strip(),
            pair_with=str(args.pair_with).strip(),
            raw_path=args.raw,
            live=bool(args.live),
            sites=_parse_sites(args.sites),
            output_dir=args.output_dir,
            artifact_dir=args.artifact_dir,
            force=bool(args.force),
            apply=bool(args.apply),
            confirm=bool(args.confirm),
        )
    except UsageError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 2
    except ChainError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
