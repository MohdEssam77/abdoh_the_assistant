"""All tests, in parts that run at the same time: about a minute instead of eight.

The test files are shared out over a few pytest processes, the slowest ones first (how long each
took last time is remembered in the temp folder); a file that takes long by itself is shared out
test by test. Every part has a temp folder of its own.
Usage: python scripts/run_tests.py [parts] [test files]   (exits 1 when a test failed)
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LONG = 25  # seconds: a file that takes longer is shared out test by test
TIMES = Path(tempfile.gettempdir()) / "abdoh-test-times.json"
PARTS = max(2, min(14, (os.cpu_count() or 4) * 7 // 10))


def known() -> dict[str, float]:
    try:
        return json.loads(TIMES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def share_out(files: list[str], times: dict[str, float], parts: int) -> list[list[str]]:
    """The files in `parts` groups that take about as long as each other."""
    usual = sum(times.values()) / len(times) if times else 1.0
    groups: list[list[str]] = [[] for _ in range(parts)]
    loads = [0.0] * parts
    for name in sorted(files, key=lambda f: -times.get(f, usual)):
        n = loads.index(min(loads))
        groups[n].append(name)
        loads[n] += times.get(name, usual)
    return [g for g in groups if g]


def tests_in(file: str) -> list[str]:
    """Every test of a file by its id, as pytest finds them now."""
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", file],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )  # fmt: skip
    found = [line for line in done.stdout.splitlines() if line.startswith(f"{file}::")]
    plain = all(line.isascii() and " " not in line for line in found)
    return found if found and plain and not done.returncode else [file]


def run(files: list[str], room: Path, n: int) -> tuple[int, str, dict[str, float]]:
    report = room / f"part-{n}.xml"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short",
         f"--basetemp={room / f'part-{n}'}", f"--junitxml={report}", *files],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )  # fmt: skip
    took: dict[str, float] = {}
    if report.exists():
        for case in ET.parse(report).getroot().iter("testcase"):
            dotted = case.get("classname", "").replace(".", "/")
            seconds = float(case.get("time") or 0)
            name = next((f for f in files if dotted.startswith(f.split("::")[0][:-3])), "")
            name = name.split("::")[0]
            took[name] = took.get(name, 0.0) + seconds
            took[f"{name}::{case.get('name')}"] = seconds
    return done.returncode, done.stdout + done.stderr, took


def main() -> int:
    sys.stdout.reconfigure(errors="replace")  # a failure may show any letter
    asked = sys.argv[1:]
    parts = int(asked.pop(0)) if asked and asked[0].isdigit() else PARTS
    files = [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "tests").rglob("test_*.py"))]
    if asked:
        wanted = {Path(name).resolve() for name in asked}
        files = [f for f in files if ROOT / f in wanted]
        if len(files) != len(wanted):
            sys.exit("There's no such test file.")
    began, times = time.perf_counter(), known()
    with ThreadPoolExecutor(4) as pool:
        long = [f for f in files if times.get(f, 0) > LONG]
        for file, tests in zip(long, pool.map(tests_in, long), strict=True):
            files.remove(file)
            files += tests
    with tempfile.TemporaryDirectory(prefix="abdoh-tests-", ignore_cleanup_errors=True) as temp:
        groups = share_out(files, times, parts)
        with ThreadPoolExecutor(len(groups)) as pool:
            results = list(pool.map(lambda g: run(g[1], Path(temp), g[0]), enumerate(groups)))
    failed = False
    times = {}
    for code, said, took in results:
        for name, seconds in took.items():  # a file shared out over parts: all of it together
            times[name] = times.get(name, 0.0) + seconds
        if code:
            failed = True
            print(said[said.find("= FAILURES") :] if "= FAILURES" in said else said[-6000:])
        else:
            print(said.strip().splitlines()[-1])
    TIMES.write_text(json.dumps({**known(), **times}), encoding="utf-8")
    print(f"{'FAILED' if failed else 'All passed'} in {time.perf_counter() - began:.0f} s")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
