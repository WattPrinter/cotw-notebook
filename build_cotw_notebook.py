"""Build and install the Windows executable and its supporting runtime."""
from __future__ import annotations

import os
from pathlib import Path
import runpy
import shutil
import sys

from notebook import __version__


PRIVATE_FILES = {"settings.json", "map_marks.json", "map_marks.bak.json", "hunt_journal.json"}
PUBLIC_DATA_TYPES = {".json", ".png", ".jpg", ".webp", ".md"}


def verify_public_resources(directory: Path, allowed_types: set[str]) -> None:
    """Fail the build if a resource tree contains anything outside its asset types."""
    for path in directory.rglob("*"):
        relative = path.relative_to(directory)
        if (
            path.is_symlink()
            or any(part.startswith(".") or part.lower() == "user_data" for part in relative.parts)
            or path.name.lower() in PRIVATE_FILES
            or path.is_file() and path.suffix.lower() not in allowed_types
        ):
            raise ValueError(f"Unexpected file in public resources: {relative}")


def main():
    test_dir = Path(sys.argv[2]).resolve() if len(sys.argv) == 3 and sys.argv[1] == "--test-dir" else None
    source = Path(__file__).resolve().parent
    build = source / ".build"
    out_dir = source / "dist"
    os.environ.setdefault("PYINSTALLER_CONFIG_DIR", str(build / "cache"))

    gallery = os.environ.get("COTW_NOTEBOOK_FUR_GALLERY")
    verify_public_resources(source / "notebook" / "data", PUBLIC_DATA_TYPES)
    gallery_args = []
    if gallery:
        gallery_dir = Path(gallery).resolve(strict=True)
        if not gallery_dir.is_dir():
            raise ValueError("COTW_NOTEBOOK_FUR_GALLERY must be a directory")
        verify_public_resources(gallery_dir, {".webp"})
        gallery_args = ["--add-data", f"{gallery_dir};fur_gallery"]
    runtime_name = "_internal"
    sys.argv = [
        "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--contents-directory",
        runtime_name,
        "--windowed",
        "--name",
        "COTW-Notebook",
        "--specpath",
        str(build / "spec"),
        "--workpath",
        str(build / "pyi"),
        "--distpath",
        str(build / "dist"),
        "--paths",
        str(source),
        "--additional-hooks-dir",
        str(source / "pyinstaller_hooks"),
        "--collect-submodules",
        "notebook",
        "--add-data",
        f'{source / "notebook/data"};notebook/data',
        *gallery_args,
        str(source / "cotw_notebook.py"),
    ]
    runpy.run_module("PyInstaller", run_name="__main__")

    dist = build / "dist" / "COTW-Notebook"
    if test_dir is not None:
        shutil.copytree(dist, test_dir)
        print(f"Built test directory: {test_dir}")
        return
    archive = out_dir / f"COTW-Notebook-{__version__}-Windows-x64"
    shutil.make_archive(str(archive), "zip", root_dir=dist.parent, base_dir=dist.name)
    print(f"Built portable archive: {archive}.zip")


if __name__ == "__main__":
    main()
