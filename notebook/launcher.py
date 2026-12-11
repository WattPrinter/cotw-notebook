"""Zero-intrusion Steam launcher supporting ONLY clean QoL mounts:
1. mount-clear-nv (remove green tint from night-vision scope/binoculars)
2. mount-fast-start (skip startup intro videos & logo screens)

Never modifies any game files on disk. Never mounts any gameplay-altering cheats.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess

from . import fast_start as intro_overlay, paths, steam_resources
from .process_mem import GameProcess

APP_ID = "518790"
FAST_START_MOUNT_NAME = "mount-fast-start"
FAST_START_DIGESTS = {
    Path("ui/intro.gfx"): "144cf24cdec999efb34707acad79ca7d317f7f5d5bdf2a5618671747f85a301b",
    Path("ui/title.gfx"): "dc5c9947e1be2ec5eb55a04023620760ec6b51cd63b2d13ac4032c056552cfbc",
}

CLEAR_NV_MOUNT_NAME = "mount-clear-nv"
CLEAR_NV_FILE = Path("environment/weather/night_vision.environc")
CLEAR_NV_ARCHIVE_KEY = 0x4BAEEED1
CLEAR_NV_ORIGINAL_SHA256 = "b6b83fe617c9d769153bd6123bed06b4e2183efeee5c0829b93b92197ec3d183"
CLEAR_NV_SHA256 = "cd30db5ff4efbe31b0c446618c6cb1ab43419a5f119d256bf341d0559e0a0013"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def find_steam(custom_steam_exe: str | None = None) -> Path:
    import winreg

    candidates = []
    if custom_steam_exe:
        candidates.append(Path(custom_steam_exe))
    candidates.extend([
        Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Steam/steam.exe",
    ])
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            executable, _ = winreg.QueryValueEx(key, "SteamExe")
            candidates.insert(1 if custom_steam_exe else 0, Path(executable))
    except OSError:
        pass
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise ValueError("未找到 Steam 客户端，请在「设置 → 读取游戏路径」中手动指定 steam.exe。")


def verify_mount_clear_nv(mount_dir: Path | None) -> tuple[bool, str]:
    if not mount_dir or not mount_dir.is_dir():
        return False, "未找到去绿滤镜挂载目录 (mount-clear-nv)"
    target = mount_dir / CLEAR_NV_FILE
    if not target.is_file():
        return False, "夜视滤镜挂载文件缺失"
    if _sha256(target) != CLEAR_NV_SHA256:
        return False, "夜视滤镜挂载文件校验未通过"
    posix = mount_dir.resolve().as_posix()
    if not posix.isascii():
        return False, "游戏无法读取中文资源路径，请将程序目录放在纯英文路径下再启动。"
    return True, posix


def verify_mount_fast_start(mount_dir: Path | None) -> tuple[bool, str]:
    if not mount_dir or not mount_dir.is_dir():
        return False, "未找到跳过开场动画挂载目录 (mount-fast-start)"
    for rel, expected in FAST_START_DIGESTS.items():
        target = mount_dir / rel
        if not target.is_file():
            return False, f"跳过动画挂载文件缺失：{rel.name}"
        if _sha256(target) != expected:
            return False, f"跳过动画挂载文件校验未通过：{rel.name}"
    posix = mount_dir.resolve().as_posix()
    if not posix.isascii():
        return False, "游戏无法读取中文资源路径，请将程序目录放在纯英文路径下再启动。"
    return True, posix


def prepare_clear_nv(steam: Path, destination: Path) -> None:
    original = steam_resources.read_assets(steam, {CLEAR_NV_ARCHIVE_KEY})[CLEAR_NV_ARCHIVE_KEY]
    if hashlib.sha256(original).hexdigest() != CLEAR_NV_ORIGINAL_SHA256:
        raise ValueError("当前游戏的夜视滤镜资源已变更，需要重新适配")
    overlay = bytearray(original)
    # Tint key and value taken from the game's white night-vision preset.
    overlay[952:956] = bytes.fromhex("c877613e")
    overlay[960:964] = bytes.fromhex("c4c3c941")
    steam_resources.write_overlay(destination, {CLEAR_NV_FILE.as_posix(): bytes(overlay)})


def _ensure_mount(steam, name, prepare, verify):
    directory = paths.find_mount_dir(name)
    if directory is None:
        directory = paths.data_dir() / name
        if not verify(directory)[0]:
            prepare(steam, directory)
    ok, reason = verify(directory)
    if not ok:
        raise ValueError(reason)
    return directory


def build_launch_args(*, clear_nv: bool = True, fast_start: bool = True, fast_start_dir: Path | None = None, clear_nv_dir: Path | None = None) -> tuple[list[str], list[str]]:
    """Build verified Apex Engine VFS arguments matching COTW's exact loader format:
    `--vfs-fs <posix_dir> ... --vfs-archive archives_win64` (NO `--`, NO `.`).
    """
    vfs_args: list[str] = []
    notes: list[str] = []
    if fast_start:
        fs_dir = fast_start_dir or paths.find_mount_dir(FAST_START_MOUNT_NAME)
        ok, info = verify_mount_fast_start(fs_dir)
        if ok:
            vfs_args.extend(["--vfs-fs", info])
            notes.append("跳过启动动画")
        else:
            raise ValueError(info)
    if clear_nv:
        nv_dir = clear_nv_dir or paths.find_mount_dir(CLEAR_NV_MOUNT_NAME)
        ok, info = verify_mount_clear_nv(nv_dir)
        if ok:
            vfs_args.extend(["--vfs-fs", info])
            notes.append("夜视去绿滤镜")
        else:
            raise ValueError(info)
    if vfs_args:
        vfs_args.extend(["--vfs-archive", "archives_win64"])
    return vfs_args, notes


def launch_game(*, clear_nv: bool = True, fast_start: bool = True, custom_steam_exe: str | None = None) -> str:
    """Launch COTW via Steam with selected zero-intrusion QoL mounts."""
    if GameProcess.find_process():
        raise ValueError("游戏正在运行中。如需切换夜视去绿/跳过动画，请先退出游戏再由此启动。")
    steam = find_steam(custom_steam_exe)
    mount_args = {}
    unavailable = []
    for enabled, name, label, prepare, verify, option in (
        (fast_start, FAST_START_MOUNT_NAME, "跳过动画", intro_overlay.prepare, verify_mount_fast_start, "fast_start_dir"),
        (clear_nv, CLEAR_NV_MOUNT_NAME, "夜视去绿", prepare_clear_nv, verify_mount_clear_nv, "clear_nv_dir"),
    ):
        if enabled:
            try:
                mount_args[option] = _ensure_mount(steam, name, prepare, verify)
            except (OSError, ValueError) as exc:
                unavailable.append(f"{label}未启用（{exc}）")
    vfs_args, notes = build_launch_args(
        clear_nv="clear_nv_dir" in mount_args,
        fast_start="fast_start_dir" in mount_args,
        **mount_args,
    )
    cmd = [str(steam), "-applaunch", APP_ID, *vfs_args]
    subprocess.Popen(cmd, cwd=str(steam.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    applied = f"（{' + '.join(notes)}）" if notes else ""
    detail = f"。{'；'.join(unavailable)}" if unavailable else ""
    return f"已通过 Steam 启动游戏{applied}{detail}"
