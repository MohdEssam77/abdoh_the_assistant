"""How long the real apps take to start, and what they cost while nothing happens.

Starts Abdoh and Codoh a few times each, one after the other, in throwaway profiles
(scripts/real_app.py: silent, no microphone, next to the ones you use), and prints a line of JSON
for each: milliseconds until the first page is drawn, memory of the app and of its window's
processes, processor time of an idle app (ms per second), and how long opening Settings takes.
Takes about a minute. Compare two versions on the same computer only.
Usage: python scripts/measure_apps.py [starts, 3] [abdoh|codoh]
"""

import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psutil
from playwright.sync_api import Error, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 9341
IDLE_SECONDS = 10
DRAWN = """() => { const p = performance.getEntriesByName('first-contentful-paint')[0];
  return p ? performance.timeOrigin + p.startTime : 0; }"""
SETTINGS = {
    "abdoh": ("showPage('settings')", ".page.active .card"),
    "codoh": ("openCodohSettings('general')", ".st-content .row"),
}


def family(pid: int) -> list[psutil.Process]:
    try:
        parent = psutil.Process(pid)
        return [parent, *parent.children(recursive=True)]
    except psutil.Error:
        return []


def cpu(processes: list[psutil.Process]) -> float:
    times = [x.cpu_times() for x in processes]
    return sum(x.user + x.system for x in times)


def page_is_there() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=1) as answer:
            return any("index.html" in x.get("url", "") for x in json.load(answer))
    except (OSError, ValueError):
        return False


def drawn(page) -> float:
    try:
        return page.evaluate(DRAWN)
    except Error:  # it was still opening
        return 0


def ours(pid: int, *names: str) -> list[psutil.Process]:
    """The app's own processes, without what it started (Claude Code asking for its models)."""
    return [x for x in family(pid) if any(n in x.name().lower() for n in names)]


def once(p, app: str, room: Path, idle: bool) -> dict:
    began = time.time()
    process = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts" / "real_app.py"), app, str(room), str(PORT)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        page = None
        while time.time() - began < 30 and page is None:
            time.sleep(0.1)
            if not page_is_there():
                continue
            browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{PORT}")
            page = browser.contexts[0].pages[0]
            while not drawn(page):
                page.wait_for_timeout(50)
        if page is None:
            raise SystemExit(f"{app} didn't show its window")
        out = {"start_ms": page.evaluate(DRAWN) - began * 1000}
        time.sleep(3)
        if idle:
            time.sleep(5)
            apps, views = ours(process.pid, "python"), ours(process.pid, "webview2")
            before, at = cpu(apps + views), time.time()
            time.sleep(IDLE_SECONDS)
            used = cpu(apps + views) - before
            out["idle_cpu_ms_per_s"] = 1000 * used / (time.time() - at)
            out["app_mb"] = sum(x.memory_info().private for x in apps) / 2**20
            out["window_mb"] = sum(x.memory_info().private for x in views) / 2**20
            out["threads"] = max(x.num_threads() for x in apps)
        opens, shows = SETTINGS[app]
        out["settings_ms"] = page.evaluate(
            """async ([run, wanted]) => {
              const at = performance.now(); eval(run);
              while (!document.querySelector(wanted)) {
                if (performance.now() - at > 9000) return -1;
                await new Promise(requestAnimationFrame);
              }
              return performance.now() - at; }""",
            [opens, shows],
        )
        return out
    finally:
        for one in reversed(family(process.pid)):
            try:
                one.kill()
            except psutil.Error:
                pass
        process.wait()
        time.sleep(0.5)


def main() -> None:
    args = sys.argv[1:]
    starts = next((int(a) for a in args if a.isdigit()), 3)
    apps = [a for a in args if a in SETTINGS] or list(SETTINGS)
    with sync_playwright() as p:
        for app in apps:
            room = Path(tempfile.mkdtemp(prefix=f"measure-{app}-"))
            try:
                once(p, app, room, idle=False)  # the first start makes the profile: not counted
                runs = [once(p, app, room, idle=n == 0) for n in range(starts)]
            finally:
                shutil.rmtree(room, ignore_errors=True)
            keys = dict.fromkeys(k for r in runs for k in r)
            print(json.dumps({"app": app, "starts": starts, **{
                k: round(statistics.median([r[k] for r in runs if k in r]), 1) for k in keys
            }}), flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
