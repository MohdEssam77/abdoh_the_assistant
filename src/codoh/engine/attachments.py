"""File and image attachments for Codoh chats (Story 222).

Supports picking files from anywhere on disk, referencing project files directly,
or pasting/dropping images and files from the clipboard. External/pasted files are
saved under ``<app_dir>/codoh/attachments/<chat_id>/`` with sanitized names.
"""

from __future__ import annotations

import base64
import mimetypes
import re
import secrets
import shutil
from pathlib import Path

from codoh.engine import workspace
from codoh.engine.workspace import VIDEO_TYPES

MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024  # 15 MB per file
MAX_ATTACHMENTS = 8
IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".json": "application/json",
    ".csv": "text/csv",
}
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def _clean_name(name: str, fallback: str = "attachment") -> str:
    base = Path(str(name or "")).name.strip()
    cleaned = _SAFE_NAME.sub("_", base).strip("._")
    return cleaned[:90] or fallback


def _mime_of(path: Path, hint: str = "") -> str:
    hint = str(hint or "").strip().lower()
    if hint and "/" in hint:
        return hint
    ext = path.suffix.lower()
    if ext in _MIME_BY_EXT:
        return _MIME_BY_EXT[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _kind_of(path: Path, mime: str) -> str:
    if path.suffix.lower() in IMAGE_EXTS or mime.startswith("image/"):
        return "image"
    return "file"


def attachments_dir(store_root: Path, chat_id: str) -> Path:
    safe_chat = _SAFE_NAME.sub("", str(chat_id or "")) or "chat"
    return Path(store_root) / "attachments" / safe_chat


def save_bytes(
    store_root: Path,
    chat_id: str,
    name: str,
    data: bytes,
    mime: str = "",
) -> dict:
    """Save pasted/dropped file bytes under the chat's attachment directory."""
    if not data:
        raise ValueError("That attachment is empty.")
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise ValueError("That attachment is too large (15 MB max).")
    ext_from_mime = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }.get(str(mime or "").lower(), "")
    clean = _clean_name(name, f"pasted{ext_from_mime or '.bin'}")
    if ext_from_mime and not Path(clean).suffix:
        clean += ext_from_mime
    folder = attachments_dir(store_root, chat_id)
    folder.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(6)
    dest = folder / f"{token}-{clean}"
    dest.write_bytes(data)
    final_mime = _mime_of(dest, mime)
    return {
        "id": token,
        "name": clean,
        "path": str(dest),
        "rel": "",
        "mime": final_mime,
        "kind": _kind_of(dest, final_mime),
        "size": len(data),
    }


def save_base64(
    store_root: Path,
    chat_id: str,
    name: str,
    data_b64: str,
    mime: str = "",
) -> dict:
    raw_str = str(data_b64 or "").strip()
    if raw_str.startswith("data:") and "," in raw_str:
        header, raw_str = raw_str.split(",", 1)
        if not mime and ";" in header:
            mime = header[5:].split(";", 1)[0]
    try:
        data = base64.b64decode(raw_str, validate=False)
    except Exception as e:
        raise ValueError("Couldn't decode that attachment.") from e
    return save_bytes(store_root, chat_id, name, data, mime=mime)


def from_local_path(
    store_root: Path,
    chat_id: str,
    project_folder: Path,
    path_str: str,
) -> dict:
    """Attach a local file: project files stay referenced in place; external files are copied
    into the chat's attachment directory so any agent can inspect them cleanly."""
    candidate = Path(str(path_str or "").strip()).expanduser()
    if not candidate.is_file():
        raise ValueError(f"File not found: {candidate.name or path_str}")
    size = candidate.stat().st_size
    if size > MAX_ATTACHMENT_BYTES:
        raise ValueError(f"{candidate.name} is too large (15 MB max).")
    resolved = candidate.resolve()
    root = Path(project_folder).resolve()
    inside = workspace.resolve_inside(root, str(resolved))
    if inside is not None and inside.is_file():
        rel = inside.relative_to(root).as_posix()
        mime = _mime_of(inside)
        return {
            "id": secrets.token_hex(6),
            "name": inside.name,
            "path": str(inside),
            "rel": rel,
            "mime": mime,
            "kind": _kind_of(inside, mime),
            "size": size,
        }
    clean = _clean_name(resolved.name, "file")
    folder = attachments_dir(store_root, chat_id)
    folder.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(6)
    dest = folder / f"{token}-{clean}"
    shutil.copy2(resolved, dest)
    mime = _mime_of(dest)
    return {
        "id": token,
        "name": resolved.name,
        "path": str(dest),
        "rel": "",
        "mime": mime,
        "kind": _kind_of(dest, mime),
        "size": size,
    }


VIEW_TEXT_BYTES = 400_000  # a text file shown in the viewer, at most
_TEXT_EXTS = frozenset({".txt", ".md", ".json", ".csv", ".log", ".yaml", ".yml", ".xml", ".ini",
                        ".toml", ".py", ".js", ".ts", ".html", ".css", ".sql"})  # fmt: skip


def find(store_root: Path, chat_id: str, att_id: str) -> Path | None:
    """A file attached to this chat from outside its project (picked, pasted or dropped), by
    its id: only the chat's own attachment folder is looked in (story 248)."""
    token = re.sub(r"[^A-Za-z0-9]", "", str(att_id or ""))
    folder = attachments_dir(store_root, chat_id)
    if not token or not folder.is_dir():
        return None
    return next((f for f in sorted(folder.glob(f"{token}-*")) if f.is_file()), None)


def _inside_dir(root: Path, candidate: Path) -> bool:
    try:
        return candidate.resolve().is_relative_to(root.resolve())
    except (OSError, ValueError):
        return False


def located(store_root: Path, chat_id: str, folder: str | Path, items: list | None) -> list[dict]:
    """A sent message's files, resolved strictly inside the chat's attachment store or the
    project folder. Any untrusted client-supplied `"path"` outside those roots is dropped."""
    att_root = attachments_dir(store_root, chat_id)
    proj_root = Path(folder)
    out: list[dict] = []
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        path = find(store_root, chat_id, str(raw.get("id") or ""))
        if path is None and raw.get("rel"):
            path = workspace.resolve_inside(proj_root, str(raw["rel"]))
        if path is None and raw.get("path"):
            candidate = Path(str(raw["path"]))
            if candidate.is_file() and (
                _inside_dir(att_root, candidate) or _inside_dir(proj_root, candidate)
            ):
                path = candidate.resolve()
        if path is None or not path.is_file():
            continue
        out.append({**raw, "path": str(path)})
    return out


def view(path: Path, name: str = "", offer=None) -> dict:
    """What the page's viewer shows: a picture or a PDF as a data URL, a text file as text, a
    video as a link (`offer(file, type)` gives it: only for this computer's window),
    anything else only its name, size and type (it opens in its own app)."""
    mime = _mime_of(path)
    shown = name or re.sub(r"^[0-9a-f]{12}-", "", path.name)
    out = {"ok": True, "name": shown, "mime": mime, "kind": _kind_of(path, mime),
           "size": path.stat().st_size}  # fmt: skip
    if out["kind"] == "image" or mime == "application/pdf":
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        out["data"] = f"data:{mime};base64,{data}"
    elif path.suffix.lower() in VIDEO_TYPES and offer is not None:
        out["video"] = offer(path, VIDEO_TYPES[path.suffix.lower()])
    elif mime.startswith("text/") or path.suffix.lower() in _TEXT_EXTS:
        raw = path.read_bytes()[:VIEW_TEXT_BYTES]
        out["text"] = raw.decode("utf-8", errors="replace")
        out["cut"] = out["size"] > VIEW_TEXT_BYTES
    return out


def cleanup_chat(store_root: Path, chat_id: str) -> None:
    folder = attachments_dir(store_root, chat_id)
    if folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)


def normalize(items: list | None) -> list[dict]:
    """Keep valid attachment dicts (capped at MAX_ATTACHMENTS)."""
    out: list[dict] = []
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        path = str(raw.get("path") or "").strip()
        if not path:
            continue
        p = Path(path)
        mime = _mime_of(p, str(raw.get("mime") or ""))
        out.append(
            {
                "id": str(raw.get("id") or secrets.token_hex(4)),
                "name": str(raw.get("name") or p.name),
                "path": path,
                "rel": str(raw.get("rel") or ""),
                "mime": mime,
                "kind": str(raw.get("kind") or _kind_of(p, mime)),
                "size": int(raw.get("size") or 0),
            }
        )
        if len(out) >= MAX_ATTACHMENTS:
            break
    return out


def prepare_prompt(text: str, attachments: list[dict] | None) -> tuple[str, list[dict]]:
    """Build the text + image list passed to an agent.
    Every attached file (including images) is also listed with its path so any agent can read
    it even if its protocol doesn't support inline image blocks."""
    items = normalize(attachments)
    if not items:
        return text, []
    images: list[dict] = []
    notes: list[str] = []
    for item in items:
        p = Path(item["path"])
        label = item["rel"] or item["path"]
        if item["kind"] == "image" and p.is_file():
            images.append({"path": str(p), "mime": item["mime"], "name": item["name"]})
            notes.append(f"- Image: {item['name']} ({label})")
        else:
            notes.append(f"- File: {item['name']} ({label})")
    header = "Attached by the user:\n" + "\n".join(notes)
    full = f"{text}\n\n{header}" if text else header
    return full, images
