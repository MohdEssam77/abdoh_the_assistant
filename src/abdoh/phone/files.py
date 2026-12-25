"""Files between the computer and the phone (ABDOH_EPIC_11.md, 2.3 and 2.6).

To the phone: Claude finds a file and writes `ACTION send_file: <full path>`; it goes only if
it's a file inside the folders Claude may work in (Settings → AI: the ones chosen there, else
the home folder and the user's main folders), never one of Abdoh's own (keys, paired phones),
and at most MAX_SEND bytes.

From the phone: saved under `<Downloads>\\From your phone` (or the first folder Claude may use
when Downloads isn't one of them), with a clean name that never overwrites anything.
"""

import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

MAX_SEND = 1024**3  # 1 GB
MAX_UPLOAD = 100 * 1024**2  # 100 MB
FOLDER = "From your phone"
PIECE = 256 * 1024
NOT_FOUND = "I couldn't find that file on the computer."
NOT_A_FILE = "That's a folder, not a file: I can only send files."
NOT_ALLOWED = (
    "I can only send files from the folders I may use (Settings → AI → Files), and that one "
    "isn't in them."
)
ABDOHS_OWN = "That's one of Abdoh's own files, with your keys and settings: I won't send it."
SENSITIVE_FILE = "I can't send private keys or credential files to your phone."
NO_PHONE = "No phone is connected to me yet. Settings, Phone shows how."
WAITS_THERE = (
    "It's in Abdoh on your phone. Open the app there to see it: its notifications are off."
)
TOO_BIG = "That file is too big to send to the phone (1 GB at most)."
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_SENSITIVE_DIRS = frozenset({".ssh", ".aws", ".gnupg", ".kube", ".claude", ".codex", ".docker"})
_SENSITIVE_NAMES = frozenset(
    {
        ".env",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".git-credentials",
        "google_client.json",
        "credentials.json",
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        "id_dsa",
    }
)
_SENSITIVE_EXTS = frozenset({".pem", ".key", ".p12", ".pfx"})


def _is_sensitive(path: Path) -> bool:
    parts = {part.lower() for part in path.parts}
    if parts & _SENSITIVE_DIRS:
        return True
    name = path.name.lower()
    if name in _SENSITIVE_NAMES or name.startswith(".env."):
        return True
    return path.suffix.lower() in _SENSITIVE_EXTS


def is_secret(path: Path, cfg, home: Path | None = None) -> str:
    """Why this file never goes anywhere (keys, sign-ins, Abdoh's own files), or ""."""
    home = Path(home or Path.home())
    if _inside(path, Path(cfg.app_dir)) or _inside(path, home / ".abdoh"):
        return ABDOHS_OWN
    return SENSITIVE_FILE if _is_sensitive(path) else ""


class FileProblem(Exception):
    """Why a file can't be sent or saved; the message is for people."""


def roots(cfg, home: Path | None = None, folders: dict | None = None) -> list[Path]:
    """Where Claude may work with files: the folders chosen in Settings, else the home folder
    and the main folders (Documents, Downloads...) wherever they really are."""
    chosen = [Path(f).expanduser() for f in cfg.claude.folders if str(f).strip()]
    if chosen:
        return chosen
    home = Path(home or Path.home())
    if folders is None:
        from abdoh.claude.code import user_folders

        folders = user_folders(home)
    found = [home]
    for folder in folders.values():
        if folder not in found:
            found.append(Path(folder))
    return found


def _inside(path: Path, folder: Path) -> bool:
    try:
        return path.is_relative_to(folder.resolve())
    except OSError:
        return False


def file_to_send(text: str, cfg, home: Path | None = None, folders: dict | None = None) -> Path:
    """The file Claude asked to send (its full path), checked. Raises FileProblem."""
    raw = str(text or "").strip().strip("\"'")
    if not raw:
        raise FileProblem(NOT_FOUND)
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise FileProblem(NOT_FOUND)
    allowed = roots(cfg, home, folders)
    if path.drive.startswith("\\\\") and path.drive.lower() not in {
        r.drive.lower() for r in allowed
    }:  # \\pc\share\…: only looking there makes Windows sign in to that computer
        raise FileProblem(NOT_ALLOWED)
    try:
        path = path.resolve(strict=True)
    except OSError:
        raise FileProblem(NOT_FOUND) from None
    if path.is_dir():
        raise FileProblem(NOT_A_FILE)
    if not path.is_file():
        raise FileProblem(NOT_FOUND)
    if not cfg.claude.allow_files or not any(_inside(path, r) for r in allowed):
        raise FileProblem(NOT_ALLOWED)
    if secret := is_secret(path, cfg, home):
        raise FileProblem(secret)
    if path.stat().st_size > MAX_SEND:
        raise FileProblem(TOO_BIG)
    return path


def upload_folder(cfg, home: Path | None = None, folders: dict | None = None) -> Path:
    """Where files from the phone go."""
    if folders is None:
        from abdoh.claude.code import user_folders

        folders = user_folders(Path(home or Path.home()))
    allowed = roots(cfg, home, folders)
    downloads = folders.get("Downloads")
    if downloads is not None and any(_inside(Path(downloads), r) for r in allowed):
        return Path(downloads) / FOLDER
    return allowed[0] / FOLDER


def clean_name(name: str) -> str:
    """A file name that's safe on Windows and stays in its folder ("../x" -> "x")."""
    name = str(name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE.sub(" ", name).strip(" .")
    name = " ".join(name.split())
    if len(name) > 100:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 95 - len(ext)] + dot + ext) if dot and len(ext) <= 8 else name[:100]
    reserved = name.split(".")[0].upper()
    if reserved in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(r"(COM|LPT)\d", reserved):
        name = "_" + name
    return name or "file"


def free_path(folder: Path, name: str) -> Path:
    """`folder/name`, or `name (2)`, `name (3)`... when it's taken."""
    path = folder / name
    stem, suffix = path.stem, path.suffix
    number = 2
    while path.exists():
        path = folder / f"{stem} ({number}){suffix}"
        number += 1
    return path


MAX_FIELD = 64 * 1024  # a form's text field (the question, a shared link or text)
MAX_FORM_FILES = 10


def _part(headers: str) -> tuple[str, str | None]:
    """A form part's name and its file's name (None: a text field)."""
    from email.message import Message
    from email.utils import collapse_rfc2231_value

    message = Message()
    for line in headers.split("\r\n"):
        key, _, value = line.partition(":")
        if key.strip():
            message[key.strip()] = value.strip()
    name = message.get_param("name", header="content-disposition")
    filename = message.get_param("filename", header="content-disposition")
    name = collapse_rfc2231_value(name) if name is not None else ""
    return str(name), (collapse_rfc2231_value(filename) if filename is not None else None)


def save_form(
    folder: Path, reader, length: int, content_type: str, limit: int = MAX_UPLOAD
) -> tuple[dict[str, str], list[Path]]:
    """A multipart/form-data body (the share sheet's): its text fields, and its files saved in
    `folder`. The body goes to a file first, a piece at a time (never all in memory), and its
    parts are cut out of that. Raises FileProblem."""
    import mmap
    import secrets
    from email.message import Message

    header = Message()
    header["content-type"] = content_type or ""
    boundary = header.get_param("boundary")
    if header.get_content_type() != "multipart/form-data" or not boundary:
        raise FileProblem("That wasn't sent as a form.")
    if length > limit + MAX_FIELD * 4:
        raise FileProblem("That's too big to send to the computer (100 MB at most).")
    if length <= 0:
        raise FileProblem("Nothing was sent.")
    folder.mkdir(parents=True, exist_ok=True)
    body_path = folder / f".{secrets.token_hex(8)}.form"
    fields: dict[str, str] = {}
    files: list[Path] = []
    try:
        delimiter = b"--" + str(boundary).encode("latin-1")
    except UnicodeEncodeError as e:
        raise FileProblem("That wasn't sent as a form.") from e
    try:
        left = length
        with open(body_path, "wb") as out:
            while left > 0:
                piece = reader.read(min(PIECE, left))
                if not piece:
                    raise FileProblem("It didn't arrive whole. Try again.")
                out.write(piece)
                left -= len(piece)
        with open(body_path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as body:
            at = body.find(delimiter)
            while at != -1:
                start = at + len(delimiter)
                if body[start : start + 2] == b"--":
                    break  # the last one
                start = body.find(b"\r\n", start) + 2
                head_end = body.find(b"\r\n\r\n", start)
                if start < 2 or head_end == -1:
                    break
                name, filename = _part(body[start:head_end].decode("utf-8", "replace"))
                content = head_end + 4
                end = body.find(b"\r\n" + delimiter, content)
                if end == -1:
                    raise FileProblem("It didn't arrive whole. Try again.")
                if filename is not None:
                    if end > content and len(files) < MAX_FORM_FILES:
                        files.append(_save_piece(folder, filename or "shared", body, content, end))
                elif name and end - content <= MAX_FIELD:
                    fields[name] = body[content:end].decode("utf-8", "replace")
                at = end + 2
    except BaseException:
        for path in files:
            path.unlink(missing_ok=True)
        raise
    finally:
        body_path.unlink(missing_ok=True)
    return fields, files


def _save_piece(folder: Path, name: str, body, start: int, end: int) -> Path:
    import secrets

    part = folder / f".{secrets.token_hex(8)}.part"
    try:
        with open(part, "wb") as out:
            for at in range(start, end, PIECE):
                out.write(body[at : min(end, at + PIECE)])
        path = free_path(folder, clean_name(name))
        part.replace(path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    log.info("Saved a file shared from the phone: %s (%d KB)", path.name, (end - start) // 1024)
    return path


def save_upload(folder: Path, name: str, reader, length: int, limit: int = MAX_UPLOAD) -> Path:
    """Write `length` bytes from `reader` to a new file in `folder`, a piece at a time. Raises
    FileProblem (too big, or cut short)."""
    if length > limit:
        raise FileProblem("That file is too big to send to the computer (100 MB at most).")
    if length <= 0:
        raise FileProblem("That file is empty.")
    import secrets

    folder.mkdir(parents=True, exist_ok=True)
    path = free_path(folder, clean_name(name))
    part = folder / f".{secrets.token_hex(8)}.part"  # its own, even when two have one name
    left = length
    try:
        with open(part, "wb") as out:
            while left > 0:
                piece = reader.read(min(PIECE, left))
                if not piece:
                    raise FileProblem("The file didn't arrive whole. Try again.")
                out.write(piece)
                left -= len(piece)
        path = free_path(folder, path.name)  # taken meanwhile: the next free name
        part.replace(path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    log.info("Saved a file from the phone: %s (%d KB)", path.name, length // 1024)
    return path
