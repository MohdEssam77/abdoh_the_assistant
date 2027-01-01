"""Lightweight localhost reverse proxy for Codoh's Embedded Browser "Design Mode".

Starts lazily on ``127.0.0.1`` with zero external dependencies only when the user enables Design
Mode in a Web Preview tab. Proxies only loopback targets (``localhost`` / ``127.0.0.1`` / ``[::1]``)
and injects a tiny (<2 KB) inspector script into HTML responses so clicking any rendered element
posts its CSS selector, HTML snippet, computed styles, and bounding rect back to Codoh via
``window.parent.postMessage``.
"""

from __future__ import annotations

import http.server
import logging
import socketserver
import threading
import urllib.error
import urllib.request
from urllib.parse import urlparse

log = logging.getLogger(__name__)

ALLOWED_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_SKIP_HEADERS = frozenset(
    {
        "transfer-encoding",
        "content-encoding",
        "content-length",
        "connection",
        "keep-alive",
        "x-frame-options",
        "content-security-policy",
        "content-security-policy-report-only",
    }
)


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """The page is told where to go instead: what it's sent to must not be fetched from here."""

    def redirect_request(self, *args, **kwargs):
        return None


# Without the system's proxy: it's this computer.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirects)

DESIGN_SCRIPT = (
    '<script data-codoh-design="1">(function(){\n'
    "if(window.__codohDesign)return;window.__codohDesign=true;\n"
    'var active=true,box=document.createElement("div"),tip=document.createElement("div");\n'
    'box.style.cssText="position:fixed;pointer-events:none;z-index:2147483646;'
    'border:2px solid #3b82f6;background:rgba(59,130,246,.14);border-radius:3px;display:none;";\n'
    'tip.style.cssText="position:fixed;pointer-events:none;z-index:2147483647;'
    "background:#0f172a;color:#f8fafc;font:11px/1.3 ui-monospace,monospace;padding:3px 6px;"
    "border-radius:4px;display:none;max-width:320px;white-space:nowrap;overflow:hidden;"
    'text-overflow:ellipsis;";\n'
    "function mount(){if(!box.parentNode&&document.body){"
    "document.body.appendChild(box);document.body.appendChild(tip);}}\n"
    'function sel(el){if(!el||el.nodeType!==1)return"";if(el.id)return"#"+el.id;\n'
    "  var p=[],cur=el;while(cur&&cur.nodeType===1&&p.length<4){\n"
    "    var s=cur.tagName.toLowerCase();\n"
    "    if(cur.classList&&cur.classList.length)"
    's+="."+Array.from(cur.classList).slice(0,2).join(".");\n'
    '    p.unshift(s);cur=cur.parentElement;}return p.join(" > ");}\n'
    "function pickStyles(cs){\n"
    '  var keys=["display","position","width","height","padding","margin","color",\n'
    '    "backgroundColor","fontSize","fontWeight","borderRadius","gap"],out={};\n'
    "  keys.forEach(function(k){var v=cs[k];"
    'if(v&&v!=="none"&&v!=="normal"&&v!=="0px")out[k]=v;});return out;}\n'
    'window.addEventListener("message",function(e){\n'
    '  if(e.data&&e.data.type==="codoh-design-toggle"){'
    'active=!!e.data.on;if(!active){box.style.display="none";tip.style.display="none";}}});\n'
    'document.addEventListener("mousemove",function(e){\n'
    "  if(!active)return;mount();var t=e.target;if(!t||t===box||t===tip)return;\n"
    "  var r=t.getBoundingClientRect();\n"
    '  box.style.display="block";box.style.left=r.left+"px";box.style.top=r.top+"px";\n'
    '  box.style.width=r.width+"px";box.style.height=r.height+"px";\n'
    '  tip.style.display="block";'
    'tip.textContent=sel(t)+" ("+Math.round(r.width)+"x"+Math.round(r.height)+")";\n'
    '  tip.style.left=Math.max(4,Math.min(window.innerWidth-260,r.left))+"px";\n'
    '  tip.style.top=(r.top>24?r.top-24:r.bottom+4)+"px";},true);\n'
    'document.addEventListener("click",function(e){\n'
    "  if(!active)return;var t=e.target;if(!t||t===box||t===tip)return;\n"
    "  e.preventDefault();e.stopPropagation();\n"
    "  var r=t.getBoundingClientRect(),cs=getComputedStyle(t);\n"
    '  window.parent.postMessage({type:"codoh-design-pick",element:{\n'
    '    tag:t.tagName.toLowerCase(),selector:sel(t),id:t.id||"",\n'
    "    classes:Array.from(t.classList||[]).slice(0,8),\n"
    '    text:(t.innerText||"").trim().slice(0,240),html:(t.outerHTML||"").slice(0,900),\n'
    "    styles:pickStyles(cs),rect:{x:Math.round(r.left),y:Math.round(r.top),\n"
    "    w:Math.round(r.width),h:Math.round(r.height)},url:location.pathname+location.search\n"
    '  }},"*");},true);\n'
    "})();</script>"
)


def is_local_url(url: str) -> bool:
    """Only proxy loopback HTTP(S) dev servers."""
    try:
        parsed = urlparse(str(url or "").strip())
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() in ALLOWED_HOSTS


def inject_design_script(html: bytes, charset: str = "utf-8") -> bytes:
    """Insert ``DESIGN_SCRIPT`` right before ``</body>`` or ``</html>`` (or append)."""
    if b'data-codoh-design="1"' in html:
        return html
    script = DESIGN_SCRIPT.encode("ascii")
    if charset.lower().startswith("utf-16"):
        script = DESIGN_SCRIPT.encode("utf-16-le")
    lower = html.lower()  # as bytes: the letters keep their places, and every page its own code
    idx = lower.rfind(b"</body>")
    if idx == -1:
        idx = lower.rfind(b"</html>")
    return html[:idx] + script + html[idx:] if idx != -1 else html + script


def charset_of(ctype: str) -> str:
    """The code a page says it's written in ("utf-8" when it doesn't)."""
    _, _, said = ctype.lower().partition("charset=")
    return said.split(";")[0].strip(" \"'") or "utf-8"


def format_element_context(el: dict) -> str:
    """Format a picked DOM element payload into concise Markdown context for the agent."""
    selector = str(el.get("selector") or el.get("tag") or "element")
    url = str(el.get("url") or "/")
    rect = el.get("rect") or {}
    dims = f"{rect.get('w', 0)}x{rect.get('h', 0)} at ({rect.get('x', 0)}, {rect.get('y', 0)})"
    styles = el.get("styles") or {}
    style_lines = ", ".join(f"{k}: {v}" for k, v in list(styles.items())[:10])
    parts = [f"Design Mode element `{selector}` on `{url}` ({dims}):"]
    if el.get("text"):
        parts.append(f"- Text: `{str(el['text'])[:180]}`")
    if style_lines:
        parts.append(f"- Styles: `{style_lines}`")
    if el.get("html"):
        parts.append(f"```html\n{str(el['html'])[:600]}\n```")
    return "\n".join(parts)


class _ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class PreviewDesignProxy:
    """Single lightweight localhost proxy serving one active target origin at a time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._server: _ThreadingServer | None = None
        self._thread: threading.Thread | None = None
        self._target_origin = ""

    @property
    def port(self) -> int:
        return int(self._server.server_address[1]) if self._server else 0

    def proxy_url(self, target_url: str) -> dict:
        """Return a proxied ``http://127.0.0.1:<port><path>`` URL for a local dev server URL."""
        raw = str(target_url or "").strip()
        if not is_local_url(raw):
            return {"ok": False, "error": "Design Mode only works on localhost URLs."}
        parsed = urlparse(raw)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        path = parsed.path or "/"
        if parsed.query:
            path += f"?{parsed.query}"
        with self._lock:
            self._target_origin = origin
            self._ensure_started()
            port = self.port
        return {"ok": True, "url": f"http://127.0.0.1:{port}{path}", "origin": origin}

    def _ensure_started(self) -> None:
        if self._server is not None:
            return
        proxy = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def _forward(self, method: str) -> None:
                origin = proxy._target_origin
                if not origin:
                    self.send_error(502, "No preview target set.")
                    return
                if not self.path.startswith("/"):  # "GET http://elsewhere/": only your own site
                    self.send_error(400, "Not a path of this site.")
                    return
                upstream = origin + self.path
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length > 0 else None
                req = urllib.request.Request(upstream, data=body, method=method)
                for key, value in self.headers.items():
                    low = key.lower()
                    if low in ("host", "accept-encoding", "connection", "content-length"):
                        continue
                    if low in ("origin", "referer"):  # your site's own address, as it expects
                        value = value.replace(f"http://{self.headers.get('Host', '')}", origin)
                    req.add_header(key, value)
                req.add_header("Accept-Encoding", "identity")
                try:
                    with _OPENER.open(req, timeout=30) as resp:
                        data = resp.read()
                        status = resp.status
                        headers = list(resp.getheaders())
                        ctype = resp.headers.get("Content-Type", "")
                except urllib.error.HTTPError as exc:
                    data = exc.read()
                    status = exc.code
                    headers = list(exc.headers.items())
                    ctype = exc.headers.get("Content-Type", "")
                except OSError as exc:
                    self.send_error(502, f"Preview target unreachable: {exc}")
                    return

                if "text/html" in ctype.lower():
                    data = inject_design_script(data, charset_of(ctype))
                self.send_response(status)
                for key, value in headers:
                    if key.lower() in _SKIP_HEADERS or key.lower() == "cache-control":
                        continue
                    if key.lower() == "location" and value.startswith(origin):
                        value = value[len(origin) :] or "/"
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(data)

            def do_GET(self):
                self._forward("GET")

            def do_HEAD(self):
                self._forward("HEAD")

            def do_POST(self):
                self._forward("POST")

            def do_PUT(self):
                self._forward("PUT")

            def do_PATCH(self):
                self._forward("PATCH")

            def do_DELETE(self):
                self._forward("DELETE")

            def do_OPTIONS(self):
                self._forward("OPTIONS")

        self._server = _ThreadingServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="codoh-design-proxy", daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        with self._lock:
            srv = self._server
            self._server = None
            self._thread = None
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except OSError:
                pass
