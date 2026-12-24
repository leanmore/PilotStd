"""reconcile 列表 sxx/sxrq 与本地状态比对（漂移确认入口，不写 detail 证据）。"""

# 约定：
# 一、列表一致才刷新 list_at；列表永不作 L2 正文证据，也不写 detail_at。
# 二、sxx/sxrq 任一为空都算 null-safe：不判漂移，但必须置 next_check_at 进 detail 复检队列。
# 三、不一致时同一 UPDATE 写 status=待确认 与 next_check_at，避免使用层先读到旧现行。
# 四、状态仲裁只在抓取层；详情复检成功后才由既有 confirm 路径写 status/evidence/detail_at。

from __future__ import annotations

from datetime import date
from typing import Any, Mapping, cast

from pilotstd.core.status import Status

from .normalization import map_flk_status, parse_flk_date


def _ensure_validity_row(db: Any, document_id: int, now: str) -> dict[str, Any]:
    """旧文档缺 legal_validity 行时补待确认行，不能把缺行当现行或忽略漂移检测。"""
    row = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (document_id,))
    # 已有 validity 行直接返回，避免重复插入覆盖既有证据。
    if row is not None:
        return cast("dict[str, Any]", row)
    db.execute(
        "INSERT INTO legal_validity (legal_document_id, status, last_status, evidence, evidence_level, "
        "last_checked_at, next_check_at, check_count, manual_confirmed_at) VALUES (?, ?, '', '', 'L2', ?, ?, 0, '')",
        (document_id, Status.PENDING.value, now, now),
    )
    return cast(
        "dict[str, Any]",
        db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (document_id,)),
    )


def reconcile_existing_row(
    db: Any,
    *,
    source_site: str,
    row: Mapping[str, Any],
    now: str,
    today: str,
) -> str:
    """比对一行已存在文档：返回 missing/consistent/drift/null。"""
    bbbs = str(row.get("bbbs") or "").strip()
    existing = db.fetchone("SELECT id FROM legal_document WHERE source_site=? AND source_doc_id=?", (source_site, bbbs))
    # 本地不存在由调用方入队补抓；这里只负责已存在文档的状态比对。
    if existing is None:
        return "missing"
    document_id = int(existing["id"])
    validity = _ensure_validity_row(db, document_id, now)
    raw_sxx = row.get("sxx")
    raw_sxrq = row.get("sxrq")
    effective = parse_flk_date(raw_sxrq)
    # null-safe：任一为空都不拿空值否决本地状态，但必须进入 detail 队列。
    # 空 sxx/sxrq 不是漂移依据，但必须排 detail 复检，避免漏检状态变化。
    if raw_sxx in (None, "") or not effective:
        db.execute(
            "UPDATE legal_validity SET next_check_at=?, coverage_annotation=? WHERE legal_document_id=?",
            (now, "null-sxx-待核", document_id),  # i18n-allow: 抓取层内部覆盖标注，不是 UI 文案
        )
        return "null"
    observed = map_flk_status(raw_sxx, effective, date.fromisoformat(today))
    local_status = str(validity["status"] or "")
    if observed == local_status:
        next_check = (
            f"{effective}T00:00:00+08:00" if observed == Status.UPCOMING.value else str(validity["next_check_at"] or "")
        )
        db.execute(
            "UPDATE legal_validity SET list_at=?, next_check_at=?, last_checked_at=? WHERE legal_document_id=?",
            (now, next_check, now, document_id),
        )
        return "consistent"
    # 列表观测不一致：先写保守待核并立即排队，绝不借列表刷新 detail_at/evidence。
    db.execute(
        "UPDATE legal_validity SET status=?, last_status=?, next_check_at=?, last_checked_at=? "
        "WHERE legal_document_id=?",
        (Status.PENDING.value, local_status, now, now, document_id),
    )
    return "drift"
