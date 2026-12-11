"""Battle-tested dual-path in-game Backtick (`) & F10 Console trigger for Windows.

Combines:
1. Windows WM_HOTKEY message window (instant when not swallowed by game/IME)
2. 25ms GetAsyncKeyState edge sampling (`key_state` + `HotkeyEdges`) so Backtick
   reliably triggers even when COTW is in foreground borderless/fullscreen
3. `SendInput` bare Left-Alt foreground unlock + `SetWindowPos(HWND_TOPMOST)`
   to reliably bring the console above the game, and `SetForegroundWindow(game_hwnd)`
   to return control cleanly to the game on close.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt
import os
from pathlib import Path
import time

VK_OEM_3 = 0xC0   # ` / ~ key (legacy)
VK_C = 0x43       # Primary console toggle key (C)
VK_F10 = 0x79
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
HOTKEY_ID_BACKTICK = 1
HOTKEY_ID_F10 = 2
HWND_TOPMOST = wt.HWND(-1)
SWP_SHOWWINDOW = 0x0040


class _MouseInput(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG), ("data", wt.DWORD),
                ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class _KeyboardInput(ctypes.Structure):
    _fields_ = [("key", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class _InputData(ctypes.Union):
    _fields_ = [("mouse", _MouseInput), ("keyboard", _KeyboardInput)]


class _WindowsInput(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("data", _InputData)]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("monitor", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


class HotkeyEdges:
    """Merge WM_HOTKEY and 25ms GetAsyncKeyState edge samples into one crisp toggle per press."""

    def __init__(self, debounce_s: float = 0.38):
        self.down: dict[int, bool] = {}
        self.dispatched_at: dict[int, float] = {}
        self.debounce_s = debounce_s

    def dispatch(self, code: int, now: float) -> bool:
        if now - self.dispatched_at.get(code, float("-inf")) < self.debounce_s:
            return False
        self.dispatched_at[code] = now
        return True

    def sample(self, code: int, down: bool, latched: bool, bare: bool, now: float) -> bool:
        prev = self.down.get(code, False)
        self.down[code] = down
        new_press = (down and not prev) or (latched and not prev)
        return new_press and bare and self.dispatch(code, now)


class WindowsFocus:
    """Battle-tested foreground detection, monitor bounds, key sampling, and Alt foreground unlock."""

    def __init__(self):
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        sigs = {
            "GetForegroundWindow": ([], wt.HWND),
            "SetForegroundWindow": ([wt.HWND], wt.BOOL),
            "IsWindow": ([wt.HWND], wt.BOOL),
            "GetAncestor": ([wt.HWND, wt.UINT], wt.HWND),
            "GetWindowThreadProcessId": ([wt.HWND, ctypes.POINTER(wt.DWORD)], wt.DWORD),
            "GetKeyboardLayout": ([wt.DWORD], wt.HANDLE),
            "VkKeyScanExW": ([wt.WCHAR, wt.HANDLE], ctypes.c_short),
            "RegisterHotKey": ([wt.HWND, ctypes.c_int, wt.UINT, wt.UINT], wt.BOOL),
            "UnregisterHotKey": ([wt.HWND, ctypes.c_int], wt.BOOL),
            "GetAsyncKeyState": ([ctypes.c_int], ctypes.c_short),
            "SetWindowPos": ([wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT], wt.BOOL),
            "ShowWindow": ([wt.HWND, ctypes.c_int], wt.BOOL),
            "GetWindowLongW": ([wt.HWND, ctypes.c_int], wt.LONG),
            "SetWindowLongW": ([wt.HWND, ctypes.c_int, wt.LONG], wt.LONG),
            "SendInput": ([wt.UINT, ctypes.POINTER(_WindowsInput), ctypes.c_int], wt.UINT),
            "MonitorFromWindow": ([wt.HWND, wt.DWORD], wt.HANDLE),
            "GetMonitorInfoW": ([wt.HANDLE, ctypes.POINTER(_MonitorInfo)], wt.BOOL),
        }
        for name, (args, res) in sigs.items():
            fn = getattr(self.user, name)
            fn.argtypes, fn.restype = args, res
        self.kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        self.kernel.OpenProcess.restype = wt.HANDLE
        self.kernel.CloseHandle.argtypes = [wt.HANDLE]
        self.kernel.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
        self.kernel.QueryFullProcessImageNameW.restype = wt.BOOL
        self._pid_is_game_cache: dict[int, tuple[bool, float]] = {}

    def foreground(self):
        return self.user.GetForegroundWindow()

    def identity(self, hwnd):
        if not hwnd:
            return None
        pid = wt.DWORD()
        tid = self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(hwnd), int(pid.value), int(tid)

    def is_game_hwnd(self, hwnd) -> bool:
        ident = self.identity(hwnd)
        if not ident:
            return False
        pid = ident[1]
        now = time.monotonic()
        cached = self._pid_is_game_cache.get(pid)
        if cached and (now - cached[1]) < 3.0:
            return cached[0]
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            self._pid_is_game_cache[pid] = (False, now)
            return False
        try:
            buf = ctypes.create_unicode_buffer(32768)
            size = wt.DWORD(len(buf))
            ok = bool(
                self.kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
                and Path(buf.value).name.casefold() == "thehuntercotw_f.exe"
            )
            self._pid_is_game_cache[pid] = (ok, now)
            return ok
        finally:
            self.kernel.CloseHandle(handle)

    def backtick_vk(self, hwnd=None) -> int:
        ident = self.identity(hwnd or self.foreground())
        if ident:
            layout = self.user.GetKeyboardLayout(ident[2])
            vk = self.user.VkKeyScanExW("`", layout)
            if 0 < (vk & 0xFF) <= 0xFF and (vk & 0xFF00) == 0:
                return vk & 0xFF
        return VK_OEM_3

    def key_down(self, vk: int) -> bool:
        return bool(self.user.GetAsyncKeyState(vk) & 0x8000)

    def key_state(self, vk: int) -> tuple[bool, bool]:
        st = self.user.GetAsyncKeyState(vk)
        return bool(st & 0x8000), bool(st & 0x0001)

    def bare_modifiers(self) -> bool:
        # True when Ctrl, Alt, Win, Shift are NOT held down
        return not any(self.key_down(k) for k in (0x10, 0x11, 0x12, 0x5B, 0x5C))

    def monitor_work_bounds(self, hwnd) -> tuple[int, int, int, int] | None:
        mon = self.user.MonitorFromWindow(hwnd, 2)
        info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
        if not mon or not self.user.GetMonitorInfoW(mon, ctypes.byref(info)):
            return None
        b = info.monitor
        if b.right <= b.left or b.bottom <= b.top:
            return None
        return int(b.left), int(b.top), int(b.right), int(b.bottom)

    def request_foreground_unlock(self) -> None:
        """Send a balanced bare Left-Alt tap so Windows unlocks SetForegroundWindow over games."""
        if not self.bare_modifiers():
            return
        events = (_WindowsInput * 2)()
        for ev, flags in zip(events, (0, 2)):
            ev.type = 1
            ev.data.keyboard = _KeyboardInput(0xA4, 0, flags, 0, 0)
        sent = self.user.SendInput(2, events, ctypes.sizeof(_WindowsInput))
        if sent == 1:
            self.user.SendInput(1, ctypes.byref(events[1]), ctypes.sizeof(_WindowsInput))

    def top_hwnd(self, tk_window) -> int:
        wid = int(tk_window.winfo_id())
        anc = self.user.GetAncestor(wid, 2)  # GA_ROOT
        return int(anc) if anc else wid

    def enable_taskbar_entry(self, tk_window) -> None:
        """Force a frameless overrideredirect Tk window to appear on the Windows Taskbar (Dock) & Alt+Tab."""
        tk_window.update_idletasks()
        hwnd = self.top_hwnd(tk_window)
        GWL_EXSTYLE = -20
        WS_EX_APPWINDOW = 0x00040000
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_NOACTIVATE = 0x08000000
        styles = self.user.GetWindowLongW(hwnd, GWL_EXSTYLE)
        new_styles = (styles | WS_EX_APPWINDOW) & ~(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        self.user.SetWindowLongW(hwnd, GWL_EXSTYLE, new_styles)
        # Briefly toggle visibility so Windows Shell registers the taskbar button cleanly
        tk_window.withdraw()
        tk_window.after(10, tk_window.deiconify)

    def show_above_game(self, tk_window, game_hwnd=None) -> None:
        if game_hwnd:
            bounds = self.monitor_work_bounds(game_hwnd)
            if bounds:
                l, t, r, b = bounds
                sw, sh = r - l, b - t
                w = max(1120, min(1480, int(sw * 0.80)))
                h = max(680, min(900, int(sh * 0.80)))
                x = l + (sw - w) // 2
                y = t + (sh - h) // 2
                tk_window.geometry(f"{w}x{h}+{x}+{y}")
        self.request_foreground_unlock()
        tk_window.deiconify()
        tk_window.attributes("-topmost", True)
        tk_window.lift()
        tk_window.update_idletasks()
        hwnd = self.top_hwnd(tk_window)
        self.user.ShowWindow(hwnd, 9)  # SW_RESTORE
        self.user.SetWindowPos(
            hwnd, HWND_TOPMOST,
            tk_window.winfo_x(), tk_window.winfo_y(),
            tk_window.winfo_width(), tk_window.winfo_height(),
            SWP_SHOWWINDOW,
        )
        self.user.SetForegroundWindow(hwnd)
        try:
            tk_window.focus_force()
        except Exception:
            pass

    def restore_game(self, game_hwnd) -> None:
        if game_hwnd and self.user.IsWindow(game_hwnd):
            self.user.SetForegroundWindow(game_hwnd)


class BacktickHotkeyManager:
    """Dual-path (WM_HOTKEY + 25ms GetAsyncKeyState) hotkey manager bound to Tk mainloop."""

    def __init__(self, root, on_toggle, on_lost_game_focus=None):
        self.root = root
        self.toggle_key = VK_C
        self.on_toggle = on_toggle
        self.on_lost_game_focus = on_lost_game_focus
        self.edges = HotkeyEdges(debounce_s=0.38)
        self.focus = WindowsFocus() if os.name == "nt" else None
        self.last_game_hwnd = None
        self.game_bound = False
        self._shown_at = 0.0
        self._own_pid = os.getpid()
        self._hwnd = None
        self._class_name = None
        self._proc_ref = None
        self._registered: list[int] = []
        self._backtick_enabled = True
        self._fallback_f10 = True
        self._closed = False
        self._poll_job = None
        if self.focus is not None:
            self._setup_window()
            self._schedule_poll()

    def _setup_window(self) -> None:
        user = self.focus.user
        procedure = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wt.UINT),
                ("lpfnWndProc", procedure),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HINSTANCE),
                ("hIcon", wt.HANDLE),
                ("hCursor", wt.HANDLE),
                ("hbrBackground", wt.HANDLE),
                ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR),
            ]

        user.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        user.DefWindowProcW.restype = ctypes.c_ssize_t
        user.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        user.RegisterClassW.restype = wt.ATOM
        user.UnregisterClassW.argtypes = [wt.LPCWSTR, wt.HINSTANCE]
        user.DestroyWindow.argtypes = [wt.HWND]
        user.CreateWindowExW.argtypes = [
            wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
        ]
        user.CreateWindowExW.restype = wt.HWND
        self.focus.kernel.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        self.focus.kernel.GetModuleHandleW.restype = wt.HINSTANCE

        self._instance = self.focus.kernel.GetModuleHandleW(None)
        self._class_name = f"COTWNotebookConsoleHK_{id(self):x}"

        @procedure
        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_HOTKEY:
                code = VK_OEM_3 if wparam == HOTKEY_ID_BACKTICK else VK_F10
                if self.edges.dispatch(code, time.monotonic()):
                    self._fire_toggle()
                return 0
            return user.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._proc_ref = wndproc
        wc = WNDCLASSW(0, wndproc, 0, 0, self._instance, None, None, None, None, self._class_name)
        if not user.RegisterClassW(ctypes.byref(wc)):
            return
        self._hwnd = user.CreateWindowExW(
            0, self._class_name, "", 0, 0, 0, 0, 0, wt.HWND(-3), None, self._instance, None
        )
        if not self._hwnd:
            user.UnregisterClassW(self._class_name, self._instance)
            return
        self.register(backtick=True, fallback_f10=True)

    def register(self, *, backtick: bool = True, fallback_f10: bool = True, key: int = VK_C) -> None:
        self._backtick_enabled = backtick
        self._fallback_f10 = fallback_f10
        self.toggle_key = key
        if not self._hwnd or not self.focus:
            return
        self.unregister()
        # Note: Do NOT globally RegisterHotKey for VK_C so typing 'c' in other apps is never blocked;
        # VK_C is handled cleanly via 25ms GetAsyncKeyState polling scoped strictly to COTW & Notebook.
        if fallback_f10 and self.focus.user.RegisterHotKey(self._hwnd, HOTKEY_ID_F10, MOD_NOREPEAT, VK_F10):
            self._registered.append(HOTKEY_ID_F10)

    def unregister(self) -> None:
        if not self._hwnd or not self.focus:
            return
        for hid in self._registered:
            self.focus.user.UnregisterHotKey(self._hwnd, hid)
        self._registered.clear()

    def _schedule_poll(self) -> None:
        if self._closed:
            return
        self._poll_job = self.root.after(25, self._poll_keys)

    def _poll_keys(self) -> None:
        if self._closed or not self.focus:
            return
        try:
            fg = self.focus.foreground()
            fg_ident = self.focus.identity(fg) if fg else None
            fg_is_game = bool(fg and self.focus.is_game_hwnd(fg))
            fg_is_ours = bool(fg_ident and fg_ident[1] == self._own_pid)
            if fg_is_game:
                self.last_game_hwnd = fg
            elif self.last_game_hwnd and not self.focus.user.IsWindow(self.last_game_hwnd):
                self.last_game_hwnd = None
                self.game_bound = False

            now = time.monotonic()
            # Game-bound auto-hide: if opened in-game and user switches to Desktop/another app, hide immediately!
            if self.game_bound and (now - self._shown_at) > 0.40:
                if not fg_is_ours and not fg_is_game:
                    self.game_bound = False
                    if self.on_lost_game_focus:
                        self.on_lost_game_focus()

            bare = self.focus.bare_modifiers()
            if self._backtick_enabled:
                down, latched = self.focus.key_state(self.toggle_key)
                typing_in_app = False
                if fg_is_ours:
                    try:
                        fw = self.root.focus_get()
                        if fw is not None and fw.winfo_class() in ("Entry", "Text", "TEntry", "Spinbox", "TSpinbox", "TCombobox"):
                            typing_in_app = True
                    except Exception:
                        pass
                in_scope = (fg_is_ours and not typing_in_app) or fg_is_game
                if in_scope and self.edges.sample(self.toggle_key, down, latched, bare, now):
                    self._fire_toggle()
                elif not in_scope:
                    self.edges.down[self.toggle_key] = down
            if self._fallback_f10:
                down10, latched10 = self.focus.key_state(VK_F10)
                if self.edges.sample(VK_F10, down10, latched10, bare, now):
                    self._fire_toggle()
        except Exception:
            pass
        finally:
            self._schedule_poll()

    def _fire_toggle(self) -> None:
        try:
            self.on_toggle()
        except Exception:
            pass

    def bring_console_front(self, tk_window) -> None:
        self._shown_at = time.monotonic()
        if self.focus and self.last_game_hwnd and self.focus.user.IsWindow(self.last_game_hwnd):
            self.game_bound = True
            self.focus.show_above_game(tk_window, self.last_game_hwnd)
        else:
            self.game_bound = False
            tk_window.attributes("-topmost", False)
            tk_window.deiconify()
            tk_window.lift()
            try:
                tk_window.focus_force()
            except Exception:
                pass

    def return_focus_to_game(self) -> None:
        self.game_bound = False
        if self.focus and self.last_game_hwnd and self.focus.user.IsWindow(self.last_game_hwnd):
            self.focus.restore_game(self.last_game_hwnd)

    def resolve_game_hwnd(self) -> int | None:
        """Return the live game HWND (cached or discovered via EnumWindows)."""
        if not self.focus:
            return None
        if self.last_game_hwnd and self.focus.user.IsWindow(self.last_game_hwnd):
            return int(self.last_game_hwnd)
        # Enumerate top-level visible windows matching theHunterCotW_F.exe
        found = [None]
        WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

        @WNDENUMPROC
        def cb(hwnd, _lp):
            if self.focus.user.IsWindowVisible(hwnd) and self.focus.is_game_hwnd(hwnd):
                found[0] = int(hwnd)
                return False
            return True

        self.focus.user.IsWindowVisible.argtypes = [wt.HWND]
        self.focus.user.IsWindowVisible.restype = wt.BOOL
        self.focus.user.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
        self.focus.user.EnumWindows.restype = wt.BOOL
        self.focus.user.EnumWindows(cb, 0)
        if found[0]:
            self.last_game_hwnd = found[0]
        return found[0]

    def close(self) -> None:
        self._closed = True
        if self._poll_job is not None:
            try:
                self.root.after_cancel(self._poll_job)
            except Exception:
                pass
            self._poll_job = None
        self.unregister()
        if self._hwnd and self.focus:
            self.focus.user.DestroyWindow(self._hwnd)
            self._hwnd = None
        if self._class_name and self.focus:
            self.focus.user.UnregisterClassW(self._class_name, self._instance)
            self._class_name = None
