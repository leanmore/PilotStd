# 模块：项目/平台/能力书启动比对
"""Win 便携版能力书启动比对：exe 同级用户文件 vs `_MEIPASS` 打包文件（#7，2026-12-07）。

## 为什么需要它

Win 便携包的 `config/site_capabilities.yaml` 一直随 exe 发布（打包进 `_MEIPASS`），
`pilotstd/platform/aggregate_factory.py` 只按「exe 同级 → `_MEIPASS` → 源码树」取**第一个
存在的文件**，从不比较版本：用户把旧能力书放在 exe 同级后，发版新版能力书永远不会生效；
反过来若用户文件损坏，也可能静默用错配置。Docker 侧已在 v0.272.0 用
`docker/bootstrap_capabilities.py` 按 `book_version` 做「播种/备份覆盖/冲突保留」，
本模块把**同一规则**用于 Win（ledger #7：与 Docker 同规则、单测覆盖）。

## 与 Docker 逐条同规则（2026-12-07 主控拍板口径）

| 场景 | 行为 |
|---|---|
| 用户文件缺失 + 包内合法 | 建目录 + 播种（复制包内书） |
| 用户文件缺失 + 包内非法 | **唯一拒绝启动**（`CapabilityBookBootstrapFatalError`） |
| 包内版本 > 用户版本 | 备份用户文件（`<name>.bak.<YYYYMMDDHHMMSS>`）→ 原子覆盖 |
| 包内版本 <= 用户版本 | 不动 |
| 同版本但内容 sha256 不同 | ERROR 日志，继续用用户文件（不覆盖） |
| 任一侧 `book_version` 非法 | ERROR 日志，继续用用户文件（不覆盖） |
| 旧用户书无 `book_version` | 按 0/旧处理（包内合法则备份 + 覆盖） |
| 播种/备份/覆盖 IO 失败（只读 U 盘等） | ERROR 日志，继续启动（不扩大 fail-fast） |

## 双实现边界（必须知道）

Docker 启动脚本**不得 import pilotstd**（启动早期业务包可能不可用），Win 侧也**不得
import docker/**（两端外壳零 import）。因此比对逻辑存在两份实现，规则由
`tests/test_win_capability_book_bootstrap.py` 的**跨实现矩阵测试**（同一场景分别跑
Docker 脚本与 Win 实现，断言动作/文件状态/备份名一致）锁定，改一侧必须同步另一侧。

## 运行时读侧

比对只决定“用户文件/包内文件谁更新”，Docker 的读侧语义是**卷（用户文件）优先**。
Win 查询路由默认读包内/源码树路径（`router_v2.default_capabilities_path`），故本模块
在 `bootstrap_win_capability_book()` 返回 `user_path/user_valid`，由 `main.py` 通过
`pilotstd.query.routing.service_cache.set_capabilities_path_override()` 注入用户文件，
保持与桌面聚合搜索（`aggregate_factory` 优先 exe 同级）同口径。
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]  # PyYAML 无类型存根，项目未引入 types-PyYAML

from pilotstd.core.capability_book_version import format_book_version, parse_book_version
from pilotstd.core.frozen import is_frozen

logger = logging.getLogger(__name__)

#: 能力书相对路径（便携 exe：exe 同级 config/；打包：`_MEIPASS/config/`）
CAPABILITIES_RELATIVE = Path("config") / "site_capabilities.yaml"
#: 备份后缀：`<name>.bak.<YYYYMMDDHHMMSS>`（与 Docker 同形）
BACKUP_SUFFIX = ".bak."
#: 播种/覆盖后的文件权限（与 Docker 一致；Windows 上 chmod 仅影响只读位）
FILE_MODE = 0o644
DIR_MODE = 0o755


class CapabilityBookBootstrapFatalError(RuntimeError):
    """唯一拒绝启动的条件：用户能力书缺失且包内能力书也不合法。"""


def load_capability_book(path: str | Path) -> dict[str, Any] | None:
    """读取能力书 YAML 根映射；缺失/解析失败/根不是映射 → None（调用方判「不可用」）。"""
    target = Path(path)
    if not target.is_file():
        return None
    try:
        payload = yaml.safe_load(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        # i18n-allow: 宿主启动/运维日志（非 UI 文案）
        logger.error("能力书无法解析（按不可用处理）: %s (%s)", target, exc)
        return None
    return payload if isinstance(payload, dict) else None


def sha256_file(path: str | Path) -> str:
    """文件内容 sha256（分块读，避免大文件一次性进内存）。"""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ensure_dir(path: Path) -> None:
    """创建目录并尽力设置 0755（权限失败只留痕，由真实写探测/后续 IO 决定成败）。"""
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, DIR_MODE)
    except OSError:
        # i18n-allow: 宿主启动/运维日志（非 UI 文案）
        logger.warning("无法设置目录权限: %s", path)


def _make_backup(path: Path) -> Path:
    """复制 `<path>.bak.<YYYYMMDDHHMMSS>`（同秒冲突追加 `-N`），返回备份路径。"""
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    for index in range(1000):
        suffix = stamp if index == 0 else f"{stamp}-{index}"
        target = path.with_name(path.name + BACKUP_SUFFIX + suffix)
        if not target.exists():
            shutil.copy2(path, target)
            return target
    raise OSError(f"cannot find free backup name for {path.name}")


def _copy_atomic(source: Path, target: Path) -> None:
    """同目录 `.tmp` → fsync → `os.replace`；成功后设 0644（不留 `.tmp`）。"""
    temporary = target.with_name(target.name + ".tmp")
    try:
        with open(source, "rb") as reader, open(temporary, "wb") as writer:
            shutil.copyfileobj(reader, writer)
            writer.flush()
            os.fsync(writer.fileno())
        os.replace(temporary, target)
        os.chmod(target, FILE_MODE)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            # i18n-allow: 宿主启动/运维日志（非 UI 文案）
            logger.warning("临时文件清理失败: %s", temporary.name)
        raise


def reconcile_capability_book(image_path: str | Path, user_path: str | Path) -> dict[str, Any]:
    """按 `book_version` 比较包内/用户能力书并执行播种或覆盖；返回动作报告。

    动作：`seeded`（用户缺失→播种）、`updated`（包内更新→备份+覆盖）、`kept`（保留用户）。
    **只有**「用户缺失 + 包内不合法」抛 `CapabilityBookBootstrapFatalError`；
    其它冲突/IO 由调用方按 Docker 语义处理（错误日志 + 继续）。
    """
    image, user = Path(image_path), Path(user_path)
    report: dict[str, Any] = {
        "action": "kept",
        "image_path": str(image),
        "user_path": str(user),
        "image_version": "",
        "user_version": "",
        "backup": "",
    }
    image_book = load_capability_book(image)
    if image_book is None:
        # i18n-allow: 宿主启动/运维日志（非 UI 文案）
        logger.error("包内能力书不可用: %s（缺失/解析失败/根不是映射）", image)

    if not user.is_file():
        if image_book is None:
            raise CapabilityBookBootstrapFatalError(
                # i18n-allow: 宿主启动/运维日志（非 UI 文案）
                f"用户能力书缺失且包内能力书不可用: user={user} image={image}（拒绝启动）"
            )
        _ensure_dir(user.parent)
        _copy_atomic(image, user)
        report["action"] = "seeded"
        report["image_version"] = str(image_book.get("book_version") or "")
        # i18n-allow: 宿主启动/运维日志（非 UI 文案）
        logger.info("能力书已播种: image=%s -> user=%s（book_version=%s）", image, user, report["image_version"])
        return report

    user_book = load_capability_book(user)
    if user_book is None:
        # i18n-allow: 宿主启动/运维日志（非 UI 文案）
        logger.error("用户能力书无法解析，保留原文件（不覆盖）: %s", user)
        return report
    if image_book is None:
        logger.error("包内能力书不可用，继续用用户能力书: %s", user)  # i18n-allow: 宿主启动/运维日志
        return report

    image_version = parse_book_version(image_book.get("book_version"))
    user_raw = user_book.get("book_version")
    user_version = parse_book_version(user_raw)
    report["image_version"] = (
        format_book_version(image_version) if image_version else str(image_book.get("book_version") or "")
    )
    report["user_version"] = format_book_version(user_version) if user_version else str(user_raw or "")
    if image_version is None:
        # i18n-allow: 宿主启动/运维日志（非 UI 文案）
        logger.error("包内 book_version 非法（%r），继续用用户能力书: %s", image_book.get("book_version"), user)
        return report
    if user_raw is not None and user_version is None:
        # i18n-allow: 宿主启动/运维日志（非 UI 文案）
        logger.error("用户 book_version 非法（%r），继续用用户能力书（不覆盖）: %s", user_raw, user)
        return report
    if user_version is not None:
        if image_version < user_version:
            # i18n-allow: 宿主启动/运维日志（非 UI 文案）
            logger.info(  # i18n-allow: 宿主启动/运维日志
                "包内能力书版本 %s < 用户 %s，保留用户能力书",
                format_book_version(image_version),
                format_book_version(user_version),
            )
            return report
        if image_version == user_version:
            if sha256_file(image) != sha256_file(user):
                # i18n-allow: 宿主启动/运维日志（非 UI 文案）
                logger.error(  # i18n-allow: 宿主启动/运维日志
                    "同版本 %s 但包内/用户内容 sha256 不同，继续用用户能力书（不覆盖）: %s",
                    format_book_version(image_version),
                    user,
                )
            else:
                # i18n-allow: 宿主启动/运维日志（非 UI 文案）
                logger.info("能力书版本一致（%s），无动作", format_book_version(image_version))
            return report

    # 包内更新，或旧用户书无 book_version（按 0/旧处理）：备份 → 覆盖
    # i18n-allow: 宿主启动/运维日志（非 UI 文案）
    old_label = format_book_version(user_version) if user_version is not None else "无版本(按旧)"
    backup = _make_backup(user)
    _copy_atomic(image, user)
    report["action"] = "updated"
    report["backup"] = str(backup)
    # i18n-allow: 宿主启动/运维日志（非 UI 文案）
    logger.info(  # i18n-allow: 宿主启动/运维日志
        "能力书已更新: %s -> %s（备份 %s）",
        old_label,
        format_book_version(image_version),
        backup.name,
    )
    return report


def _win_capability_book_paths() -> tuple[Path, Path]:
    """返回 (包内/镜像路径, exe 同级用户路径)；冻结态由 `sys.executable`/`_MEIPASS` 推导。"""
    exe_dir = Path(str(getattr(sys, "executable", "") or "")).resolve().parent
    meipass = str(getattr(sys, "_MEIPASS", "") or "")
    image_root = Path(meipass) if meipass else exe_dir
    return image_root / CAPABILITIES_RELATIVE, exe_dir / CAPABILITIES_RELATIVE


def bootstrap_win_capability_book() -> dict[str, Any]:
    """Win 启动入口：冻结态执行能力书比对；开发/服务端 no-op。

    返回动作报告（含 `user_path`/`user_valid` 供 `main.py` 决定路由读侧）。
    IO 失败（只读 U 盘、备份失败）只记 ERROR 并返回 `action=error`，不阻断启动；
    唯一 fatal 条件（用户缺失 + 包内非法）原样抛出 `CapabilityBookBootstrapFatalError`。
    """
    if not is_frozen():
        return {"action": "skipped", "reason": "not_frozen", "user_path": "", "user_valid": False}
    image_path, user_path = _win_capability_book_paths()
    try:
        report = reconcile_capability_book(image_path, user_path)
    except CapabilityBookBootstrapFatalError:
        raise
    except OSError as exc:
        # i18n-allow: 宿主启动/运维日志（非 UI 文案）
        logger.error("能力书启动比对 IO 失败（继续启动，读侧回退包内书）: %s", exc)
        return {
            "action": "error",
            "error": str(exc),
            "image_path": str(image_path),
            "user_path": str(user_path),
            "user_valid": False,
        }
    user_book = load_capability_book(user_path)
    report["user_valid"] = (
        user_book is not None and parse_book_version(user_book.get("book_version")) is not None
    )
    return report
