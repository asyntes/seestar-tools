r"""Map Seestar MyWorks folder names to local object folders.

Local layout (nothing is written on the telescope):

    D:\Seestar S50 Pro\
        Sun\
            Photos\     # jpg, jpeg, fit, fits
            Videos\     # mp4, mov, avi
        Moon\
            Photos\
            Videos\
        M45\
            Photos\
            Videos\
            subs\       # from M 45_sub (raw frames stay here)
        logs\

Edit OBJECT_ALIASES to add or change object names. Suffix rules in
FOLDER_SUFFIXES strip _photo, _video, and _sub from the Seestar folder
name before the alias is applied. Media type folders are Photos and Videos.
"""

from __future__ import annotations

from pathlib import Path

OBJECT_ALIASES = {
    "solar": "Sun",
    "sun": "Sun",
    "lunar": "Moon",
    "moon": "Moon",
}

# Matched case-insensitively at the end of a MyWorks folder name.
# _sub / _subs land in <Object>\subs; _photo and _video are stripped
# so photos and videos share the same object folder, then split into
# Photos\ or Videos\ by file extension.
FOLDER_SUFFIXES = ("_subs", "_sub", "_photo", "_video")

SKIP_ROOTS = {"myworks", "my works", "emmc images", "emmc_images"}

PHOTO_EXTS = {".jpg", ".jpeg", ".fit", ".fits"}
VIDEO_EXTS = {".mp4", ".mov", ".avi"}

PHOTOS_DIR = "Photos"
VIDEOS_DIR = "Videos"
SUBS_DIR = "subs"


def normalize_object_name(stem: str) -> str:
    key = stem.strip()
    compact = key.lower().replace(" ", "")
    alias = OBJECT_ALIASES.get(key.lower()) or OBJECT_ALIASES.get(compact)
    if alias:
        return alias
    # "M 45" -> "M45"; other names keep their characters minus spaces.
    return "".join(key.split())


def split_seestar_folder(folder: str) -> tuple[str, bool]:
    """Return (object_name, is_subs) for a single MyWorks folder name."""
    name = folder.strip().strip("/\\")
    lower = name.lower()
    is_subs = lower.endswith("_sub") or lower.endswith("_subs")
    stem = name
    changed = True
    while changed and stem:
        changed = False
        lower = stem.lower()
        for suf in FOLDER_SUFFIXES:
            if lower.endswith(suf) and len(stem) > len(suf):
                stem = stem[: len(stem) - len(suf)]
                changed = True
                break
    if not stem:
        stem = name
    return normalize_object_name(stem), is_subs


def drop_prefix(parts: list[str]) -> list[str]:
    cleaned = list(parts)
    while cleaned and cleaned[0].lower() in SKIP_ROOTS:
        cleaned = cleaned[1:]
    return cleaned


def media_kind_folder(filename: str) -> str | None:
    """Return Photos or Videos from the file extension, or None if unknown."""
    ext = Path(filename).suffix.lower()
    if ext in PHOTO_EXTS:
        return PHOTOS_DIR
    if ext in VIDEO_EXTS:
        return VIDEOS_DIR
    return None


def local_relative_path(source_relative: str | Path) -> Path:
    """Convert a path relative to the sync source into a local relative path.

    Examples:
        Solar_photo/a.jpg          -> Sun/Photos/a.jpg
        Solar_video/b.mp4          -> Sun/Videos/b.mp4
        MyWorks/M 45_sub/c.fit     -> M45/subs/c.fit
    """
    rel = Path(source_relative)
    parts = drop_prefix([p for p in rel.parts if p not in {".", ""}])
    if not parts:
        return Path()
    if len(parts) == 1:
        kind = media_kind_folder(parts[0])
        return Path(kind, parts[0]) if kind else Path(parts[0])
    folder, *rest = parts
    obj, is_subs = split_seestar_folder(folder)
    if is_subs:
        return Path(obj) / SUBS_DIR / Path(*rest)
    kind = media_kind_folder(rest[-1]) if rest else None
    if kind:
        return Path(obj) / kind / Path(*rest)
    return Path(obj) / Path(*rest)
