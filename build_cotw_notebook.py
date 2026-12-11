"""Build and install the Windows executable and its supporting runtime."""
from __future__ import annotations

import os
from pathlib import Path
import runpy
import shutil
import sys

from notebook import __version__


def main():
    source = Path(__file__).resolve().parent
    build = source / ".build"
    out_dir = source / "dist"
    os.environ.setdefault("PYINSTALLER_CONFIG_DIR", str(build / "cache"))

    gallery = os.environ.get("COTW_NOTEBOOK_FUR_GALLERY")
    gallery_args = ["--add-data", f"{Path(gallery).resolve()};fur_gallery"] if gallery else []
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
    archive = out_dir / f"COTW-Notebook-{__version__}-Windows-x64"
    shutil.make_archive(str(archive), "zip", root_dir=dist.parent, base_dir=dist.name)
    print(f"Built portable archive: {archive}.zip")


if __name__ == "__main__":
    main()
