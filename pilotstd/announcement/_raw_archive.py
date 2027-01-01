"""公告原文 / 附件归档：把抓到的详情 HTML 与附件落盘，供事后复核。

2026-11-20 补齐：此前只把正文写进 `announcements.raw_data`（DB），
`data/announcements/{gb,hb,db}` 目录只被创建、从未写入 —— 用户看到的"原始网页/附件没保存"
就是这个原因。本模块把原始 HTML 与附件字节落到：

    {data_dir}/announcements/{std_type}/{announce_no}.html
    {data_dir}/announcements/{std_type}/{announce_no}{ext}

约定：
- 开关 `announcement.save_raw_files`（默认 True），目录 `announcement.raw_dir`（默认空 ⇒ 上面路径）；
- 归档失败**只告警不影响解析**：原文是证据链，不是业务数据；
- 同一公告重抓/重解析直接覆盖（幂等）。
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

logger = logging.getLogger(__name__)

# 附件扩展名白名单：只接受这些后缀，其余按 `.bin` 存，避免 URL 里的怪字符拼出畸形文件名
_ATTACH_EXTS = (
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".wps", ".et", ".ppt", ".pptx",
    ".zip", ".rar", ".7z", ".txt", ".html", ".htm", ".csv", ".jpg", ".png",
)
_UNSAFE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff._-]+")
_ATTACHMENT_FAILURE_REASON = "attachment_archive_failed"


def _safe_name(text: str, fallback: str = "unknown") -> str:
    """文件名安全化：保留中日韩/字母数字/._-，其余压成单个下划线，限长 80。"""
    s = _UNSAFE.sub("_", (text or "").strip()).strip("._-")
    return (s or fallback)[:80]


def _settings() -> tuple[bool, str]:
    """读开关与根目录；配置不可用时按"开 + 默认目录"降级（原文归档宁愿多存）。"""
    enabled = True
    raw_dir = ""
    try:
        from pilotstd.core.config import ConfigManager

        cfg = ConfigManager()
        enabled = bool(cfg.get("announcement.save_raw_files", True))
        raw_dir = str(cfg.get("announcement.raw_dir", "") or "")
    except Exception as exc:  # noqa: BLE001 — 配置异常不得影响抓取
        logger.warning("读取公告归档配置失败，按默认值处理: %s", exc)  # i18n-allow: 内部日志
    if not raw_dir:
        from pilotstd.core.config import get_data_dir

        raw_dir = os.path.join(get_data_dir(), "announcements")
    return enabled, raw_dir


# 目录结构固定为 <root>/<std_type>/，std_type 来自适配器（gb/hb/db），不信任外部输入；
# 公告号只做文件名，安全化后不允许包含路径分隔符，因此不可能越级写到归档根之外。
def _target(std_type: str, announce_no: str, suffix: str) -> Path | None:
    """算出归档路径并建目录；关闭归档时返回 None。"""
    enabled, root = _settings()
    if not enabled:
        return None
    folder = Path(root) / _safe_name(std_type, "unknown")
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{_safe_name(announce_no)}{suffix}"


# 原文按 utf-8 存：源站响应已被 `_fetch_detail` 统一按 utf-8 解码，这里存解码后的文本，
# 便于事后直接用编辑器/浏览器复核，不需要再猜源站编码。
def archive_html(std_type: str, announce_no: str, html: str) -> str | None:
    """落盘公告详情 HTML；成功返回路径，关闭/失败返回 None。"""
    if not html:
        return None
    try:
        path = _target(std_type, announce_no, ".html")
        if path is None:
            return None
        path.write_text(html, encoding="utf-8")
        return str(path)
    except Exception as exc:  # noqa: BLE001 — 归档失败不阻断解析
        logger.warning("公告原文归档失败: type=%s no=%s err=%s", std_type, announce_no, exc)  # i18n-allow: 内部日志
        return None


# 只认白名单后缀：URL 可能带查询串或奇怪扩展名（.php/.asp），一律降级为 `.bin`，
# 避免把可执行后缀写进归档目录造成误解或误双击。
def _attachment_suffix(url: str) -> str:
    """从 URL 取白名单后缀；取不到用 .bin（不猜，避免写出 `.php` 之类）。"""
    try:
        suffix = Path(str(url).split("?")[0]).suffix.lower()
    except Exception:  # noqa: BLE001 — 只做后缀判断
        suffix = ""
    return suffix if suffix in _ATTACH_EXTS else ".bin"


def _relative_target(root: str, std_type: str, announce_no: str, suffix: str, path: Path | None) -> str:
    """失败记录里的目标路径：优先真实目标的相对路径，算不出时给预期相对路径。"""
    if path is not None:
        try:
            return os.path.relpath(str(path), root)
        # Windows 下 path 与 root 不在同一盘符时 os.path.relpath 抛 ValueError，
        # 于是退回按类型/公告号拼出的预期相对路径。
        # 失败记录里仍写归档根下的相对路径，不会因这个异常漏记附件失败。
        except ValueError:
            return os.path.join(_safe_name(std_type, "unknown"), f"{_safe_name(announce_no)}{suffix}")
    return os.path.join(_safe_name(std_type, "unknown"), f"{_safe_name(announce_no)}{suffix}")


def _record_attachment_failure(
    std_type: str,
    announce_no: str,
    relative_path: str,
    exc: BaseException,
) -> None:
    """把附件落盘失败写入 fetch_failures（P2-26/V3-F05）。

    只写“原因 + 公告号 + 相对路径 + 脱敏异常”，不写绝对路径（避免经
    `/api/announce/fetch-failures` 把本机目录暴露给登录用户）。
    任何写库失败都只 warning，绝不影响本次解析。
    """
    try:
        import sqlite3

        from pilotstd.core.config import get_db_path
        from pilotstd.core.task_reason import redact_error
        from pilotstd.core.time_utils import iso_now_utc

        message = (
            f"{_ATTACHMENT_FAILURE_REASON}: announce_no={announce_no}; "
            f"path={relative_path}; err={redact_error(str(exc))}"
        )
        conn = sqlite3.connect(get_db_path(), timeout=5)
        try:
            conn.execute(
                "INSERT INTO fetch_failures "
                "(task_type, source_site, since_date, error_message, reason_code, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "attachment",
                    f"announcement_{std_type}",
                    "",
                    message,
                    _ATTACHMENT_FAILURE_REASON,
                    iso_now_utc(),
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as record_exc:  # noqa: BLE001 — 失败记录不得反向阻断解析
        logger.warning(  # i18n-allow: 内部日志
            "公告附件失败落库失败: type=%s no=%s err=%s", std_type, announce_no, record_exc
        )


def archive_attachment(std_type: str, announce_no: str, url: str, data: bytes | None) -> str | None:
    """落盘公告附件字节；成功返回路径，关闭/失败返回 None。"""
    if not data:
        return None
    enabled, root = _settings()
    if not enabled:
        return None
    suffix = _attachment_suffix(url)
    path: Path | None = None
    try:
        path = _target(std_type, announce_no, suffix)
        if path is None:
            return None
        path.write_bytes(data)
        try:
            from ._raw_store import set_attachment_url

            set_attachment_url(
                announce_no,
                "",
                _relative_target(root, std_type, announce_no, suffix, path).replace("\\", "/"),
            )
        except Exception as link_exc:  # noqa: BLE001 — 关联失败不影响附件落盘
            logger.warning(  # i18n-allow: 内部归档日志
                "公告附件关联回写失败: no=%s err=%s", announce_no, link_exc
            )
        return str(path)
    except Exception as exc:  # noqa: BLE001 — 归档失败不阻断解析
        relative_path = _relative_target(root, std_type, announce_no, suffix, path)
        _record_attachment_failure(std_type, announce_no, relative_path, exc)
        logger.warning(  # i18n-allow: 内部日志
            "公告附件归档失败: type=%s no=%s url=%s err=%s",
            std_type,
            announce_no,
            str(url)[:80],
            exc,
        )
        return None


def attachment_relative_path(std_type: str, announce_no: str, url: str) -> str:
    """返回附件在 data/announcements 下的相对路径（P2-29 落库用）。"""
    enabled, root = _settings()
    suffix = _attachment_suffix(url)
    if not enabled:
        return os.path.join(_safe_name(std_type, "unknown"), f"{_safe_name(announce_no)}{suffix}")
    expected = Path(root) / _safe_name(std_type, "unknown") / f"{_safe_name(announce_no)}{suffix}"
    return _relative_target(root, std_type, announce_no, suffix, expected).replace("\\", "/")
