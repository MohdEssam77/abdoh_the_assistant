"""Files you give Abdoh with a request in its window (ABDOH_EPIC_27.md, story 353).

A file chosen with the clip stays where it is: only its path goes with the request. A copy is
made (in Downloads, "Sent to Abdoh") for what has no path here, a file dropped or pasted in, and
for a file outside the folders the AI may use: you gave that one, so it may read it. Keys,
sign-in files and Abdoh's own files are refused, as everywhere.
"""

import base64
import binascii
import io
import logging
import shutil
from pathlib import Path

from abdoh.phone.files import (
    ABDOHS_OWN,
    MAX_UPLOAD,
    FileProblem,
    clean_name,
    free_path,
    is_secret,
    roots,
    save_upload,
    upload_folder,
)
from abdoh.phone.media import file_kind, file_type

log = logging.getLogger(__name__)

FOLDER = "Sent to Abdoh"
MOST = 10  # files with one request
MAX_DATA = 25 * 1024**2  # dropped or pasted: it comes through the page
THUMBNAIL = 96

GONE = "“{name}” isn't there any more."
A_FOLDER = "“{name}” is a folder. Choose the files in it."
SECRET = "“{name}” looks like a key or a sign-in file, so I won't take it."
OWN = "“{name}” is one of Abdoh's own files, with your keys and settings: I won't take it."
FILES_OFF = "I may not use your files. “Work with your files” in Permissions turns it on."
TOO_BIG = "“{name}” is too big to drop or paste (25 MB at most). Use the clip for this one."
TOO_BIG_TO_COPY = "“{name}” is outside the folders I may use, and too big to copy (100 MB at most)."
NOT_READ = "“{name}” couldn't be read."


def copies_folder(cfg, home: Path | None = None, folders: dict | None = None) -> Path:
    return upload_folder(cfg, home, folders).with_name(FOLDER)


def _refuse_secret(path: Path, cfg, home: Path | None) -> None:
    if secret := is_secret(path, cfg, home):
        raise FileProblem((OWN if secret == ABDOHS_OWN else SECRET).format(name=path.name))


def give(path, cfg, home: Path | None = None, folders: dict | None = None) -> Path:
    """The file as the AI can use it: itself, or its copy. Raises FileProblem."""
    if not cfg.claude.allow_files:
        raise FileProblem(FILES_OFF)
    given = Path(str(path or ""))
    if not given.is_absolute():
        raise FileProblem(GONE.format(name=given.name))
    try:
        real = given.resolve(strict=True)
    except OSError:
        raise FileProblem(GONE.format(name=given.name)) from None
    if real.is_dir():
        raise FileProblem(A_FOLDER.format(name=given.name))
    _refuse_secret(real, cfg, home)
    for folder in roots(cfg, home, folders):
        if real.is_relative_to(folder.resolve()):
            return real
    try:
        if real.stat().st_size > MAX_UPLOAD:
            raise FileProblem(TOO_BIG_TO_COPY.format(name=given.name))
        folder = copies_folder(cfg, home, folders)
        folder.mkdir(parents=True, exist_ok=True)
        return Path(shutil.copy2(real, free_path(folder, clean_name(real.name))))
    except OSError as e:
        log.warning("Couldn't copy a file for the AI", exc_info=True)
        raise FileProblem(NOT_READ.format(name=given.name)) from e


def save(name: str, data: str, cfg, home: Path | None = None, folders: dict | None = None) -> Path:
    """A file dropped or pasted into the page (`data`: a data: URL), saved. Raises FileProblem."""
    if not cfg.claude.allow_files:
        raise FileProblem(FILES_OFF)
    _refuse_secret(Path(str(name or "").replace("\\", "/").rsplit("/", 1)[-1]), cfg, home)
    name = clean_name(name)  # (".env" would be "env" now)
    encoded = str(data or "").partition(",")[2]
    if len(encoded) // 4 * 3 > MAX_DATA + 3:
        raise FileProblem(TOO_BIG.format(name=name))
    try:
        found = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as e:
        raise FileProblem(NOT_READ.format(name=name)) from e
    try:
        return save_upload(copies_folder(cfg, home, folders), name, io.BytesIO(found), len(found))
    except OSError as e:
        log.warning("Couldn't save a dropped file", exc_info=True)
        raise FileProblem(NOT_READ.format(name=name)) from e


def view(path: Path) -> dict:
    """What the page shows of it: its name, its size, and a small picture of a picture."""
    kind = file_kind(file_type(path.name))
    shown = {"path": str(path), "name": path.name, "size": path.stat().st_size, "kind": kind}
    if kind == "image":
        shown["picture"] = _small(path)
    return shown


def _small(path: Path) -> str:
    from PIL import Image

    try:
        with Image.open(path) as picture:
            picture.draft("RGB", (THUMBNAIL * 2, THUMBNAIL * 2))  # a big photo: read small
            picture.thumbnail((THUMBNAIL, THUMBNAIL))
            out = io.BytesIO()
            picture.convert("RGBA").save(out, "WEBP", quality=70)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return ""  # a picture this can't read: shown by its name
    return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode("ascii")
