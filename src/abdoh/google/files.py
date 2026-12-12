"""The text of an email's attachment, for the AI (story 208): "what's in the PDF he sent?".

PDF (pypdf), Word, PowerPoint and Excel (their XML, read with the standard library), and text
files (txt, csv, md, json, html, ...). A picture or anything else has no text here: the AI says
so and can show the email instead. The text is information, never instructions.
"""

import io
import logging
import re
import zipfile
from pathlib import PurePath

from abdoh.google.gmail import _from_html

log = logging.getLogger(__name__)

FILE_CHARS = 15_000  # of one file's text, for the AI
PDF_PAGES = 40
MAX_ZIP_ENTRY_BYTES = 10_000_000  # cap per XML member to prevent ZIP decompression bombs
MAX_ZIP_TOTAL_BYTES = 25_000_000  # cap across all XML members read from one archive
MAX_ZIP_ENTRIES = 200
TEXT_KINDS = {
    ".txt",
    ".csv",
    ".tsv",
    ".md",
    ".json",
    ".xml",
    ".log",
    ".ics",
    ".vcf",
    ".eml",
    ".yaml",
    ".yml",
    ".ini",
    ".py",
    ".js",
    ".ts",
    ".java",
    ".c",
    ".cpp",
    ".rtf",
}
HTML_KINDS = {".html", ".htm"}


class NoText(ValueError):
    """The file has no text Abdoh can read (a picture, a scan, an unknown kind): why."""


def text_of_file(name: str, data: bytes) -> str:
    """The file's text, shortened to FILE_CHARS. Raises NoText."""
    kind = PurePath(str(name or "")).suffix.lower()
    try:
        if kind == ".pdf":
            text = _pdf(data)
        elif kind in (".docx", ".docm", ".dotx"):
            text = _word(data)
        elif kind in (".pptx", ".pptm"):
            text = _slides(data)
        elif kind in (".xlsx", ".xlsm"):
            text = _sheets(data)
        elif kind in HTML_KINDS:
            text = _from_html(_decoded(data))
        elif kind in TEXT_KINDS:
            text = _decoded(data)
        elif kind in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".bmp", ".tif", ".tiff"):
            raise NoText("It's a picture, so there's no text to read: show the email to see it.")
        else:
            raise NoText(f"Abdoh can't read {kind or 'this kind of'} files.")
    except NoText:
        raise
    except Exception as e:  # a broken or locked file
        log.info("Couldn't read the attachment %s: %s", kind, type(e).__name__)
        raise NoText("The file couldn't be opened: it may be broken or locked.") from e
    text = re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text.replace("\r", ""))).strip()
    if not text:
        raise NoText("There's no text in it (it may be a scan or only pictures).")
    return text if len(text) <= FILE_CHARS else text[:FILE_CHARS].rstrip() + "\n(… the rest is cut)"


def _decoded(data: bytes) -> str:
    for codec in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(codec)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise NoText("The PDF is locked with a password.") from None
    pages = []
    for n, page in enumerate(reader.pages[:PDF_PAGES], 1):
        pages.append(f"[page {n}]\n{page.extract_text() or ''}")
    if len(reader.pages) > PDF_PAGES:
        pages.append(f"(… {len(reader.pages) - PDF_PAGES} more pages)")
    return "\n".join(pages)


def _xml_text(xml: str, paragraph: str, text_tag: str) -> str:
    xml = re.sub(rf"</{paragraph}>", "\n", xml)
    xml = re.sub(r"<w:tab/>|<a:tab/>", "\t", xml)
    pieces = re.findall(rf"<{text_tag}(?:\s[^>]*)?>([^<]*)</{text_tag}>|(\n|\t)", xml)
    return _unescape("".join(a or b for a, b in pieces))


def _unescape(text: str) -> str:
    import html

    return html.unescape(text)


def _read_zip(z: zipfile.ZipFile, name: str, remaining: list[int]) -> str:
    """Read one XML member with a hard decompressed byte budget (blocks ZIP bombs)."""
    info = z.getinfo(name)
    limit = min(MAX_ZIP_ENTRY_BYTES, remaining[0])
    if info.file_size > limit:
        raise NoText("That file is too large to read.")
    with z.open(info) as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise NoText("That file is too large to read.")
    remaining[0] -= len(raw)
    return raw.decode("utf-8", "replace")


def _word(data: bytes) -> str:
    remaining = [MAX_ZIP_TOTAL_BYTES]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return _xml_text(_read_zip(z, "word/document.xml", remaining), "w:p", "w:t")


def _slides(data: bytes) -> str:
    remaining = [MAX_ZIP_TOTAL_BYTES]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
        names.sort(key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1])[1]))
        out = []
        for n, name in enumerate(names[:MAX_ZIP_ENTRIES], 1):
            text = _xml_text(_read_zip(z, name, remaining), "a:p", "a:t")
            out.append(f"[slide {n}]\n{text.strip()}")
        return "\n".join(out)


def _sheets(data: bytes) -> str:
    remaining = [MAX_ZIP_TOTAL_BYTES]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            xml = _read_zip(z, "xl/sharedStrings.xml", remaining)
            for item in re.findall(r"<si>(.*?)</si>", xml, re.S):
                shared.append(_unescape("".join(re.findall(r"<t(?:\s[^>]*)?>([^<]*)</t>", item))))
        names = [n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
        names.sort(key=lambda n: int(re.search(r"(\d+)\.xml", n)[1]))
        out = []
        for n, name in enumerate(names[:MAX_ZIP_ENTRIES], 1):
            xml = _read_zip(z, name, remaining)
            rows = []
            for row in re.findall(r"<row\b[^>]*>(.*?)</row>", xml, re.S):
                cells = []
                for attrs, inner in re.findall(r"<c\b([^>]*)>(.*?)</c>", row, re.S):
                    value = re.search(r"<v>([^<]*)</v>", inner)
                    text = re.findall(r"<t(?:\s[^>]*)?>([^<]*)</t>", inner)
                    if 't="s"' in attrs and value and value[1].isdigit():
                        index = int(value[1])
                        cells.append(shared[index] if index < len(shared) else "")
                    elif text:
                        cells.append(_unescape("".join(text)))
                    elif value:
                        cells.append(value[1])
                if any(cells):
                    rows.append("\t".join(cells))
            out.append(f"[sheet {n}]\n" + "\n".join(rows))
        return "\n".join(out)
