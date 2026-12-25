# CLAUDE.md

Abdoh (called Xanthos, then Krekos, for a while; the code always used the `abdoh` package name)
is a simple, voice-first personal assistant. `ABDOH_EPIC_27.md` is the current source of truth:
work through its stories in order. Epics 1 to 26 (`ABDOH_EPIC.md` to `ABDOH_EPIC_26.md`) are done; their architecture still
applies unless epic 27 changes it.

## Working rules

1. **One branch per story:** `story/<number>-<short-name>` (e.g. `story/04-commands-file`).
2. **Small commits** using Conventional Commits: `feat:`, `fix:`, `test:`, `docs:`, `chore:`, `refactor:`.
   Commit after each meaningful step, not one giant commit per story.
3. **Before every commit:** `ruff check . --fix && ruff format . && pytest -q`. Never commit with failing tests.
4. **When a story's acceptance criteria are met:** push the branch, merge into `main`
   (`git checkout main && git merge --no-ff story/... && git push origin main`), then start the next story.
   If a GitHub remote / `gh` CLI is available, open a PR and merge it instead.
5. **Never commit** `.env`, `config.yaml`, `commands.yaml` (user copies), or anything in `models/`.
6. **Hardware-dependent code** (mic, speakers, screen) must sit behind interfaces so tests use fakes.
   Unit tests must never need a microphone, speakers, network, or API key.
7. **Keep it simple.** No new dependencies beyond the epic's tech stack without a one-line
   justification in the commit message.
8. Update `GUIDE.md` (the details) at the end of each story if setup or usage changed, and
   `README.md` (short: what it does, how to run it) only for something big.
9. If something is blocked (e.g. OS permission needed), finish everything else, write a `TODO(blocked):`
   note in GUIDE.md's "Known issues" section, and continue to the next story.

## Layout (3-package monorepo)

- `src/abdoh_core/`: shared building blocks (speech, models cache, AI providers, IPC, ...).
- `src/abdoh/`: the voice assistant (`python -m abdoh`, phone PWA on :443).
- `src/codoh/`: the standalone coding app (`python -m codoh`, phone PWA on :8443).
- **Boundary rule:** `abdoh` and `codoh` may import `abdoh_core`, never each other;
  `abdoh_core` imports neither. `tests/test_package_boundaries.py` enforces it. Abdoh talks to
  Codoh only over the local link (`abdoh/codoh_bridge.py`, `abdoh/ipc_server.py`).
- Voice models are shared in `%LOCALAPPDATA%\AbdohSuite\models`.

## Dev commands

```
python -m venv .venv && .venv\Scripts\activate   # Windows (source .venv/bin/activate elsewhere)
pip install -e .[dev]
ruff check . --fix && ruff format . && pytest -q
python -m abdoh --help
python -m codoh --help
python scripts/run_tests.py     # all tests in parallel parts (about a minute; same tests as pytest -q)
python scripts/check_pages.py   # demo pages of both apps
```
