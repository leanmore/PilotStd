#!/usr/bin/env python3
# 模块：容器/启动—能力书版本比对 + 实测 JSON 播种（纯 PyYAML/stdlib，不 import pilotstd）
"""容器启动引导：**能力书镜像/卷版本比对** + **能力书实测 JSON 只补不覆盖**。

## 为什么需要它（2026-12-07 v0.272.0）

`./config:/app/config` 是挂载卷（`docker-compose.yml`），镜像内 `config/` 只是构建快照；
旧 `docker/entrypoint.sh` 只在卷文件**缺失**时播种 ⇒ 能力书发版后生产永远停在旧文件。
本脚本在 **root 阶段、DB 初始化之前**运行（entrypoint 调用），按 `book_version` 决定是否
自动更新卷；同时把镜像内置的实测 JSON 播种到数据卷，避免「发版后还要人手拷文件」。

## 能力书策略（主控 2026-12-07 拍板）

| 场景 | 行为 | 退出码 |
|---|---|---|
| 卷缺失 + 镜像合法 | 建目录 + 播种 + 日志 | 0 |
| 卷缺失 + 镜像非法 | **拒绝启动**（唯一 fail-fast 条件） | 1 |
| 镜像 > 卷 | 备份卷（`site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>`）→ 覆盖 → 日志 `old -> new` | 0 |
| 镜像 <= 卷 | 不动 | 0 |
| 同版本但内容 sha256 不同 | ERROR 日志，继续用卷（不覆盖） | 0 |
| 任一侧 `book_version` 非法 | ERROR 日志，继续用卷（不覆盖） | 0 |
| 旧卷无 `book_version` | 按 0/旧处理（镜像合法则备份+覆盖） | 0 |

非上述条件（如播种时 IO/权限失败）只记 ERROR 继续启动，不扩大 fail-fast 范围。

基础策略见上表。**备份保留（2026-12-07 起）**：每次因「镜像更新」生成备份后，同目录只保留
最近 `CAPABILITY_BACKUP_KEEP=5` 份 `<卷文件>.bak.*`（按 mtime 倒序；第 6 个出现时删最旧）。
只匹配 `<卷文件>.bak.` 前缀——迁移快照、未知文件、`.tmp` 一律不删；目录缺失/不可读只记
warning 不抛。op apply 产生的同命名备份在下一次容器启动时纳入同一裁剪（bootstrap 是能力书
备份的**唯一 prune 点**，不在 apply 路径里做，避免两套规则）。

## 实测 JSON 策略

镜像源 `/app/pilotstd/data/capability_measurements/*.json` → 卷目标
`/app/data/capability_measurements/`：**只补不覆盖**——卷无该 run_id → 复制；同名同 hash →
跳过；同名不同 hash → ERROR 并保留卷（不覆盖、不删除）。文件名白名单
`[A-Za-z0-9._-]+` 且以 `.json` 结尾。

## 用法

```bash
python docker/bootstrap_capabilities.py                     # 容器内默认路径
python docker/bootstrap_capabilities.py --image-capabilities <p> --volume-capabilities <p> \
    --image-measurements <d> --volume-measurements <d>      # 受控测试/排障
```

环境变量覆盖（容器部署用）：`CAPABILITY_IMAGE_PATH` / `CAPABILITY_VOLUME_PATH` /
`CAPABILITY_MEASUREMENTS_IMAGE_DIR` / `CAPABILITY_MEASUREMENTS_VOLUME_DIR`。

**约束**：只依赖 stdlib + PyYAML（镜像运行阶段已有），**不 import pilotstd**（启动早期
业务包可能尚不可用；也保证脚本可独立测试）。
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import re
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

import yaml  # type: ignore[import-untyped]  # PyYAML 无类型存根，项目未引入 types-PyYAML

logger = logging.getLogger("pilotstd.bootstrap")

DEFAULT_IMAGE_CAPABILITIES = os.getenv("CAPABILITY_IMAGE_PATH", "/app/config-defaults/site_capabilities.yaml")
DEFAULT_VOLUME_CAPABILITIES = os.getenv("CAPABILITY_VOLUME_PATH", "/app/config/site_capabilities.yaml")
DEFAULT_IMAGE_MEASUREMENTS = os.getenv(
    "CAPABILITY_MEASUREMENTS_IMAGE_DIR", "/app/pilotstd/data/capability_measurements"
)
DEFAULT_VOLUME_MEASUREMENTS = os.getenv(
    "CAPABILITY_MEASUREMENTS_VOLUME_DIR", "/app/data/capability_measurements"
)

#: `book_version` 形态：`YYYYMMDD.N`（N≥1；与 scripts/check_site_capabilities.py 同一契约）
BOOK_VERSION_RE = re.compile(r"^(\d{8})\.(\d+)$")
#: 实测文件名白名单（同时拒绝路径分隔符/`..`/隐藏文件）
MEASUREMENT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.json$")
#: 备份后缀：`<name>.bak.<YYYYMMDDHHMMSS>`
BACKUP_SUFFIX = ".bak."
#: 能力书备份保留数量（2026-12-07 起：最近 5 份；与 DB 定时备份 BACKUP_KEEP 独立同值）
CAPABILITY_BACKUP_KEEP = 5
FILE_MODE = 0o644
DIR_MODE = 0o755


class BootstrapFatalError(RuntimeError):
    """唯一拒绝启动的条件：卷能力书缺失且镜像能力书也不合法。"""


def parse_book_version(value: object) -> tuple[date, int] | None:
    """解析 `YYYYMMDD.N`；非法/日期不存在/N<1 返回 None（不抛异常）。"""
    if not isinstance(value, str):
        return None
    match = BOOK_VERSION_RE.match(value.strip())
    if not match:
        return None
    try:
        day = date(int(match.group(1)[:4]), int(match.group(1)[4:6]), int(match.group(1)[6:]))
    except ValueError:
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.info("book_version 日期非法（按缺失处理）: %r", value)
        return None
    number = int(match.group(2))
    return (day, number) if number >= 1 else None


def format_book_version(version: tuple[date, int]) -> str:
    """`(date, N)` → `YYYYMMDD.N`（日志/响应同一写法）。"""
    day, number = version
    return f"{day:%Y%m%d}.{number}"


def sha256_file(path: str | Path) -> str:
    """文件内容 sha256（分块读，避免大文件一次性进内存）。"""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_capability_book(path: str | Path) -> dict | None:
    """读取能力书 YAML 根映射；文件缺失/解析失败/根不是映射 → None（调用方判「不可用」）。"""
    target = Path(path)
    if not target.is_file():
        return None
    try:
        payload = yaml.safe_load(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.info("能力书无法解析（按不可用处理）: %s", target)
        return None
    return payload if isinstance(payload, dict) else None


def _ensure_dir(path: Path) -> None:
    """创建目录并设置 0755（已存在则只校正权限，失败留给调用方处理）。"""
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, DIR_MODE)
    except OSError:
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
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


def _prune_capability_backups(volume: Path, keep: int = CAPABILITY_BACKUP_KEEP) -> list[str]:
    """只保留最近 `keep` 份能力书备份（同目录，按 mtime 倒序），返回被删文件名。

    三点约定（与 DB 备份保留同口径）：
    1. 只匹配 `<卷文件>.bak.*`——迁移快照/未知文件/`.tmp` 一律不删（不猜、不扩大删除面）；
    2. 排序依据 `mtime`（时间语义），不依赖文件名字典序；
    3. 目录缺失/不可读/单文件删除失败只记 warning 并返回已删列表（不抛、不阻断启动）。

    调用点只在 bootstrap **成功生成备份之后**：能力书 `.bak` 的三处生产点
    （bootstrap 覆盖、op apply、一次性 backfill 脚本）命名一致，统一由本函数裁剪。
    """
    prefix = volume.name + BACKUP_SUFFIX
    directory = volume.parent
    try:
        names = [name for name in os.listdir(directory) if name.startswith(prefix)]
    # 备份目录不可读（权限/路径异常）时只告警并直接返回已删列表 []，宁可不删也不冒险误删。
    # 代价是保留裁剪本轮跳过，超过 CAPABILITY_BACKUP_KEEP 的旧备份会继续占磁盘，等下次目录可读再清。
    except OSError as exc:
        # i18n-allow: 容器启动/运维日志（非 UI 文案），日志即运维证据
        logger.warning("能力书备份目录不可读，跳过保留裁剪: %s (%s)", directory, exc)
        return []
    names.sort(key=lambda name: _backup_mtime(directory, name), reverse=True)
    removed: list[str] = []
    for name in names[keep:]:
        try:
            os.remove(directory / name)
        except FileNotFoundError:
            # i18n-allow: 容器启动/运维日志（非 UI 文案），日志即运维证据
            logger.info("待清理能力书备份已不存在（并发删除？）: %s", name)
            continue
        except OSError as exc:
            # i18n-allow: 容器启动/运维日志（非 UI 文案），日志即运维证据
            logger.warning("删除旧能力书备份失败（磁盘可能只增不减）: %s (%s)", name, exc)
            continue
        removed.append(name)
        # i18n-allow: 容器启动/运维日志（非 UI 文案），日志即运维证据
        logger.info("已清理旧能力书备份: %s", name)
    return removed


def _backup_mtime(directory: Path, name: str) -> float:
    """取备份文件 mtime；取不到时返回 0（视为最旧，优先被裁剪）。"""
    try:
        return (directory / name).stat().st_mtime
    except OSError:
        return 0.0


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
            # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
            logger.warning("临时文件清理失败: %s", temporary.name)
        raise


def bootstrap_capabilities(image_path: str | Path, volume_path: str | Path) -> str:
    """按 `book_version` 比较镜像/卷能力书并执行播种或覆盖；返回动作标识。

    动作：`seeded`（卷缺失→播种）、`updated`（镜像更新→备份+覆盖）、`kept`（保留卷）。
    **只有**「卷缺失 + 镜像不合法」抛 `BootstrapFatalError`；其它冲突只记 ERROR。
    """
    image, volume = Path(image_path), Path(volume_path)
    image_book = load_capability_book(image)
    if image_book is None:
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.error("镜像能力书不可用: %s（缺失/解析失败/根不是映射）", image)

    if not volume.is_file():
        if image_book is None:
            raise BootstrapFatalError(
                # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
                f"卷能力书缺失且镜像能力书不可用: volume={volume} image={image}（拒绝启动）"
            )
        _ensure_dir(volume.parent)
        _copy_atomic(image, volume)
        logger.info(
            # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
            "能力书已播种: image=%s -> volume=%s（book_version=%s）",
            image,
            volume,
            image_book.get("book_version"),
        )
        return "seeded"

    volume_book = load_capability_book(volume)
    if volume_book is None:
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.error("卷能力书无法解析，保留原文件（不覆盖）: %s", volume)
        return "kept"
    if image_book is None:
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.error("镜像能力书不可用，继续用卷: %s", volume)
        return "kept"

    image_version = parse_book_version(image_book.get("book_version"))
    volume_raw = volume_book.get("book_version")
    volume_version = parse_book_version(volume_raw)
    if image_version is None:
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.error("镜像 book_version 非法（%r），继续用卷: %s", image_book.get("book_version"), volume)
        return "kept"
    if volume_raw is not None and volume_version is None:
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.error("卷 book_version 非法（%r），继续用卷（不覆盖）: %s", volume_raw, volume)
        return "kept"
    if volume_version is not None:
        if image_version < volume_version:
            logger.info(
                # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
                "镜像能力书版本 %s < 卷 %s，保留卷",
                format_book_version(image_version),
                format_book_version(volume_version),
            )
            return "kept"
        if image_version == volume_version:
            if sha256_file(image) != sha256_file(volume):
                logger.error(
                    # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
                    "同版本 %s 但镜像/卷内容 sha256 不同，继续用卷（不覆盖）: %s",
                    format_book_version(image_version),
                    volume,
                )
            else:
                # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
                logger.info("能力书版本一致（%s），无动作", format_book_version(image_version))
            return "kept"

    # 镜像更新，或旧卷无 book_version（按 0/旧处理）：备份 → 覆盖
    # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
    old_label = format_book_version(volume_version) if volume_version is not None else "无版本(按旧)"
    backup = _make_backup(volume)
    pruned = _prune_capability_backups(volume)
    _copy_atomic(image, volume)
    logger.info(
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        "能力书已更新: %s -> %s（备份 %s）",
        old_label,
        format_book_version(image_version),
        backup.name,
    )
    if pruned:
        logger.info(
            # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
            "能力书备份已裁剪 %d 份（只保留最近 %d 份）: %s",
            len(pruned),
            CAPABILITY_BACKUP_KEEP,
            ", ".join(pruned),
        )
    return "updated"


def bootstrap_measurements(image_dir: str | Path, volume_dir: str | Path) -> dict[str, int]:
    """把镜像内置实测 JSON 播种到数据卷（只补不覆盖）；返回计数摘要。"""
    source_dir, target_dir = Path(image_dir), Path(volume_dir)
    summary = {"seeded": 0, "skipped": 0, "conflicts": 0}
    if not source_dir.is_dir():
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.info("镜像无实测目录，跳过播种: %s", source_dir)
        return summary
    files = sorted(p for p in source_dir.iterdir() if p.is_file() and MEASUREMENT_NAME_RE.match(p.name))
    if not files:
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.info("镜像实测目录为空，跳过播种: %s", source_dir)
        return summary
    _ensure_dir(target_dir)
    for source in files:
        target = target_dir / source.name
        if target.exists():
            if sha256_file(source) == sha256_file(target):
                summary["skipped"] += 1
                continue
            summary["conflicts"] += 1
            # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
            logger.error("实测文件同名但 hash 不同，继续用卷（不覆盖/不删除）: %s", target)
            continue
        _copy_atomic(source, target)
        summary["seeded"] += 1
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.info("实测文件已播种: %s", target.name)
    logger.info(
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        "实测播种完成: 新增 %d，已存在同 hash %d，冲突保留卷 %d（源 %s）",
        summary["seeded"],
        summary["skipped"],
        summary["conflicts"],
        source_dir,
    )
    return summary


def _build_parser() -> argparse.ArgumentParser:
    """CLI 参数（默认值即容器内路径；测试/排障可显式覆盖）。"""
    # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
    parser = argparse.ArgumentParser(description="容器启动：能力书版本比对 + 实测 JSON 播种")
    # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
    parser.add_argument("--image-capabilities", default=DEFAULT_IMAGE_CAPABILITIES, help="镜像能力书路径")
    # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
    parser.add_argument("--volume-capabilities", default=DEFAULT_VOLUME_CAPABILITIES, help="卷能力书路径")
    # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
    parser.add_argument("--image-measurements", default=DEFAULT_IMAGE_MEASUREMENTS, help="镜像实测目录")
    # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
    parser.add_argument("--volume-measurements", default=DEFAULT_VOLUME_MEASUREMENTS, help="卷实测目录")
    # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
    parser.add_argument("--skip-measurements", action="store_true", help="只做能力书比对，跳过实测播种")
    # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
    parser.add_argument("--log-level", default="INFO", help="日志级别（默认 INFO）")
    return parser


def main(argv: list[str] | None = None) -> int:
    """入口：先能力书（唯一 fail-fast 点），再实测播种；返回进程退出码。"""
    args = _build_parser().parse_args(argv)
    logging.basicConfig(level=getattr(logging, str(args.log_level).upper(), logging.INFO),
                        format="[INIT] %(levelname)s %(message)s", stream=sys.stdout)
    try:
        bootstrap_capabilities(args.image_capabilities, args.volume_capabilities)
    except BootstrapFatalError as exc:
        logger.critical("%s", exc)
        return 1
    except OSError as exc:
        # 播种/备份 IO 失败不扩大 fail-fast：镜像能力书仍在，健康检查可回退读取
        # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
        logger.error("能力书播种/更新失败（继续启动）: %s", exc)
    if not args.skip_measurements:
        try:
            bootstrap_measurements(args.image_measurements, args.volume_measurements)
        except OSError as exc:
            # i18n-allow: 容器启动/运维日志与 CLI help（非 UI 文案），日志即运维证据
            logger.error("实测播种失败（继续启动）: %s", exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
