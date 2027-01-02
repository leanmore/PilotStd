# 模块：项目/监控/库根标准导入—文件意图日志（root_standard_import_journal）
"""库根标准导入的**文件意图日志**：不加 schema 的最小崩溃恢复锚点。

为什么不复用 `root_relocation_intents` 表：
- 两张既有意图表分别绑定 root_relocation / root_consistency 的字段与恢复语义，
  复用会被对方的启动恢复/回滚扫描误当成本家意图；
- 本 op 只做“移动 + 两本账 upsert”，加新表需要迁移与回滚方案；文件日志放在
  `<data>/maintenance/root_standard_import_journal.json`（与 DB 同数据目录），
  原子替换写入，不依赖 audit_logs（审计有保留期，不能当持久意图）。

状态判定（只读，dry-run 与 apply 共用）：
- `committed`：DB 两本账已指向目标且目标文件在、源文件不在 → 已完成，可清理；
- `rollback`：DB 未提交但目标文件在、源文件不在 → 需 `recover_intent` 移回源；
- `cleanup`：DB 未提交且源文件仍在、目标不在 → 等同未移动，视为已回滚，可清理；
- `ambiguous`：文件位置/指纹与意图不符（双在/双无/hash 变了）→ 保留，交人工。
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from pathlib import Path
from typing import Any

from pilotstd.core.file_utils import hash_file_content

logger = logging.getLogger("pilotstd.monitor.root_standard_import_journal")

#: 相对数据目录的意图日志位置（固定在 DB 同目录，随数据卷备份）
JOURNAL_REL_PATH = Path("maintenance") / "root_standard_import_journal.json"
# 日志格式版本固定为 1：不支持版本直接拒绝，避免旧/未来格式被误读
JOURNAL_VERSION = 1

STATE_COMMITTED = "committed"
STATE_ROLLBACK = "rollback"
STATE_CLEANUP = "cleanup"
STATE_AMBIGUOUS = "ambiguous"


class JournalError(RuntimeError):
    """意图日志不可读/结构不合法：apply 必须拒绝写入，避免丢弃未决意图。"""


def data_dir_from_db_path(db_path: str) -> str:
    """由 DB 文件路径推出数据目录（意图日志与 DB 同目录）。"""
    text = str(db_path or "")
    # 内存库没有同目录可放日志，返回空串让调用方按“无日志”处理；生产/测试都是文件库
    if not text or text == ":memory:":
        return ""
    return str(Path(text).resolve().parent)


def data_dir_from_conn(conn: sqlite3.Connection) -> str:
    """由 SQLite 连接反推数据目录（供 `build_plan(conn)` 直接调用时用）。"""
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
    # 只读连接也支持该 PRAGMA；异常时降级为无日志，不阻断只读盘点
    except Exception as exc:  # noqa: BLE001 - 诊断信息必须留痕（G-050）
        logger.warning("读取 database_list 失败，按无意图日志处理: %s", exc)  # i18n-allow: 内部运维日志
        return ""
    file_path = str(row[2] or "") if row is not None else ""
    # 内存库或空路径没有同目录可放日志：按无日志处理，不阻断只读盘点
    if not file_path or file_path == ":memory:":
        return ""
    return str(Path(file_path).resolve().parent)


def journal_path(data_dir: str | Path) -> Path:
    """返回意图日志绝对路径。"""
    return Path(data_dir) / JOURNAL_REL_PATH


def entry_key(entry: dict[str, Any]) -> str:
    """意图条目的稳定键：优先 entry_id，手工构造的条目退回字段组合。"""
    entry_id = str(entry.get("entry_id") or "")
    if entry_id:
        return entry_id
    return "|".join(
        [
            str(entry.get("action") or ""),
            str(entry.get("source") or ""),
            str(entry.get("target") or ""),
            str(entry.get("sha256") or ""),
        ]
    )


def load_intents(data_dir: str | Path) -> list[dict[str, Any]]:
    """读取意图列表；文件不存在视为空，结构损坏抛 `JournalError`。"""
    # 数据目录为空说明无法定位日志：按无日志处理，只读不报错
    if not str(data_dir or ""):
        return []
    path = journal_path(data_dir)
    # 日志文件不存在即无未决意图；首次 apply 前不创建空文件，避免把“无意图”写成残留
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise JournalError(f"journal unreadable: {path}: {exc}") from exc
    # 结构/版本不符：拒绝读取，避免把损坏日志当成“无意图”而丢恢复锚点
    if not isinstance(payload, dict) or int(payload.get("version") or 0) != JOURNAL_VERSION:
        raise JournalError(f"journal version unsupported: {path}")
    intents = payload.get("intents")
    # 条目必须都是对象；脏日志一律拒绝，交人工而不是猜着恢复
    if not isinstance(intents, list) or any(not isinstance(item, dict) for item in intents):
        raise JournalError(f"journal intents malformed: {path}")
    return [dict(item) for item in intents]


def save_intents(data_dir: str | Path, intents: list[dict[str, Any]]) -> None:
    """原子写入意图列表；空列表删除日志文件（不留空壳）。

    先写同目录 `.tmp` 再 `os.replace`，避免进程在写一半时崩溃留下半个 JSON。
    """
    # 数据目录为空时拒绝写入：避免把意图写到当前工作目录/错误位置
    if not str(data_dir or ""):
        raise JournalError("journal data_dir is empty; refuse to write intents")
    path = journal_path(data_dir)
    # 空列表删除日志文件，不留空壳；非空才原子替换写入，避免残留空意图
    if not intents:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.error("删除已清空的导入意图日志失败: %s: %s", path, exc)  # i18n-allow: 内部运维日志
            raise
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        payload = {"version": JOURNAL_VERSION, "intents": intents}
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        logger.error("写入导入意图日志失败: %s: %s", path, exc)  # i18n-allow: 内部运维日志
        raise


def _sha(path: str) -> str:
    """统一内容指纹（项目混合哈希，禁止 hashlib 直算文件指纹）。"""
    return hash_file_content(path)


def _norm(path: str) -> str:
    """路径比较口径：绝对化 + 大小写归一（Windows 盘符/大小写不敏感）。"""
    return os.path.normcase(os.path.abspath(path)) if path else ""


def _db_committed(conn: sqlite3.Connection, entry: dict[str, Any]) -> bool:
    """DB 两本账是否已是“提交后”状态（与 apply 的同事务审计写入互为印证）。"""
    target = str(entry.get("target") or "")
    digest = str(entry.get("sha256") or "")
    # 缺目标路径/指纹无法证明已提交，按未提交处理，避免误判为已完成
    if not target or not digest:
        return False
    fi = conn.execute("SELECT * FROM file_index WHERE file_path=?", (target,)).fetchone()
    # 目标行不存在或 hash 不符：账本尚未指向本次导入的这份文件，不能算完成
    if fi is None or str(fi["file_hash"] or "") != digest:
        return False
    # 目标行挂 missing：不算完成，交日志状态机继续判定并暴露给 dry-run
    if str(fi["file_status"] or "active") != "active":
        return False
    action = str(entry.get("action") or "")
    if action == "replace_stale":
        std = conn.execute("SELECT * FROM standards WHERE id=?", (int(entry.get("standard_id") or 0),)).fetchone()
        if std is None:
            return False
        return (
            str(std["sha256"] or "") == digest
            and int(std["size"] or 0) == int(entry.get("size") or 0)
            and _norm(str(std["local_path"] or "")) == _norm(target)
            and str(std["scan_status"] or "") == "indexed"
        )
    expected = entry.get("expected") or {}
    code = str(expected.get("code") or "")
    name = str(expected.get("name") or "")
    std = conn.execute(
        "SELECT 1 FROM standards WHERE sha256=? AND code=? AND name=? AND size=?"
        " AND local_path=? AND scan_status='indexed'",
        (digest, code, name, int(entry.get("size") or 0), target),
    ).fetchone()
    return std is not None


def classify_intents(conn: sqlite3.Connection, intents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """逐条判定意图状态；返回 `[{entry, state, reason}]`，不修改文件/DB/日志。"""
    results: list[dict[str, Any]] = []
    for entry in intents:
        source = str(entry.get("source") or "")
        target = str(entry.get("target") or "")
        digest = str(entry.get("sha256") or "")
        source_ok = bool(source) and os.path.isfile(source)
        target_ok = bool(target) and os.path.isfile(target)
        state = STATE_AMBIGUOUS
        reason = ""
        if _db_committed(conn, entry):
            # DB 已提交只认“目标在、源不在”；文件被挪走时不能当完成，交人工核对
            if target_ok and not source_ok:
                state, reason = STATE_COMMITTED, "db_and_file_committed"
            else:
                reason = "journal_db_file_mismatch"
        elif target_ok and not source_ok:
            # 文件已移动但 DB 未提交：这是崩溃窗口，唯一自动恢复动作是把文件移回源
            if _sha(target) == digest:
                state, reason = STATE_ROLLBACK, "uncommitted_target_present"
            else:
                reason = "target_hash_mismatch"
        elif source_ok and not target_ok:
            # 意图写了但文件没动，或进程内失败已移回；无半状态，视为已回滚
            if _sha(source) == digest:
                state, reason = STATE_CLEANUP, "uncommitted_source_present"
            else:
                reason = "source_hash_mismatch"
        else:
            # 双在/双无无法判定文件归属，既不自动移也不自动删
            reason = "file_state_ambiguous"
        results.append({"entry": entry, "state": state, "reason": reason})
    return results


__all__ = [
    "JOURNAL_REL_PATH",
    "JOURNAL_VERSION",
    "STATE_AMBIGUOUS",
    "STATE_CLEANUP",
    "STATE_COMMITTED",
    "STATE_ROLLBACK",
    "JournalError",
    "classify_intents",
    "data_dir_from_conn",
    "data_dir_from_db_path",
    "entry_key",
    "journal_path",
    "load_intents",
    "save_intents",
]
