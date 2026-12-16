"""Cross-platform PID liveness check for scheduler lock recovery."""

from __future__ import annotations

import os


def pid_is_alive(pid: int) -> bool:
    """Return True when ``pid`` exists; permission errors count as alive."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        pid = 0
    if pid <= 0:
        return False
    if os.name != "nt":
        alive = True
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            alive = False
        except PermissionError:
            alive = True
        except OSError:
            alive = True
        return alive
    import ctypes
    from ctypes import wintypes

    win_dll = getattr(ctypes, "WinDLL", None)
    if win_dll is None:
        return False
    kernel32 = win_dll("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        get_last_error = getattr(ctypes, "get_last_error", None)
        return bool(get_last_error and get_last_error() == 5)
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return bool(code.value == 259)
    finally:
        kernel32.CloseHandle(handle)
