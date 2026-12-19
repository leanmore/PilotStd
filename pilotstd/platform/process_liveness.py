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
        # 非 Windows 探活里 ProcessLookupError 之外（含权限不足和其它 OSError）都按存活：宁可把已退出进程当活着，
        # 也不把仍在运行的实例误判为死亡。
        # 误判死亡会让调度锁被并发接管；代价是探活异常时死进程也可能被当活着，锁接管要等后续心跳超时分支。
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
    # 打不开进程句柄不是结论：空句柄时还要看 GetLastError 才能区分已退出与无权访问，若直接返回 False
    # 会把受保护进程误判为已结束
    if not handle:
        get_last_error = getattr(ctypes, "get_last_error", None)
        # 5 是 Windows 的 ERROR_ACCESS_DENIED：OpenProcess 被权限挡住说明进程存在，按存活处理，
        # 避免把高权限或受保护进程误报为已退出。
        return bool(get_last_error and get_last_error() == 5)
    try:
        code = wintypes.DWORD()
        # GetExitCodeProcess 失败（句柄权限或 API 调用异常）时拿不到退出码，不代表进程已退出；按存活处理是保守的
        # fail-safe，避免把仍在运行的实例误判为死亡，代价是死进程可能多当一会。
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        # 259 是 Windows 的 STILL_ACTIVE 退出码：GetExitCodeProcess 成功时只有它表示进程仍在运行，其它退出码都已结束
        return bool(code.value == 259)
    finally:
        kernel32.CloseHandle(handle)
