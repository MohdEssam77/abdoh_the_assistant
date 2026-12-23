"""An email as it looks (story 189): its HTML made safe to show, its inline pictures, its
attachments. Pure functions of an `EmailMessage`; mailbox.py fetches the message.

The HTML is shown in a sandboxed iframe with no scripts (app.js). It is also cleaned here:
scripts, frames, forms, objects, `on...` attributes and `javascript:` links are taken out, so
nothing runs even if the sandbox were wrong. Pictures from the web are blocked by the page's
Content-Security-Policy until the user clicks "Show pictures" (senders use them to see that
and when a mail was opened); inline pictures (`cid:`) are put in as data: URLs.
"""

import base64
import html
import re
from email.message import EmailMessage
from html.parser import HTMLParser

HTML_MAX = 400_000  # characters of HTML shown; past that, the plain text
INLINE_MAX = 4_000_000  # bytes of inline pictures put in, in all
NAME_CHARS = 120

# Taken out with everything inside them.
_DROP = {"script", "iframe", "frameset", "object", "applet", "noscript", "template", "svg",
         "math", "title"}  # fmt: skip
# Taken out; they have no end tag, so nothing inside them to drop.
_SKIP = {"embed", "frame", "param", "keygen"}
# Taken out, their contents kept (some mails are laid out inside one big form).
_UNWRAP = {"form", "html", "head", "body", "button", "select", "option", "textarea", "input",
           "label", "base", "link", "meta"}  # fmt: skip
_VOID = {"area", "br", "col", "hr", "img", "wbr", "source", "track", "input", "link", "meta",
         "base"}  # fmt: skip
_URL_ATTRS = {"href", "src", "background", "action", "poster", "xlink:href", "srcset"}
_SAFE_SCHEMES = ("http:", "https:", "mailto:", "cid:", "data:image/", "#")
_REMOTE = re.compile(
    r"(?:src|background|srcset)=\"\s*(?:https?:)?//|url\(\s*['\"]?\s*(?:https?:)?//", re.I
)
_UNSEEN = re.compile(r"<style\b.*?</style>|<(?!img\b)[^>]*>|&(?:nbsp|zwnj);|\s", re.I | re.S)
_CSS_BAD = re.compile(r"expression\s*\(|javascript:|behavior\s*:|-moz-binding|@import", re.I)


class _Cleaner(HTMLParser):
    def __init__(self, inline: dict[str, str]):
        super().__init__(convert_charrefs=False)
        self.inline = inline
        self.out: list[str] = []
        self.dropping = 0  # inside a dropped element (nested count)

    def handle_starttag(self, tag, attrs):
        if self.dropping:
            if tag in _DROP:
                self.dropping += 1
            return
        if tag in _DROP:
            self.dropping = 1
            return
        if tag in _UNWRAP or tag in _SKIP:
            return
        kept = []
        for name, value in attrs:
            name = name.lower()
            value = value or ""
            if name.startswith("on") or name in ("srcdoc", "formaction", "http-equiv"):
                continue
            if name in _URL_ATTRS:
                value = self._url(value, name)
                if value is None:
                    continue
            if name == "style" and _CSS_BAD.search(value):
                continue
            kept.append(f' {name}="{html.escape(value, quote=True)}"')
        if tag == "a":
            kept.append(' target="_blank" rel="noopener noreferrer"')
        self.out.append(f"<{tag}{''.join(kept)}>")

    def handle_startendtag(self, tag, attrs):
        if tag in _DROP or tag in _SKIP:  # <script/>, <svg/>: nothing inside to drop
            return
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if self.dropping:
            if tag in _DROP:
                self.dropping -= 1
            return
        if tag in _UNWRAP or tag in _VOID or tag in _DROP or tag in _SKIP:
            return
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.dropping:
            self.out.append(html.escape(data, quote=False))

    def handle_entityref(self, name):
        if not self.dropping:
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if not self.dropping:
            self.out.append(f"&#{name};")

    def _url(self, value: str, name: str) -> str | None:
        plain = re.sub(r"[\x00-\x20]", "", html.unescape(value)).lower()
        if name == "srcset":
            return value if not re.search(r"javascript:|vbscript:", plain) else None
        if plain.startswith("cid:"):
            return self.inline.get(value.strip()[4:].strip("<>"))  # None: a picture not there
        if not plain or plain.startswith(_SAFE_SCHEMES) or ":" not in plain.split("/")[0]:
            return value  # a relative link is harmless (there's nothing to resolve it against)
        return None  # javascript:, vbscript:, data:text/html, file:...


def _style_blocks(text: str) -> tuple[str, list[str]]:
    """<style> blocks are kept (mails need them to look right) but cleaned of what runs."""
    styles = []

    def keep(match):
        css = match.group(1)
        if not _CSS_BAD.search(css):
            styles.append(css.replace("</", "<\\/"))
        return ""

    return re.sub(r"<style\b[^>]*>(.*?)</style\s*>", keep, text, flags=re.I | re.S), styles


def clean_html(text: str, inline: dict[str, str] | None = None) -> str:
    """The mail's HTML, safe to show: see the module's note."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text, styles = _style_blocks(text)
    cleaner = _Cleaner(inline or {})
    cleaner.feed(text)
    cleaner.close()
    css = "".join(f"<style>{s}</style>" for s in styles)
    return css + "".join(cleaner.out)


def page(body_html: str, pictures: bool) -> str:
    """The iframe's whole document: the cleaned mail, and a policy that blocks everything from
    the web (pictures too, until `pictures`) and every script."""
    images = "data: https: http:" if pictures else "data:"
    policy = f"default-src 'none'; img-src {images}; style-src 'unsafe-inline'; font-src data:"
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        "<style>body{margin:0;padding:16px;font:14px/1.5 'Segoe UI',Arial,sans-serif;"
        "color:#202124;background:#fff;overflow-wrap:anywhere}img{max-width:100%;height:auto}"
        "table{max-width:100%}</style></head><body>" + body_html + "</body></html>"
    )


def _name(part) -> str:
    from abdoh.phone.files import clean_name

    raw = str(part.get_filename() or "").strip()
    if not raw:
        return "attachment"
    cleaned = clean_name(raw)
    if cleaned == "file" and raw.lower() != "file":
        return "attachment"
    return cleaned[:NAME_CHARS]


def _content(part) -> bytes:
    try:
        data = part.get_payload(decode=True)
    except Exception:  # a broken part
        return b""
    return data if isinstance(data, bytes) else b""


def _text(part) -> str:
    try:
        content = part.get_content()
    except Exception:  # an unknown charset: decode it as best we can
        data = _content(part)
        return data.decode("utf-8", "replace")
    return content if isinstance(content, str) else ""


def _head(mail, name: str) -> str:
    try:
        value = mail.get(name)
    except Exception:  # a broken header is left out
        return ""
    return " ".join(str(value).split()) if value is not None else ""


def attachments(mail: EmailMessage) -> list:
    """The parts that are attachments, in order (their index is what Open and Save use)."""
    out = []
    for part in mail.walk():
        if part.is_multipart():
            continue
        disposition = part.get_content_disposition()
        if disposition == "attachment" or (
            part.get_filename() and part.get_content_maintype() not in ("text", "multipart")
            and not part.get("content-id")
        ):  # fmt: skip
            out.append(part)
    return out


def view(mail: EmailMessage) -> dict:
    """What the chat's mail card shows: from, to, cc, date, subject; `html` (cleaned, "" when
    there's none, or it's too long), `text`, and the attachments' names, types and sizes."""
    inline, spent = {}, 0
    for part in mail.walk():
        cid = str(part.get("content-id") or "").strip().strip("<>")
        if cid and part.get_content_maintype() == "image":
            data = _content(part)
            if data and spent + len(data) <= INLINE_MAX:
                spent += len(data)
                kind = part.get_content_type()
                inline[cid] = f"data:{kind};base64,{base64.b64encode(data).decode()}"
    html_part = text_part = None
    try:
        html_part = mail.get_body(preferencelist=("html",))
        text_part = mail.get_body(preferencelist=("plain",))
    except Exception:  # a message cut short
        pass
    if html_part is None and text_part is None and not mail.is_multipart():
        text_part = mail
    body = _text(html_part) if html_part is not None else ""
    text = _text(text_part) if text_part is not None else ""
    cleaned = clean_html(body, inline) if body and len(body) <= HTML_MAX else ""
    if text and not _UNSEEN.sub("", cleaned):
        cleaned = ""  # nothing left to see in it: its plain text instead
    if not text and body:
        from abdoh.google.gmail import _from_html

        text = _from_html(body)
    files = [
        {"index": n, "name": _name(p), "type": p.get_content_type(), "size": len(_content(p))}
        for n, p in enumerate(attachments(mail))
    ]
    return {
        "from": _head(mail, "from"),
        "to": _head(mail, "to"),
        "cc": _head(mail, "cc"),
        "date": _head(mail, "date"),
        "subject": _head(mail, "subject"),
        "html": cleaned,
        "remote": bool(cleaned and _REMOTE.search(cleaned)),  # pictures from the web
        "text": text.strip(),
        "attachments": files,
    }


def attachment(mail: EmailMessage, index: int) -> tuple[str, bytes]:
    """(its file name, its bytes); IndexError when there's no such attachment."""
    part = attachments(mail)[index]
    return _name(part), _content(part)
