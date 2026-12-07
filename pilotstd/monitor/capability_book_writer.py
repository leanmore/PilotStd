# 模块：项目/监控/能力书 YAML round-trip 写入器（ruamel 写层）
"""能力书 YAML 的 round-trip 写盘、文件备份与原子替换（文件型维护 op 的写层）。

为什么「lazy import ruamel」
--------------------------
Win 端继续只用 PyYAML 只读、不打包 ruamel；本模块顶层零第三方依赖，只有真正写盘
（Docker 维护 op apply）时才 `import ruamel.yaml`。Docker 依赖锁定
`docker/requirements-docker.txt` 的 `ruamel.yaml>=0.18,<0.19`。

Round-trip 参数（2026-12-06 基线实测：对 `config/site_capabilities.yaml`
`load → dump` **逐字节一致**，含 41 行历史注释与站点顺序）：
`preserve_quotes=True`、`allow_unicode=True`、`width=4096`、
`indent(mapping=2, sequence=4, offset=2)`。行尾跟随源文件（容器 LF / Windows 工作树
CRLF 均可字节级往返，备份恢复因此可断言逐字节一致）。

安全语义
--------
- **只加一行头标记**（`MARKER_LINE`，插在文件首个非注释行之前；历史注释保留），幂等；
- 只修改目标站点的 `status.*` 测量字段（调用方给白名单字段），**不改**路由字段/站点集；
- `write_atomic`：同目录 `.tmp` → `fsync` → `os.replace`；任何异常清理 `.tmp`；
- `backup`：`<yaml>.bak.<YYYYMMDDHHMMSS>`（同秒冲突追加 `-N`），`copy2` 逐字节保留；
- `restore`：把备份字节原子写回（apply 失败 / reload 失败的自动回滚）。
"""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Mapping, MutableMapping
from datetime import datetime
from itertools import count
from pathlib import Path
from typing import Any

logger = logging.getLogger("pilotstd.monitor.capability_book_writer")

#: 写回文件头标记（幂等：已存在则不再插入；保留其上方历史注释）
MARKER_LINE = "# 由 capability_book_apply 生成，勿手改"  # i18n-allow: YAML 文件内容契约（用户要求逐字），非 UI 文案
#: 备份文件后缀：`site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>`
BACKUP_SUFFIX = ".bak."
#: round-trip 缩进参数（与仓库基线一致，见模块 docstring）
_INDENT_MAPPING = 2
_INDENT_SEQUENCE = 4
_INDENT_OFFSET = 2
#: 需要强制双引号的字符串键（与基线 YAML 风格一致；字符串本身是日期/来源标识/文件版本）
_QUOTED_KEYS = ("measured_at", "source", "book_version")


class WriterError(RuntimeError):
    """写层受控失败：`code` 由 op 层映射为 HTTP/审计错误码（如 `backup_failed`）。"""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail or code)
        self.code = code
        self.detail = detail or code


def _yaml() -> Any:
    """构造 round-trip YAML 解析器（lazy import ruamel：仅 Docker 写盘路径需要）。"""
    try:
        from ruamel.yaml import YAML
    except ImportError as exc:  # pragma: no cover - Docker requirements 已声明
        raise WriterError(
            "yaml_writer_unavailable",
            "ruamel.yaml is required to write capability book (see docker/requirements-docker.txt)",
        ) from exc
    parser = YAML(typ="rt")
    parser.preserve_quotes = True
    parser.allow_unicode = True
    parser.width = 4096
    parser.indent(mapping=_INDENT_MAPPING, sequence=_INDENT_SEQUENCE, offset=_INDENT_OFFSET)
    return parser


def detect_newline(text: str) -> str:
    """返回源文件主行尾（`\\r\\n` 或 `\\n`），用于写回时保持字节形态。"""
    return "\r\n" if "\r\n" in text else "\n"


def read_text(path: str | Path) -> str:
    """读取 UTF-8 YAML 文本；IO/编码错误 → `WriterError`。"""
    # 用 bytes 读取而不是 read_text：Windows 文本模式会把 CRLF 翻译成 LF，
    # 导致「备份逐字节可恢复 / 无改动写回逐字节一致」无法成立。
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise WriterError("yaml_read_failed", f"cannot read {Path(path).name}: {exc}") from exc
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:  # pragma: no cover - 能力书恒为 UTF-8
        raise WriterError("yaml_read_failed", f"{Path(path).name} is not valid UTF-8: {exc}") from exc


def ensure_marker(text: str) -> str:
    """确保文件头存在 `MARKER_LINE`（插在首个非注释行之前；已有则原样返回）。"""
    lines = text.splitlines(keepends=True)
    if any(line.strip() == MARKER_LINE for line in lines[:60]):
        return text
    newline = detect_newline(text)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            lines.insert(index, MARKER_LINE + newline)
            return "".join(lines)
    return text if text.endswith(("\n", "\r")) else text + newline + MARKER_LINE + newline


def _scalarize(key: str, value: Any) -> Any:
    """按基线风格给日期/来源字符串加双引号（ruamel 会保留 DoubleQuoted 标量）。"""
    if key in _QUOTED_KEYS and isinstance(value, str):
        try:
            from ruamel.yaml.scalarstring import DoubleQuotedScalarString
        except ImportError as exc:  # pragma: no cover - _yaml 已先失败
            raise WriterError("yaml_writer_unavailable", str(exc)) from exc
        return DoubleQuotedScalarString(value)
    return value


def _assign_mapping(parent: MutableMapping[str, Any], key: str, values: Mapping[str, Any]) -> None:
    """写入嵌套映射：沿用既有节点（保留 flow 风格/注释），缺省时新建 flow 风格映射。"""
    from ruamel.yaml.comments import CommentedMap

    current = parent.get(key)
    if not isinstance(current, MutableMapping):
        current = CommentedMap()
        current.fa.set_flow_style()
        parent[key] = current
    for sub_key, sub_value in values.items():
        current[sub_key] = _scalarize(sub_key, sub_value)


def _site_entry(document: Any, site_id: str) -> MutableMapping[str, Any]:
    """在 YAML 文档中定位站点条目；能力书结构异常/站点缺失 → `WriterError`。"""
    sites = document.get("sites") if isinstance(document, MutableMapping) else None
    if not isinstance(sites, list):
        raise WriterError("yaml_invalid", "capability book `sites` must be a list")
    for entry in sites:
        if isinstance(entry, MutableMapping) and str(entry.get("site_id")) == site_id:
            return entry
    raise WriterError("site_not_found", f"site not found in capability book: {site_id}")


def apply_writes(
    source_text: str,
    writes: list[dict[str, Any]],
    *,
    top_level: Mapping[str, Any] | None = None,
) -> str:
    """把站点字段（+可选顶层标量）写进 YAML 文本并返回新文本（不落盘；行尾跟随源文件）。

    `top_level`：顶层标量（当前只有 `book_version`），同样走 ruamel round-trip，
    注释/顺序/既有键保持不动；缺省不触碰顶层。

    注意：ruamel round-trip 对 CRLF 输入的注释行归属会漂移（实测：会插入空行），
    因此内部统一在 LF 形态上解析/写回，最后再还原源文件行尾。
    """
    newline = detect_newline(source_text)
    text = ensure_marker(source_text.replace("\r\n", "\n"))
    parser = _yaml()
    try:
        document = parser.load(text)
        if not isinstance(document, MutableMapping):
            raise WriterError("yaml_invalid", "capability book root must be a mapping")
        for item in writes:
            site_id = str(item.get("site_id") or "")
            fields = item.get("fields") or {}
            entry = _site_entry(document, site_id)
            status = entry.get("status")
            if not isinstance(status, MutableMapping):
                raise WriterError("yaml_invalid", f"site {site_id!r} missing status mapping")
            for field_name, field_value in fields.items():
                if isinstance(field_value, Mapping):
                    _assign_mapping(status, field_name, field_value)
                else:
                    status[field_name] = _scalarize(field_name, field_value)
        for key, value in (top_level or {}).items():
            document[key] = _scalarize(key, value)
        import io

        buffer = io.StringIO()
        parser.dump(document, buffer)
        dumped = buffer.getvalue()
    except WriterError:
        raise
    except Exception as exc:  # noqa: BLE001 - ruamel/YAML 解析写入失败统一转受控错误
        raise WriterError("yaml_write_failed", f"{type(exc).__name__}: {exc}") from exc
    return dumped.replace("\n", newline) if newline == "\r\n" else dumped


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    """同目录 `.tmp` → fsync → `os.replace`；任何异常清理临时文件（不留 `.tmp`）。"""
    temporary = path.with_name(path.name + ".tmp")
    try:
        with open(temporary, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:  # pragma: no cover - 清理失败不掩盖原始异常
            logger.warning("failed to clean temporary file: %s", temporary.name)
        raise


def write_atomic(path: str | Path, text: str) -> None:
    """原子写 UTF-8 文本（`os.replace` 同目录替换；失败不留 `.tmp`）。"""
    try:
        _write_bytes_atomic(Path(path), text.encode("utf-8"))
    except OSError as exc:
        raise WriterError("yaml_write_failed", f"cannot write {Path(path).name}: {exc}") from exc


def backup(path: str | Path) -> str:
    """复制一份逐字节备份，返回备份路径（`<yaml>.bak.<YYYYMMDDHHMMSS>`）。"""
    source = Path(path)
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    for index in count(0):
        suffix = stamp if index == 0 else f"{stamp}-{index}"
        target = source.with_name(source.name + BACKUP_SUFFIX + suffix)
        if not target.exists():
            break
    try:
        shutil.copy2(source, target)
    except OSError as exc:
        raise WriterError("backup_failed", f"cannot backup {source.name}: {exc}") from exc
    return str(target)


#: 能力书备份保留数量（与 DB 定时备份同值：最近 5 份）
BACKUP_KEEP = 5


def prune_backups(path: str | Path, keep: int = BACKUP_KEEP) -> list[str]:
    """只保留目标 YAML 最近 `keep` 份 `.bak.`，删除更旧的同名备份，返回删除文件名。"""
    source = Path(path)
    prefix = source.name + BACKUP_SUFFIX
    try:
        candidates = [p for p in source.parent.iterdir() if p.name.startswith(prefix) and p.is_file()]
    except OSError as exc:
        logger.warning("capability backup dir unreadable, skip prune: %s (%s)", source.parent, exc)
        return []
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    removed: list[str] = []
    for old in candidates[keep:]:
        try:
            old.unlink()
        except FileNotFoundError:
            logger.info("capability backup already removed: %s", old.name)
        except OSError as exc:
            logger.warning("capability backup prune failed: %s (%s)", old.name, exc)
        removed.append(old.name)
    return removed


def backup_and_prune(path: str | Path, keep: int = BACKUP_KEEP) -> str:
    """备份并立即裁剪（op apply 用；备份失败抛错，裁剪失败只记 warning 不阻断）。"""
    target = backup(path)
    try:
        prune_backups(path, keep=keep)
    except Exception:  # noqa: BLE001 - 清理失败不影响备份正确性
        logger.warning("capability backup prune failed after backup", exc_info=True)
    return target


def restore(path: str | Path, backup_path: str | Path) -> None:
    """用备份字节原子恢复目标文件（apply/reload 失败的回滚入口）。"""
    try:
        data = Path(backup_path).read_bytes()
    except OSError as exc:
        raise WriterError("backup_restore_failed", f"cannot read backup {Path(backup_path).name}: {exc}") from exc
    try:
        _write_bytes_atomic(Path(path), data)
    except OSError as exc:
        raise WriterError("backup_restore_failed", f"cannot restore {Path(path).name}: {exc}") from exc


__all__ = [
    "BACKUP_KEEP",
    "backup_and_prune",
    "BACKUP_SUFFIX",
    "MARKER_LINE",
    "WriterError",
    "apply_writes",
    "backup",
    "detect_newline",
    "ensure_marker",
    "read_text",
    "restore",
    "write_atomic",
]
