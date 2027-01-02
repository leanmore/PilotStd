# 模块：项目/监控/库根标准导入—候选分类（root_standard_import_classify）
"""库根标准 PDF 的只读分类与证据构造（`root_standard_import` 的纯判定层）。

判定顺序（先磁盘后账本，任一歧义即 `needs_review`）：
1. 目标目录不存在 / 目标同名冲突 / 目标同内容 → review 或 skip；
2. file_index 目标行 → review；源行同 hash active → skip，否则 review；
3. standards：同 hash 已在别处（活路径）→ 新导入 skip / 旧记录待修 review；
   同代号+名称多行 → review；大小不符 → review；
4. 无记录 → `new_import`（要求目标空闲、无同 hash 索引、无其他候选）；
5. 唯一记录且同名同大小：旧路径缺失 → `replace_stale`（`basis` 明示证据）；
   旧路径仍存在 → review（旧版仍在，不归本 op 处理）。

本层不写库、不移动文件、不写日志；所有分支只返回计划项（含 basis/evidence）。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from pilotstd.core.file_utils import hash_file_content
from pilotstd.core.registration_validity import TABLE_FILE_INDEX, is_live_registration
from pilotstd.organizer.industry_lookup import get_folder_name

ACTION_NEW = "new_import"
ACTION_REPLACE = "replace_stale"
ACTION_RECOVER = "recover_intent"
ACTION_REVIEW = "needs_review"
ACTION_SKIP = "skip"
EXECUTABLE_ACTIONS = (ACTION_NEW, ACTION_REPLACE, ACTION_RECOVER)
IMPORT_ACTIONS = (ACTION_NEW, ACTION_REPLACE)
CATEGORIES = (ACTION_NEW, ACTION_REPLACE, ACTION_RECOVER, ACTION_REVIEW, ACTION_SKIP)
# 判定顺序：先磁盘目标，再 file_index，最后 standards；可执行项附 basis，其余附 reason/evidence。
_PART_RE = re.compile(r"第\s*(\d+)\s*部分")  # i18n-allow: 标准文件名分册标记（数据值）


def _code_candidates(parsed: Any) -> list[str]:
    """复用扫描入库的代号候选口径（归一 logical_code + 原始别名 + canonical），不造第二套归一。"""
    # 延迟导入：manager 包初始化较重，且只在真正解析到标准时才需要
    from pilotstd.manager.scheduled_service import _scan_code_candidates

    return _scan_code_candidates(parsed)


def same_path(left: str, right: str) -> bool:
    """路径比较：绝对化 + 大小写归一，兼容 Windows 盘符/大小写差异。"""
    # 空路径不参与比较：避免两个空串被误判为同一路径而命中错误候选
    if not left or not right:
        return False
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(os.path.abspath(right))


def base_item(
    *,
    source: str,
    filename: str,
    digest: str,
    size: int,
    parsed: Any = None,
    codes: list[str] | None = None,
) -> dict[str, Any]:
    """计划项骨架：可 JSON 序列化，不含 parser 对象/正文。"""
    item: dict[str, Any] = {
        "action": ACTION_REVIEW,
        "reason": "",
        "source": source,
        "filename": filename,
        "target": "",
        "folder": "",
        "sha256": digest,
        "size": int(size),
        "logical_code": "",
        "number": 0,
        "year": 0,
        "part": -1,
        "std_name": "",
        "raw_number": "",
        "code_candidates": list(codes or []),
        "standard_id": 0,
        "old_sha256": "",
        "old_local_path": "",
        "file_move": False,
        "basis": [],
        "evidence": {},
    }
    if parsed is not None:
        item.update(
            {
                "logical_code": str(getattr(parsed, "logical_code", "") or ""),
                "number": int(getattr(parsed, "number", 0) or 0),
                "year": int(getattr(parsed, "year", 0) or 0),
                # 与 file_index 约定一致：无分册号存 -1
                "part": int(parsed.part) if getattr(parsed, "part", None) is not None else -1,
                "std_name": str(getattr(parsed, "std_name", "") or ""),
                "raw_number": str(getattr(parsed, "raw_number", "") or getattr(parsed, "number", 0) or ""),
            }
        )
    return item


def review(item: dict[str, Any], reason: str, evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    """标为 needs_review（apply 不碰），可附证据。"""
    item["action"] = ACTION_REVIEW
    item["reason"] = reason
    if evidence is not None:
        item["evidence"] = evidence
    return item


def skip(item: dict[str, Any], reason: str, evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    """标为 skip（已有登记/同 hash/目标已有同内容），避免重复导入。"""
    item["action"] = ACTION_SKIP
    item["reason"] = reason
    if evidence is not None:
        item["evidence"] = evidence
    return item


def _parsed_complete(parsed: Any) -> bool:
    """解析结果是否足够安全落账：代号/名称/编号/年份缺一不可，缺了不猜。"""
    return (
        bool(str(getattr(parsed, "logical_code", "") or "").strip())
        and bool(str(getattr(parsed, "std_name", "") or "").strip())
        and int(getattr(parsed, "number", 0) or 0) > 0
        and int(getattr(parsed, "year", 0) or 0) > 0
    )


def _target_info(
    base: Path,
    folder: str,
    source: str,
    target: Path,
    digest: str,
    file_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """目标目录/目标文件/两本账的现状（只读）。"""
    # 目标同名状态必须查盘（不只查账）：账上无行但盘上已有文件时，覆盖就是事故
    target_exists = target.exists() or target.is_symlink()
    target_hash = hash_file_content(str(target)) if target.is_file() else ""
    fi_source: list[dict[str, Any]] = []
    fi_target: list[dict[str, Any]] = []
    fi_same_hash: list[dict[str, Any]] = []
    for row in file_rows:
        path = str(row.get("file_path") or "")
        if same_path(path, source):
            fi_source.append(row)
        if same_path(path, str(target)):
            fi_target.append(row)
        if digest and str(row.get("file_hash") or "") == digest:
            fi_same_hash.append(row)
    return {
        "target_dir_exists": (base / folder).is_dir(),
        "target_exists": target_exists,
        "target_hash": target_hash,
        "fi_source": fi_source,
        "fi_target": fi_target,
        "fi_same_hash": fi_same_hash,
    }


def _standard_candidates(
    std_rows: list[dict[str, Any]],
    codes: list[str],
    name: str,
    size: int,
    digest: str,
    source: str,
    target: str,
) -> dict[str, list[dict[str, Any]]]:
    """按代号+名称/大小、hash、路径三口径找 standards 候选（只读内存命中）。"""
    # standards 无 number/year/part 列：身份用 code+name+size，另查 hash/路径找副本与悬挂记录
    code_set = set(codes)
    identity: list[dict[str, Any]] = []
    code_name: list[dict[str, Any]] = []
    code_rows: list[dict[str, Any]] = []
    hash_rows: list[dict[str, Any]] = []
    path_rows: list[dict[str, Any]] = []
    for row in std_rows:
        if str(row.get("code") or "") in code_set:
            code_rows.append(row)
            if str(row.get("name") or "") == name:
                code_name.append(row)
                if int(row.get("size") or 0) == int(size):
                    identity.append(row)
        if digest and str(row.get("sha256") or "") == digest:
            hash_rows.append(row)
        local_path = str(row.get("local_path") or "")
        if same_path(local_path, source) or same_path(local_path, target):
            path_rows.append(row)
    return {
        "identity": identity,
        "code_name": code_name,
        "code_rows": code_rows,
        "hash_rows": hash_rows,
        "path_rows": path_rows,
    }


def _std_live(row: dict[str, Any]) -> bool:
    """standards.local_path 指向的文件当前是否存在（判活）。"""
    path = str(row.get("local_path") or "")
    return bool(path) and os.path.exists(path)


def _title_and_part(name: str) -> tuple[str, int | None]:
    """拆名称的“基础标题 + 分册号”，供判定改过名的旧记录是否可能是同一份标准。"""
    match = _PART_RE.search(name)
    if match:
        return name[: match.start()].strip(), int(match.group(1))
    return name.strip(), None


def _same_title_candidate(row_name: str, parsed_name: str, parsed_part: int | None) -> bool:
    """同代号旧行是否像同一份标准：标题相同/前缀包含，且分册不冲突。

    仅凭“同代号+大小不同”不足以识别改过名的旧记录；但标题明显不同（如 713 与其它
    GB/T）不能当候选，避免把无关标准的旧行误配到本文件。
    """
    row_title, row_part = _title_and_part(row_name)
    parsed_title, parsed_name_part = _title_and_part(parsed_name)
    # 标题需相同或一方包含另一方（旧名可能被改短/加长）；否则不视为同一份，避免误配
    if not row_title or not parsed_title:
        return False
    # 标题明显不同的其它标准旧行不能当候选，否则会把无关标准拖进人工核对
    if not (row_title == parsed_title or row_title.startswith(parsed_title) or parsed_title.startswith(row_title)):
        return False
    effective_part = parsed_part if parsed_part is not None else parsed_name_part
    # 任一方没有分册标记时无法排除是同一份；都有标记则必须同分册
    if effective_part is None or row_part is None:
        return True
    return row_part == effective_part

def _fi_brief(row: dict[str, Any]) -> dict[str, Any]:
    """file_index 行证据摘要（只读展示，截断由调用方）。"""
    path = str(row.get("file_path") or "")
    return {
        "id": int(row.get("id") or 0),
        "file_path": path,
        "file_hash": str(row.get("file_hash") or ""),
        "file_status": str(row.get("file_status") or "active"),
        "path_exists": bool(path) and os.path.exists(path),
    }


def _std_brief(row: dict[str, Any]) -> dict[str, Any]:
    """standards 行证据摘要（旧路径是否存在、旧 hash/大小/状态）。"""
    local_path = str(row.get("local_path") or "")
    return {
        "id": int(row.get("id") or 0),
        "code": str(row.get("code") or ""),
        "name": str(row.get("name") or ""),
        "size": int(row.get("size") or 0),
        "sha256": str(row.get("sha256") or ""),
        "scan_status": str(row.get("scan_status") or ""),
        "local_path": local_path,
        "path_exists": bool(local_path) and os.path.exists(local_path),
    }


def _evidence(item: dict[str, Any], info: dict[str, Any], cand: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """汇总计划项证据：目标/索引/标准行现状 + 旧记录字段，供人工确认 basis。"""
    # 证据列表最多 5 条，避免大候选集把 dry-run 响应撑爆；完整候选留待人工查库
    std_rows = cand["code_name"] or cand["hash_rows"] or cand["path_rows"] or cand["code_rows"]
    return {
        "target_dir_exists": info["target_dir_exists"],
        "target_exists": info["target_exists"],
        "target_hash": info["target_hash"],
        "file_index_at_source": len(info["fi_source"]),
        "file_index_at_target": len(info["fi_target"]),
        "file_index_same_hash": len(info["fi_same_hash"]),
        "file_index_same_hash_rows": [_fi_brief(row) for row in info["fi_same_hash"][:5]],
        "standard_rows_code_name": [_std_brief(row) for row in cand["code_name"][:5]],
        "standard_rows_same_code": [_std_brief(row) for row in cand["code_rows"][:5]],
        "standard_rows_same_hash": [_std_brief(row) for row in cand["hash_rows"][:5]],
        "standard_rows": [_std_brief(row) for row in std_rows[:5]],
    }


def _replace_or_review(
    item: dict[str, Any],
    info: dict[str, Any],
    candidate: dict[str, Any],
    cand: dict[str, list[dict[str, Any]]],
    digest: str,
) -> dict[str, Any]:
    """唯一 standards 记录的分支：旧路径缺失才允许 replace_stale，否则留人工。"""
    # 旧路径仍存在时绝不自动替换：旧版替换属于 root_consistency 语义，本 op 只做导入
    old_path = str(candidate.get("local_path") or "")
    old_exists = bool(old_path) and os.path.exists(old_path)
    old_sha = str(candidate.get("sha256") or "")
    if old_exists:
        same_hash = bool(old_path) and hash_file_content(old_path) == digest
        # 旧路径另有同内容副本：已归档，不重复导入；旧路径仍存在但内容不同：旧版仍在，交人工
        # 只有“旧路径不在库根”时才算已归档；旧路径恰是 root 文件本身时不能跳过
        if same_hash and not same_path(old_path, item["source"]):
            return skip(item, "same_hash_standard", _evidence(item, info, cand))
        return review(item, "standard_path_alive", _evidence(item, info, cand))
    item["action"] = ACTION_REPLACE
    item["standard_id"] = int(candidate.get("id") or 0)
    item["old_sha256"] = old_sha
    item["old_local_path"] = old_path
    basis = ["same_code_name_size", "old_path_missing" if old_path else "old_path_empty"]
    basis.append("root_hash_differs_from_record" if old_sha != digest else "hash_matches_old_record")
    basis += ["unique_standard_row", "no_other_same_hash_copy", "target_free"]
    item["basis"] = basis
    item["evidence"] = _evidence(item, info, cand)
    return item


def _standards_dispatch(
    item: dict[str, Any],
    info: dict[str, Any],
    cand: dict[str, list[dict[str, Any]]],
    digest: str,
) -> dict[str, Any]:
    """在目标/索引检查通过后，按 standards 候选决定 new/replace/skip/review。"""
    # 多行/大小不符/同 hash 已归档在别处：信息不足，不能自动择一
    identity = cand["identity"]
    code_name = cand["code_name"]
    identity_ids = {int(row.get("id") or 0) for row in identity}
    foreign_hash = [row for row in cand["hash_rows"] if int(row.get("id") or 0) not in identity_ids]
    if foreign_hash:
        live = [row for row in foreign_hash if _std_live(row)]
        # 同 hash 已归档在别处：新导入直接跳过；旧记录待修时交人工，避免制造双份
        if live and identity:
            return review(item, "same_hash_standard_path_alive", _evidence(item, info, cand))
        if live:
            return skip(item, "same_hash_standard", _evidence(item, info, cand))
        return review(item, "same_hash_standard_path_missing", _evidence(item, info, cand))
    if len(code_name) > 1:
        return review(item, "multiple_standard_rows", _evidence(item, info, cand))
    # 同名同代号仅大小不同：不足以证明是同一份，交人工核对 size
    if len(code_name) == 1 and not identity:
        return review(item, "standard_size_mismatch", _evidence(item, info, cand))
    other_paths = [row for row in cand["path_rows"] if int(row.get("id") or 0) not in identity_ids]
    if other_paths:
        return review(item, "standard_path_conflict", _evidence(item, info, cand))
    live_fi = [row for row in info["fi_same_hash"] if is_live_registration(row, TABLE_FILE_INDEX)]
    # 无 identity 记录才可能 new_import；以下逐项排除同 hash/同名副本，避免重复入库
    if not identity:
        # 同代号、同标题/同分册但名称不同：可能是改过名/改过大小的旧记录，不能当无记录新建
        parsed_part = int(item["part"]) if int(item["part"]) >= 0 else None
        same_title_others = [
            row
            for row in cand["code_rows"]
            if str(row.get("name") or "") != item["std_name"]
            and _same_title_candidate(str(row.get("name") or ""), item["std_name"], parsed_part)
        ]
        if same_title_others:
            return review(item, "standard_name_mismatch", _evidence(item, info, cand))
        if live_fi:
            return skip(item, "same_hash_indexed", _evidence(item, info, cand))
        if info["fi_same_hash"]:
            return review(item, "same_hash_index_row_dead", _evidence(item, info, cand))
        item["action"] = ACTION_NEW
        item["basis"] = [
            "parse_ok",
            "no_standard_row",
            "no_index_row",
            "target_dir_exists",
            "target_free",
            "root_hash_unique",
        ]
        item["evidence"] = _evidence(item, info, cand)
        return item
    # 唯一 identity 记录但同 hash 已在别的活路径：旧记录待修 + 副本存在，不能自动择一
    if live_fi:
        return review(item, "same_hash_indexed", _evidence(item, info, cand))
    if info["fi_same_hash"]:
        return review(item, "same_hash_index_row_dead", _evidence(item, info, cand))
    return _replace_or_review(item, info, identity[0], cand, digest)


def _dispatch(
    item: dict[str, Any],
    info: dict[str, Any],
    cand: dict[str, list[dict[str, Any]]],
    digest: str,
) -> dict[str, Any]:
    """根上目标状态 → file_index 状态 → standards 状态的顺序判定（先磁盘后账本）。"""
    # 目标同名同内容按重复跳过（不重复导入）；不同内容/目录冲突一律人工，绝不覆盖
    if not info["target_dir_exists"]:
        return review(item, "target_dir_missing", _evidence(item, info, cand))
    if info["target_exists"]:
        # 目标同名：同内容按重复跳过；不同内容/目录冲突一律人工，绝不覆盖
        if info["target_hash"] and info["target_hash"] == digest:
            return skip(item, "dup_at_target", _evidence(item, info, cand))
        return review(item, "target_conflict", _evidence(item, info, cand))
    if info["fi_target"]:
        return review(item, "target_indexed", _evidence(item, info, cand))
    if info["fi_source"]:
        matched = any(
            str(row.get("file_hash") or "") == digest and str(row.get("file_status") or "active") == "active"
            for row in info["fi_source"]
        )
        # 源路径已有同 hash active 行：已登记；hash 不同或挂 missing：不猜，交人工
        if matched:
            return skip(item, "already_indexed_source", _evidence(item, info, cand))
        return review(item, "file_index_source_state", _evidence(item, info, cand))
    return _standards_dispatch(item, info, cand, digest)


def classify_root_pdf(
    entry: Path,
    base: Path,
    parser: Any,
    file_rows: list[dict[str, Any]],
    std_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """对一个库根直接 PDF 生成带证据/动作的计划项；不写盘、不写库。"""
    # 每个根 PDF 只解析一次、哈希一次；解析失败/字段不完整只出 review，不猜目标目录
    name = entry.name
    source = str(entry)
    size = entry.stat().st_size
    digest = hash_file_content(source)
    parsed = parser.parse(name)
    codes = _code_candidates(parsed) if parsed is not None else []
    item = base_item(source=source, filename=name, digest=digest, size=size, parsed=parsed, codes=codes)
    # 哈希为空说明文件不可读/被占用：不猜内容，标 needs_review 留人工
    if not digest:
        return review(item, "unreadable", {"detail": "hash_file_content returned empty"})
    if parsed is None:
        return review(item, "parse_failed")
    # 解析字段不完整时不落账，避免把残缺元数据写进两本账
    if not _parsed_complete(parsed):
        return review(item, "parse_insufficient")
    folder = get_folder_name(parsed.logical_code)
    target = base / folder / name
    item.update({"folder": folder, "target": str(target)})
    info = _target_info(base, folder, source, target, digest, file_rows)
    cand = _standard_candidates(std_rows, codes, item["std_name"], size, digest, source, str(target))
    return _dispatch(item, info, cand, digest)


__all__ = [
    "ACTION_NEW",
    "ACTION_RECOVER",
    "ACTION_REPLACE",
    "ACTION_REVIEW",
    "ACTION_SKIP",
    "CATEGORIES",
    "EXECUTABLE_ACTIONS",
    "IMPORT_ACTIONS",
    "base_item",
    "classify_root_pdf",
    "review",
    "same_path",
    "skip",
]
