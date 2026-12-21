"""Run buttons (story 311): the project's scripts, the user's own, a run in its own terminal
tab, and the address a dev server prints."""

from __future__ import annotations

import json

import pytest

from codoh.engine import project_runs
from codoh.engine.terminal import TerminalSession
from codoh.phone import views
from tests.codoh._helpers import codoh_world  # noqa: F401

MAKEFILE = """\
.PHONY: build test
CC := gcc
VERSION ?= 1
build: deps
\tgo build ./...
test:
\tgo test ./...
%.o: %.c
\t$(CC) -c $<
docs/site: build
"""


def test_scripts_are_found_in_the_projects_files(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"scripts": {"dev": "vite", "test": "vitest"}})
    )
    (tmp_path / "pnpm-lock.yaml").write_text("")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\n[project.scripts]\nweather = "weather.cli:main"\n'
        '[tool.poetry.scripts]\nserve = "weather.web:run"\n'
    )
    (tmp_path / "Makefile").write_text(MAKEFILE)
    (tmp_path / "manage.py").write_text("")
    got = [(r["from"], r["name"], r["command"]) for r in project_runs.found(tmp_path)]
    assert got == [
        ("package.json", "dev", "pnpm run dev"), ("package.json", "test", "pnpm run test"),
        ("pyproject.toml", "weather", "weather"), ("pyproject.toml", "serve", "poetry run serve"),
        ("Makefile", "build", "make build"), ("Makefile", "test", "make test"),
        ("Makefile", "docs/site", "make docs/site"),
        ("manage.py", "runserver", "python manage.py runserver"),
    ]  # fmt: skip


def test_a_broken_file_or_no_folder_finds_nothing(tmp_path):
    (tmp_path / "package.json").write_text("{ not json")
    (tmp_path / "pyproject.toml").write_text("[project")
    (tmp_path / "yarn.lock").write_text("")
    assert project_runs.found(tmp_path) == []
    assert project_runs.found(tmp_path / "gone") == []
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"start": "node ."}}))
    assert project_runs.found(tmp_path)[0]["command"] == "yarn start"


@pytest.mark.parametrize(("line", "address"), [
    ("  ➜  Local:   http://localhost:5173/", "http://localhost:5173/"),
    ("Starting development server at http://127.0.0.1:8000/", "http://127.0.0.1:8000/"),
    ("Uvicorn running on http://0.0.0.0:8080 (Press CTRL+C to quit)", "http://localhost:8080"),
    ("See https://vitejs.dev/config for more", ""),
    ("listening on localhost:3000", ""),
])  # fmt: skip
def test_a_dev_servers_address_is_read_from_its_output(line, address):
    assert project_runs.address_in(line) == address


def test_the_terminal_keeps_the_first_address_of_a_run(tmp_path):
    session = TerminalSession(tmp_path, "t2", "dev")
    session._append("cmd", "$ npm run dev -- http://localhost:1/")  # the command line isn't output
    session._append("out", "  ➜  Local:   http://localhost:5173/")
    session._append("out", "  ➜  Network: http://localhost:5174/")
    assert session.summary()["address"] == "http://localhost:5173/"
    assert session.poll(0)["address"] == "http://localhost:5173/"


@pytest.fixture
def ran(monkeypatch):
    """Commands aren't started: the fake one prints a dev server's address and keeps running."""
    started = []

    def run(self, command):
        started.append((self.name, command))
        self.running, self.command, self.address = True, command, ""
        self._append("out", "  VITE ready in 412 ms")
        self._append("out", "  ➜  Local:   http://localhost:5173/")
        return {"ok": True, "running": True}

    monkeypatch.setattr(TerminalSession, "run", run)
    return started


def test_a_run_opens_in_its_own_tab_and_its_address_is_offered(world, ran):
    (world.project / "package.json").write_text(json.dumps({"scripts": {"dev": "vite"}}))
    cid = world.new_chat()
    listed = world.codoh.runs(cid)
    assert [r["key"] for r in listed["found"]] == ["package.json:dev"] and listed["own"] == []
    started = world.codoh.run_start(cid, "package.json:dev")
    assert started["ok"] and ran == [("dev", "npm run dev")]
    tabs = world.codoh.term_list(cid)["terminals"]
    assert [t["name"] for t in tabs] == ["Terminal 1", "dev"]
    dev = world.codoh.runs(cid)["found"][0]
    assert dev["running"] and dev["term_id"] == started["term_id"]
    assert dev["address"] == "http://localhost:5173/"  # the Preview offer
    again = world.codoh.run_start(cid, "package.json:dev")
    assert again["already"] and len(ran) == 1  # still running: shown, not started twice
    assert not world.codoh.run_start(cid, "package.json:gone")["ok"]


def test_the_users_own_commands_are_kept_by_codoh_per_folder(world, ran):
    cid = world.new_chat()
    before = sorted(p.name for p in world.project.iterdir())
    saved = world.codoh.run_save(
        cid, {"name": "api", "command": "uvicorn app:api", "url": "localhost:8000"}
    )
    assert saved["ok"] and saved["run"]["url"] == "http://localhost:8000"
    assert not world.codoh.run_save(cid, {"name": "x", "command": "a\nb"})["ok"]
    assert not world.codoh.run_save(cid, {"name": "", "command": "ls"})["ok"]
    world.codoh.run_save(cid, {"name": "api2", "command": "uvicorn app:api --port 9000"}, "api")
    own = world.codoh.runs(cid)["own"]
    assert [(r["name"], r["key"], r["from"]) for r in own] == [("api2", "own:api2", "yours")]
    assert sorted(p.name for p in world.project.iterdir()) == before  # nothing in the project
    other = world.new_chat()  # same folder: the same commands
    assert [r["name"] for r in world.codoh.runs(other)["own"]] == ["api2"]
    started = world.codoh.run_start(cid, "own:api2")
    assert started["ok"] and ran[-1] == ("api2", "uvicorn app:api --port 9000")
    assert world.codoh.run_delete(cid, "api2")["ok"] and world.codoh.runs(cid)["own"] == []


def test_the_phone_runs_scripts_only_with_the_terminal_allowed(world, ran):
    (world.project / "Makefile").write_text("serve:\n\tpython -m http.server\n")
    cid = world.new_chat()
    with pytest.raises(PermissionError):
        views.get(world.codoh, "/api/codoh/term/runs", {"id": cid}, False)
    with pytest.raises(PermissionError):
        views.post(world.codoh, "/api/codoh/term", {"id": cid, "op": "script", "key": "x"}, False)
    listed = views.get(world.codoh, "/api/codoh/term/runs", {"id": cid}, True)
    assert [r["key"] for r in listed["found"]] == ["Makefile:serve"]
    got = views.post(world.codoh, "/api/codoh/term", {"id": cid, "op": "script",
                                                       "key": "Makefile:serve"}, True)  # fmt: skip
    assert got["ok"] and ran == [("serve", "make serve")]
