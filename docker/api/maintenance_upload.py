# 模块：容器/接口—能力书实测 JSON 上传（管理员，受控写数据卷）
"""`POST /api/maintenance/uploads/{run_id}`：上报一轮能力实测 JSON 到数据卷。

## 为什么需要接口（2026-12-07 v0.272.0）

能力书回写 op（`capability_book_apply`）只认 `<data_dir>/capability_measurements/<run_id>.json`；
此前把实测文件放进生产数据卷只能 `docker cp`/NAS 手拷（无鉴权记录、无结构校验、可覆盖他人文件）。
本接口把「上传一轮实测」变成受控操作：admin + CSRF（`AuthMiddleware`）→ 结构校验
（复用 `pilotstd/monitor/capability_measurement.py` 的 normalize/load 校验）→ 原子写卷 → 审计。

## 契约

- **鉴权**：`@require_role("admin")`；写方法由既有 `AuthMiddleware` 校验 CSRF（`X-CSRF-Token`）；
- **`run_id` 白名单**：`[A-Za-z0-9._-]` 且不含 `..`（拒绝路径穿越；不做 URL 解码后二次拼接）；
- **body**：单轮 measurement JSON（`finished_at`/`generated_at` 之一或文件名时间、`sites` 映射/列表）；
  若 body 带 `run_id` 必须与路径一致（防文件名/内容错配）；
- **幂等/冲突**：同名文件已存在——内容 sha256 相同 → 200 `duplicate=true`（不重写）；
  hash 不同 → **409 `measurement_exists`**（绝不覆盖已有实测证据）；
- **落盘**：`<data_dir>/capability_measurements/<run_id>.json`（同目录 `.tmp` → `os.replace`，0644）；
- **审计**：动作 `CAPABILITY_MEASUREMENT_UPLOAD`（detail 只放 `run_id`/sha256/字节数/duplicate/from_ip）；
- **不新增表/迁移**：审计复用既有 `audit_logs`。

错误码：401/403（鉴权/CSRF）、413 `payload_too_large`、422 `run_id_invalid` /
`run_id_mismatch` / `measurement_invalid`、409 `measurement_exists`。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field

from pilotstd.core.audit import get_current_user_id as audit_actor_id
from pilotstd.core.audit import get_db_path
from pilotstd.core.db import Database
from pilotstd.core.notification.security_notifier import client_ip
from pilotstd.monitor import capability_measurement as measurement

from ..auth import require_role

logger = logging.getLogger(__name__)

router = APIRouter(tags=["maintenance"])

#: 路由/请求参数契约（与 bootstrap/健康检查同一白名单口径）
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
#: body 上限：单轮 24 站 JSON ≈ 34KB；2MB 足够且防内存放大
MAX_BODY_BYTES = 2 * 1024 * 1024
AUDIT_ACTION = "CAPABILITY_MEASUREMENT_UPLOAD"
FILE_MODE = 0o644


class MeasurementUploadResponse(BaseModel):
    """上传结果：是否落盘、是否重复、内容 hash 与最终路径。"""

    run_id: str
    written: bool
    duplicate: bool = False
    sha256: str
    path: str
    bytes: int = 0
    # i18n-allow: API 响应字段说明（内部契约，非 UI 文案）
    audit_log_id: int = Field(default=0, description="op 域审计 id；写审计失败为 0（不阻断主流程）")


def _http_error(status_code: int, code: str, detail: str) -> HTTPException:
    """统一错误体（code/message_key/detail，与维护 op 端点同口径供前端分支）。"""
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message_key": f"maintenance.error.{code}", "detail": detail},
    )


def validate_run_id(run_id: str) -> str:
    """校验 `run_id` 白名单并返回；非法 → 422 `run_id_invalid`。"""
    value = str(run_id or "").strip()
    # run_id 会直接拼成 capability_measurements 下的落盘文件名；限制字符集、200 字符并拒绝 '..'
    # 是防路径穿越与超长文件名的安全边界，非法直接 422。
    # 避免调用方借 run_id 把测量 JSON 写出目录或落到别的路径。
    if not value or len(value) > 200 or not RUN_ID_RE.match(value) or ".." in value:
        raise _http_error(422, "run_id_invalid", "run_id must match [A-Za-z0-9._-]+ and must not contain '..'")
    return value


def _write_audit(run_id: str, sha256: str, size: int, duplicate: bool, request: Request) -> int:
    """写上传审计并返回 `audit_logs.id`；失败只 warning（不吞已完成的落盘结果）。"""
    try:
        database = Database(get_db_path())
        try:
            cursor = database.execute(
                "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
                (
                    audit_actor_id(),
                    AUDIT_ACTION,
                    f"POST /api/maintenance/uploads/{run_id}",
                    json.dumps(
                        {
                            "run_id": run_id,
                            "sha256": sha256,
                            "bytes": size,
                            "duplicate": duplicate,
                            "from_ip": client_ip(request),
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
            return int(cursor.lastrowid or 0)
        finally:
            database.close()
    except Exception:  # noqa: BLE001 - 审计失败不掩盖上传结果（与 core.audit 同口径）
        logger.warning("capability measurement upload audit failed: run_id=%s", run_id, exc_info=True)
        return 0


def _parse_payload(run_id: str, raw: bytes) -> dict:
    """JSON 解析 + `run_id` 一致性校验；返回原始 payload（结构校验交给 measurement 模块）。"""
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _http_error(422, "measurement_invalid", f"body is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise _http_error(422, "measurement_invalid", "body root must be a mapping")
    body_run_id = payload.get("run_id")
    # 测量 JSON 按 URL 路径的 run_id 落盘并供能力书回写读取；body 自报另一个 run_id 就 422，防止把一次实测数据挂到别的
    # run_id 名下。
    # 路径是权威标识，body 的 run_id 可省略但不能与路径不一致。
    if body_run_id is not None and str(body_run_id) != run_id:
        raise _http_error(422, "run_id_mismatch", f"body run_id={body_run_id!r} != path run_id={run_id!r}")
    return payload


def _write_atomic(target: Path, data: bytes) -> None:
    """同目录 `.tmp` → fsync → `os.replace`；失败清理临时文件并抛 OSError。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    try:
        with open(temporary, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        os.chmod(target, FILE_MODE)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            logger.warning("upload temp file cleanup failed: %s", temporary.name)
        raise


@router.post("/api/maintenance/uploads/{run_id}", response_model=MeasurementUploadResponse)
@require_role("admin")
async def upload_capability_measurement(run_id: str, request: Request):
    """上传一轮能力实测 JSON（**仅管理员**，写操作 → 结构校验 + 原子写 + 审计）。

    `run_id` 命中白名单且 body 结构合法才落盘；同名同 hash 返回幂等成功（不重写），
    同名不同 hash 返回 409（既有实测证据不可覆盖）。`rounds`/`capability_book_apply` 的
    输入校验彻底复用 `capability_measurement.load_round_from_bytes`，不另写一套规则。
    """
    run_id = validate_run_id(run_id)
    raw = await request.body()
    # 统一 LF：Windows 客户端/编辑器可能带 CRLF，若不归一化会让「同一逻辑内容」在卷/镜像/重复
    # 上传之间 hash 不同，进而误报 measurement_conflict / 非幂等。本契约 JSON 无多行字符串。
    raw = raw.replace(b"\r\n", b"\n")
    if len(raw) > MAX_BODY_BYTES:
        raise _http_error(413, "payload_too_large", f"body exceeds {MAX_BODY_BYTES} bytes")
    _parse_payload(run_id, raw)  # JSON 解析 + run_id 一致性
    try:
        # 复用实测契约校验（计数/站点/时间）
        measurement.load_round_from_bytes(raw, run_id)
    except measurement.MeasurementError as exc:
        raise _http_error(422, exc.code, exc.detail) from exc
    digest = hashlib.sha256(raw).hexdigest()
    directory = measurement.measurements_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        target = (directory / f"{run_id}.json").resolve()
        # 即使 run_id 已过字符白名单，也把目标路径 resolve 后确认父目录正是 capability_measurements：
        # 防符号链接或今后正则放宽时仍把文件写到目录外。
        # 不一致按 run_id_invalid 422 拒绝。
        if target.parent != directory.resolve():
            raise _http_error(422, "run_id_invalid", "run_id escapes capability_measurements/")
        if target.is_file():
            existing = hashlib.sha256(target.read_bytes()).hexdigest()
            # 同一 run_id 的测量文件按不可变证据处理：内容哈希相同视为幂等重复上传（不重写），哈希不同则 409 拒绝覆盖。
            # 避免已发布能力书引用的实测结果被静默改写；要更正只能换 run_id 或人工处理。
            if existing != digest:
                raise _http_error(
                    409,
                    "measurement_exists",
                    f"measurement {run_id} already exists with different content (sha256 {existing[:12]})",
                )
            audit_id = _write_audit(run_id, digest, len(raw), True, request)
            return MeasurementUploadResponse(
                run_id=run_id,
                written=False,
                duplicate=True,
                sha256=digest,
                path=str(target),
                bytes=len(raw),
                audit_log_id=audit_id,
            )
        _write_atomic(target, raw)
    except HTTPException:
        raise
    except OSError as exc:
        raise _http_error(500, "upload_write_failed", f"cannot write {run_id}.json: {exc}") from exc
    audit_id = _write_audit(run_id, digest, len(raw), False, request)
    logger.info("capability measurement uploaded: run_id=%s sha256=%s", run_id, digest[:12])
    return MeasurementUploadResponse(
        run_id=run_id,
        written=True,
        duplicate=False,
        sha256=digest,
        path=str(target),
        bytes=len(raw),
        audit_log_id=audit_id,
    )


__all__ = ["AUDIT_ACTION", "MAX_BODY_BYTES", "MeasurementUploadResponse", "validate_run_id"]
