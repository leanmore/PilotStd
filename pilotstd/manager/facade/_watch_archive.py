# 模块：项目/管理器/门面/_监听归档脚本
"""Win 文件监听「落盘即归档」的单文件入口（2026-12-07，#9）。

## 背景

`pilotstd/scan/watcher.py` 过去只把新文件 upsert 进 `file_index`，用户把文件丢进
标准库目录后**不会**被归档（`docs/onboarding/08-known-boundaries.md` #3）。本模块是
watcher 回调的实现：解析文件名 → 走**既有**归档入口 `archive_standards()`（不新写
归档/搬移/去重算法）→ 逐条原因落日志。

## 环终止（必须）

归档会把文件 move 进目标目录，watchdog 会再发 moved/created 事件；若再次进入归档，
就会出现「归档 → 事件 → 再归档」环。判据：

1. **目标路径 == 源路径** ⇒ 已在归档位置，跳过（`FileMover.normalize_filename` 与
   organizer 同一实现，见 `OrganizerCore.target_path`）；
2. 目标已存在且内容相同 ⇒ 交给 organizer 的 dedup 分支（`outcome=dedup_skipped`），
   记 INFO 不告警，不产生冲突待确认记录。

## 失败可见（必须）

`archive_standards()` 的 `result["items"]` 带 `outcome/reason_code/reason`；本模块按
`moved/word_mirrored`（成功）、`dedup_skipped`（预期跳过）、其余（未移动）分级记录，
**不得静默**。通知用 `notify=False`：单文件自动归档不刷屏（批次汇总由用户主动操作负责）。
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - 仅类型检查用
    from ._organize import OrganizeHandler

logger = logging.getLogger(__name__)

#: 视为「已归档成功」的逐条 outcome（与 `pilotstd/manager/organize/result_items.py` 同键）
_SUCCESS_OUTCOMES = frozenset({"moved", "word_mirrored"})
#: 视为「预期跳过、不算失败」的逐条 outcome（去重/已在位/待确认）
_EXPECTED_SKIP_OUTCOMES = frozenset({"dedup_skipped", "skipped_exists", "conflict_pending", "skipped_pending"})


def archive_watched_file(handler: "OrganizeHandler", path: str) -> dict[str, Any]:
    """把 watcher 上报的单个落盘文件交给 `archive_standards()` 归档；返回结构化结果。

    返回键：`path` / `outcome` / `moved` / `reason_code` / `reason` /（可归档时）`target`。
    任何异常由调用方（watcher timer）兜底；本函数内部不吞归档异常。
    """
    result: dict[str, Any] = {
        "path": path,
        "outcome": "skipped",
        "moved": 0,
        "reason_code": "",
        "reason": "",
    }
    core = handler._core
    parser = getattr(core, "parser", None)
    parsed = parser.parse(os.path.basename(path)) if parser is not None else None
    if parsed is None:
        result.update(
            outcome="unparsed",
            reason_code="unparsed_filename",
            reason="文件名无法解析为标准号",  # i18n-allow: 机器键 reason_code 为准，本文案仅内部日志
        )
        # i18n-allow: 内部运维日志
        logger.info("watcher 自动归档跳过（文件名不可解析）: %s", path)
        return result

    parsed.source_path = path
    target = ""
    try:
        target = handler.target_path(parsed)
    except Exception:  # noqa: BLE001 - 目标路径算不出时仍可交给归档入口判定（由归档记原因）
        # i18n-allow: 内部运维日志
        logger.warning("watcher 自动归档：目标路径计算失败，继续走归档入口: %s", path, exc_info=True)
    result["target"] = target
    if target and _same_path(target, path):
        result.update(
            outcome="already_archived",
            reason="文件已在归档目标位置",  # i18n-allow: 机器键 outcome 为准，本文案仅内部日志
        )
        logger.debug("watcher 自动归档跳过（已在归档目标位置）: %s", path)  # i18n-allow: 内部运维日志
        return result

    archive_result = handler.archive_standards([parsed], notify=False)
    entries = [entry for entry in (archive_result.get("items") or []) if isinstance(entry, dict)]
    entry = entries[0] if entries else {}
    moved = int(archive_result.get("moved", 0) or 0)
    outcome = str(entry.get("outcome", "") or ("moved" if moved else "skipped"))
    result.update(
        outcome=outcome,
        moved=moved,
        reason_code=str(entry.get("reason_code", "") or ""),
        reason=str(entry.get("reason", "") or ""),
    )
    _log_outcome(result, str(entry.get("to", "") or ""))
    return result


def _same_path(left: str, right: str) -> bool:
    """路径比较（Windows 大小写/分隔符不敏感；用 normcase+abspath，安全）。"""
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(os.path.abspath(right))


def _log_outcome(result: dict[str, Any], dst: str) -> None:
    """按逐条 outcome 分级记录（成功 INFO / 预期跳过 INFO / 未移动 WARNING），禁止静默。"""
    outcome = str(result.get("outcome", ""))
    if outcome in _SUCCESS_OUTCOMES:
        # i18n-allow: 内部运维日志
        logger.info("watcher 自动归档完成: %s -> %s", result.get("path", ""), dst or result.get("target", ""))
        return
    if outcome in _EXPECTED_SKIP_OUTCOMES:
        # i18n-allow: 内部运维日志
        logger.info(  # i18n-allow: 内部运维日志
            "watcher 自动归档跳过: path=%s outcome=%s reason_code=%s reason=%s",
            result.get("path", ""),
            outcome,
            result.get("reason_code", ""),
            result.get("reason", ""),
        )
        return
    # i18n-allow: 内部运维日志
    logger.warning(  # i18n-allow: 内部运维日志
        "watcher 自动归档未移动: path=%s outcome=%s reason_code=%s reason=%s",
        result.get("path", ""),
        outcome,
        result.get("reason_code", ""),
        result.get("reason", ""),
    )
