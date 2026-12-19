# 容器//脚本—系统管理接口（版本信息、自更新、重启、资源监控）
import json
import logging
import os
import subprocess
from contextlib import suppress
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from pilotstd import __version__
from pilotstd.core.time_utils import iso_now

from ..auth import require_role
from ..manager import get_manager_dep

router = APIRouter(prefix="/api/system", tags=["system"])

class ArchiveStatsResponse(BaseModel):
    """公告归档目录统计（只读）：按来源统计 HTML/附件数量与总体积。"""

    root: str
    exists: bool
    total_files: int
    total_bytes: int
    by_type: dict[str, dict[str, int]]
    samples: list[str]


logger = logging.getLogger(__name__)

# 镜像仓库地址常量
IMAGE_REGISTRY = "ghcr.io/leanmore/pilotstd"
IMAGE_LATEST = f"{IMAGE_REGISTRY}:latest"
IMAGE_VERSIONED = f"{IMAGE_REGISTRY}:v{__version__}"


class SystemVersionResponse(BaseModel):
    """版本信息响应：当前版本、版本标签与镜像地址。"""

    version: str
    tag: str
    image: str
    image_latest: str


class SystemUpdateNotNeededResponse(BaseModel):
    """镜像更新检查结果：已是最新版本。"""

    updated: bool
    message: str
    version: str
    digest: str


class SystemUpdateAppliedResponse(BaseModel):
    """镜像更新结果：已拉取新镜像，restarted 表示是否已重建容器。"""

    updated: bool
    restarted: bool
    method: str
    message: str
    old_digest: str
    new_digest: str


# 更新端点两种成功形态：无更新 / 已拉取并尝试重建
SystemUpdateResponse = SystemUpdateNotNeededResponse | SystemUpdateAppliedResponse


class SystemAdapterHealth(BaseModel):
    """适配器健康摘要：适配器总数与状态正常的数量。"""

    count: int
    available: int


class SystemHealthResponse(BaseModel):
    """系统健康检查响应：整体 ok、各检查项状态与适配器摘要。"""

    ok: bool
    timestamp: str
    database: str
    cache: str
    adapters: SystemAdapterHealth | str


class SystemCpuInfo(BaseModel):
    """CPU 使用情况：占用百分比与逻辑核心数。"""

    percent: float
    count: int | None


class SystemMemoryInfo(BaseModel):
    """内存使用情况（字节）。"""

    total: int
    available: int
    percent: float


class SystemDiskInfo(BaseModel):
    """根分区磁盘使用情况（字节）。"""

    total: int
    used: int
    free: int
    percent: float


class SystemResourcesResponse(BaseModel):
    """系统资源使用情况响应。"""

    cpu: SystemCpuInfo
    memory: SystemMemoryInfo
    disk: SystemDiskInfo
    timestamp: str
    error: str | None = None


class SystemResourcesUnavailable(BaseModel):
    """psutil 未安装时的资源响应。"""

    error: str


# 资源端点两种成功形态：正常采集 / `psutil` 缺失
SystemResourcesPayload = SystemResourcesResponse | SystemResourcesUnavailable


def _get_image_tag() -> str:
    """返回拉取时使用的镜像标签，优先版本号标签，异常时降级 latest。"""
    if __version__ and __version__ != "0.0.0":
        tag = IMAGE_VERSIONED
    else:
        tag = IMAGE_LATEST
        logger.warning("__version__ 无效 (%s)，降级使用 latest 标签", __version__)
    return tag


def _get_container_id() -> str:
    """读取当前容器的 ID（从 /proc/self/cgroup 或 HOSTNAME 环境变量）。"""
    try:
        with open("/proc/self/cgroup") as f:
            for line in f:
                # 容器行包含"容器"或""关键字
                if "docker" in line or "containerd" in line:
                    return line.strip().split("/")[-1][:12]
    except Exception as e:
        logger.warning("获取容器 ID 失败: %s", e)
    return os.environ.get("HOSTNAME", os.environ.get("CONTAINER_NAME", ""))


def _run_docker(args: list, timeout: int = 120) -> subprocess.CompletedProcess:
    """执行 docker 命令，docker.sock 未挂载时提前报错。"""
    # 未挂载容器.时提前报错，避免后续超时等待
    if not os.path.exists("/var/run/docker.sock"):
        raise RuntimeError("docker.sock 未挂载，无法执行容器管理操作")
    return subprocess.run(
        ["docker"] + args,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


@router.get("/version", response_model=SystemVersionResponse)
async def get_version(request: Request):
    """返回当前版本和镜像信息（公开接口）。

    SEC-001: 移除 @require_role（版本号是登录页/系统状态卡片的基础信息），
    并从返回值移除 container_id（容器 ID 是容器逃逸攻击的辅助信息，前端不使用）。
    """
    return {
        "version": __version__,
        "tag": f"v{__version__}",
        "image": IMAGE_VERSIONED,
        "image_latest": IMAGE_LATEST,
    }


def _get_current_digest(cid: str) -> str:
    """获取容器当前镜像的 RepoDigest，失败返回空字符串。"""
    # 容器获取容器元数据→从中提取
    inspect = _run_docker(["inspect", cid])
    info = json.loads(inspect.stdout)[0]
    old_image = info.get("Image", "")
    old_digest = ""
    try:
        # 查询镜像的（含256哈希）
        img_inspect = _run_docker(["image", "inspect", old_image, "--format", "{{.RepoDigests}}"])
        old_digest = img_inspect.stdout.strip()
    # 旧镜像 digest 探测异常时只告警并返回空串；_pull_and_compare 要求新旧 digest 都非空且相等才算无需更新，
    # 任一缺失都保守判 needs_update=True。
    # 代价是可能多拉一次镜像或提示有更新，但不把无法确认的情况误报为已最新。
    except Exception as e:
        logger.warning("Docker 镜像检查失败: %s", e)
    return old_digest


def _pull_and_compare(old_digest: str) -> tuple[str, bool]:
    """拉取版本号标签镜像并比对 digest，返回 (new_digest, needs_update)。"""
    tag = _get_image_tag()
    logger.info("拉取镜像: %s", tag)
    pull = _run_docker(["pull", tag], timeout=300)
    pulled_layers = [line for line in pull.stdout.split("\n") if "Downloaded" in line or "Pulled" in line]
    if pulled_layers:
        logger.info("拉取的新层: %s", pulled_layers)
    new_inspect = _run_docker(["image", "inspect", tag, "--format", "{{.RepoDigests}}"])
    new_digest = new_inspect.stdout.strip()
    needs_update = not (new_digest and old_digest and new_digest == old_digest)
    return new_digest, needs_update


def _restart_via_compose() -> bool:
    """执行 docker compose up -d 重建容器，返回是否成功。"""
    compose_file = os.environ.get("COMPOSE_FILE", "")
    compose_project = os.environ.get("COMPOSE_PROJECT_NAME", "")
    if not compose_file or not os.path.exists(compose_file):
        return False
    try:
        _run_docker(
            ["compose", "-f", compose_file, "-p", compose_project, "up", "-d", "--force-recreate"],
            timeout=120,
        )
        return True
    except Exception as e:
        logger.warning("compose 重启失败: %s", e)
        return False


def _build_update_response(restart_ok: bool, old_digest: str, new_digest: str) -> dict:
    """构造更新响应体（已检测到新版本时调用）。"""
    return {
        "updated": True,
        "restarted": restart_ok,
        "method": "compose" if restart_ok else "",
        "message": (
            "已拉取并应用更新"
            if restart_ok
            else "已拉取新镜像，但需要 compose 配置才能重建容器。"
            "请设置 COMPOSE_FILE 环境变量后重试，或手动执行 docker compose up -d"
        ),
        "old_digest": old_digest[:80] if old_digest else "",
        "new_digest": new_digest[:80] if new_digest else "",
    }


def _notify_update_failed(mgr: Any, error: str) -> None:
    """镜像更新检查失败时发送通知（失败记录日志，不静默）。"""
    try:
        if hasattr(mgr, "notification_mgr") and mgr.notification_mgr:
            mgr.notification_mgr.send_event(
                "image_update_available",
                {"error": error},
            )
    except Exception as e:
        logger.warning("镜像更新失败通知发送失败: %s", e)


def _audit_release(
    result: str,
    old_digest: str = "",
    new_digest: str = "",
    restarted: bool = False,
    error: str = "",
) -> None:
    """B5：镜像发布动作写审计（成功/失败/无更新都留一行，便于回滚取证）。"""
    try:
        from pilotstd.core.audit import write_audit

        write_audit(
            action="RELEASE_UPDATE",
            resource="/api/system/update",
            detail={
                "result": result,
                "old_digest": (old_digest or "")[:80],
                "new_digest": (new_digest or "")[:80],
                "restarted": bool(restarted),
                "error": (error or "")[:500],
            },
        )
    # 发布动作（拉镜像、尝试重建/重启容器）此前已执行，审计只是事后留痕；写失败只告警，不能把已做的动作改报失败或回滚。
    # 代价是本次 RELEASE_UPDATE 缺审计行，需从日志排查补证。
    except Exception as e:
        logger.warning("release audit write failed: %s", e)


@router.post("/update", response_model=SystemUpdateResponse)
@require_role("admin")
async def update_container(request: Request, mgr=Depends(get_manager_dep)):
    """拉取最新镜像并检查是否有更新（仅管理员）。需挂载 /var/run/docker.sock。

    流程：
      1. 获取当前容器使用的镜像 digest
      2. docker pull 最新镜像
      3. 比较 digest → 有变化则尝试重启容器
      4. 返回更新状态

    注意：容器重启后此请求不会收到 HTTP 响应，前端应设超时处理。
    """
    cid = _get_container_id()
    if not cid:
        raise HTTPException(500, "无法获取容器 ID，请设置 HOSTNAME 环境变量")

    try:
        # NEW-03：这三步内部都是同步外部命令调用（容器命令，拉取镜像可达 300 秒），
        # 在 `async` 端点里直接调用会阻塞事件循环 —— 期间健康检查/其它用户请求全部挂起。
        # 包进线程池后事件循环继续服务其它请求。
        old_digest = await run_in_threadpool(_get_current_digest, cid)
        new_digest, needs_update = await run_in_threadpool(_pull_and_compare, old_digest)
        if not needs_update:
            _audit_release("up_to_date", old_digest, new_digest)
            return {
                "updated": False,
                "message": "已是最新版本",
                "version": __version__,
                "digest": new_digest[:80],
            }

        logger.info("检测到新镜像: %s → %s", old_digest[:80], new_digest[:80])
        # 重启本身也会阻塞（容器编排命令），同样放线程池
        restart_ok = await run_in_threadpool(_restart_via_compose)
        _audit_release("applied", old_digest, new_digest, restarted=restart_ok)
        # 镜像更新通知(1.7)
        try:
            if hasattr(mgr, "notification_mgr"):
                mgr.notification_mgr.send_event(
                    "image_update_available",
                    {
                        "old_digest": old_digest,
                        "new_digest": new_digest,
                        "old_version": os.environ.get("APP_VERSION", ""),
                        "new_version": "",
                    },
                )
        except Exception as e:
            logger.warning("镜像更新通知发送失败: %s", e)
        return _build_update_response(restart_ok, old_digest, new_digest)
    except subprocess.TimeoutExpired:
        _notify_update_failed(mgr, "docker pull 超时")
        _audit_release("failed", error="docker pull 超时")
        raise HTTPException(504, "docker pull 超时")
    except RuntimeError as e:
        _notify_update_failed(mgr, str(e))
        _audit_release("failed", error=str(e))
        raise HTTPException(503, str(e))
    except Exception as e:
        logger.error("自更新失败: %s", e)
        _notify_update_failed(mgr, str(e))
        _audit_release("failed", error=str(e))
        raise HTTPException(500, f"更新失败: {e}")


@router.get("/health", response_model=SystemHealthResponse)
@require_role("admin")
def system_health(request: Request, mgr=Depends(get_manager_dep)) -> dict:
    """系统健康检查。

    检查项：数据库连接、缓存状态、适配器总数/可用数。
    始终返回 200，通过 ok 字段指示整体健康状态。
    """

    result: dict = {"ok": True, "timestamp": iso_now()}

    # 1. 数据库连接
    status = mgr.system_service.get_status()
    if status["db_connected"]:
        result["database"] = "ok"
    else:
        result["database"] = "error"
        result["ok"] = False

    # 2. 缓存状态
    try:
        from pilotstd.core.cache_manager import CacheManager

        CacheManager(mgr.db)
        result["cache"] = "ok"
    except Exception as e:
        result["cache"] = f"error: {e}"
        result["ok"] = False

    # 3. 适配器状态
    try:
        if hasattr(mgr, "adapter_manager"):
            adapters = mgr.adapter_manager.list_adapters()
            available = 0
            for a in adapters:
                status = mgr.adapter_manager.get_adapter_status(a)
                if status.get("status") == "normal":
                    available += 1
            result["adapters"] = {"count": len(adapters), "available": available}
        else:
            result["adapters"] = "未初始化"
            result["ok"] = False
    except Exception as e:
        result["adapters"] = f"error: {e}"
        result["ok"] = False

    return result


@router.get("/resources", response_model=SystemResourcesPayload)
@require_role("admin")
def system_resources(request: Request):
    """获取系统资源使用情况。"""
    try:
        import psutil  # type: ignore[import-untyped]

        return {
            "cpu": {"percent": psutil.cpu_percent(interval=0.3), "count": psutil.cpu_count()},
            "memory": {
                "total": psutil.virtual_memory().total,
                "available": psutil.virtual_memory().available,
                "percent": psutil.virtual_memory().percent,
            },
            "disk": {
                "total": psutil.disk_usage("/").total,
                "used": psutil.disk_usage("/").used,
                "free": psutil.disk_usage("/").free,
                "percent": psutil.disk_usage("/").percent,
            },
            "timestamp": iso_now(),
        }
    except ImportError:
        return {"error": "psutil 未安装"}  # i18n-allow: 内部诊断端点错误字段

def _archive_root() -> str:
    """归档根目录：配置 `announcement.raw_dir` 优先，否则 `{data_dir}/announcements`。"""
    from pilotstd.core.config import ConfigManager, get_data_dir

    try:
        configured = str(ConfigManager().get("announcement.raw_dir", "") or "")
    except Exception:  # noqa: BLE001 — 配置读不到就用默认路径
        configured = ""
    return configured or os.path.join(get_data_dir(), "announcements")


def _scan_tree(root: str, *, primary_ext: str = ".html") -> ArchiveStatsResponse:
    """扫描某个数据目录并按一级子目录汇总（纯函数，便于测试）。只读，不创建目录。"""
    by_type: dict[str, dict[str, int]] = {}
    total_files = 0
    total_bytes = 0
    samples: list[str] = []
    exists = os.path.isdir(root)
    if exists:
        for type_dir in sorted(os.listdir(root)):
            full = os.path.join(root, type_dir)
            if not os.path.isdir(full):
                continue
            html = 0
            other = 0
            size = 0
            for name in os.listdir(full):
                path = os.path.join(full, name)
                if not os.path.isfile(path):
                    continue
                other_file = not name.lower().endswith(primary_ext)
                html += 0 if other_file else 1
                other += 1 if other_file else 0
                # 并发删除/权限问题会让单文件读大小失败；不影响统计，直接跳过
                with suppress(OSError):
                    size += os.path.getsize(path)
                if len(samples) < 10:
                    samples.append(f"{type_dir}/{name}")
            by_type[type_dir] = {"html": html, "attachments": other, "bytes": size}
            total_files += html + other
            total_bytes += size
    return ArchiveStatsResponse(
        root=root,
        exists=exists,
        total_files=total_files,
        total_bytes=total_bytes,
        by_type=by_type,
        samples=samples,
    )


@router.get("/archive-stats", response_model=ArchiveStatsResponse)
@require_role("admin")
def archive_stats(request: Request) -> ArchiveStatsResponse:
    """统计 `data/announcements` 下落盘的原文件（HTML/附件），用于核对补抓结果。

    只读：不创建目录、不修改文件；目录不存在时返回 `exists=false`。
    """
    return _scan_tree(_archive_root())

def _quarantine_root() -> str:
    """隔离区根目录：`{data_dir}/_quarantine`（整理失败/重复文件的落点）。"""
    from pilotstd.core.config import get_data_dir

    return os.path.join(get_data_dir(), "_quarantine")


@router.get("/quarantine-stats", response_model=ArchiveStatsResponse)
@require_role("admin")
def quarantine_stats(request: Request) -> ArchiveStatsResponse:
    """统计隔离区落盘情况（只读）。

    为什么要这个端点：`/api/files` 只允许 standards/inbox 两个根，隔离区看不到，
    「文案说有 30 个物理副本」这类结论无法在生产上自证（21 项重验里 G-05 因此判“无法复现”）。
    """
    return _scan_tree(_quarantine_root(), primary_ext=".pdf")
