# 模块：容器/API/健康检查端点
# 无鉴权（仅生产环境限制内网），用于部署后快速验证核心服务可用性
import ipaddress
import logging
import os
import re
import shutil
from datetime import date, datetime
from pathlib import Path

import yaml  # type: ignore[import-untyped]  # PyYAML 无类型存根，项目未引入 types-PyYAML
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

router = APIRouter()
logger = logging.getLogger(__name__)

#: book_version 形态（`YYYYMMDD.N`；与 check_site_capabilities / bootstrap_capabilities 同一契约）
_BOOK_VERSION_RE = re.compile(r"^(\d{8})\.(\d+)$")
#: 能力书默认位置：项目根 config/（Docker 挂载卷）与镜像 defaults（/app/config-defaults/）
_PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 允许的私有网络段（RFC1918 + 回环地址）
_PRIVATE_NETWORKS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
]

# 数据目录磁盘剩余低于 500MB 时 _check_disk 返回 ok=False，整体健康变 degraded/207，并在 checks.disk
# 暴露阈值供外部监控告警。
# 留出余量避免盘满导致 SQLite/日志写入失败；500MB 的取值依据待作者确认。
DISK_THRESHOLD_MB = 500.0
# 调度器 heartbeat_at 距今超过 180 秒（或缺失/不可解析）即判后台任务假死，健康变 degraded/207。
# 调度器每 30 秒写一次心跳，180 秒容忍数次写失败；为何取 180 而非其他值待作者确认。
SCHEDULER_TIMEOUT_SECONDS = 180.0
#: 能力书陈旧阈值（天）：30 = 主控 2026-12-07 拍板；依据与口径见
#: `docs/ops/capability-measurements.md`「能力书陈旧告警」——能力书是路由事实源，
#: 月度未刷新「版本/测量证据」即可能反爬/命中率漂移。
CAPABILITY_STALE_DAYS = 30


def _is_private_ip(ip_str: str) -> bool | None:
    """检查 IP 是否在 RFC1918 或 loopback 段内。

    Returns:
        True / False；IP 无法解析时返回 **None（第三态 unknown）**——调用方不得把它
        当作「公网」处理（U-3/U-4 批 2a：非法 IP 原被静默当成公网）。
    """
    try:
        ip = ipaddress.ip_address(ip_str)
        return any(ip in net for net in _PRIVATE_NETWORKS)
    except ValueError:
        # i18n-allow: 内部运维日志
        logger.warning("IP 格式非法，健康检查来源判定为 unknown: %s", ip_str)
        return None


def _check_database_read(mgr) -> bool:
    """数据库读连通性：SELECT 1。"""
    try:
        result = mgr.db.fetchone("SELECT 1 AS ok")
        return result is not None and result.get("ok") == 1
    except Exception:
        logger.warning("健康检查: 数据库读取不可用", exc_info=True)
        return False


def _check_database_write(mgr) -> bool:
    """数据库写连通性：TEMP 表写入/删除（不触碰业务表）。"""
    try:
        mgr.db.execute("CREATE TEMP TABLE IF NOT EXISTS _health_probe (x INTEGER)")
        mgr.db.execute("INSERT INTO _health_probe (x) VALUES (1)")
        mgr.db.execute("DELETE FROM _health_probe")
        return True
    except Exception:
        # i18n-allow: 内部日志
        logger.warning("健康检查: 数据库写入不可用", exc_info=True)
        return False


def _check_monitor_service(mgr) -> bool:
    """检查 monitor_service 是否已初始化。"""
    return hasattr(mgr, "monitor_service") and mgr.monitor_service is not None


def _check_parser(mgr) -> bool:
    """检查 parser 是否已初始化。"""
    return hasattr(mgr, "parser") and mgr.parser is not None


def _get_schema_version(mgr) -> int:
    """读取当前库 schema 版本；用于部署后确认迁移是否真的执行。"""
    try:
        return int(mgr.db.schema_version)
    except Exception:
        # i18n-allow: 内部日志；读失败不应让健康检查整体 500
        logger.warning("健康检查: schema 版本读取失败", exc_info=True)
        return 0


def _check_disk(mgr) -> dict:
    """数据目录磁盘余量；低于 500MB 视为 degraded。"""
    data_dir = os.path.dirname(os.path.abspath(mgr.db.path))
    try:
        usage = shutil.disk_usage(data_dir)
        free_mb = round(usage.free / (1024 * 1024), 1)
        return {"free_mb": free_mb, "threshold_mb": DISK_THRESHOLD_MB, "ok": free_mb >= DISK_THRESHOLD_MB}
    except OSError:
        # i18n-allow: 内部日志
        logger.warning("健康检查: 磁盘余量读取失败", exc_info=True)
        return {"free_mb": 0.0, "threshold_mb": DISK_THRESHOLD_MB, "ok": False}


def _check_scheduler(mgr) -> dict:
    """scheduler_lock 心跳；缺失或超过 180s 未更新视为后台任务假死。"""
    try:
        row = mgr.db.fetchone("SELECT heartbeat_at FROM scheduler_lock WHERE id=1")
        if not row or not row.get("heartbeat_at"):
            return {"heartbeat_at": None, "age_seconds": None, "ok": False}
        from pilotstd.core.time_utils import now, parse_iso

        hb = parse_iso(str(row["heartbeat_at"]))
        age = (now() - hb).total_seconds() if hb else None
        return {
            "heartbeat_at": str(row["heartbeat_at"]),
            "age_seconds": round(age, 1) if age is not None else None,
            "ok": age is not None and age <= SCHEDULER_TIMEOUT_SECONDS,
        }
    except Exception:
        # i18n-allow: 内部日志
        logger.warning("健康检查: 调度器心跳读取失败", exc_info=True)
        return {"heartbeat_at": None, "age_seconds": None, "ok": False}


def _capability_book_paths() -> tuple[Path, Path]:
    """返回 (卷路径, 镜像路径)；环境变量覆盖用于受控测试/排障（默认 Docker 语义）。"""
    volume = Path(os.getenv("CAPABILITY_VOLUME_PATH", str(_PROJECT_ROOT / "config" / "site_capabilities.yaml")))
    image = Path(
        os.getenv("CAPABILITY_IMAGE_PATH", str(_PROJECT_ROOT / "config-defaults" / "site_capabilities.yaml"))
    )
    return volume, image


def _is_valid_book_version(raw: str) -> bool:
    """`YYYYMMDD.N` 且日期真实存在、N≥1（非法值只标注，不影响服务可用性）。"""
    match = _BOOK_VERSION_RE.match(raw.strip())
    if not match:
        return False
    try:
        date(int(match.group(1)[:4]), int(match.group(1)[4:6]), int(match.group(1)[6:]))
    except ValueError:
        # i18n-allow: 内部运维日志；非法日期只标注 valid=false，不抛给健康检查
        logger.warning("能力书 book_version 日期非法: %s", raw)
        return False
    return int(match.group(2)) >= 1


def _read_capability_book_payload(path: Path) -> tuple[bool, dict | None]:
    """读取能力书 YAML：返回 (文件可解析为映射, payload)；失败返回 (False, None)。"""
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return False, None
    if not isinstance(payload, dict):
        return False, None
    return True, payload


def _parse_measured_date(value: object) -> date | None:
    """把 `status.measured_at` 解析为日期（兼容 YAML 原生 date/datetime 与 ISO 字符串）。"""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            # i18n-allow: 内部运维日志；非法测量日期不参与陈旧判定，不阻断健康检查
            logger.info("能力书 measured_at 非法（忽略该站点）: %r", value)
    return None


def _latest_measured_at(payload: dict) -> str | None:
    """能力书 `sites[].status.measured_at` 中**最新**的 ISO 日期；无合法值返回 None。"""
    latest: date | None = None
    sites = payload.get("sites")
    if not isinstance(sites, list):
        return None
    for entry in sites:
        if not isinstance(entry, dict):
            continue
        status = entry.get("status")
        if not isinstance(status, dict):
            continue
        parsed = _parse_measured_date(status.get("measured_at"))
        if parsed is not None and (latest is None or parsed > latest):
            latest = parsed
    return latest.isoformat() if latest is not None else None


def _book_version_date(raw: object) -> date | None:
    """从 `book_version`（`YYYYMMDD.N`）取日期；格式/日期非法返回 None。"""
    if not isinstance(raw, str):
        return None
    match = _BOOK_VERSION_RE.match(raw.strip())
    if not match:
        return None
    try:
        return date(int(match.group(1)[:4]), int(match.group(1)[4:6]), int(match.group(1)[6:]))
    except ValueError:
        # i18n-allow: 内部运维日志；非法日期按缺失处理（不猜、不阻断健康检查）
        logger.warning("能力书 book_version 日期非法（按缺失处理）: %s", raw)
        return None


def _stale_annotation(payload: dict, book_version: object) -> dict:
    """能力书陈旧标注（只读）: `measured_at`/`age_days`/`stale`。

    口径（`docs/ops/capability-measurements.md` 写死）：取「`book_version` 日期」与
    「`sites[].status.measured_at` 最新日期」中**较旧者**为参照；`age_days` 为今天减参照
    （未来日期钳到 0）；`stale = age_days > CAPABILITY_STALE_DAYS`。两者都取不到 →
    `stale=null`（不可判定，不伪装成 false）。
    """
    measured_at = _latest_measured_at(payload)
    measured_day = date.fromisoformat(measured_at) if measured_at is not None else None
    candidates = [day for day in (_book_version_date(book_version), measured_day) if day is not None]
    # 两个日期都取不到时无法判定是否陈旧，返回 stale=None（未知）而不是 False/True；
    # 消费方据此不把它当健康新鲜或已过期告警。
    # 若伪报 False 会漏掉能力书过期告警，伪报 True 会误触降级。
    if not candidates:
        return {"measured_at": measured_at, "age_days": None, "stale": None}
    age_days = max(0, (date.today() - min(candidates)).days)
    return {"measured_at": measured_at, "age_days": age_days, "stale": age_days > CAPABILITY_STALE_DAYS}


def _check_capability_book() -> dict:
    """读能力书版本/陈旧度（卷优先、镜像回退；只读；任何异常都不抛给健康检查调用方）。"""
    volume, image = _capability_book_paths()
    for source, path in (("volume", volume), ("image", image)):
        if not path.is_file():
            continue
        parsed, payload = _read_capability_book_payload(path)
        if not parsed or payload is None:
            continue  # 文件在但无法解析：尝试下一来源，不因坏文件让健康检查 500
        raw = payload.get("book_version")
        version = raw if isinstance(raw, str) else None
        return {
            "version": version,
            "source": source,
            "valid": _is_valid_book_version(version) if version is not None else False,
            **_stale_annotation(payload, version),
        }
    # 两处都不可解析：仍如实标注「找到了哪个来源的文件」，不误报 none
    empty = {"measured_at": None, "age_days": None, "stale": None}
    for source, path in (("volume", volume), ("image", image)):
        if path.is_file():
            return {"version": None, "source": source, "valid": False, **empty}
    return {"version": None, "source": "none", "valid": False, **empty}



class HealthServices(BaseModel):
    """兼容旧字段：数据库、监控服务、解析器可用性。"""

    database: bool
    monitor_service: bool
    parser: bool


class HealthDisk(BaseModel):
    """数据目录磁盘余量。"""

    free_mb: float
    threshold_mb: float
    ok: bool


class HealthScheduler(BaseModel):
    """调度器心跳。"""

    heartbeat_at: str | None
    age_seconds: float | None
    ok: bool


class HealthDatabase(BaseModel):
    """数据库读/写连通性。"""

    read: bool
    write: bool


class HealthCapabilityBook(BaseModel):
    """能力书只读字段：版本/来源/陈旧告警（不写库、不阻塞健康检查）。

    `source`：`volume`（挂载卷 `/app/config/`）、`image`（镜像 defaults
    `/app/config-defaults/`）、`none`（两处都没有）。`version` 为原始
    `book_version` 字符串（缺失/非字符串为 null）；`valid` 标注格式/日期是否合法。

    陈旧告警（2026-12-07 起，只读）：`measured_at` = `sites[].status.measured_at` 最新日期；
    `age_days` = 今天减「`book_version` 日期与 `measured_at` 中较旧者」的天数；
    `stale = age_days > 30`（阈值常量 `CAPABILITY_STALE_DAYS`）。两者都取不到 →
    `stale/age_days` 为 null（不可判定）。不改变 HTTP 状态码。
    """

    version: str | None = None
    source: str = "none"
    valid: bool = False
    measured_at: str | None = None
    age_days: int | None = None
    stale: bool | None = None


class HealthChecks(BaseModel):
    """真实健康指标集合。"""

    disk: HealthDisk
    scheduler: HealthScheduler
    database_rw: HealthDatabase


class HealthCheckResponse(BaseModel):
    """健康检查响应。"""

    status: str
    timestamp: str
    version: str
    schema_version: int
    services: HealthServices
    checks: HealthChecks
    capability_book: HealthCapabilityBook


@router.get("/api/health", response_model=HealthCheckResponse)
def health_check(request: Request):
    """健康检查：数据库读写、磁盘余量、调度器心跳、能力书版本/来源（只读）。

    状态码：200=ok，207=degraded（磁盘/心跳异常但服务可用），500=down（数据库不可读写）。
    能力书字段（v0.272.0）：`{"version": str|null, "source": "volume"|"image"|"none", "valid": bool}`，
    读卷优先、卷无则镜像；版本非法如实标注，读取失败不阻塞健康检查。
    能力书陈旧告警（2026-12-07 起，只读附加）：`measured_at`/`age_days`/`stale`，
    30 天阈值与「较旧者」口径见 `docs/ops/capability-measurements.md`；**不改变状态码**。
    """
    from ..manager import get_manager

    env = os.getenv("ENV", "development")
    if env == "production":
        client_host = request.client.host if request.client else "unknown"
        is_private = _is_private_ip(client_host)
        if is_private is None:
            # fail-safe：IP 解析失败（unknown）按「非内部 IP」拒绝，绝不因解析不了而放行
            # i18n-allow: 内部运维日志
            logger.warning("客户端 IP 格式非法，按非内部 IP 处理（拒绝）: %s", client_host)
            raise HTTPException(status_code=403, detail="Forbidden")
        if is_private is False:
            raise HTTPException(status_code=403, detail="Forbidden")

    mgr = get_manager()
    db_read = _check_database_read(mgr)
    db_write = _check_database_write(mgr)
    schema_version = _get_schema_version(mgr)
    disk = _check_disk(mgr)
    scheduler = _check_scheduler(mgr)
    try:
        capability_book = _check_capability_book()
    except Exception:  # noqa: BLE001 - 健康检查不因只读附加字段失败而整体 500
        # i18n-allow: 内部运维日志
        logger.warning("健康检查: 能力书版本读取失败", exc_info=True)
        capability_book = {"version": None, "source": "none", "valid": False}

    services = {
        "database": db_read,
        "monitor_service": _check_monitor_service(mgr),
        "parser": _check_parser(mgr),
    }
    if not (db_read and db_write):
        status, code = "down", 500
    elif not (disk["ok"] and scheduler["ok"]):
        status, code = "degraded", 207
    elif capability_book.get("stale") is True:
        # #2：能力书 30 天未更新是**可告警的运维降级**（字段之外再给监控一个状态码信号）；
        # Docker healthcheck 只判 <400，207 不触发重启；外部监控可据此告警。
        status, code = "degraded", 207
    else:
        status, code = "ok", 200

    from pilotstd.core.time_utils import iso_now

    return JSONResponse(
        status_code=code,
        content={
            "status": status,
            "timestamp": iso_now(),
            "version": os.getenv("APP_VERSION", "unknown"),
            "schema_version": schema_version,
            "services": services,
            "checks": {"disk": disk, "scheduler": scheduler, "database_rw": {"read": db_read, "write": db_write}},
            "capability_book": capability_book,
        },
    )
