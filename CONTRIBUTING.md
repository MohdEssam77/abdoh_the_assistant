# Contributing

Thanks for wanting to help with Abdoh and Codoh. Bug reports, ideas and pull requests are all
welcome.

## Reporting a bug or asking for something

- **Bugs**: open an issue with the *Bug report* form. Say which app (Abdoh, Codoh or both), its
  version (bottom left of Abdoh's window, or Codoh's Settings → General), and what you did.
  Logs help: Abdoh's is `%USERPROFILE%\.abdoh\abdoh.log`, Codoh's `%USERPROFILE%\.codoh\codoh.log`.
  Read a log before you paste it, and take out names, emails and anything else private.
- **Ideas**: open an issue with the *Feature request* form, and say what you want to do rather
  than how it should be built.
- **Security problems**: please don't open an issue. See [SECURITY.md](SECURITY.md).

## Setting up

Windows 10 or 11 and Python 3.11 or newer:

```
git clone https://github.com/MohdEssam77/abdoh_the_assistant.git
cd abdoh_the_assistant
python -m venv .venv && .venv\Scripts\activate
pip install -e .[dev]
python -m abdoh --help
python -m codoh --help
```

[GUIDE.md](GUIDE.md) explains running both apps from source, their settings and how they work.

## How the code is laid out

The repository holds three Python packages:

- `src/abdoh_core/`: shared parts (speech, the AI providers, the link between the apps, ...).
- `src/abdoh/`: the voice assistant.
- `src/codoh/`: the coding app.

`abdoh` and `codoh` may import `abdoh_core`, but never each other, and `abdoh_core` imports
neither. `tests/test_package_boundaries.py` checks this.

## Making a change

1. Branch from `main`.
2. Keep it small and focused. Hardware (microphone, speakers, screen) stays behind an interface,
   so tests can use fakes: **tests must never need a microphone, speakers, network, API key or
   Claude Code.**
3. Add or update tests for what you changed.
4. Before you commit, run:

   ```
   ruff check . --fix && ruff format . && pytest -q
   ```

   If you changed a page of either app, also run `python scripts/check_pages.py`.
5. Write commit messages in the [Conventional Commits](https://www.conventionalcommits.org/)
   style: `feat: ...`, `fix: ...`, `docs: ...`, `test: ...`, `refactor: ...`, `chore: ...`.
6. Update [GUIDE.md](GUIDE.md) if setup or usage changed.
7. Open a pull request and fill in its short form.

New dependencies need a good reason: say why in the commit message. Never commit `.env`,
`config.yaml`, `commands.yaml` or anything in `models/`.

## License

By contributing, you agree that your contributions are licensed under the repository's
[GPL-3.0-or-later license](LICENSE).

Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).
