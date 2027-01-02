# Abdoh and Codoh

[![Latest release](https://img.shields.io/github/v/release/MohdEssam77/abdoh_the_assistant)](https://github.com/MohdEssam77/abdoh_the_assistant/releases/latest)
[![Tests](https://github.com/MohdEssam77/abdoh_the_assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/MohdEssam77/abdoh_the_assistant/actions/workflows/tests.yml)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)
![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4)

Two free Windows apps from one repository. Install either one, or both: they work alone and link up
when both run.

| App | What it is | Download for Windows |
|---|---|---|
| **Abdoh** | a voice-first personal assistant | **[mohdessam77.github.io/abdoh_the_assistant](https://mohdessam77.github.io/abdoh_the_assistant/)** |
| **Codoh** | your coding agents (Claude Code, Codex, Antigravity, OpenCode) in one app | **[mohdessam77.github.io/abdoh_the_assistant/codoh](https://mohdessam77.github.io/abdoh_the_assistant/codoh/)** |

## Abdoh

A voice-first personal assistant for your Windows laptop. Say "Hey Abdoh" (or press
Ctrl+Alt+Space) and ask: Abdoh runs your own commands instantly, handles everyday things by
itself, and sends everything else to Claude on your own Claude plan. It answers by voice and
lives in the system tray.

Speech recognition runs on your computer. Only Claude requests go over the network, through
your own Claude account (or your ChatGPT plan, or an API key).

### What it does

- **Your commands**: "good morning", "focus time": links, apps, timers and more, done at once.
- **Everyday things**: timers, reminders, wake-up calls that don't stop until you're up, volume and music, opening apps, screenshots, screens.
- **Claude for everything else**: questions, files, the web. Or your ChatGPT plan, Gemini, or
  any model through OpenRouter; **Automatic** moves to the next account when one's limit is hit.
- **Gmail and Google Calendar**: "anything from Anna this week?", "reply that 8 is fine", "put
  the dentist in on Tuesday at 3". Sending and changing things wait for your yes.
- **Connectors**: GitHub, Notion, Todoist, Linear, Home Assistant, Zapier, LinkedIn or any MCP server,
  for any AI: "what did Sara push to my repo today?", "add milk to my shopping list". You choose
  what each may change; a routine can watch one and tell you only what's new.
- **WhatsApp and Telegram**: "any new messages?", "tell Sara I'll be late", and an away reply
  for private messages while you're busy (linked with a QR code; WhatsApp may ban accounts that
  use unofficial tools, see the guide).
- **Routines that do the work**: "every Monday, find companies that could buy my app and draft
  each an email": Abdoh's AI does the whole job on its schedule (the web, your mail, connectors,
  chat apps), saves a report, and sends only what you let it; the rest waits for your OK.
- **Speaks up by itself**: a heads-up before your events, a brief of the day, and "tell me when
  Anna replies". Long work goes on in the background while it keeps listening; tables, charts
  and emails (as they look) show in the chat.
- **Your screen**: "what's this error?", or "watch me fill this in and tell me if I get it wrong"
  (live, following whichever monitor you're using). It **draws on your screen** to show you (flying
  pointer, circles, arrows, numbered steps; click where it points for the next step), and can
  **use your mouse and keyboard** for you with any AI — either while watching your screen or in
  its dedicated hands-free **Control Mode** (say "control my laptop" or click **Control** in the
  header to give direct commands without the wake word or cluttering chat; exact UI Automation
  buttons, no pause, your mouse always wins, Esc twice stops, and it always asks before sending,
  deleting, paying or installing).
- **Codoh, when it runs too**: "tell Codoh to run the tests", "what is Codoh doing?", and it
  says when Codoh needs you.
- **My pages**: "make me a page for my goals this year": Abdoh writes it while you watch (to-dos,
  goals, habits, tables, charts, calendars, small apps). Change it with a click or by asking; Abdoh
  knows your pages in every conversation.
- **Act as**: a German teacher, a math tutor, with a board for code, maths and drawings.
- **Modes and lamps**: "movie mode" switches screens, volume and your WiZ lamps at once. Modes and
  commands can start by themselves: at a time, with an app, or when a screen or headphones connect.
- **Quick to find and undo**: Ctrl+K searches everything, your own shortcuts, a clipboard history,
  one file with all your settings for another computer, and Undo where something is deleted.
- **Memory**: it remembers what you tell it, and the week's conversations.
- **Talk naturally**: interrupt it, keep talking without the wake word, "stop listening".
- **On your phone**: talk, type or call it from anywhere, privately through Tailscale; see its
  steps, the screen and the board there, and send files both ways. Notifications and
  timers on the phone, tap and type on the screen, lamps, your commands, the camera,
  "Hey Siri, ask Abdoh", "where's my phone?", and a double-tap on the back of the iPhone for
  "Abdoh, look" at what's on its screen.

The app's **Catalog** page lists every feature with what to say. [GUIDE.md](GUIDE.md) explains
everything in detail, for both apps: each feature, configuration, troubleshooting and known issues.

## Codoh

A coding app for the real agents, on your own Claude, ChatGPT or Gemini plan or an OpenRouter key.

- **Several models on one task**: "plan with Opus, review with GPT, implement with Sonnet", or let
  two of them discuss the plan first.
- **Every step shown**: files read, edits as diffs, commands and their output. It asks before it
  changes things, unless you let it.
- **Talk to it while it works**: add to the task, ask on the side, or queue what comes next.
- **Reply here**: ask about one part of an answer in a small box right below it, while the work
  goes on; or react to an answer with an emoji.
- **Yours to arrange**: move, rename or hide the buttons, on the messages too.
- **Source control, files and a terminal** next to the chat, and **two chats side by side**.
- **A chat in its own copy** of the project: try something, then bring it in or throw it away.
- **Find anything**: Ctrl+K, search in all chats, saved prompts, an archive, and messages for later.
- **Dictation and spoken notices**, with the speech models it shares with Abdoh.
- **Its own phone app** through Tailscale, next to Abdoh's.

Used Codoh inside Abdoh before? Its first start copies your projects and chats over.

## Run it from source

You need Python 3.11 or newer and a microphone.

```
git clone https://github.com/MohdEssam77/abdoh_the_assistant.git
cd abdoh_the_assistant
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
pip uninstall -y onnxruntime && pip install --no-deps onnxruntime-directml==1.24.4
python scripts/download_models.py
python -m abdoh run --show   # the assistant
python -m codoh run --show   # or the coding app
```

The onnxruntime swap lets speech recognition use a graphics card; redo it after every
`pip install -e`. Check the Claude connection with `python -m abdoh claude-check`, and add Abdoh
to the Start Menu with `python -m abdoh install --login`. Your commands live in
`commands.yaml` and your settings in `config.yaml` (both made on the first run; the app's pages
edit them for you).

## Development

```
ruff check . --fix && ruff format . && pytest -q
```

The repo holds three packages: `abdoh_core` (shared), `abdoh` and `codoh` (which never import
each other). Tests never need a microphone, speakers, network, API key or Claude Code.
`CLAUDE.md` has the working rules. `scripts/build_installer.py` builds `Abdoh-Setup.exe` and
`scripts/build_codoh_installer.py` builds `Codoh-Setup.exe`; pushing a `v*` tag builds and
publishes both (see
[GUIDE.md](GUIDE.md#6-install-it-like-an-app)).

## Contributing

Bug reports, ideas and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). Please report security problems privately, as
[SECURITY.md](SECURITY.md) explains.

## License

GPL-3.0 or later (see `LICENSE`), because Abdoh includes Piper for its voices. The models,
voices and libraries it comes with keep their own licenses: see
[GUIDE.md](GUIDE.md#license).
