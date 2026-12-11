"""Minimal Windows process helper for verified COTW player camera, FOV.

Zero animal-scanning or radar functionality exists in this module.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020

MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
PAGE_NOACCESS = 0x01

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
GAME_EXE = "theHunterCotW_F.exe"

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
kernel32.VirtualQueryEx.restype = ctypes.c_size_t
kernel32.ReadProcessMemory.restype = wt.BOOL
kernel32.ReadProcessMemory.argtypes = (
    wt.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
)
kernel32.WriteProcessMemory.restype = wt.BOOL
kernel32.WriteProcessMemory.argtypes = (
    wt.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
)
kernel32.CloseHandle.argtypes = (wt.HANDLE,)
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = (wt.DWORD, wt.DWORD)


class MEMORY_BASIC_INFORMATION64(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_ulonglong),
        ("AllocationBase", ctypes.c_ulonglong),
        ("AllocationProtect", wt.DWORD),
        ("__alignment1", wt.DWORD),
        ("RegionSize", ctypes.c_ulonglong),
        ("State", wt.DWORD),
        ("Protect", wt.DWORD),
        ("Type", wt.DWORD),
        ("__alignment2", wt.DWORD),
    ]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


kernel32.Process32FirstW.restype = wt.BOOL
kernel32.Process32FirstW.argtypes = (wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
kernel32.Process32NextW.restype = wt.BOOL
kernel32.Process32NextW.argtypes = (wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W))


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wt.DWORD), ("dwHighDateTime", wt.DWORD)]


kernel32.GetProcessTimes.restype = wt.BOOL
kernel32.GetProcessTimes.argtypes = (
    wt.HANDLE,
    ctypes.POINTER(_FILETIME),
    ctypes.POINTER(_FILETIME),
    ctypes.POINTER(_FILETIME),
    ctypes.POINTER(_FILETIME),
)


def _process_start(handle) -> int | None:
    creation, exit_t, kernel_t, user_t = _FILETIME(), _FILETIME(), _FILETIME(), _FILETIME()
    if not kernel32.GetProcessTimes(
        handle, ctypes.byref(creation), ctypes.byref(exit_t), ctypes.byref(kernel_t), ctypes.byref(user_t)
    ):
        return None
    return (creation.dwHighDateTime << 32) | creation.dwLowDateTime


_PID_CACHE: tuple[int | None, float] = (None, 0.0)
_PID_TTL = 2.0


def find_game_pid(exe_name: str = GAME_EXE, *, fresh: bool = False) -> int | None:
    """Locate the running COTW PID with a lightweight 2s cache."""
    global _PID_CACHE
    now = time.monotonic()
    cached_pid, cached_at = _PID_CACHE
    if not fresh and cached_pid and (now - cached_at) < _PID_TTL:
        return cached_pid
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return None
    target = exe_name.lower()
    found = None
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                if entry.szExeFile.lower() == target:
                    found = int(entry.th32ProcessID)
                    break
                if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snap)
    _PID_CACHE = (found, now)
    return found


class GameProcess:
    """Thin process opener compatible with live_fov and live_player."""

    def __init__(self):
        self.pid: int | None = None
        self.last_error: str | None = None

    @staticmethod
    def find_process(exe_name: str = GAME_EXE) -> tuple[int, str] | None:
        pid = find_game_pid(exe_name)
        return (pid, exe_name) if pid else None

    def _find_pid(self) -> int | None:
        return find_game_pid()

    def _open(self, access: int = PROCESS_QUERY_INFORMATION | PROCESS_VM_READ):
        pid = find_game_pid()
        if not pid:
            self.pid = None
            self.last_error = "未检测到运行中的游戏"
            return None
        handle = kernel32.OpenProcess(access, False, pid)
        if not handle:
            # Retry once with fresh PID lookup in case the game restarted
            pid = find_game_pid(fresh=True)
            if not pid:
                self.pid = None
                self.last_error = "未检测到运行中的游戏"
                return None
            handle = kernel32.OpenProcess(access, False, pid)
        if not handle:
            self.pid = None
            self.last_error = "无法访问游戏进程（权限不足）"
            return None
        self.pid = pid
        self.last_error = None
        return handle
