"""Project folder browsing and safe file preview for Codoh (Stories 220 & 221).

All paths are strictly contained inside the project folder via ``git.inside`` so
a link or tree request can never read files outside the workspace.
"""

from __future__ import annotations

import codecs
import hashlib
import mimetypes
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote

from abdoh_core.files import decode
from codoh.engine import git as codoh_git

IGNORE_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".next",
        ".nuxt",
        ".dart_tool",
        ".gradle",
        "target",
        ".tox",
        ".eggs",
    }
)

MAX_ENTRIES = 500
MAX_SCAN_FILES = 6000
MAX_PREVIEW_BYTES = 5 * 1024 * 1024  # Preview shows the whole file up to this (story 302)

_LANG_BY_EXT = {
    ".py": "py",
    ".pyw": "py",
    ".js": "js",
    ".mjs": "js",
    ".cjs": "js",
    ".jsx": "js",
    ".ts": "ts",
    ".tsx": "ts",
    ".json": "json",
    ".css": "css",
    ".scss": "css",
    ".html": "html",
    ".htm": "html",
    ".xml": "html",
    ".svg": "html",
    ".md": "md",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".sh": "sh",
    ".bash": "sh",
    ".ps1": "ps1",
    ".go": "go",
    ".rs": "rs",
    ".java": "java",
    ".kt": "kt",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "cs",
    ".rb": "rb",
    ".sql": "sql",
    ".dart": "dart",
}


def lang_for(path: Path) -> str:
    return _LANG_BY_EXT.get(path.suffix.lower(), "")


STAMP_ENTRIES = 4000


def _dir_stamp(target: Path) -> str:
    """What one folder holds, as a short hash: its names, and each file's size and time."""
    import hashlib

    seen: list[str] = []
    try:
        with os.scandir(target) as it:
            for entry in it:
                if len(seen) >= STAMP_ENTRIES:
                    break
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name not in IGNORE_DIRS:
                            seen.append(f"d:{entry.name}")
                        continue
                    st = entry.stat(follow_symlinks=False)  # free on Windows: scandir has it
                    seen.append(f"f:{entry.name}:{st.st_size}:{st.st_mtime_ns}")
                except OSError:
                    continue
    except OSError:
        return ""
    seen.sort()
    return hashlib.blake2b("\n".join(seen).encode("utf-8", "replace"), digest_size=8).hexdigest()


def stamps(folder: Path, rels: list[str], file: str = "", outside: bool = False) -> dict:
    """Cheap signs of change for the files panel (asked every few seconds): one stamp per
    folder shown in the tree ("" = gone) and one for the file in the preview, so a file
    added, deleted, renamed or saved outside Codoh shows at once."""
    root = Path(folder)
    if not root.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    root_resolved = root.resolve()
    dirs: dict[str, str] = {}
    for rel in list(dict.fromkeys(str(r or "") for r in rels or [""]))[:64]:
        target = root_resolved if not rel.strip() else codoh_git.inside(root_resolved, rel)
        dirs[rel] = _dir_stamp(target) if target is not None and target.is_dir() else ""
    file_stamp = ""
    if str(file or "").strip():
        target = codoh_git.inside(root_resolved, str(file))
        if target is None and outside:
            target = outside_file(str(file), root_resolved)
        try:
            if target is not None and target.is_file():
                st = target.stat()
                file_stamp = f"{st.st_size}:{st.st_mtime_ns}"
        except OSError:
            file_stamp = ""
    return {"ok": True, "dirs": dirs, "file": file_stamp}


def resolve_inside(folder: Path, path: str) -> Path | None:
    """Resolve `path` strictly inside `folder`, stripping common git diff a/ b/ prefixes
    only when the raw path doesn't exist inside `folder`."""
    raw = str(path or "").strip().strip('"').strip("'")
    if raw.lower().startswith("file:///"):
        raw = raw[8:]
    elif raw.lower().startswith("file://"):
        raw = raw[7:]
    if not raw:
        return None
    target = codoh_git.inside(folder, raw)
    if target is not None and target.exists():
        return target
    if raw.startswith(("a/", "b/", "a\\", "b\\")):
        trimmed = codoh_git.inside(folder, raw[2:])
        if trimmed is not None and trimmed.exists():
            return trimmed
    return target


def list_dir(
    folder: Path,
    rel: str = "",
    statuses: dict[str, str] | None = None,
    show_ignored: bool = False,
) -> dict:
    """List one directory inside `folder`: directories first, then files."""
    root = Path(folder)
    if not root.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    root_resolved = root.resolve()
    target = root_resolved if not str(rel or "").strip() else codoh_git.inside(root_resolved, rel)
    if target is None:
        return {"ok": False, "error": "That path is outside this project folder."}
    if not target.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}

    statuses = statuses or {}
    dirs: list[dict] = []
    files: list[dict] = []
    try:
        with os.scandir(target) as it:
            for entry in it:
                name = entry.name
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if is_dir and not show_ignored and name in IGNORE_DIRS:
                    continue
                entry_path = Path(entry.path)
                try:
                    rel_posix = entry_path.resolve().relative_to(root_resolved).as_posix()
                except (ValueError, OSError):
                    continue
                if is_dir:
                    prefix = rel_posix + "/"
                    dir_state = "changed" if any(k.startswith(prefix) for k in statuses) else ""
                    dirs.append(
                        {
                            "name": name,
                            "path": rel_posix,
                            "kind": "dir",
                            "state": dir_state,
                        }
                    )
                else:
                    try:
                        size = entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        size = 0
                    files.append(
                        {
                            "name": name,
                            "path": rel_posix,
                            "kind": "file",
                            "size": size,
                            "state": statuses.get(rel_posix, ""),
                        }
                    )
    except OSError as e:
        return {"ok": False, "error": f"Couldn't read that folder: {e.strerror or e}"}

    dirs.sort(key=lambda x: x["name"].lower())
    files.sort(key=lambda x: x["name"].lower())
    combined = dirs + files
    truncated = len(combined) > MAX_ENTRIES
    rel_out = "" if target == root_resolved else target.relative_to(root_resolved).as_posix()
    return {
        "ok": True,
        "path": rel_out,
        "entries": combined[:MAX_ENTRIES],
        "truncated": truncated,
    }


def find_files(
    folder: Path,
    query: str,
    limit: int = 80,
    statuses: dict[str, str] | None = None,
) -> dict:
    """Case-insensitive substring search for project files inside `folder`."""
    root = Path(folder)
    if not root.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    root_resolved = root.resolve()
    q = " ".join(str(query or "").strip().lower().split())
    limit = max(1, min(int(limit or 80), 200))
    statuses = statuses or {}

    matches: list[tuple[int, str, dict]] = []
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(root_resolved):
        dirnames[:] = sorted(
            [d for d in dirnames if d not in IGNORE_DIRS],
            key=str.lower,
        )
        base = Path(dirpath)
        for name in sorted(filenames, key=str.lower):
            scanned += 1
            if scanned > MAX_SCAN_FILES:
                break
            full = base / name
            try:
                rel_posix = full.relative_to(root_resolved).as_posix()
            except ValueError:
                continue
            low_name = name.lower()
            low_path = rel_posix.lower()
            if not q:
                rank = 1
            elif low_name.startswith(q):
                rank = 0
            elif q in low_name:
                rank = 1
            elif all(part in low_path for part in q.split()):
                rank = 2
            else:
                continue
            matches.append(
                (
                    rank,
                    low_path,
                    {
                        "name": name,
                        "path": rel_posix,
                        "kind": "file",
                        "state": statuses.get(rel_posix, ""),
                    },
                )
            )
        if scanned > MAX_SCAN_FILES:
            break

    matches.sort(key=lambda item: (item[0], len(item[1]), item[1]))
    return {
        "ok": True,
        "query": q,
        "files": [item[2] for item in matches[:limit]],
        "truncated": len(matches) > limit or scanned > MAX_SCAN_FILES,
    }


def list_paths(folder: Path) -> dict:
    """Every file and folder of the project (not node_modules and the like), as paths from its
    root ("src/app.py", "src/" for a folder): what Codoh's @ picker ranks while you type
    (ABDOH_EPIC_17.md, story 236)."""
    root = Path(folder)
    if not root.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    root_resolved = root.resolve()
    files: list[str] = []
    folders: list[str] = []
    truncated = False
    for dirpath, dirnames, filenames in os.walk(root_resolved):
        dirnames[:] = sorted((d for d in dirnames if d not in IGNORE_DIRS), key=str.lower)
        base = Path(dirpath)
        rel_dir = base.relative_to(root_resolved).as_posix()
        prefix = "" if rel_dir == "." else rel_dir + "/"
        folders.extend(prefix + d + "/" for d in dirnames)
        for name in sorted(filenames, key=str.lower):
            files.append(prefix + name)
        if len(files) > MAX_SCAN_FILES:
            truncated = True
            break
    return {"ok": True, "files": files[:MAX_SCAN_FILES], "folders": folders,
            "truncated": truncated}  # fmt: skip


def outside_file(path: str, root: Path) -> Path | None:
    """A full path to a file outside the project (an agent wrote a note in its own folder):
    the computer's Preview may show it, marked as outside; the phone never asks for it."""
    raw = str(path or "").strip().strip('"').strip("'")
    if raw.lower().startswith("file:///"):
        raw = raw[8:]
    if not raw or not Path(raw).is_absolute() or codoh_git.far(Path(raw), root):
        return None
    try:
        target = Path(raw).resolve()
    except OSError:
        return None
    return target if target.is_file() else None


def _text(raw: bytes) -> str | None:
    """What a file says, whatever wrote it (UTF-8, PowerShell's UTF-16, an old editor's own
    letters), or None when it isn't text."""
    utf16 = raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    if b"\0" in raw[:4096] and not utf16:
        return None
    return decode(raw).replace("\r\n", "\n").replace("\r", "\n")


def read_file_preview(
    folder: Path,
    path: str,
    line: int = 1,
    outside: bool = False,
) -> dict:
    """Safely read a whole text file inside `folder` (story 302: Preview shows all of it, up to
    5 MB), with `focus` the line to scroll to. With `outside`, a full path to a file elsewhere is
    read too, marked "external". `truncated`: only a file over 5 MB, cut there."""
    root = Path(folder)
    if not root.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    root_resolved = root.resolve()
    target = resolve_inside(root_resolved, path)
    external = target is None and outside
    if external:
        target = outside_file(path, root_resolved)
    if target is None:
        return {"ok": False, "error": "That file is outside this project folder."}
    if not target.is_file():
        return {"ok": False, "error": "That file wasn't found in this project."}

    rel_posix = str(target) if external else target.relative_to(root_resolved).as_posix()
    try:
        size = target.stat().st_size
        with target.open("rb") as fh:
            raw = fh.read(MAX_PREVIEW_BYTES + 1)
    except OSError as e:
        return {"ok": False, "error": f"Couldn't read that file: {e.strerror or e}"}

    text = _text(raw[:MAX_PREVIEW_BYTES])
    if text is None:
        return {
            "ok": True,
            "path": rel_posix,
            "name": target.name,
            "lang": lang_for(target),
            "external": external,
            "binary": True,
            "size": size,
            "truncated": False,
            "start": 1,
            "end": 0,
            "total": 0,
            "focus": 0,
            "lines": [],
        }

    all_lines = text.split("\n")  # not splitlines: it ends a line at a form feed too, git doesn't
    if not all_lines[-1]:
        all_lines.pop()
    total = len(all_lines)
    focus = max(1, min(int(line or 1), total)) if total else 0
    return {
        "ok": True,
        "path": rel_posix,
        "name": target.name,
        "lang": lang_for(target),
        "external": external,
        "binary": False,
        "size": size,
        "truncated": len(raw) > MAX_PREVIEW_BYTES,
        "start": 1,
        "end": total,
        "total": total,
        "focus": focus,
        "lines": all_lines,
    }


def _command(exe: str, args: list[str]) -> list[str] | str:
    """How to start a program. VS Code's `code` is a batch file: cmd reads its line, and takes
    an & in a name ("R&D") as the end of the command unless the name is in quotes."""
    if not exe.lower().endswith((".cmd", ".bat")):
        return [exe, *args]
    return " ".join(f'"{part}"' for part in [exe, *args])  # a Windows name has no " in it


def open_in_editor(
    folder: Path,
    path: str = "",
    line: int = 0,
    open_path=None,
    outside: bool = False,
) -> dict:
    """Open `folder` (or a specific `path` inside it, optionally at `line`) in VS Code / Cursor,
    falling back to the OS file explorer. With `outside`, a full path elsewhere too."""
    root = Path(folder)
    if not root.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    root_resolved = root.resolve()
    target = root_resolved
    is_file = False
    if str(path or "").strip():
        resolved = resolve_inside(root_resolved, path)
        if resolved is None and outside:
            resolved = outside_file(path, root_resolved)
        if resolved is None or not resolved.exists():
            return {"ok": False, "error": "That file wasn't found in this project."}
        target = resolved
        is_file = target.is_file()

    line_no = int(line or 0)
    for name in ("code", "cursor"):
        exe = shutil.which(name)
        if not exe:
            continue
        args = ["--goto", f"{target}:{line_no}"] if is_file and line_no > 0 else [str(target)]
        try:
            subprocess.Popen(  # noqa: S603 - the user's own editor, their own workspace
                _command(exe, args),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return {"ok": True, "editor": "VS Code" if name == "code" else "Cursor"}
        except OSError:
            continue

    if open_path is not None:
        open_path(target if target.is_dir() else target.parent)
    return {"ok": True, "editor": "Explorer"}


# ----- Markdown files read as documents (ABDOH_EPIC_17.md, story 237) -----

MAX_DOC_BYTES = 512 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {
    ".png": "image/png",
    ".apng": "image/apng",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".jfif": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".bmp": "image/bmp",
    ".ico": "image/x-icon",
    ".avif": "image/avif",
}
# videos the window and the phone play (a .mov from a phone or a Mac is an MP4 in all but name)
VIDEO_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/mp4",
    ".webm": "video/webm",
    ".mkv": "video/webm",
    ".ogv": "video/ogg",
}
NO_VIDEO = "This kind of video can't be played here. Open it in its own app."
# pictures a page can't draw: they're turned into a PNG or JPEG, at most this wide and high
OTHER_IMAGES = {".tif", ".tiff", ".tga", ".psd", ".ppm", ".pgm", ".pbm", ".jp2", ".dds", ".icns"}
REDRAWN_SIDE = 4096
HEAVY_IMAGE = 300 * 1024  # a photo over this is made smaller for the phone
MAX_WHOLE_BYTES = 200 * 1024 * 1024  # a file saved to the phone
NO_HEIC = (
    "This kind of photo (HEIC, from an iPhone) can't be shown here. Save it as a JPEG or PNG to "
    "see it."
)


def read_document(folder: Path, path: str, outside: bool = False) -> dict:
    """A text file whole (up to 512 KB), for Preview's rendered Markdown."""
    root = Path(folder)
    if not root.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    root_resolved = root.resolve()
    target = resolve_inside(root_resolved, path)
    external = target is None and outside
    if external:
        target = outside_file(path, root_resolved)
    if target is None:
        return {"ok": False, "error": "That file is outside this project folder."}
    if not target.is_file():
        return {"ok": False, "error": "That file wasn't found in this project."}
    try:
        with target.open("rb") as fh:
            raw = fh.read(MAX_DOC_BYTES + 1)
    except OSError as e:
        return {"ok": False, "error": f"Couldn't read that file: {e.strerror or e}"}
    text = _text(raw[:MAX_DOC_BYTES])
    if text is None:
        return {"ok": False, "error": "That isn't a text file."}
    cut = len(raw) > MAX_DOC_BYTES
    where = str(target) if external else target.relative_to(root_resolved).as_posix()
    return {"ok": True, "path": where, "text": text, "truncated": cut, "external": external}


def read_image(folder: Path, path: str, outside: bool = False, offer=None) -> dict:
    """A picture for Preview or in a Markdown file: {ok, url, path, size, external}, by its name.
    A video too (with `video`), but only as a link.
    `offer(file, type)` gives the link the computer's window loads it from, whatever its size;
    without one it's a data URL, at most 5 MB. With `outside`, a full path elsewhere is fine too."""
    import base64

    root = Path(folder)
    if not root.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    root_resolved = root.resolve()
    asked = str(path or "")
    external = False
    target = resolve_inside(root_resolved, asked)
    if target is None or not target.is_file():  # in a Markdown file: icon.svg#dark, a.png?raw=1
        target = resolve_inside(root_resolved, asked.split("#")[0].split("?")[0])
    if (target is None or not target.is_file()) and outside:
        target = outside_file(asked, root_resolved)
        external = target is not None
    if target is None or not target.is_file():
        return {"ok": False, "error": "That picture isn't in this project."}
    ending = target.suffix.lower()
    video = ending in VIDEO_TYPES
    kind = IMAGE_TYPES.get(ending) or VIDEO_TYPES.get(ending)
    if ending in (".heic", ".heif"):
        return {"ok": False, "error": NO_HEIC}
    if (mimetypes.guess_type(target.name)[0] or "").startswith("video/") and not video:
        return {"ok": False, "error": NO_VIDEO}
    if video and offer is None:
        return {"ok": False, "video": True, "error": "That video can't be played from here."}
    if kind is None and ending not in OTHER_IMAGES:
        return {"ok": False, "error": "That isn't a picture."}
    try:
        size = target.stat().st_size
        if kind and offer is not None:
            url = offer(target, kind)
        else:
            if kind and size > MAX_IMAGE_BYTES:
                return {"ok": False, "error": "That picture is over 5 MB."}
            data = target.read_bytes() if kind else b""
            if not kind:
                data, kind = _redrawn(target)
            url = f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"
    except OSError as e:
        return {"ok": False, "error": f"Couldn't read that picture: {e.strerror or e}"}
    where = str(target) if external else target.relative_to(root_resolved).as_posix()
    got = {"ok": True, "url": url, "path": where, "size": size, "external": external}
    return {**got, "video": True} if video else got


_SHOWN = re.compile(r"!\[[^\]\n]*\]\((<[^>\n]+>|[^)\s]+)")


def shows(text: str, path: str) -> bool:
    """Whether an agent's answer shows the picture `path` (![what](path)), however it wrote it."""

    def plain(name: str) -> str:
        name = unquote(name.strip("<>")).replace("\\", "/").lower()
        return name.removeprefix("file:///")

    return plain(path) in {plain(found) for found in _SHOWN.findall(text)}


def whole_file(folder: Path, path: str, side: int = 0, outside: bool = False) -> dict:
    """A project file as it is, for the phone to save: {ok, file, name, type, size}. With `side`,
    a picture to look at: a heavy one is made at most that many pixels wide and high ({data}
    instead of {file}), as no more fits the phone's screen. `outside`: a full path to a picture
    or video elsewhere is fine too."""
    root = Path(folder).resolve()
    target = resolve_inside(root, path)
    if target is None and outside:
        target = outside_file(path, root)
        if target is not None and target.suffix.lower() not in {
            *IMAGE_TYPES, *OTHER_IMAGES, *VIDEO_TYPES}:  # fmt: skip
            target = None
    if target is None or not target.is_file():
        return {"ok": False, "error": "That file wasn't found in this project."}
    try:
        size = target.stat().st_size
    except OSError as e:
        return {"ok": False, "error": f"Couldn't read that file: {e.strerror or e}"}
    ending = target.suffix.lower()
    kind = IMAGE_TYPES.get(ending)
    if side:
        if ending in (".heic", ".heif"):
            return {"ok": False, "error": NO_HEIC}
        if ending in OTHER_IMAGES or (kind and size > HEAVY_IMAGE and ending != ".svg"):
            try:
                data, small = _redrawn(target, max(400, min(int(side), REDRAWN_SIDE)))
            except OSError as e:
                if kind is None:
                    return {"ok": False, "error": f"Couldn't read that picture: {e.strerror}"}
                data = b""  # one that moves, or Pillow can't read: as it is
            if data and (kind is None or len(data) < size):
                return {"ok": True, "data": data, "name": target.name, "type": small, "size": size}
    if size > MAX_WHOLE_BYTES:
        return {"ok": False, "error": f"That file is too big for the phone ({size >> 20} MB)."}
    kind = kind or VIDEO_TYPES.get(ending) or mimetypes.guess_type(target.name)[0]
    kind = kind or "application/octet-stream"
    return {"ok": True, "file": target, "name": target.name, "type": kind, "size": size}


def inside_page(folder: Path, path: str | Path, side: int = 1600) -> str:
    """A picture as a data URL, for a chat saved as a web page; "" when there's none to show."""
    import base64

    if not Path(folder).is_dir():
        return ""
    got = whole_file(folder, str(path), side, outside=True)
    if not got["ok"] or not got["type"].startswith("image/"):
        return ""
    if "data" not in got and got["size"] > MAX_IMAGE_BYTES:
        return ""
    try:
        data = got["data"] if "data" in got else got["file"].read_bytes()
    except OSError:
        return ""
    return f"data:{got['type']};base64,{base64.b64encode(data).decode('ascii')}"


def seen(data: bytes | None, name: str, side: int) -> dict | None:
    """A version of a picture (from git) to look at: {url, size} with a data URL, made at most
    `side` pixels wide and high when it's heavy; {error, size} when it can't be shown."""
    import base64

    if data is None:
        return None
    ending, size = Path(name).suffix.lower(), len(data)
    kind = IMAGE_TYPES.get(ending)
    if data.startswith(b"version https://git-lfs"):
        return {"error": "Git LFS keeps this one somewhere else.", "size": 0}
    if ending in (".heic", ".heif"):
        return {"error": NO_HEIC, "size": size}
    if kind is None or (size > HEAVY_IMAGE and ending != ".svg"):
        try:
            small, small_kind = _redrawn(data, max(400, min(side, REDRAWN_SIDE)))
            if kind is None or len(small) < size:
                data, kind = small, small_kind
        except OSError as e:
            if kind is None:
                return {"error": f"Couldn't read that picture: {e.strerror}", "size": size}
    if len(data) > MAX_IMAGE_BYTES:
        return {"error": "That picture is over 5 MB.", "size": size}
    url = f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"
    return {"url": url, "size": size}


def _redrawn(picture: Path | bytes, side: int = REDRAWN_SIDE) -> tuple[bytes, str]:
    """(the picture as a JPEG, or as a PNG when parts of it are see-through, its type), at most
    `side` pixels wide and high. OSError when it can't be read, or when it moves."""
    import io

    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(picture) if isinstance(picture, bytes) else picture) as opened:
            if getattr(opened, "is_animated", False) and opened.format in ("GIF", "PNG", "WEBP"):
                raise OSError(0, "it moves")
            opened.draft("RGB", (side, side))  # a big JPEG: read at half or a quarter of its size
            image = ImageOps.exif_transpose(opened)
            if image.mode.startswith(("I", "F")):  # 16 or 32 bits a pixel: scaled to 8, not cut
                image = image.convert("F")
                low, high = image.getextrema()
                image = image.point(lambda v: (v - low) * (255 / ((high - low) or 1))).convert("L")
            image.thumbnail((side, side), Image.Resampling.LANCZOS)
            see_through = "A" in image.getbands() or "transparency" in image.info
            out = io.BytesIO()
            keep = {"icc_profile": image.info.get("icc_profile")}  # a phone's photos: wide colours
            if see_through:
                image.convert("RGBA").save(out, "PNG", **keep)
            else:
                image.convert("RGB").save(out, "JPEG", quality=88, **keep)
    except (ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise OSError(0, "it's damaged, or too big") from e
    return out.getvalue(), "image/png" if see_through else "image/jpeg"


MAX_WRITE_BYTES = 2 * 1024 * 1024


def _editable(folder: str | Path, rel_path: str) -> tuple[Path | None, str]:
    """The file to edit, and why not. Git's own folder isn't a place for it: a hook there runs."""
    root = Path(str(folder or ""))
    if not root.is_dir():
        return None, "Project folder doesn't exist."
    clean = str(rel_path or "").strip()
    target = codoh_git.inside(root, clean) if clean else None
    if target is None or target == root.resolve():
        return None, "That path is outside the project folder." if clean else "Missing file path."
    if ".git" in (part.lower() for part in target.relative_to(root.resolve()).parts):
        return None, "Git's own files aren't edited here."
    return target, ""


def _written_in(raw: bytes) -> tuple[str, bytes]:
    """How a file is written: its code and what stands before it, to save it the same way."""
    for mark, code in ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"),
                       (codecs.BOM_UTF16_BE, "utf-16-be")):  # fmt: skip
        if raw.startswith(mark):
            return code, mark
    return "utf-8", b""


def _stamp(raw: bytes) -> str:
    return hashlib.sha1(raw, usedforsecurity=False).hexdigest()


def read_to_edit(folder: str | Path, rel_path: str) -> dict:
    """A whole text file, to change and save: {ok, text, stamp}. Never a part of one, as saving
    that would cut the rest off."""
    target, why = _editable(folder, rel_path)
    if target is None:
        return {"ok": False, "error": why}
    try:
        if target.stat().st_size > MAX_WRITE_BYTES:
            return {"ok": False, "error": "File is too large for inline editing (over 2 MB)."}
        raw = target.read_bytes()
    except OSError as exc:
        return {"ok": False, "error": f"Couldn't read that file: {exc.strerror or exc}"}
    code, mark = _written_in(raw)
    try:
        if b"\0" in raw and code == "utf-8":
            raise UnicodeError
        text = raw[len(mark) :].decode(code)
    except UnicodeError:
        return {"ok": False, "error": "That isn't a text file Codoh can save again as it was."}
    return {"ok": True, "text": text.replace("\r\n", "\n"), "stamp": _stamp(raw)}


def write_file(folder: str | Path, rel_path: str, content: str, stamp: str = "") -> dict:
    """Safely save edited text back into a file strictly inside ``folder``, with the line ends and
    the code it had. ``stamp``: of `read_to_edit`; an agent may have changed it meanwhile."""
    from abdoh_core.files import write_bytes

    target, why = _editable(folder, rel_path)
    if target is None:
        return {"ok": False, "error": why}
    root = Path(str(folder))
    text = str(content if content is not None else "").replace("\r\n", "\n")
    try:
        old = target.read_bytes() if target.is_file() else None
        if stamp and (old is None or _stamp(old) != stamp):
            return {"ok": False, "changed": True,
                    "error": "This file was changed since you opened it. Copy your text, then "
                             "open it again."}  # fmt: skip
        code, mark = _written_in(old or b"")
        if "\r\n" in (old or b"")[len(mark) :].decode(code, "replace"):
            text = text.replace("\n", "\r\n")
        encoded = mark + text.encode(code)
        if len(encoded) > MAX_WRITE_BYTES:
            return {"ok": False, "error": "File is too large for inline editing (over 2 MB)."}
        target.parent.mkdir(parents=True, exist_ok=True)
        mode = target.stat().st_mode if old is not None else None
        write_bytes(target, encoded)
        if mode is not None:
            target.chmod(mode)  # a script stays one that may run
    except (OSError, UnicodeError) as exc:
        return {"ok": False, "error": f"Couldn't save file: {exc}"}
    return {
        "ok": True,
        "path": target.relative_to(root.resolve()).as_posix(),
        "bytes": len(encoded),
        "lines": text.count("\n") + (1 if text else 0),
        "stamp": _stamp(encoded),
    }
