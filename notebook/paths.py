"""Resource and writable state path helpers for COTW Notebook."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "COTWNotebook"
APP_TITLE = "COTW Notebook · 荒野手账"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    if frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return PROJECT_ROOT


def app_home() -> Path:
    """Directory beside the running EXE (or project root when unfrozen)."""
    if frozen():
        return Path(sys.executable).resolve().parent
    return PROJECT_ROOT


def package_data_dir() -> Path:
    return Path(__file__).resolve().parent / "data"


def data_dir() -> Path:
    override = os.environ.get("COTW_NOTEBOOK_DATA_DIR")
    if override:
        path = Path(override)
    elif frozen():
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or Path.home()
        path = Path(base) / APP_NAME
    else:
        path = PROJECT_ROOT / "user_data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_file(name: str) -> Path:
    return data_dir() / name


def find_fur_gallery_dir() -> Path | None:
    """Locate the offline fur_gallery .webp folder beside the exe or in sibling output folders."""
    override = os.environ.get("COTW_NOTEBOOK_FUR_GALLERY")
    candidates = [Path(override)] if override else []
    candidates += [
        app_home() / "fur_gallery",
        bundle_root() / "fur_gallery",
        PROJECT_ROOT / "fur_gallery",
        PROJECT_ROOT.parent.parent / "outputs" / "cotw-notebook" / "fur_gallery",
        PROJECT_ROOT.parent.parent / "outputs" / "compass-field-atlas" / "fur_gallery",
    ]
    for path in candidates:
        if path.is_dir():
            return path
    return None


def find_mount_dir(mount_name: str) -> Path | None:
    """Locate a zero-intrusion VFS mount directory (mount-clear-nv or mount-fast-start)."""
    candidates = [
        app_home() / mount_name,
        bundle_root() / mount_name,
        PROJECT_ROOT / mount_name,
        PROJECT_ROOT.parent.parent / "outputs" / "cotw-notebook" / mount_name,
        PROJECT_ROOT.parent.parent / "outputs" / "compass-field-atlas" / mount_name,
    ]
    for path in candidates:
        if path.is_dir():
            return path
    return None


def find_save_slot_dir() -> Path | None:
    """Auto-discover the active COTW Steam save slot directory (read-only)."""
    docs = Path.home() / "Documents" / "Avalanche Studios" / "COTW" / "Saves"
    if not docs.is_dir():
        return None
    best: tuple[float, Path] | None = None
    for child in docs.iterdir():
        if not child.is_dir():
            continue
        for marker in ("worlditemsdata_adf", "hunting_log_adf", "found_need_zones_adf", "settings_adf"):
            probe = child / marker
            if probe.is_file():
                mtime = probe.stat().st_mtime
                if best is None or mtime > best[0]:
                    best = (mtime, child)
                break
    return best[1] if best else None
