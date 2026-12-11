"""Read Steam archive assets and write Notebook-local overlays."""
import re
import struct
from pathlib import Path


def _find_archives(steam: Path) -> Path:
    libraries = [steam.parent]
    manifest = steam.parent / "steamapps" / "libraryfolders.vdf"
    if manifest.is_file():
        libraries.extend(
            Path(value.replace("\\\\", "\\"))
            for value in re.findall(r'^\s*"path"\s*"([^"\r\n]+)"', manifest.read_text(encoding="utf-8-sig"), re.M)
        )
    for library in libraries:
        archives = library / "steamapps/common/theHunterCotW/archives_win64"
        if archives.is_dir():
            return archives
    raise ValueError("未在 Steam 库找到游戏资源")


def read_assets(steam: Path, keys: set[int]) -> dict[int, bytes]:
    archives = _find_archives(steam)
    pending = set(keys)
    assets = {}
    for index in sorted(archives.glob("game*.tab")):
        inventory = index.read_bytes()
        if not inventory.startswith(b"TAB\x00") or (len(inventory) - 12) % 12:
            continue
        for key, offset, size in struct.iter_unpack("<III", inventory[12:]):
            if key in pending:
                with index.with_suffix(".arc").open("rb") as source:
                    source.seek(offset)
                    assets[key] = source.read(size)
                if len(assets[key]) != size:
                    raise ValueError(f"游戏资源归档读取不完整（{key:#x}）")
                pending.remove(key)
        if not pending:
            return assets
    if pending:
        raise ValueError("Steam 游戏归档中缺少所需资源")
    return assets


def write_overlay(destination: Path, overlays: dict[str, bytes]) -> None:
    for relative, data in overlays.items():
        file = destination / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        staged = file.with_suffix(".tmp")
        staged.write_bytes(data)
        staged.replace(file)
