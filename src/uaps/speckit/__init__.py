"""The UAPS extension for GitHub Spec Kit: Evaluate and Release stages after /speckit.implement.

``uaps speckit export DIR`` writes the extension; ``specify extension add --dev DIR``
installs it into a Spec Kit project.
"""
from __future__ import annotations

import shutil
from importlib import resources
from pathlib import Path

from .._version import __version__


def extension_dir() -> Path:
    return Path(str(resources.files("uaps.speckit").joinpath("extension")))


def export(dest: Path, *, force: bool = False) -> list[Path]:
    """Copy the extension to ``dest`` with this UAPS version filled in. Returns the files written."""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()) and not force:
        raise FileExistsError(f"{dest} is not empty; pass force=True to overwrite")
    written = []
    for src in sorted(p for p in extension_dir().rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = src.relative_to(extension_dir())
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix in (".yml", ".md"):
            out.write_text(src.read_text(encoding="utf-8").replace("{uaps_version}", __version__), encoding="utf-8")
        else:
            shutil.copyfile(src, out)
        written.append(out)
    return written
