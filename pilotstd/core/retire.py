"""0.274.17：唯一 retire 原语（移隔离 + 可选 ledger），禁止各模块各写一套移动逻辑。

签名固定（PR3 依赖）：
    retire_path(path, *, root, quarantine_root=None, reason, ledger=None)

- 缺省隔离根：<root>/_quarantine/retention/<YYYYMMDD>/<相对路径>
- 附件（data/announcements）显式传 quarantine_root，不另写第二套移动逻辑。
- ledger 是可选回调 `(action: str, detail: dict) -> None`；失败不撤销已完成的移动，
  调用方必须根据异常决定是否重试/告警。
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

Ledger = Callable[[str, dict[str, Any]], None]


def retire_path(
    path: str,
    *,
    root: str,
    quarantine_root: str | None = None,
    reason: str,
    ledger: Ledger | None = None,
) -> str:
    """把 `path` 移入库内隔离区，返回新路径；不做删除。"""
    root_path = Path(root).resolve()
    source = Path(path).resolve()
    if not source.exists():
        raise FileNotFoundError(str(source))
    try:
        relative = source.relative_to(root_path)
    except ValueError as exc:
        raise ValueError(f"retire 源不在库根内: {source}") from exc  # i18n-allow: 内部异常
    if quarantine_root is None:
        stamp = datetime.now().strftime("%Y%m%d")
        quarantine_root = str(root_path / "_quarantine" / "retention" / stamp)
    target = Path(quarantine_root).resolve() / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(str(target))
    shutil.move(str(source), str(target))
    detail = {
        "source": str(source),
        "target": str(target),
        "reason": reason,
        "root": str(root_path),
    }
    if ledger is not None:
        ledger("RETENTION_RETIRE", detail)
    return str(target)


__all__ = ["Ledger", "retire_path"]
