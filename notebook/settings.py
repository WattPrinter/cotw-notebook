"""Persisted user settings for COTW Notebook (FOV, shortcuts, launch QoL, tents)."""
from __future__ import annotations

import json
from pathlib import Path

from . import keybinds, live_fov, paths

DEFAULT_SETTINGS = {
    "console_key": keybinds.DEFAULT_CONSOLE,
    "bino_key": keybinds.DEFAULT_BINO,
    "fov": dict(live_fov.DEFAULT_FOV_SETTINGS),
    "clear_nv": True,
    "fast_start": True,
    "auto_read_tents": True,
    "hotkey_backtick": True,
    "c_toggle_bino": True,
    "last_reserve_id": 9,
    "custom_save_dir": "",
    "custom_steam_exe": "",
}


def load_settings(path: Path | None = None) -> dict:
    p = path or paths.data_file("settings.json")
    cfg = {
        "console_key": keybinds.DEFAULT_CONSOLE,
        "bino_key": keybinds.DEFAULT_BINO,
        "fov": dict(live_fov.DEFAULT_FOV_SETTINGS),
        "clear_nv": True,
        "fast_start": True,
        "auto_read_tents": True,
        "hotkey_backtick": True,
        "c_toggle_bino": True,
        "last_reserve_id": 9,
        "custom_save_dir": "",
        "custom_steam_exe": "",
    }
    if not p.is_file():
        return cfg
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return cfg
        for key in ("console_key", "bino_key"):
            cfg[key] = keybinds.validated(raw.get(key), cfg[key])
        cfg["fov"] = live_fov.clamp_fov_settings(raw.get("fov"))
        for key in ("clear_nv", "fast_start", "auto_read_tents", "hotkey_backtick", "c_toggle_bino"):
            if isinstance(raw.get(key), bool):
                cfg[key] = raw[key]
        if isinstance(raw.get("last_reserve_id"), int):
            cfg["last_reserve_id"] = raw["last_reserve_id"]
        for key in ("custom_save_dir", "custom_steam_exe"):
            if isinstance(raw.get(key), str):
                cfg[key] = raw[key].strip()
    except (OSError, ValueError):
        pass
    return cfg


def save_settings(cfg: dict, path: Path | None = None) -> None:
    p = path or paths.data_file("settings.json")
    clean = {
        "console_key": keybinds.validated(cfg.get("console_key"), keybinds.DEFAULT_CONSOLE),
        "bino_key": keybinds.validated(cfg.get("bino_key"), keybinds.DEFAULT_BINO),
        "fov": live_fov.clamp_fov_settings(cfg.get("fov")),
        "clear_nv": bool(cfg.get("clear_nv", True)),
        "fast_start": bool(cfg.get("fast_start", True)),
        "auto_read_tents": bool(cfg.get("auto_read_tents", True)),
        "hotkey_backtick": bool(cfg.get("hotkey_backtick", True)),
        "c_toggle_bino": bool(cfg.get("c_toggle_bino", True)),
        "last_reserve_id": int(cfg.get("last_reserve_id", 9)),
        "custom_save_dir": str(cfg.get("custom_save_dir") or "").strip(),
        "custom_steam_exe": str(cfg.get("custom_steam_exe") or "").strip(),
    }
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)
