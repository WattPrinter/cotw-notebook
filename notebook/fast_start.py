"""Prepare the intro-skip overlay from the player's installed Steam assets."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import struct
import zlib


@dataclass(frozen=True)
class IntroPatch:
    path: str
    archive_key: int
    original_digest: str
    tag_length_offset: int
    code_start: int
    code_end: int
    code: bytes

    def apply(self, original: bytes) -> bytes:
        if hashlib.sha256(original).hexdigest() != self.original_digest:
            raise ValueError(f"当前游戏的 {self.path} 已变更，需要适配跳过动画")
        declared_size, = struct.unpack_from("<I", original, 4)
        payload = bytearray(zlib.decompress(original[8:])[:declared_size - 8])
        tag_length, = struct.unpack_from("<I", payload, self.tag_length_offset)
        delta = len(self.code) - (self.code_end - self.code_start)
        struct.pack_into("<I", payload, self.tag_length_offset, tag_length + delta)
        payload[self.code_start:self.code_end] = self.code
        return original[:4] + struct.pack("<I", len(payload) + 8) + zlib.compress(payload, 9)


PATCHES = (
    IntroPatch(
        "ui/intro.gfx", 0x8E37E43A,
        "374fd5a71fbf21e459170f7c9807282514cd8bcd2e9303bd755c9818315d326e",
        2693, 48034, 48277, bytes.fromhex("12 d030 d026688c03 d026688b03 d04f9d0300 47"),
    ),
    IntroPatch(
        "ui/title.gfx", 0x2C8DE90E,
        "5a0844309a2387ffe53dc41c662d4e11036afc34e316ae5cf5dbba864c9f80d5",
        12358, 70039, 70088,
        bytes.fromhex("1e d030d1762a1206000029d066be0496120a0000 d02668be04d04fc40400 47"),
    ),
)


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


def prepare(steam: Path, destination: Path) -> None:
    archives = _find_archives(steam)
    pending = {patch.archive_key: patch for patch in PATCHES}
    overlays = {}
    for index in sorted(archives.glob("game*.tab")):
        inventory = index.read_bytes()
        if not inventory.startswith(b"TAB\x00") or (len(inventory) - 12) % 12:
            continue
        for key, offset, size in struct.iter_unpack("<III", inventory[12:]):
            if key in pending:
                patch = pending.pop(key)
                with index.with_suffix(".arc").open("rb") as source:
                    source.seek(offset)
                    overlays[patch.path] = patch.apply(source.read(size))
        if not pending:
            break
    if pending:
        raise ValueError("Steam 游戏归档中缺少启动动画资源")
    for relative, data in overlays.items():
        file = destination / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        staged = file.with_suffix(".tmp")
        staged.write_bytes(data)
        staged.replace(file)
