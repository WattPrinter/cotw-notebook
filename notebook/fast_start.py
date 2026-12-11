"""Prepare the intro-skip overlay from the player's installed Steam assets."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct
import zlib

from . import steam_resources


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


def prepare(steam: Path, destination: Path) -> None:
    assets = steam_resources.read_assets(steam, {patch.archive_key for patch in PATCHES})
    overlays = {patch.path: patch.apply(assets[patch.archive_key]) for patch in PATCHES}
    steam_resources.write_overlay(destination, overlays)
