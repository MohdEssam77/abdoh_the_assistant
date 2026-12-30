"""Abdoh's own browser on the kinds of pages that make automation fail, in the installed Edge or
Chrome (headless, a throwaway profile, pages of this computer only; about half a minute).

    python scripts/check_browser.py

Comment boxes that are rich text (plain, one that keeps its own copy like React's editors, one
in a shadow root, one in a frame), buttons drawn on plain boxes, menus, dialogs, message boxes,
new tabs, uploads, long lists, and that nothing is sent without a yes.
"""

from __future__ import annotations

import sys
import tempfile
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from abdoh.browser.engine import BrowserManager, PlaywrightBackend, detect_system_channel

FEED = """<!doctype html><title>Feed</title><style>.b{cursor:pointer;padding:6px}
[contenteditable]{border:1px solid;min-height:30px;width:400px}</style>
<div id=feed></div><div id=log></div>
<script>
const log = (t) => fetch('/sent', { method: 'POST', body: t });
// Two posts with the same buttons, as plain boxes; the comment box comes on a click
for (const [who, n] of [['Anna Berg', 1], ['Ben Koch', 2]]) {
  const post = document.createElement('article');
  post.innerHTML = `<h3>${who} wrote something long enough to read here</h3>
    <button class=like>Like</button><div class=b><span>Comment</span></div><div class=box></div>`;
  post.querySelector('.like').onclick = () => log('like ' + who);
  post.querySelector('.b').onclick = () => {
    post.querySelector('.box').innerHTML = `<div contenteditable role=textbox
      aria-label="Add a comment"><p><br></p></div><div class=send></div>`;
    const ed = post.querySelector('[contenteditable]'), send = post.querySelector('.send');
    ed.addEventListener('input', () => {   // the button only comes once something is written
      send.innerHTML = ed.innerText.trim() ? '<button>Comment</button>' : '';
      const b = send.querySelector('button');
      if (b) b.onclick = () => { log('comment ' + who + ': ' + ed.innerText.trim());
        ed.innerHTML = ''; send.innerHTML = 'Your comment was added'; };
    });
  };
  feed.append(post);
}
</script>"""

# An editor with its own copy of the text (Lexical, Draft.js, ProseMirror): it takes only what
# comes through beforeinput and draws itself again
MODEL = """<!doctype html><title>Model editor</title>
<div id=ed contenteditable role=textbox aria-label="Write a post" style="min-height:40px"></div>
<button id=go disabled>Post</button><script>
let model = '';
const draw = () => { ed.innerHTML = ''; for (const l of model.split('\\n')) {
  const p = document.createElement('p'); p.textContent = l || '\\u200b'; ed.append(p); }
  const s = getSelection(), r = document.createRange(); r.selectNodeContents(ed.lastChild);
  r.collapse(false); s.removeAllRanges(); s.addRange(r); go.disabled = !model.trim(); };
ed.addEventListener('beforeinput', (e) => { e.preventDefault();
  if (e.inputType === 'insertText') model += e.data || '';
  else if (/insert(LineBreak|Paragraph)/.test(e.inputType)) model += '\\n';
  else if (/^delete/.test(e.inputType)) model = String(getSelection()).trim().length > 1 ? ''
    : model.slice(0, -1);
  draw(); });
new MutationObserver(() => { const said = ed.innerText.replace(/[\\u200b\\n]/g, '');
  if (said !== model.replace(/\\n/g, '')) draw(); }).observe(ed, { childList: true, subtree: true,
  characterData: true });
go.onclick = () => fetch('/sent', { method: 'POST', body: 'post ' + model });
</script>"""

PARTS = """<!doctype html><title>Parts</title><div id=host></div>
<iframe src=/frame width=500 height=140></iframe>
<button aria-haspopup=menu id=m aria-label="More options"><svg width=10 height=10></svg></button>
<div id=menu role=menu hidden><div role=menuitem id=del>Delete post</div></div>
<button id=ask>Remove account</button><a href=/other target=_blank>Open in a tab</a>
<button id=pop>Open help</button><input type=file id=f aria-label="Attach a file">
<select aria-label=Country><option>Italy<option>Spain</select>
<script>
const say = (t) => fetch('/sent', { method: 'POST', body: t });
host.attachShadow({ mode: 'open' }).innerHTML =
  '<p>Words in a shadow</p><textarea aria-label="Shadow note"></textarea><button>Save it</button>';
host.shadowRoot.querySelector('button').onclick = () =>
  say('shadow ' + host.shadowRoot.querySelector('textarea').value);
m.onclick = () => { menu.hidden = false; }; del.onclick = () => say('deleted');
ask.onclick = () => { if (confirm('Really remove it?')) say('removed'); };
pop.onclick = () => window.open('/other');
f.onchange = () => say('file ' + f.files[0].name);
</script>"""
FRAME = """<body contenteditable aria-label="Message body"></body>"""
OTHER = """<!doctype html><title>Other</title><p>The other page</p>
<button onclick="window.close()">Close window</button>"""
MANY = "<!doctype html><title>Many</title>" + "".join(
    f"<p style='height:60px'><a href='/x{n}'>Item {n}</a></p>" for n in range(400)
)
ROBOT = """<!doctype html><title>Just a moment...</title><p>Verify you are human</p>
<button onclick="document.title='News';
  document.querySelector('p').textContent='Welcome'">OK</button>"""
PAGED = """<!doctype html><title>Paged</title>
<style>html, body { margin: 0; height: 100%; overflow: hidden }
main { height: 100vh; overflow-y: auto } p { height: 500px }</style>
<main><p>Part 1</p><p>and more</p><p>of it</p><i></i></main>
<script>
  let part = 1;
  new IntersectionObserver(async (seen) => {
    if (!seen.some((one) => one.isIntersecting)) return;
    await fetch("/next", { method: "POST", body: "next" });
    part += 1;
    document.querySelector("i").insertAdjacentHTML("beforebegin", `<p>Part ${part}</p>`);
  }).observe(document.querySelector("i"));
</script>"""
PAGES = {"/feed": FEED, "/model": MODEL, "/parts": PARTS, "/frame": FRAME, "/other": OTHER,
         "/many": MANY, "/robot": ROBOT, "/pages": PAGED}  # fmt: skip


@dataclass
class Check:
    failed: list[str] = field(default_factory=list)
    done: int = 0

    def that(self, what: str, ok: bool, more: object = "") -> None:
        self.done += 1
        print(f"{'ok  ' if ok else 'FAIL'} {what}" + (f"  ({more})" if not ok else ""), flush=True)
        if not ok:
            self.failed.append(what)


def serve() -> tuple[ThreadingHTTPServer, list[str]]:
    sent: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = PAGES.get(self.path.split("?")[0], "<p>empty</p>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            sent.append(self.rfile.read(size).decode())
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, sent


def named(snap, label: str, nth: int = 0, **also) -> dict:
    found = [e for e in snap.elements
             if e["label"] == label and all(e.get(k) == v for k, v in also.items())]  # fmt: skip
    if len(found) <= nth:
        raise LookupError(f"no “{label}” among {[e['label'] for e in snap.elements][:40]}")
    return found[nth]


def paged(manager, site, sent, check) -> None:
    """A feed that asks for its next part with a POST, as LinkedIn's does: held back while only
    reading (and said), and there with "Ask first"."""
    sent.clear()
    with manager.session(site, read_only=True) as page:
        page.goto(site.url + "pages")
        said = [page.act({"action": "scroll"}).said for _ in range(3)][-1]
        check.that("only reading: nothing is sent", not sent, sent)
        check.that("... and why nothing more comes is said", "Ask first" in said, said)
    with manager.session(site, read_only=False) as page:
        page.goto(site.url + "pages")
        text = [page.act({"action": "scroll"}).text for _ in range(3)][-1]
        check.that("with “Ask first” the next part comes", "Part 2" in text, text[-80:])


def feed(page, sent, check) -> None:
    snap = page.goto(page.site.url + "feed")
    box = named(snap, "Comment", 1)
    check.that("a button made of a plain box is there, with its post", "Ben Koch" in box["near"])
    snap = page.act({"action": "click", "id": box["id"]})
    check.that("the comment box opens without a question", not snap.error, snap.error)
    snap = page.act({"action": "type", "id": named(snap, "Add a comment")["id"],
                     "text": "Well said, Ben."})  # fmt: skip
    check.that(
        "a comment is written", snap.writing == "Well said, Ben.", snap.error or snap.writing
    )
    send = named(snap, "Comment", tag="button")
    snap = page.act({"action": "click", "id": send["id"]})
    check.that("it isn't sent without a yes", bool(snap.error) and not sent, sent)
    yes = {"action": "click", "id": 999, "label": "Comment", "tag": "button",
           "near": send["near"], "approved": True}  # fmt: skip
    snap = page.act(yes)
    check.that("after the yes it's sent, once", sent == ["comment Ben Koch: Well said, Ben."],
               (sent, snap.error))  # fmt: skip
    check.that("the page says so", "Your comment was added" in snap.text)
    like = named(snap, "Like", 0)
    snap = page.act({"action": "click", "id": like["id"]})
    check.that("a like asks too", bool(snap.error) and len(sent) == 1, sent)
    page.act({"action": "click", "id": like["id"], "label": "Like", "tag": "button",
              "near": named(page.last, "Like", 1)["near"], "approved": True})  # fmt: skip
    check.that("a yes for Ben's post is never Anna's", sent[-1:] == ["like Ben Koch"], sent)


def model(page, sent, check) -> None:
    snap = page.goto(page.site.url + "model")
    text = "First line\nSecond line"
    snap = page.act({"action": "type", "id": named(snap, "Write a post")["id"], "text": text})
    check.that("an editor with its own copy takes the text", not snap.error, snap.error)
    post = named(snap, "Post")
    check.that("its button is on now", "disabled" not in post["state"], post["state"])
    page.act({"action": "click", "id": post["id"], "label": "Post", "tag": "button",
              "near": post["near"], "approved": True})  # fmt: skip
    said = " ".join(sent[-1].split()) if sent else ""
    check.that("what's sent is what was written", said == "post First line Second line", sent)
    snap = page.act({"action": "press", "key": "Control+Enter"})
    check.that("Ctrl+Enter asks", bool(snap.error), snap.error)


def parts(page, sent, check, folder: Path) -> None:
    snap = page.goto(page.site.url + "parts")
    check.that("words in a shadow root are read", "Words in a shadow" in snap.rest)
    snap = page.act({"action": "type", "id": named(snap, "Shadow note")["id"], "text": "hi"})
    check.that("a box in a shadow root is written in", snap.writing == "hi", snap.error)
    snap = page.act({"action": "type", "id": named(snap, "Message body")["id"], "text": "Dear A"})
    body = named(snap, "Message body")
    check.that("an editor in a frame is written in", body["value"] == "Dear A", snap.error)
    snap = page.act({"action": "click", "id": named(snap, "More options")["id"]})
    first = snap.elements[0]
    check.that("a menu that opened comes first", first["label"] == "Delete post", first["label"])
    snap = page.act({"action": "click", "id": first["id"]})
    check.that("deleting asks", bool(snap.error) and "deleted" not in sent)
    snap = page.act(
        {"action": "click", "id": named(snap, "Remove account")["id"], "approved": True}
    )
    check.that("an approved question of the page is answered", "removed" in sent, snap.said)
    snap = page.act({"action": "select", "id": named(snap, "Country")["id"], "text": "Spain"})
    check.that("a list is chosen from", named(snap, "Country")["value"] == "Spain", snap.error)
    file = folder / "notes.txt"
    file.write_text("x")
    attach = named(snap, "Attach a file")
    snap = page.act({"action": "upload", "id": attach["id"], "path": str(file)})
    check.that("a file isn't sent without a yes", bool(snap.error) and "file notes.txt" not in sent)
    page.act({"action": "upload", "id": attach["id"], "path": str(file), "approved": True})
    check.that("... and is after it", "file notes.txt" in sent, sent)
    for how in ("Open in a tab", "Open help"):
        snap = page.act({"action": "click", "id": named(page.last, how)["id"]})
        check.that(f"a new tab is followed ({how})", "The other page" in snap.text, snap.error)
        snap = page.act({"action": "click", "id": named(snap, "Close window")["id"]})
        check.that("... and back when it closes", snap.title == "Parts", (snap.title, snap.error))
    at = page.element_for({"action": "click_at", "x": 5, "y": 700})
    check.that("a spot with nothing on it is unknown", not (at or {}).get("known"), at)


def many(page, sent, check) -> None:
    snap = page.goto(page.site.url + "many")
    check.that("a long page's list is cut, and says so", snap.more > 200, snap.more)
    snap = page.act({"action": "scroll", "dy": 6000})
    check.that(
        "after scrolling, what's on the screen comes first",
        snap.elements[0]["label"] not in ("Item 0", "Item 1"),
        snap.elements[0]["label"],
    )
    shot = page.snapshot(screenshot=True)
    check.that("a picture of it", len(shot.screenshot_b64) > 1000)


def robot(manager, site, check) -> None:
    """A CAPTCHA is handed over in a window, and Abdoh sees when the user is past it."""
    with manager.session(site, read_only=False) as page:
        wall = page.goto(site.url + "robot").login_wall
    check.that("a CAPTCHA is noticed", wall == "captcha", wall)
    check.that("no window is no answer", manager.past_it(site) is None)
    opened = manager.hand_over(site, site.url + "robot")
    check.that("the window opens at that page", opened.get("url", "").endswith("/robot"), opened)
    check.that("the CAPTCHA is still there", manager.past_it(site) is False)
    backend = manager.backend
    window = next(c for c in backend._contexts.values() if not c.headless)
    backend._call(lambda: window.ctx.pages[-1].click("button"))  # as the user would
    check.that("solved: Abdoh may go on", manager.past_it(site) is True)
    with manager.session(site, read_only=False, use_interactive=True) as page:
        check.that("and does, in the same window", page.goto(site.url + "other").title == "Other")
    check.that("the user's page stays open", manager.past_it(site) is True)
    manager.backend.close_interactive()
    check.that("a closed window is noticed", manager.past_it(site) is None)


def main() -> int:
    if not detect_system_channel():
        print("No Edge or Chrome here: skipped.")
        return 0
    server, sent = serve()
    check = Check()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        manager = BrowserManager(folder, backend=PlaywrightBackend(folder / "chromium"))
        site = manager.vault.register(f"http://127.0.0.1:{server.server_port}/", name="Test")
        try:
            for run in (feed, model, parts, many):
                sent.clear()
                with manager.session(site, read_only=False) as page:
                    try:
                        run(page, sent, check, folder) if run is parts else run(page, sent, check)
                    except Exception as exc:
                        check.that(f"{run.__name__} went to its end", False, repr(exc)[:500])
            try:
                paged(manager, site, sent, check)
            except Exception as exc:
                check.that("paged went to its end", False, repr(exc)[:500])
            try:
                robot(manager, site, check)
            except Exception as exc:
                check.that("robot went to its end", False, repr(exc)[:500])
        finally:
            manager.close()
            server.shutdown()
    print(f"\n{check.done - len(check.failed)} of {check.done} right.")
    return 1 if check.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
