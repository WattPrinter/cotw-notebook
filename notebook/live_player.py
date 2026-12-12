"""Read ONLY the player's own live camera and personal waypoint; zero animal memory reads."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import math
import struct

from .process_mem import GameProcess, _process_start, kernel32

CAMERA_OFFSETS = {
    "f13154dab7a888a13a85d8861904a1489e7cbfe082c866989ade6c984b66a706": 0x27F03D4,
    "9e8fddaf4bfdf3a11b3f139142b67539f3ba76f4747de2cd1f89755fdbad882f": 0x27F03D4,  # Steam 27286122
}


# User waypoint shared by the binocular and map UI, Steam 27286122.
WAYPOINT_UI = {"9e8fddaf4bfdf3a11b3f139142b67539f3ba76f4747de2cd1f89755fdbad882f": 0x280C698}


def decode_waypoint(data):
    if len(data) != 68 or data[67] != 1 or struct.unpack_from("<Q", data, 16)[0] != 0x123456789:
        return None
    x, y, z = struct.unpack_from("<fff", data)
    if not all(math.isfinite(v) for v in (x, y, z)) or max(abs(x), abs(z)) > 30000:
        return None
    return x, z


def read_waypoint(handle, slot):
    if not slot:
        return None
    ptr = ctypes.c_uint64()
    if not kernel32.ReadProcessMemory(handle, ctypes.c_void_p(slot), ctypes.byref(ptr), 8, None):
        return None
    if not 0x10000 <= ptr.value < 0x7ffffffff000:
        return None
    buf = ctypes.create_string_buffer(68)
    if kernel32.ReadProcessMemory(handle, ctypes.c_void_p(ptr.value + 0x390), buf, 68, None):
        return decode_waypoint(buf.raw)
    return None


class LivePlayer:
    def __init__(self):
        self.waypoint = self.waypoint_slot = None
        self.process_key = None
        self.camera_address = None
        self.failure = None

    def _setup(self, handle, key):
        self.waypoint_slot = None
        self.process_key, self.camera_address, self.failure = None, None, None
        query = kernel32.QueryFullProcessImageNameW
        query.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        query.restype = wintypes.BOOL
        buffer = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(buffer))
        if not query(handle, 0, buffer, ctypes.byref(length)):
            self.failure = "无法确认游戏版本"
            return
        digest = hashlib.sha256()
        try:
            with open(buffer.value, "rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError:
            self.failure = "无法确认游戏版本"
            return
        camera_offset = CAMERA_OFFSETS.get(digest.hexdigest())
        if camera_offset is None:
            self.process_key = key
            self.failure = "实时坐标未适配此版本"
            return
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.EnumProcessModules.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.HMODULE),
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        psapi.EnumProcessModules.restype = wintypes.BOOL
        psapi.GetModuleBaseNameW.argtypes = [wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
        modules = (wintypes.HMODULE * 2048)()
        needed = wintypes.DWORD()
        if not psapi.EnumProcessModules(handle, modules, ctypes.sizeof(modules), ctypes.byref(needed)):
            self.failure = "无法读取游戏模块"
            return
        count = min(len(modules), needed.value // ctypes.sizeof(wintypes.HMODULE))
        for module in modules[:count]:
            name = ctypes.create_unicode_buffer(512)
            if psapi.GetModuleBaseNameW(handle, module, name, len(name)) and name.value.lower() == "thehuntercotw_f.exe":
                self.camera_address = module + camera_offset
                offset = WAYPOINT_UI.get(digest.hexdigest())
                self.waypoint_slot = module + offset if offset else None
                self.process_key = key
                return
        self.failure = "无法找到游戏模块"

    def read(self) -> tuple[tuple[float, float] | None, str | None]:
        self.waypoint = None
        proc = GameProcess()
        handle = proc._open()
        if not handle:
            return None, proc.last_error or "未检测到运行中的游戏"
        try:
            start = _process_start(handle)
            if start is None:
                return None, "无法确认游戏进程"
            key = (proc.pid, start)
            if self.process_key != key:
                self._setup(handle, key)
            if not self.camera_address:
                return None, self.failure or "实时坐标不可用"
            buf = ctypes.create_string_buffer(12)
            count = ctypes.c_size_t()
            ok = kernel32.ReadProcessMemory(
                handle, ctypes.c_void_p(self.camera_address), buf, 12, ctypes.byref(count)
            )
            if not ok or count.value != 12:
                return None, "实时坐标不可读"
            x, y, z = struct.unpack("<fff", buf.raw)
            if not all(math.isfinite(v) for v in (x, y, z)) or abs(x) > 30000 or abs(z) > 30000 or not (-500 <= y <= 5000):
                return None, "当前不在保护区地图内"
            if x == y == z == 0:
                return None, "等待玩家进入地图"
            self.waypoint = read_waypoint(handle, self.waypoint_slot)
            return (float(x), float(z)), None
        finally:
            kernel32.CloseHandle(handle)
