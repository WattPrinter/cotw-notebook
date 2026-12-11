"""Live first-person FOV & weapon viewmodel FOV controller for COTW.

Adjusts two distinct Apex Engine first-person camera parameters live in memory while
the game is running (no disk modifications, no restart required):
1. World first-person FOV (EGameFOV int32 inside g_SettingsManager, stock max 90 -> up to 170).
2. First-person weapon/viewmodel ForeGroundFOV (float32 inside loaded FirstPersonCameraModifierParams
   ADF instances: default/prone/free-look weapon FOV stock 33 -> up to 120, scope distance stock 28,
   and iron-sight distance stock 20).

The world setting is identified from the loaded executable’s FOV lookup instructions.
Weapon camera parameters are checked against their structure signatures before writing.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import re
import math
import struct

from .process_mem import (
    MEM_COMMIT,
    MEMORY_BASIC_INFORMATION64,
    PAGE_GUARD,
    PAGE_NOACCESS,
    GameProcess as Radar,
    _process_start,
    kernel32,
)

# mov edx, 0x38; load settings manager; call int getter; update camera world FOV
WORLD_FOV_LOOKUP = re.compile(
    rb"\xba\x38\x00\x00\x00\x48\x8b\x0d(....)\xe8(....)"
    rb"\x66\x0f\x6e\xc0\x0f\x5b\xc0\xf3\x0f\x11\x83\xa4\x00\x00\x00",
    re.DOTALL,
)
SETTINGS_GETTER = bytes.fromhex("49 8b 82 70 10 00 00 48 63 ca 8b 04 88 c3")
SETTINGS_ARRAY_OFFSET = 0x1070
GAME_FOV_OFFSET = 0x38 * 4

# Process access flags strictly for live FOV inspection & adjustment
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
FOV_PROCESS_ACCESS = (
    PROCESS_QUERY_INFORMATION | PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE
)

PAGE_READWRITE = 0x04
MEM_PRIVATE = 0x20000
MEM_MAPPED = 0x40000
MAX_SCAN_REGION = 512 * 1024 * 1024
SCAN_CHUNK = 4 * 1024 * 1024

# Exact ADF structure markers from local_player_character.ee camera .ctunec files:
BB_KEY_NEEDLE = b"RelativeCameraTransform\x00"
FP_PRONE_TAIL = struct.pack("<3f", 0.3, 0.3, 0.2)
VEHICLE_TAIL = struct.pack("<3f", 10.0, 30.0, 60.0)

# Safe user-adjustable ranges (expanded up to ~2x+ stock ceilings while avoiding tan(90 deg) singularity)
FOV_LIMITS = {
    "world_fov": (50, 170),   # Stock in-game slider: 50..90 (nearly 2x upper limit)
    "weapon_fov": (20, 120),  # Stock ForeGroundFOV: 33 (3.6x upper limit; 45..65 shows full gun cleanly)
    "scope_fov": (15, 90),    # Stock aim_scope ForeGroundFOV: 28
    "iron_fov": (15, 90),     # Stock iron_sight ForeGroundFOV: 20
}

STOCK_FOV = {
    "world_fov": 90,
    "weapon_fov": 33,
    "scope_fov": 28,
    "iron_fov": 20,
}

DEFAULT_FOV_SETTINGS = {
    "world_fov": 90,
    "weapon_fov": 33,
    "scope_fov": 28,
    "iron_fov": 20,
    "auto_apply": True,
}

kernel32.WriteProcessMemory.restype = wintypes.BOOL
kernel32.WriteProcessMemory.argtypes = (
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
)


def clamp_fov_settings(raw: dict | None) -> dict:
    """Normalize and safely clamp persisted or user-supplied FOV settings."""
    data = raw if isinstance(raw, dict) else {}
    out = {}
    for key, (lo, hi) in FOV_LIMITS.items():
        val = data.get(key, DEFAULT_FOV_SETTINGS[key])
        try:
            num = int(round(float(val)))
        except (TypeError, ValueError):
            num = DEFAULT_FOV_SETTINGS[key]
        out[key] = max(lo, min(hi, num))
    out["auto_apply"] = bool(data.get("auto_apply", False))
    return out


def is_custom_fov(settings: dict) -> bool:
    """Return True if any FOV value differs from stock defaults."""
    norm = clamp_fov_settings(settings)
    return any(norm[k] != STOCK_FOV[k] for k in FOV_LIMITS)


def _valid_ptr(address: int) -> bool:
    return 0x10000 <= address < 0x7FFF_FFFF_FFFF


def _read_bytes(handle, address: int, size: int) -> bytes | None:
    if not _valid_ptr(address) or size <= 0:
        return None
    buf = ctypes.create_string_buffer(size)
    count = ctypes.c_size_t()
    ok = kernel32.ReadProcessMemory(handle, ctypes.c_void_p(address), buf, size, ctypes.byref(count))
    if not ok or count.value != size:
        return None
    return buf.raw


def _write_bytes(handle, address: int, payload: bytes) -> bool:
    if not _valid_ptr(address) or not payload:
        return False
    buf = ctypes.create_string_buffer(payload, len(payload))
    count = ctypes.c_size_t()
    ok = kernel32.WriteProcessMemory(handle, ctypes.c_void_p(address), buf, len(payload), ctypes.byref(count))
    return bool(ok and count.value == len(payload))


def classify_camera_params_block(block: bytes, base_va: int, str_va: int) -> str | None:
    """Validate and classify a candidate FirstPersonCameraModifierParams memory block.

    ``block`` starts at ``base_va + 0xA0`` and spans up to ``str_va + len(BB_KEY_NEEDLE)``.
    Returns one of ``'weapon_fov'``, ``'scope_fov'``, ``'iron_fov'``, or ``None``.
    """
    str_rel = str_va - base_va
    if str_rel != 0xD0 or len(block) < 0x30 + len(BB_KEY_NEEDLE):
        return None
    if block[0x30 : 0x30 + len(BB_KEY_NEEDLE)] != BB_KEY_NEEDLE:
        return None
    fg_fov, world_fov = struct.unpack_from("<2f", block, 0x00)
    if not (math.isfinite(fg_fov) and math.isfinite(world_fov)):
        return None
    if not (5.0 <= fg_fov <= 175.0 and 10.0 <= world_fov <= 175.0):
        return None
    use_game_fov = block[0x08]
    if use_game_fov not in (0, 1):
        return None
    (sensitivity,) = struct.unpack_from("<f", block, 0x0C)
    (bb_ptr,) = struct.unpack_from("<Q", block, 0x10)
    # Apex ADF fixup resolves relative offset 0xD0 into absolute pointer str_va
    if bb_ptr not in (str_va, 0xD0):
        return None
    pitch_enabled = block[0x18]
    if pitch_enabled not in (0, 1):
        return None
    if block[0x20:0x2C] != FP_PRONE_TAIL:
        return None
    if abs(sensitivity - 0.25) < 1e-4:
        return "weapon_fov"
    if abs(sensitivity - 0.02) < 1e-4:
        return "scope_fov"
    if abs(sensitivity - 0.10) < 1e-4:
        return "iron_fov"
    return None


def locate_settings_pointer(handle, base: int, image: bytes) -> int | None:
    """Resolve the settings pointer from a unique, corroborated FOV lookup."""
    pe, = struct.unpack_from("<I", image, 0x3C)
    if image[:2] != b"MZ" or image[pe:pe + 4] != b"PE\x00\x00":
        return None
    sections, = struct.unpack_from("<H", image, pe + 6)
    optional_size, = struct.unpack_from("<H", image, pe + 20)
    section_header = pe + 24 + optional_size
    text = None
    data_ranges = []
    for index in range(sections):
        header = section_header + 40 * index
        name = image[header:header + 8].rstrip(b"\x00")
        size, rva, raw_size, raw_offset = struct.unpack_from("<IIII", image, header + 8)
        if name == b".text":
            text = rva, image[raw_offset:raw_offset + raw_size]
        if name == b".data":
            data_ranges.append((rva, rva + size))
    if text is None:
        return None
    rva, instructions = text
    pointers = set()
    for match in WORLD_FOV_LOOKUP.finditer(instructions):
        instruction = rva + match.start()
        pointer = instruction + 12 + int.from_bytes(match[1], "little", signed=True)
        getter = instruction + 17 + int.from_bytes(match[2], "little", signed=True)
        if not any(start <= pointer <= end - 8 for start, end in data_ranges):
            continue
        if not rva <= getter <= rva + len(instructions) - 133:
            continue
        if SETTINGS_GETTER not in instructions[getter - rva:getter - rva + 133]:
            continue
        if _read_bytes(handle, base + instruction, len(match[0])) == match[0]:
            pointers.add(base + pointer)
    return next(iter(pointers)) if len(pointers) == 1 else None


class LiveFovController:
    """Live FOV reader and writer for theHunterCotW_F.exe."""

    def __init__(self):
        self.process_key = None
        self.settings_pointer = None
        self.failure = None
        self.cached_camera_addrs: list[tuple[int, str, int]] = []  # (base_va, kind, str_va)

    def _open_rw(self) -> tuple[int | None, int | None, str | None]:
        proc = Radar.find_process()
        if not proc:
            return None, None, "未检测到游戏运行"
        pid, _ = proc
        handle = kernel32.OpenProcess(FOV_PROCESS_ACCESS, False, pid)
        if not handle:
            err = ctypes.get_last_error()
            return None, None, f"无法打开游戏进程进行实时调节（错误 {err}）"
        return handle, pid, None

    def _locate_process(self, handle, key) -> None:
        self.process_key = key
        self.settings_pointer = None
        self.failure = None
        self.cached_camera_addrs = []

        query = kernel32.QueryFullProcessImageNameW
        query.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        query.restype = wintypes.BOOL
        buffer = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(buffer))
        if not query(handle, 0, buffer, ctypes.byref(length)):
            self.failure = "无法读取游戏程序路径"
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
                try:
                    with open(buffer.value, "rb") as executable:
                        self.settings_pointer = locate_settings_pointer(handle, int(module), executable.read())
                except (OSError, struct.error):
                    self.failure = "无法读取游戏视野指令"
                    return
                if self.settings_pointer is None:
                    self.failure = "未能定位游戏的视野参数"
                return
        self.failure = "未找到游戏主模块"

    def _ensure_ready(self, handle, pid: int) -> str | None:
        start = _process_start(handle)
        if start is None:
            return "无法确认游戏进程"
        key = (pid, start)
        if self.process_key != key:
            self._locate_process(handle, key)
        if self.settings_pointer is None:
            return self.failure or "实时视角不可用"
        return None

    def _resolve_world_fov_addr(self, handle) -> int | None:
        sm_raw = _read_bytes(handle, self.settings_pointer, 8)
        if not sm_raw:
            return None
        (sm_ptr,) = struct.unpack("<Q", sm_raw)
        if not _valid_ptr(sm_ptr):
            return None
        arr_raw = _read_bytes(handle, sm_ptr + SETTINGS_ARRAY_OFFSET, 8)
        if not arr_raw:
            return None
        (arr_ptr,) = struct.unpack("<Q", arr_raw)
        if not _valid_ptr(arr_ptr):
            return None
        fov_addr = arr_ptr + GAME_FOV_OFFSET
        cur_raw = _read_bytes(handle, fov_addr, 4)
        if not cur_raw:
            return None
        (cur_val,) = struct.unpack("<i", cur_raw)
        if not (30 <= cur_val <= 175):
            return None
        return fov_addr

    def _validate_cached_cameras(self, handle) -> bool:
        if not self.cached_camera_addrs:
            return False
        needed_len = 0x30 + len(BB_KEY_NEEDLE)
        for base_va, kind, str_va in self.cached_camera_addrs:
            block = _read_bytes(handle, base_va + 0xA0, needed_len)
            if not block or classify_camera_params_block(block, base_va, str_va) != kind:
                return False
        return True

    def _scan_camera_params(self, handle) -> list[tuple[int, str, int]]:
        found: list[tuple[int, str, int]] = []
        seen: set[int] = set()
        info = MEMORY_BASIC_INFORMATION64()
        address = 0x10000
        needle = BB_KEY_NEEDLE
        needed_len = 0x30 + len(needle)
        overlap = len(needle) - 1

        while address < 0x7FFF_FFFF_FFFF:
            res = kernel32.VirtualQueryEx(
                wintypes.HANDLE(handle),
                ctypes.c_void_p(address),
                ctypes.byref(info),
                ctypes.c_size_t(ctypes.sizeof(info)),
            )
            if not res:
                break
            region_base = int(info.BaseAddress)
            region_size = int(info.RegionSize)
            if region_size <= 0:
                break
            next_addr = region_base + region_size
            protect = int(info.Protect)
            if (
                info.State == MEM_COMMIT
                and info.Type in (MEM_PRIVATE, MEM_MAPPED)
                and (protect & 0xFF) == PAGE_READWRITE
                and not (protect & (PAGE_GUARD | PAGE_NOACCESS))
                and 0 < region_size <= MAX_SCAN_REGION
            ):
                offset = 0
                while offset < region_size:
                    chunk_sz = min(SCAN_CHUNK, region_size - offset)
                    raw = _read_bytes(handle, region_base + offset, chunk_sz)
                    if raw:
                        pos = 0
                        while True:
                            idx = raw.find(needle, pos)
                            if idx < 0:
                                break
                            str_va = region_base + offset + idx
                            base_va = str_va - 0xD0
                            if base_va not in seen and _valid_ptr(base_va):
                                block = _read_bytes(handle, base_va + 0xA0, needed_len)
                                if block:
                                    kind = classify_camera_params_block(block, base_va, str_va)
                                    if kind is not None:
                                        seen.add(base_va)
                                        found.append((base_va, kind, str_va))
                            pos = idx + 1
                    step = chunk_sz - overlap if offset + chunk_sz < region_size else chunk_sz
                    offset += max(step, 1)
            address = next_addr
        self.cached_camera_addrs = found
        return found

    def _get_camera_addrs(self, handle, force_rescan: bool = False) -> list[tuple[int, str, int]]:
        if not force_rescan and self._validate_cached_cameras(handle):
            return self.cached_camera_addrs
        return self._scan_camera_params(handle)

    def read_live(self, *, rescan: bool = False) -> tuple[dict | None, str | None]:
        """Read current live world_fov & weapon/scope/iron ForeGroundFOV from the running game."""
        handle, pid, err = self._open_rw()
        if err:
            return None, err
        try:
            err = self._ensure_ready(handle, pid)
            if err:
                return None, err
            world_addr = self._resolve_world_fov_addr(handle)
            if world_addr is None:
                return None, "游戏正在启动或尚未初始化视野参数"
            (world_val,) = struct.unpack("<i", _read_bytes(handle, world_addr, 4))
            result = {
                "world_fov": int(world_val),
                "weapon_fov": None,
                "scope_fov": None,
                "iron_fov": None,
                "camera_count": 0,
                "process_key": self.process_key,
            }
            cams = self._get_camera_addrs(handle, force_rescan=rescan)
            result["camera_count"] = len(cams)
            for base_va, kind, _ in cams:
                if result[kind] is not None:
                    continue
                fg_raw = _read_bytes(handle, base_va + 0xA0, 4)
                if fg_raw:
                    (fg_val,) = struct.unpack("<f", fg_raw)
                    result[kind] = int(round(fg_val))
            return result, None
        finally:
            kernel32.CloseHandle(handle)

    def apply_live(self, settings: dict, *, force_rescan: bool = False) -> tuple[dict | None, str | None]:
        """Write clamped world & foreground weapon FOV values directly into the running game."""
        cfg = clamp_fov_settings(settings)
        handle, pid, err = self._open_rw()
        if err:
            return None, err
        try:
            err = self._ensure_ready(handle, pid)
            if err:
                return None, err
            world_addr = self._resolve_world_fov_addr(handle)
            if world_addr is None:
                return None, "游戏正在加载，请进入地图后再尝试实时应用"
            if not _write_bytes(handle, world_addr, struct.pack("<i", int(cfg["world_fov"]))):
                return None, "写入世界视野失败"

            cams = self._get_camera_addrs(handle, force_rescan=force_rescan)
            updated_counts = {"weapon_fov": 0, "scope_fov": 0, "iron_fov": 0}
            needed_len = 0x30 + len(BB_KEY_NEEDLE)
            for base_va, kind, str_va in cams:
                # Final re-validation right before write to guarantee zero stale-address writes
                block = _read_bytes(handle, base_va + 0xA0, needed_len)
                if not block or classify_camera_params_block(block, base_va, str_va) != kind:
                    continue
                target_fg = float(cfg[kind])
                if _write_bytes(handle, base_va + 0xA0, struct.pack("<f", target_fg)):
                    updated_counts[kind] += 1
                # Also sync WorldFOV immediately on camera params that use game settings
                if block[0x08] == 1:
                    _write_bytes(handle, base_va + 0xA4, struct.pack("<f", float(cfg["world_fov"])))

            info = {
                "world_fov": cfg["world_fov"],
                "weapon_fov": cfg["weapon_fov"],
                "scope_fov": cfg["scope_fov"],
                "iron_fov": cfg["iron_fov"],
                "updated_cameras": updated_counts,
                "total_cameras": sum(updated_counts.values()),
                "process_key": self.process_key,
            }
            return info, None
        finally:
            kernel32.CloseHandle(handle)
