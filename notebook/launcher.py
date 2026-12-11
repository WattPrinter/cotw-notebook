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

from . import fast_start as intro_overlay, paths
from .process_mem import GameProcess

APP_ID = "518790"
FAST_START_MOUNT_NAME = "mount-fast-start"
FAST_START_DIGESTS = {
    Path("ui/intro.gfx"): "144cf24cdec999efb34707acad79ca7d317f7f5d5bdf2a5618671747f85a301b",
    Path("ui/title.gfx"): "dc5c9947e1be2ec5eb55a04023620760ec6b51cd63b2d13ac4032c056552cfbc",
}

CLEAR_NV_MOUNT_NAME = "mount-clear-nv"
CLEAR_NV_FILE = Path("environment/weather/night_vision.environc")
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


def build_launch_args(*, clear_nv: bool = True, fast_start: bool = True, fast_start_dir: Path | None = None) -> tuple[list[str], list[str]]:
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
        nv_dir = paths.find_mount_dir(CLEAR_NV_MOUNT_NAME)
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
    fast_start_dir = paths.find_mount_dir(FAST_START_MOUNT_NAME) if fast_start else None
    unavailable = None
    if fast_start and fast_start_dir is None:
        try:
            fast_start_dir = paths.data_dir() / FAST_START_MOUNT_NAME
            if not verify_mount_fast_start(fast_start_dir)[0]:
                intro_overlay.prepare(steam, fast_start_dir)
            ok, detail = verify_mount_fast_start(fast_start_dir)
            if not ok:
                raise ValueError(detail)
        except (OSError, ValueError) as exc:
            fast_start_dir = None
            unavailable = str(exc)
    vfs_args, notes = build_launch_args(
        clear_nv=clear_nv and paths.find_mount_dir(CLEAR_NV_MOUNT_NAME) is not None,
        fast_start=fast_start and fast_start_dir is not None,
        fast_start_dir=fast_start_dir,
    )
    cmd = [str(steam), "-applaunch", APP_ID, *vfs_args]
    subprocess.Popen(cmd, cwd=str(steam.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if unavailable:
        return f"已通过 Steam 启动游戏。跳过动画未启用：{unavailable}"
    if notes:
        return f"已通过 Steam 启动游戏（零侵入加载：{' + '.join(notes)}）"
    return "已通过 Steam 原版启动游戏"
