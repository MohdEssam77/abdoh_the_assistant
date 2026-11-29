"""Record "footage" of Abdoh's real pages (their ?demo mode) in headless Edge, frame by frame.

A shot is a director script (tools/shots/<name>.js) that defines
    window.setup = async () => {...}   // once, after the page loads (open a chat, fill the board)
    window.renderAt = (t) => {...}     // put the page in its state at t seconds (pure in t)
and a SHOTS entry below (page, size, length). Frames go to public/footage/<name>/0000.jpg.

    ..\\.venv\\Scripts\\python tools\\rec.py <shot> [--stills 0.5,2,3.5]
A local server serves the repo (started here), so pages load as they do in the app's window.
"""

import argparse
import asyncio
import base64
import functools
import http.server
import itertools
import json
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import websockets

TOOLS = Path(__file__).resolve().parent
VIDEO = TOOLS.parent
ROOT = VIDEO.parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
APP = "/src/abdoh/ui/web/index.html?theme=dark"
PHONE = "/src/abdoh/phone/web/index.html?demo"
FPS = 30

# name: (url, css width, css height, device pixel ratio, seconds)
SHOTS = {
    "screen_editor": ("/video/tools/mocks/editor.html", 1600, 900, 1.25, 0),
    "screen_music": ("/video/tools/mocks/music.html", 1600, 900, 1.25, 0),
    "home": (APP + "&demo=empty&page=home", 1280, 720, 2, 4.5),
    "watch": (APP + "&demo=empty&page=home&watch", 960, 900, 1.5, 5.0),
    "board": (APP + "&demo&page=roles&role=Math%20teacher", 1600, 900, 1.5, 5.5),
    "codoh": (APP + "&demo&page=codoh", 1600, 900, 1.5, 7.5),
    "memory": (APP + "&demo&page=memory", 1600, 900, 1.5, 2.0),
    "lamps": (APP + "&demo&page=lamps", 1600, 900, 1.5, 2.0),
    "phone_call": (PHONE, 390, 844, 3, 2.6),
    "phone_screen": (PHONE, 390, 844, 3, 3.9),
    "phone_codoh": (PHONE, 390, 844, 3, 4.5),
}


def serve(port: int) -> http.server.ThreadingHTTPServer:
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    handler = functools.partial(Quiet, directory=str(ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class Page:
    def __init__(self, ws):
        self.ws, self.ids = ws, itertools.count(1)

    async def call(self, method, **params):
        i = next(self.ids)
        await self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == i:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    async def eval(self, expr):
        r = await self.call(
            "Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True
        )
        if "exceptionDetails" in r:
            raise RuntimeError(json.dumps(r["exceptionDetails"])[:1500])
        return r["result"].get("value")

    async def shot(self, path: Path, fmt="jpeg"):
        params = {"format": fmt, "fromSurface": True}
        if fmt == "jpeg":
            params["quality"] = 93
        r = await self.call("Page.captureScreenshot", **params)
        path.write_bytes(base64.b64decode(r["data"]))


async def record(name: str, stills: list[float] | None, port: int, debug_port: int) -> None:
    url, width, height, dpr, seconds = SHOTS[name]
    common = (TOOLS / "shots" / "_common.js").read_text(encoding="utf-8")
    director = common + "\n" + (TOOLS / "shots" / f"{name}.js").read_text(encoding="utf-8")
    profile = tempfile.mkdtemp()
    edge = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={debug_port}",
                             f"--user-data-dir={profile}", "--no-first-run", "--hide-scrollbars",
                             "--disable-gpu", "--window-size=1600,1000",
                             "--force-prefers-reduced-motion", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    try:
        for _ in range(100):
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{debug_port}/json"))
                break
            except OSError:
                time.sleep(0.2)
        target = next(t for t in targets if t["type"] == "page")
        async with websockets.connect(target["webSocketDebuggerUrl"], max_size=2**29) as ws:
            page = Page(ws)
            await page.call("Page.enable")
            await page.call("Page.bringToFront")
            await page.call("Emulation.setFocusEmulationEnabled", enabled=True)
            await page.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                            deviceScaleFactor=dpr, mobile=width < 500)  # fmt: skip
            await page.call("Emulation.setEmulatedMedia", features=[
                {"name": "prefers-color-scheme", "value": "dark"},
                {"name": "prefers-reduced-motion", "value": "reduce"}])  # fmt: skip
            await page.call("Page.navigate", url=f"http://127.0.0.1:{port}{url}")
            await asyncio.sleep(3.0)  # the demo pushes its status a moment after load
            await page.eval(
                "(() => {\n" + director + "\n})()"
            )  # its own scope: no clash with the page
            print("setup:", await page.eval("window.setup ? window.setup() : null"))
            if stills is not None:
                out = TOOLS / "work" / "stills" / name
                out.mkdir(parents=True, exist_ok=True)
                for t in stills:
                    await page.eval(f"window.renderAt({t})")
                    await page.eval(
                        "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
                    )
                    await page.shot(out / f"t{t:05.2f}.png", "png")
                print("stills in", out)
                return
            out = VIDEO / "public" / "footage" / name
            out.mkdir(parents=True, exist_ok=True)
            for old in out.glob("*.jpg"):
                old.unlink()
            total = max(1, round(seconds * FPS))
            start = time.time()
            for n in range(total):
                await page.eval(f"window.renderAt({n / FPS})")
                await page.shot(out / f"{n:04d}.jpg")  # a screenshot draws a fresh frame itself
            print(f"{name}: {total} frames in {time.time() - start:.0f}s -> {out}")
    finally:
        edge.terminate()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("shots", nargs="+")
    parser.add_argument("--stills")
    args = parser.parse_args()
    server = serve(8771)
    try:
        for i, name in enumerate(args.shots):
            stills = [float(x) for x in args.stills.split(",")] if args.stills else None
            asyncio.run(record(name, stills, 8771, 9341 + i))
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
