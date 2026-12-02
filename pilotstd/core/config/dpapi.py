# 模块：项目/核心/配置/Windows DPAPI 凭据保护
"""DPAPI 加解密助手：用当前 Windows 用户的凭据保护 `.fernet_key` 等本地密钥文件。

背景（权限评估 §二 / 对齐白皮书 §五）：Windows 上 `os.chmod(0o600)` 只改只读属性，
**不构成访问控制**，因此 Fernet 主密钥在 Win 端必须用 DPAPI（`CryptProtectData`，
绑定当前登录用户）保护；Linux/CI 行为保持原样（明文 key + 0600）。

实现优先级（不新增 pywin32 硬依赖）：
1. `win32crypt`（若环境已安装 pywin32）——调用最简；
2. `ctypes` 直调 `crypt32.dll`（默认路径，标准库即可）；
3. 均不可用 → 抛 `DPAPIError`，由调用方决定"保留旧明文 + 告警"（绝不静默丢密钥）。

密文格式：`b"DPAPI1:" + CryptProtectData(...)`。前缀用于区分"DPAPI 密文"与"旧明文
Fernet key"，从而支持读取顺序 DPAPI 密文 → 旧明文一次性升级。
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from typing import cast

logger = logging.getLogger(__name__)

# 密文文件魔数：出现即按 DPAPI 密文解析；旧明文 Fernet key（base64 文本）不会以此开头
MAGIC = b"DPAPI1:"

# CRYPTPROTECT_UI_FORBIDDEN：禁止弹系统提示框（后台/打包无 UI 环境必须）
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class DPAPIError(RuntimeError):
    """DPAPI 不可用或加解密失败（调用方必须显式处理，禁止静默清空密钥）。"""


class _DataBlob(ctypes.Structure):
    """Win32 `DATA_BLOB` 结构（CryptProtectData/CryptUnprotectData 的输入输出）。"""

    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def is_supported() -> bool:
    """当前平台是否支持 DPAPI（仅 Windows；Linux/CI 走旧明文分支）。"""
    return sys.platform == "win32"


def is_encrypted(payload: bytes) -> bool:
    """payload 是否为 DPAPI 密文（带魔数前缀）。"""
    return payload.startswith(MAGIC)


def _win_error() -> OSError:
    """取 Windows 最近一次 API 错误；Linux/CI 下 ctypes.WinError 不存在，用 OSError 兜底。"""
    factory = getattr(ctypes, "WinError", None)
    if factory is not None:
        return cast("OSError", factory())
    return OSError("Win32 API call failed")

def _make_blob(data: bytes) -> tuple[_DataBlob, ctypes.Array[ctypes.c_char]]:
    """构造 DATA_BLOB；返回 (blob, buffer) 以保持缓冲区生命周期。"""
    buf = ctypes.create_string_buffer(data, len(data))
    blob = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf


def _protect_win32crypt(data: bytes) -> bytes:
    """用 win32crypt（pywin32）加密。"""
    import win32crypt  # type: ignore[import-not-found]

    return bytes(win32crypt.CryptProtectData(data, None, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN))


def _unprotect_win32crypt(payload: bytes) -> bytes:
    """用 win32crypt（pywin32）解密。"""
    import win32crypt  # type: ignore[import-not-found]

    return bytes(win32crypt.CryptUnprotectData(payload, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN)[1])


def _protect_ctypes(data: bytes) -> bytes:
    """ctypes 直调 crypt32.dll 加密（无 pywin32 时的默认路径）。"""
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    in_blob, _in_buf = _make_blob(data)
    out_blob = _DataBlob()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise DPAPIError(f"CryptProtectData failed: {_win_error()}")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)  # type: ignore[attr-defined]


def _unprotect_ctypes(payload: bytes) -> bytes:
    """ctypes 直调 crypt32.dll 解密。"""
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    in_blob, _in_buf = _make_blob(payload)
    out_blob = _DataBlob()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise DPAPIError(f"CryptUnprotectData failed: {_win_error()}")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)  # type: ignore[attr-defined]


def protect(data: bytes) -> bytes:
    """用 DPAPI 加密并加上魔数前缀；不支持 Windows 时抛 `DPAPIError`。"""
    if not is_supported():
        raise DPAPIError("DPAPI is only available on Windows")
    try:
        blob = _protect_win32crypt(data)
        logger.info("DPAPI protect via win32crypt")  # i18n-allow: 内部诊断日志
    except ImportError as e:
        logger.info("win32crypt unavailable, fallback to ctypes: %s", e)  # i18n-allow: 内部诊断日志
        blob = _protect_ctypes(data)
    except DPAPIError:
        raise
    except Exception as e:
        # pywintypes.error 等：统一收敛为 DPAPIError，调用方按统一契约处理
        raise DPAPIError(f"CryptProtectData failed: {e}") from e
    return MAGIC + blob


def unprotect(payload: bytes) -> bytes:
    """剥掉魔数前缀并用 DPAPI 解密；输入非密文/解密失败抛 `DPAPIError`。"""
    if not is_encrypted(payload):
        raise DPAPIError("payload is not DPAPI-encrypted")
    blob = payload[len(MAGIC) :]
    if not is_supported():
        raise DPAPIError("DPAPI is only available on Windows")
    try:
        return _unprotect_win32crypt(blob)
    except ImportError as e:
        logger.info("win32crypt unavailable, fallback to ctypes: %s", e)  # i18n-allow: 内部诊断日志
        return _unprotect_ctypes(blob)
    except DPAPIError:
        raise
    except Exception as e:
        raise DPAPIError(f"CryptUnprotectData failed: {e}") from e
