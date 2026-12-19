# 模块：项目/核心/配置/迁移脚本
# 配置迁移+规则导入导出—从配置脚本拆分

import json
import logging
import os
from datetime import datetime
from typing import Any

_log = logging.getLogger("pilotstd.config")


def _write_atomic_json(path: str, data: dict[str, Any]) -> None:
    """原子写 JSON（同目录 .tmp → replace），供迁移备份使用。"""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _chmod_600(path: str) -> None:
    """POSIX 下把文件权限收紧为仅所有者可读写（Windows 无对应语义，跳过）。"""
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError as e:  # chmod 0600 只是额外加固：失败不阻断迁移，但仍告警提示权限可能宽于预期
            _log.warning("chmod 600 failed for %s: %s", path, e)


def migrate_plaintext_secrets(config: Any, filepath: str) -> dict[str, Any]:
    """把 config.json 中的明文密钥迁移为 Fernet 密文（幂等、失败可回滚）。

    触发点：`ConfigManager._load()` 检测到明文敏感字段时自动调用（首次启动钩子）。
    流程：读盘检测 → **原文件改名备份** → `config.save()` 加密写回 → 校验 → 备份也加密；
    任一步失败即还原备份（功能等价，不阻塞启动）。幂等：无明文直接 no-op，不产生新备份。

    :return: ``{"migrated": bool, "noop": bool, "backup": str | None, "error": str | None}``
    """
    from .crypto import _get_fernet, _walk_sensitive, has_plaintext_sensitive

    report: dict[str, Any] = {"migrated": False, "noop": False, "backup": None, "error": None}
    if not os.path.exists(filepath):
        report["noop"] = True
        return report
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        report["error"] = f"read failed: {e}"
        return report
    if not isinstance(raw, dict) or not has_plaintext_sensitive(raw):
        report["noop"] = True
        return report

    backup = f"{filepath}.pre-secrets.{datetime.now().strftime('%Y%m%d%H%M%S%f')}.bak"
    try:
        fernet = _get_fernet(os.path.dirname(filepath))
        # 先把明文原文件移出目标路径：避免 config.save() 的写前 `.bak` 复制出第二份明文副本
        os.replace(filepath, backup)
        config.save()
    except Exception as e:
        # 未产生新文件时还原备份；已产生损坏目标时同样以备份覆盖（保证功能等价）
        if os.path.exists(backup):
            try:
                os.replace(backup, filepath)
            except OSError as restore_error:  # 还原也失败时保留原始迁移错误并返回 error；备份仍在原处，不能假报成功
                _log.error("secret migration rollback failed: %s", restore_error)
        report["error"] = str(e)
        return report

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            after = json.load(f)
        if has_plaintext_sensitive(after):
            raise RuntimeError("encrypted rewrite still contains plaintext")
    except Exception as e:
        try:
            os.replace(backup, filepath)
        except OSError as restore_error:  # 校验后的最后补救也失败：保留备份并返回原校验错误，不能把异常状态当成功
            _log.error("secret migration rollback failed: %s", restore_error)
        report["error"] = str(e)
        return report

    # 迁移前备份**同样加密**：备份文件不得成为新的明文泄露面；回滚时用同一把 Fernet 可读。
    try:
        _write_atomic_json(backup, _walk_sensitive(raw, encrypt=True, fernet=fernet))
        _chmod_600(backup)
        report["backup"] = backup
    except OSError as e:
        # 目标已是密文（迁移成功）；备份加密失败则删除明文备份，避免"为了回滚反而泄露"
        try:
            os.remove(backup)
        except OSError as remove_error:  # 迁移已成功不能回滚；删除明文备份失败只告警，磁盘残留需人工清理
            _log.warning("plaintext backup removal failed (%s): %s", backup, remove_error)
            # 主配置已经是密文，不能谎报 removed；把明文残留路径与两个错误都交给调用方显示和人工清理。
            report["error"] = (
                f"backup encryption failed; 明文备份删除失败，仍留在 {backup}，需人工清理; "
                f"plaintext backup removal failed: {remove_error}; encryption error: {e}"
            )
        else:
            report["error"] = f"backup encryption failed; plaintext backup removed: {e}"
    report["migrated"] = True
    return report



# ──键名映射表：旧版.*→新版.*──
# 版本零5.使用"."前缀，版本零6起统一为"."
# 此映射确保老用户升级后配置不丢失
_UI_MIGRATION_MAP = {
    "ui.column_widths": "appearance.column_widths",
    "ui.window_geometry": "appearance.window_geometry",
    "ui.main_splitter": "appearance.main_splitter",
    "ui.right_splitter": "appearance.right_splitter",
    "ui.sort_column": "appearance.sort_column",
    "ui.sort_order": "appearance.sort_order",
    "ui.last_import_path": "appearance.last_import_path",
}


def _migrate_ui_keys(config: Any) -> None:
    """将旧版 ui.* 键迁移到 appearance.* 前缀（v0.5.x → v0.6 兼容）。"""
    # 遍历映射表，仅在新键不存在时才迁移，不覆盖已有的新键值
    for old, new in _UI_MIGRATION_MAP.items():
        val = config.get(old)
        if val is not None:
            if config.get(new) is None:
                config.set(new, val)
            # 从旧位置删除已迁移的键，清理残留数据
            node: Any = config._data
            parts = old.split(".")
            for p in parts[:-1]:
                if isinstance(node, dict) and p in node:
                    node = node[p]
                else:
                    node = None
                    break
            if node and isinstance(node, dict) and parts[-1] in node:
                del node[parts[-1]]


def export_rules(config: Any, file_path: str) -> bool:
    """将当前所有规则导出到 JSON 文件。返回 True/False。"""
    try:
        # 规则以数据字符串形式存储在.规则中，需先解析
        rules_raw = config.get("sites.rules", "[]")
        if isinstance(rules_raw, str):
            try:
                rules = json.loads(rules_raw)
            except json.JSONDecodeError:
                # 存储的数据损坏时导出空列表，不阻断用户操作
                rules = []
        elif isinstance(rules_raw, list):
            rules = rules_raw
        else:
            rules = []
        # 统一导出格式：++规则列表
        payload = {
            "version": "1.0",
            "description": "PilotStd 网站规则导出",
            "rules": rules,
        }
        os.makedirs(os.path.dirname(file_path) or ".", exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return True
    except (OSError, json.JSONDecodeError) as e:
        _log.error("导出规则失败: %s", e)
        return False


def import_rules(config: Any, file_path: str) -> int:
    """从 JSON 文件导入规则并合并到已有配置。返回成功导入的规则数，-1 表示失败。"""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        _log.error("读取规则文件失败: %s", e)
        return -1

    # 兼容两种格式：{"规则":[...]}或直接的列表
    imported = data.get("rules", []) if isinstance(data, dict) else data
    if not isinstance(imported, list):
        _log.error("规则数据格式无效：期望列表或对象")  # i18n-allow: 既有内部日志
        return -1

    # 读取已有规则（同样兼容字符串/列表两种存储格式）
    rules_raw = config.get("sites.rules", "[]")
    if isinstance(rules_raw, str):
        try:
            existing = json.loads(rules_raw)
        except json.JSONDecodeError:
            existing = []
    elif isinstance(rules_raw, list):
        existing = rules_raw
    else:
        existing = []

    # 按去重合并：同名规则不重复导入
    added = 0
    for rule in imported:
        if not isinstance(rule, dict) or "name" not in rule:
            continue
        if not any(r.get("name") == rule["name"] for r in existing):
            # 只保留预定义的字段，过滤掉导入文件中的未知字段
            existing.append(
                {
                    "name": rule.get("name", ""),
                    "type": rule.get("type", ""),
                    "url": rule.get("url", ""),
                    "xpath": rule.get("xpath", ""),
                    "regex": rule.get("regex", ""),
                    "captcha": rule.get("captcha", ""),
                }
            )
            added += 1

    # 写回数据字符串存储，并立即落盘
    config.set("sites.rules", json.dumps(existing, ensure_ascii=False))
    config.save()
    return added
