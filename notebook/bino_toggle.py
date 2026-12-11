"""Game-foreground-only Mouse Side-Upper (XBUTTON2) toggle for holding Right Mouse Button (Binoculars hands-free).

Press Mouse Side-Upper / Forward button (`VK_XBUTTON2`) while COTW is the active foreground window
to hold Right Mouse Button down; press it again (or press C / Esc / Tab / M / 1-9, or switch away
from the game) to immediately release Right Mouse Button so it can never get stuck.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt
import time

VK_XBUTTON2 = 0x06  # Mouse Forward / Side-Upper thumb button (鼠标侧上键)
INPUT_MOUSE = 0
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010

# Keys that naturally exit binoculars / switch weapon / open menus or Notebook -> auto-release RMB
AUTO_RELEASE_VKS = (
    0x1B,  # Esc
    0x09,  # Tab
    0x4D,  # M (Map)
    0x43,  # C (Open COTW Notebook console)
    0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39,  # 1..9 slots
)


class _MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _InputUnion(ctypes.Union):
    _fields_ = [("mi", _MouseInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _InputUnion)]


def _send_rmb(down: bool) -> None:
    try:
        user32 = ctypes.windll.user32
        inp = _Input()
        inp.type = INPUT_MOUSE
        inp.u.mi.dwFlags = MOUSEEVENTF_RIGHTDOWN if down else MOUSEEVENTF_RIGHTUP
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_Input))
    except Exception:
        pass


class BinoHoldController:
    """Safe edge-triggered Mouse Side-Upper (XBUTTON2) Right-Mouse-Button hold toggle (COTW foreground only)."""

    def __init__(self, focus=None, *, enabled: bool = True, key: int = VK_XBUTTON2, send_rmb_fn=None):
        self.focus = focus
        self.toggle_key = key
        self.enabled = bool(enabled)
        self._send_rmb = send_rmb_fn or _send_rmb
        self.holding = False
        self._btn_was_down = False
        self._last_toggle_at = float("-inf")
        self._cancel_prev: dict[int, bool] = {}

    def set_key(self, key: int) -> None:
        if self.toggle_key != key:
            self.release()
            self.toggle_key = key
            self._btn_was_down = self._sample_key(key)[0]

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        if not self.enabled and self.holding:
            self.release()

    def engage(self) -> None:
        if not self.holding:
            self.holding = True
            self._send_rmb(True)

    def release(self) -> None:
        if self.holding:
            self.holding = False
            self._send_rmb(False)

    def _is_game_foreground(self) -> bool:
        if not self.focus:
            return False
        try:
            fg = self.focus.foreground()
            return bool(fg and self.focus.is_game_hwnd(fg))
        except Exception:
            return False

    def _sample_key(self, vk: int) -> tuple[bool, bool]:
        if not self.focus:
            return False, False
        try:
            return self.focus.key_state(vk)
        except Exception:
            return False, False

    def _no_system_modifiers(self) -> bool:
        """Allow Shift/Ctrl (crouch/breath in-game), only guard against Alt/Win."""
        if not self.focus:
            return True
        try:
            return not any(self.focus.key_down(k) for k in (0x12, 0x5B, 0x5C))
        except Exception:
            return True

    def step(
        self,
        *,
        game_fg: bool,
        btn_down: bool,
        btn_latched: bool,
        bare: bool,
        cancel_pressed: bool,
        now: float,
    ) -> None:
        """Pure state-machine step (unit-testable without real OS input)."""
        if self.holding and (not self.enabled or not game_fg or cancel_pressed):
            self.release()
            self._btn_was_down = btn_down
            return

        new_press = (btn_down and not self._btn_was_down) or (btn_latched and not self._btn_was_down)
        self._btn_was_down = btn_down

        if not self.enabled or not game_fg:
            return

        if new_press and bare and (now - self._last_toggle_at) >= 0.25:
            self._last_toggle_at = now
            if self.holding:
                self.release()
            else:
                self.engage()

    def poll(self) -> None:
        game_fg = self._is_game_foreground()
        btn_down, btn_latched = self._sample_key(self.toggle_key)
        bare = self._no_system_modifiers()
        cancel_pressed = False
        if self.holding:
            for vk in AUTO_RELEASE_VKS:
                if vk == self.toggle_key:
                    continue
                d, lat = self._sample_key(vk)
                prev = self._cancel_prev.get(vk, False)
                self._cancel_prev[vk] = d
                if (d and not prev) or (lat and not prev):
                    cancel_pressed = True
        else:
            self._cancel_prev.clear()
        self.step(
            game_fg=game_fg,
            btn_down=btn_down,
            btn_latched=btn_latched,
            bare=bare,
            cancel_pressed=cancel_pressed,
            now=time.monotonic(),
        )
