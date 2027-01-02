"""The Catalog: everything Abdoh can do, how to use it, and where its settings are.

One list for two readers: the Catalog page shows it (with whether each feature is on right
now), and Abdoh sends the parts that matter to Claude when it reads its own log, so Claude knows
how a feature is meant to work. Tests check that every page, setting and permission named here
exists.

A feature: id, section, title, icon, line (one sentence), what (a few sentences), say (phrases
to try), steps, where ({page, label, anchor}), tips, needs ("claude", "claude_code", "tools", "chatgpt",
"openrouter", "lamps"), setting (a switch that turns it off: "memory", "claude.allow_screen",
or "follow_up_seconds" for a number that is off at 0), try (a harmless phrase the page may send).
"""

import re
from pathlib import Path

from abdoh.config import Config

SECTIONS = [
    {
        "id": "talk",
        "title": "Talking",
        "icon": "mic",
        "line": "Waking it, talking, interrupting, quiet",
    },
    {
        "id": "do",
        "title": "Getting things done",
        "icon": "bolt",
        "line": "Timers, apps, music, volume, windows",
    },
    {
        "id": "claude",
        "title": "Claude, your AI",
        "icon": "sparkles",
        "line": "Answers, the web, files, your plans",
    },
    {
        "id": "screen",
        "title": "Your screen",
        "icon": "eye",
        "line": "Looking at it, and watching you work",
    },
    {
        "id": "roles",
        "title": "Act as & the board",
        "icon": "role",
        "line": "Teachers, coaches, lessons",
    },
    {
        "id": "home",
        "title": "Modes & lamps",
        "icon": "lamp",
        "line": "Set the scene with one phrase",
    },
    {
        "id": "pages",
        "title": "My pages",
        "icon": "list",
        "line": "Lists, goals and anything else you keep",
    },
    {
        "id": "memory",
        "title": "Memory",
        "icon": "memory",
        "line": "What it remembers, and your week",
    },
    {"id": "codoh", "title": "Codoh", "icon": "code", "line": "Your coding assistant"},
    {
        "id": "abdoh",
        "title": "Abdoh itself",
        "icon": "settings",
        "line": "Settings, logs, updates, your phone",
    },
]

START = [
    {
        "title": "Say “Hey Abdoh”",
        "line": "Then ask anything: “what's the weather tomorrow?” Or press Ctrl+Alt+Space, or type on Home.",
        "page": "home",
    },
    {
        "title": "Connect your AI",
        "line": "Use your Claude plan, ChatGPT plan, Gemini plan, Anthropic/Gemini API keys, or OpenRouter.",
        "page": "settings",
    },
    {
        "title": "Make it yours",
        "line": "Your own commands, modes for movie night or work, roles like a German teacher, and lamps.",
        "page": "commands",
    },
]

FEATURES: list[dict] = [
    # ----- talking -----
    {
        "id": "wake-word",
        "section": "talk",
        "title": "Wake word and hotkey",
        "icon": "mic",
        "line": "Say “Hey Abdoh”, or press Ctrl+Alt+Space, and talk.",
        "what": "Abdoh listens on this computer for its name. A soft chime says it woke up; then "
        "say what you want. You can pause after “Hey Abdoh”: it waits a few seconds for the rest. "
        "The hotkey works even while Abdoh is paused, and stops a reply too.",
        "say": ["Hey Abdoh, what time is it?", "Hey Abdoh … set a timer for 10 minutes"],
        "steps": [
            "Say “Hey Abdoh” clearly, at a normal volume.",
            "Wait for the soft chime (or just keep talking).",
            "Say your request; a short pause ends it.",
        ],
        "where": {"page": "settings", "label": "Settings → Wake word and hotkey"},
        "tips": [
            "Wakes up by itself? Raise the sensitivity, or teach it your voice.",
            "Doesn't wake? Lower the sensitivity and check the microphone level in Settings.",
        ],
        "try": "What time is it?",
    },
    {
        "id": "voice-check",
        "section": "talk",
        "title": "Only your voice wakes it",
        "icon": "shield",
        "line": "Teach Abdoh your voice, and a video saying its name won't wake it.",
        "what": "Record yourself saying the wake word a few times; afterwards Abdoh checks that "
        "it's you before it wakes. Everything stays on this computer.",
        "say": [],
        "steps": ["Settings → Wake word → Teach it your voice.", "Say “Hey Abdoh” when asked."],
        "where": {"page": "settings", "label": "Settings → Wake word → Teach it your voice"},
        "tips": ["“How sure it must be that it's you” makes it stricter or looser."],
    },
    {
        "id": "keep-talking",
        "section": "talk",
        "title": "Keep talking, without the wake word",
        "icon": "chat",
        "line": "After an answer, Abdoh listens a few more seconds so you can go on.",
        "what": "When Claude answers a question, Abdoh keeps listening for about six seconds (one "
        "soft note). Say the next thing, or “thanks” to end. When Claude asks you something, "
        "just answer.",
        "say": ["… and what about Sunday?", "Thanks, that's all"],
        "steps": ["Ask something.", "Right after the answer, just say the next thing."],
        "where": {
            "page": "settings",
            "label": "Settings → Conversation → Keep listening after a reply",
        },
        "setting": "follow_up_seconds",
        "tips": ["If you were talking to someone else, Claude notices and Abdoh stays quiet."],
    },
    {
        "id": "interrupt",
        "section": "talk",
        "title": "Talk over a reply",
        "icon": "wave",
        "line": "Just start talking: Abdoh goes quiet and listens.",
        "what": "While Abdoh speaks, talk and it stops at once. “Okay” or “go on” lets it carry "
        "on; “wait” stops it; anything else becomes your next request. It hears you over its own "
        "voice with echo cancellation (nothing recorded). A stray word from people nearby lets "
        "it carry on.",
        "say": ["Wait", "Go on", "Actually, make it Paris"],
        "steps": ["While Abdoh talks, just speak."],
        "where": {
            "page": "settings",
            "label": "Settings → Conversation → Stop when I start talking",
        },
        "setting": "voice_interrupts",
        "tips": [
            "Works best with headphones or the volume not too loud.",
            "Stops by itself on loud speakers? Lower “How easily your voice stops Abdoh”.",
        ],
    },
    {
        "id": "quiet",
        "section": "talk",
        "title": "Shut up, stop or pause listening",
        "icon": "pause",
        "line": "“Stop listening” ends the conversation; “pause listening” pauses Abdoh.",
        "what": "“Shut up”, “not you”, “stop listening” (any words) end the conversation "
        "silently: no listening for more, the wake word again. “Pause listening” (“turn off "
        "your mic”) asks first, then Abdoh hears nothing and makes no sound until “Abdoh, start "
        "listening”.",
        "say": [
            "Shut up",
            "You can stop listening now",
            "Pause listening",
            "Abdoh, start listening",
        ],
        "steps": [
            "Say it in any words.",
            "To come back: “Abdoh, start listening”, or the switch on Home.",
        ],
        "where": {"page": "home", "label": "Home → the Wake word switch"},
        "tips": ["The hotkey still works while Abdoh is paused."],
    },
    {
        "id": "voice",
        "section": "talk",
        "title": "Voices, Arabic and GPU speech",
        "icon": "speaker",
        "line": "Natural offline voices in your language, optional Munsit Arabic, and NVIDIA GPU speed.",
        "what": "Abdoh speaks with natural offline voices (Piper, or Kokoro for English) and answers "
        "in the language you used. Add your languages in Settings; Arabic runs offline on Whisper "
        "or with higher accuracy via CNTXT Munsit, and NVIDIA GPUs automatically speed up local "
        "speech recognition.",
        "say": ["Wie spät ist es?", "Speak slower", "I speak Arabic too"],
        "steps": [
            "Settings → Voice: pick a voice and a speed.",
            "Settings → Speech recognition: pick your languages, Munsit for Arabic, and GPU.",
        ],
        "where": {"page": "settings", "label": "Settings → Voice"},
        "tips": ["Voice replies off (the switch on Home): read answers instead of hearing them."],
    },
    {
        "id": "wake-media",
        "section": "talk",
        "title": "Music, videos and calls on wake",
        "icon": "wave",
        "line": "Pause music or videos when Abdoh wakes up, lower their volume, or leave them alone.",
        "what": "Choose what happens to playing music or videos when you say the wake word: pause "
        "playback cleanly (and resume automatically when the turn finishes), lower the volume to a "
        "chosen percentage, or keep it unchanged. Live calls are handled separately and are never "
        "paused — only lowered or left as is.",
        "say": [
            "Pause music when you wake up",
            "Lower volume instead of pausing when you wake up",
        ],
        "steps": [
            "Settings → Conversation → Music and videos on wake.",
            "Settings → Conversation → Live calls on wake.",
        ],
        "where": {"page": "settings", "label": "Settings → Conversation"},
        "tips": [
            "If you ask Abdoh to stop or change music during the turn, it won't auto-resume the old track."
        ],
    },
    # ----- getting things done -----
    {
        "id": "skills",
        "section": "do",
        "title": "Everyday things, instantly",
        "icon": "bolt",
        "line": "Timers, reminders, volume, apps, music, notes: done at once, without Claude.",
        "what": "Abdoh does the everyday things itself, in a split second, and plays a short "
        "sound instead of talking. Several at once work too: “stop the music and open WhatsApp”.",
        "say": [
            "Set a timer for 10 minutes",
            "How long is left on my timer?",
            "Remind me at 5 to call mom",
            "Snooze it for 10 minutes",
            "Volume 30",
            "Open Spotify",
            "Next song",
            "Take a note: the door code is 4471",
            "What's 15 percent of 80?",
        ],
        "steps": ["Just ask."],
        "where": {"page": "home", "label": "Home"},
        "tips": [
            "Prefer to hear what it did? Settings → Conversation → When it does something for you."
        ],
        "try": "What's 15 percent of 80?",
    },
    {
        "id": "computer",
        "section": "do",
        "title": "Windows, screens and speakers",
        "icon": "monitor",
        "line": "Move windows, switch screens off, change the speakers, dark mode.",
        "what": "Abdoh numbers your monitors and switches them on and off, moves and maximizes "
        "windows, changes the sound output, dark mode, night light and power modes.",
        "say": [
            "Only screen 2",
            "Move Chrome to screen 1 maximized",
            "Use the headphones",
            "Dark mode",
        ],
        "steps": ["Name your screens on the Modes page (“TV”) to use the names."],
        "where": {"page": "modes", "label": "Modes → Your screens"},
        "tips": ["Screens come back where they were when you turn them on again."],
    },
    {
        "id": "power",
        "section": "do",
        "title": "Sleep, shut down, restart",
        "icon": "power",
        "line": "“Shut down in 30 minutes”, “go to sleep”: Abdoh asks first when it's now.",
        "what": "Abdoh puts the computer to sleep, shuts it down or restarts it when you say so, "
        "and asks first for anything right now. “Cancel the shutdown” takes it back.",
        "say": ["Shut down in 30 minutes", "Cancel the shutdown", "Lock my computer"],
        "steps": ["Say it; answer yes when Abdoh asks."],
        "where": {"page": "permissions", "label": "Permissions → Sleep, shut down and restart"},
        "setting": "allow_power",
        "tips": [],
    },
    {
        "id": "commands",
        "section": "do",
        "title": "Your own commands",
        "icon": "bolt",
        "line": "A phrase you say, and the steps Abdoh does: instantly, without Claude.",
        "what": "Make commands like “good morning” (open the mail, the calendar, the news) on the "
        "Commands page, from a template or your own. Or ask Abdoh to do something and then say "
        "“remember that as good morning”.",
        "say": ["Remember that as music time", "Good morning"],
        "steps": [
            "Commands → New command (or Templates).",
            "Give it a phrase and its steps.",
            "Say the phrase.",
        ],
        "where": {"page": "commands", "label": "Commands"},
        "tips": ["Ask for the same thing twice and Abdoh offers to make it a command."],
    },
    {
        "id": "browser",
        "section": "do",
        "title": "Abdoh's private browser",
        "icon": "globe",
        "line": "A separate browser where you sign in once, so Abdoh can read and do things there.",
        "what": "Abdoh has its own isolated browser profile (never touching your personal Chrome "
        "or Edge). Sign into university portals like Saarland CMS once—handling passwords, SSO, "
        "and 2FA yourself—and Abdoh can read logged-in pages, track updates, and do what you can "
        "do there: comment, fill in, download, upload. It asks before anything is sent or deleted.",
        "say": [
            "Open your browser",
            "Open CMS in your browser",
            "Check my CMS courses",
            "Comment on Anna's last LinkedIn post that I agree",
        ],
        "steps": [
            "Open the Browser page (or click Open Browser on Home).",
            "Sign into your portal once in Abdoh's browser window.",
            "Ask Abdoh to check it or set up a recurring routine.",
        ],
        "where": {"page": "browser", "label": "Browser"},
        "setting": "claude.allow_browser",
        "tips": [
            "Background checks are strictly read-only and domain-locked.",
            "Avoid signing into primary banking or password managers.",
        ],
    },
    {
        "id": "routines",
        "section": "do",
        "title": "Stateful recurring routines",
        "icon": "clock",
        "line": "Track courses, assignments, and deadlines automatically with smart alerts.",
        "what": "Turn standing orders into stateful routines that remember what they already saw "
        "and alert you only on new items, moved deadlines, or 48h/6h before due—speaking aloud "
        "at your laptop and pushing the whole message to your phone. Edit any routine: its name, "
        'how often, what it tracks, and notes such as "download new sheets to my Uni folder".',
        "say": [
            "Keep checking my CMS courses for new assignments every 2 hours",
            "List my routines",
            "Pause the CMS routine",
            "Make the CMS routine every 6 hours",
        ],
        "steps": [
            "Open Browser → Routines & Upcoming Deadlines, or ask Abdoh by voice.",
            "Set a schedule like every 2h or daily 08:00.",
            "Quiet hours defer non-urgent alerts until morning.",
            "Press Edit on a routine to change it, or add notes for Abdoh.",
        ],
        "where": {"page": "browser", "label": "Browser → Routines"},
        "tips": [
            "Missed checks while your laptop sleeps are combined into one catch-up digest.",
            "A routine can watch a connector too (“tell me when someone pushes to my app "
            "repo”): from every 5 minutes, and no AI is used while nothing changed.",
        ],
    },
    {
        "id": "connectors",
        "section": "do",
        "title": "Connectors: GitHub, Notion and more",
        "icon": "plug",
        "line": "Your online services, for any AI: GitHub, Notion, Todoist, Linear, Home "
        "Assistant, Zapier, LinkedIn.",
        "what": "Connect a service once on the Connectors page (a sign-in in your browser, or a "
        "token you paste) and Abdoh can read it whichever AI answers: Claude, ChatGPT, Gemini or "
        "a key. Each connector says what Abdoh may do there: read only, ask before changes (it "
        "tells you what it's about to do and waits for your yes), or allow changes. Tokens stay "
        "on this computer, encrypted. A desktop app (Notion, Todoist) is the same account, so "
        "the connector sees what it shows.",
        "say": [
            "What did Sara push to my app repo today?",
            "Add milk to my shopping list in Todoist",
            "Which connectors do I have?",
            "Make Notion read only",
            "Tell me when someone pushes to my app repo",
        ],
        "steps": [
            "Open Connectors and press Connect on a service.",
            "Sign in in your browser, or paste a token (the card says how to make one).",
            "Pick what Abdoh may do there, then just ask.",
        ],
        "where": {"page": "connectors", "label": "Connectors"},
        "tips": [
            "Abdoh never asks for a token out loud: say “connect GitHub” and it opens the form.",
            "Letting a connector change things without asking always needs your own yes.",
        ],
    },
    {
        "id": "routine-tasks",
        "section": "do",
        "title": "Routines that do the work",
        "icon": "clock",
        "line": "Jobs on a schedule: research, a report, drafts, and what you allowed it to do.",
        "what": "A task routine does a whole job on its schedule, like an agent: “every Monday, "
        "find companies that could buy my app (the repo abdoh on my GitHub), who to contact "
        "there, and draft each of them an email”. Abdoh's AI works through it by itself with "
        "the web, your mail, your connectors, your chat apps and the sites in Abdoh's browser, "
        "saves a report (Documents\\Abdoh\\Routines) and tells you what it found. Emails are "
        "saved as drafts unless you let it send them; anything else that would change something "
        "waits for your OK. It remembers what earlier runs did, so it doesn't write to the same "
        "people twice.",
        "say": [
            "Every Monday find companies that could buy my app and draft them an email",
            "Every morning check the news about my competitors and send me a summary",
            "Send the emails the buyers routine is holding",
            "What did the buyers routine find?",
            "Let the buyers routine send emails without asking me",
        ],
        "steps": [
            "Tell Abdoh the job and how often, or open Browser → Routines → Add a task.",
            "Say what it may do without asking (send emails, chat messages, changes in "
            "connected services or the calendar); otherwise it drafts and waits for you.",
            "After each run: the report in the chat and in Documents\\Abdoh\\Routines, drafts "
            "in your mail, and Do it / Skip for what waits.",
        ],
        "where": {"page": "browser", "label": "Browser → Routines → Add a task"},
        "tips": [
            "Press Run now to try a new task before its first time comes.",
            "What it reads on the web or in emails never lets it do more than you allowed.",
            "Schedules can be one day a week: “every Monday at 9”.",
        ],
    },
    {
        "id": "chat-apps",
        "section": "do",
        "title": "WhatsApp and Telegram",
        "icon": "chat",
        "line": "Read and send messages, watch chats, and an away reply while you're busy.",
        "what": "Link WhatsApp or Telegram once with a QR code and Abdoh can read your chats and "
        "send messages for you (\u201ctell Sara I'll be late\u201d: it says who and what and "
        "sends on your yes, or straight away if you allow it). Watches and routines can follow "
        "a chat, and an away reply answers private messages (never groups) while you're busy: "
        "you choose only your contacts or everyone. They run as WhatsApp Web and Telegram Web "
        "in Abdoh's own browser, in the background. WhatsApp doesn't allow unofficial tools and "
        "may ban an account that uses one: Abdoh says so before you link.",
        "say": [
            "Do I have new WhatsApp messages?",
            "Tell Sara on WhatsApp I'll be late",
            "What did Omar say on Telegram?",
            "I'm in a meeting until 5, reply to my contacts that I'll get back to them",
            "I'm back",
        ],
        "steps": [
            "Open Connectors: Chat apps is at the top.",
            "Press Link, then scan the QR code with your phone (WhatsApp: Linked devices).",
            "Pick what Abdoh may do there: read only, ask before sending, or send.",
        ],
        "where": {"page": "connectors", "label": "Connectors"},
        "tips": [
            "Reading a chat marks it read on your phone too.",
            "The away reply works only while Abdoh runs, and tells you who got it when you're back.",
            "Signal, Messenger and Discord can't be linked.",
        ],
    },
    {
        "id": "loose-yes",
        "section": "talk",
        "title": "Answer yes your way",
        "icon": "chat",
        "line": "\u201cSure\u201d, \u201cgo for it\u201d, \u201cتمام\u201d: any answer that means yes is a yes.",
        "what": "When Abdoh asks before doing something (sending, deleting, a risky step), "
        "answer however you like: anything that means yes goes ahead, anything that means no "
        "stops it, and anything else is taken as a new request.",
        "say": ["Sure, go ahead", "Yeah do it", "Nah, leave it"],
        "steps": ["Abdoh asks: just answer it."],
        "where": {"page": "home", "label": "Home"},
        "tips": ["A short answer Abdoh isn't sure about is checked quickly by your AI."],
    },
    # ----- Claude -----
    {
        "id": "claude",
        "section": "claude",
        "title": "Ask anything",
        "icon": "sparkles",
        "line": "Everything your commands don't cover goes to Claude, with your own plan.",
        "what": "Questions, advice, writing, the weather, recipes: Claude answers in a few spoken "
        "sentences and can do things on the computer for you (open sites, play videos, set "
        "lamps). It searches the web when it needs current information.",
        "say": [
            "What's the weather in Cairo tomorrow?",
            "Put on some relaxing jazz",
            "Explain black holes simply",
        ],
        "steps": [
            "Connect an AI in Settings (your Claude plan, a key, OpenRouter or ChatGPT).",
            "Ask.",
        ],
        "where": {"page": "settings", "label": "Settings → AI"},
        "needs": "claude",
        "tips": ["Your own instructions for Claude are on the Permissions page."],
        "try": "What's a good name for a grey cat?",
    },
    {
        "id": "plans",
        "section": "claude",
        "title": "Your plans: Claude, ChatGPT, Gemini, keys",
        "icon": "key",
        "line": "Connect Claude Code, ChatGPT, Gemini (Antigravity), OpenRouter, or API keys.",
        "what": "Sign in with your Claude plan (Claude Code), ChatGPT plan (and Codex), or Gemini "
        "plan (Antigravity), or add Anthropic, Gemini, or OpenRouter API keys. Abdoh never sees "
        "your passwords; keys and tokens stay locally on this computer.",
        "say": ["Think harder", "Set Gemini to medium effort"],
        "steps": [
            "Settings → AI.",
            "Connect one or several, and set the order you prefer.",
            "Under an account's Options: its model, and its effort (lower answers sooner and "
            "uses less).",
        ],
        "where": {"page": "settings", "label": "Settings → AI"},
        "tips": ["Press Test in Settings → AI to see which account answers."],
    },
    {
        "id": "fallback",
        "section": "claude",
        "title": "The next AI when one runs out",
        "icon": "swap",
        "line": "When one of your AI accounts can't answer (its limit, credit or key), the next "
        "one does.",
        "what": "Automatic goes through your AI accounts in your order. When one can't answer, "
        "Abdoh says so once (“Claude's limit is used up until 8:50 PM, so your ChatGPT plan "
        "answers until then”), the next one answers, and Abdoh goes back to the first by itself "
        "once its limit resets. Codoh's chats move too; when no other plan is ready, they wait "
        "and go on by themselves once the limit resets.",
        "say": [],
        "steps": [
            "Connect two or more AI accounts in Settings → AI.",
            "Keep “Which one answers” on Automatic, and put them in the order you like.",
        ],
        "where": {"page": "settings", "label": "Settings → AI → Which one answers"},
        "needs": "two_ais",
        "setting": "claude.fallback",
        "tips": [
            "Files, web search, email and calendar work across your connected AI accounts too."
        ],
    },
    {
        "id": "email-calendar",
        "section": "claude",
        "title": "Email and Google Calendar",
        "icon": "calendar",
        "line": "Read, search and reply to email and check your Google Calendar with any AI.",
        "what": "Connect any email account with an app password (IMAP/SMTP) and connect Google "
        "Calendar in Settings → Email and calendar. Every AI account can read your inbox, display "
        "rich emails in chat, draft or send replies (asking first by default), check your schedule, "
        "and give you event heads-ups and morning briefs.",
        "say": [
            "Do I have any unread emails from today?",
            "Show me the email from TAP",
            "What's on my calendar tomorrow?",
            "Add a dentist appointment Friday at 3 PM",
        ],
        "steps": [
            "Settings → Email and calendar → connect your inbox with an app password.",
            "Settings → Email and calendar → Connect with Google for Calendar and Contacts.",
        ],
        "where": {"page": "settings", "label": "Settings → Email and calendar"},
        "needs": "claude",
        "tips": [
            "Sending emails always asks you first unless you turn on “Send emails without asking”."
        ],
    },
    {
        "id": "pictures",
        "section": "claude",
        "title": "Pictures made by AI",
        "icon": "board",
        "line": "Ask for a picture: it appears on the board and stays in Pictures › Abdoh.",
        "what": "With an OpenRouter key, whichever AI answers can have a picture made: it opens "
        "on the board (on your phone too when you asked from there, as a card you can save to "
        "Photos). Every one is kept in Pictures › Abdoh; the board's Open and Show in folder "
        "open it, and “put it on my desktop” copies the latest one there.",
        "say": ["Make me a picture of a really cool coffee mug", "Put it on my desktop"],
        "steps": ["Save an OpenRouter key in Settings → AI.", "Ask for a picture, in any words."],
        "where": {"page": "settings", "label": "Settings → AI → OpenRouter key → Options"},
        "needs": "openrouter",
        "tips": [
            "A picture costs a little (FLUX 3 Klein: about $0.009); the same one again is free."
        ],
    },
    {
        "id": "give-files",
        "section": "claude",
        "title": "Give it a file",
        "icon": "file",
        "line": "Drop a file or paste a picture, and ask about it.",
        "what": "The clip in the message box chooses files, or drop them anywhere in the window, or "
        "paste a picture. Then say what to do: sum it up, translate it, compare two offers. Up to "
        "ten at once. Keys and sign-in files are refused.",
        "say": [
            "Sum this up in five lines",
            "Which of these two offers is cheaper?",
            "Translate this letter and write an answer",
        ],
        "steps": ["Drop a file on the window.", "Write what Abdoh should do, and press Enter."],
        "where": {"page": "home", "label": "Home → the message box"},
        "needs": "tools",
        "setting": "claude.allow_files",
        "tips": [
            "Shift+Enter makes a new line. ↑ in the empty box brings back what you asked before.",
        ],
    },
    {
        "id": "files",
        "section": "claude",
        "title": "Your files, Gmail and Calendar",
        "icon": "folder",
        "line": "Claude sorts files and reads your mail and calendar, asking before changes.",
        "what": "With Claude Code, Claude works with the files in your folders (and runs "
        "PowerShell), and uses the services connected to your Claude account, like Gmail and "
        "Google Calendar. Your other AI accounts work with your files through their own agent "
        "(Codex for ChatGPT, Antigravity for Gemini, OpenCode for a key). It asks before "
        "deleting, overwriting or sending anything.",
        "say": [
            "How many files are in my Downloads?",
            "What's on my calendar tomorrow?",
            "Move the PDFs from Downloads into a folder called Taxes",
        ],
        "steps": ["Permissions → Work with your files.", "Permissions → Connected services."],
        "where": {"page": "permissions", "label": "Permissions"},
        "needs": "tools",
        "setting": "claude.allow_files",
        "tips": ["Limit it to some folders under “Folders Claude may use”."],
    },
    {
        "id": "background",
        "section": "claude",
        "title": "Long work in the background",
        "icon": "refresh",
        "line": "It keeps working on a big task while you ask other things.",
        "what": "When something takes more than a minute (what fills your disk, sorting a "
        "folder), Abdoh goes on with it in the background and listens to you again. A strip "
        "above the chat shows it with Stop; Abdoh tells you when it's done.",
        "say": [
            "Find out what fills my SSD",
            "How's the analysis going?",
            "Stop the analysis",
        ],
        "steps": ["Just ask; long work moves to the background by itself."],
        "where": {"page": "settings", "label": "Settings → Advanced"},
        "needs": "claude",
        "tips": ["Up to 5 things at once, each for up to 30 minutes."],
    },
    {
        "id": "watch-for",
        "section": "claude",
        "title": "Keep an eye on something",
        "icon": "eye",
        "line": "“Tell me when Anna replies”: it checks and tells you once.",
        "what": "Abdoh checks every so often by itself (in your mail, your calendar or on the "
        "web) and speaks up, and tells your phone, when the answer turns to yes. Up to 10 at "
        "once, listed above the chat.",
        "say": [
            "Tell me when Anna replies",
            "Tell me when the RTX 5070 is under 500 euros, check every 6 hours",
            "What are you keeping an eye on?",
            "Stop watching the GPU price",
        ],
        "steps": ["Just ask."],
        "where": {"page": "home", "label": "Home"},
        "needs": "claude",
        "tips": ["Each check uses a little of your AI plan; choose how often."],
    },
    {
        "id": "chat-cards",
        "section": "claude",
        "title": "Tables, charts and emails in the chat",
        "icon": "chat",
        "line": "What's easier seen than heard shows under the answer.",
        "what": "Tables, steps, code, math, drawings and charts show in the home page's chat. "
        "“Show me that email” shows an email as it looks, with its attachments; pictures from "
        "the web stay off until you press Show pictures.",
        "say": [
            "Compare the three laptops in a table",
            "Chart my disk space by folder",
            "Show me the email from TAP",
        ],
        "steps": ["Just ask."],
        "where": {"page": "home", "label": "Home"},
        "needs": "claude",
        "tips": ["In a role with a board, they go on the board instead."],
    },
    {
        "id": "wake-up",
        "section": "do",
        "title": "Wake-up calls",
        "icon": "clock",
        "line": "Abdoh calls until you're really up, then starts your day.",
        "what": "Abdoh rings, calls your name, plays your music or sings to you, a little louder "
        "each time, until you say you're up. Your phone rings too. Then it does what you chose: "
        "the weather and your day, a mode, anything you can ask for. Good for pills and flights "
        "too: “and don't let go”.",
        "say": [
            "Wake me up at 7 every weekday",
            "Wake me up at 7 with loud jazz",
            "From now on wake me up by singing",
            "Call me at 3 until I pick up",
            "Remind me to take my pills at 9, and don't let go",
            "Don't wake me up tomorrow",
            "Cancel my wake-up call",
        ],
        "steps": [
            "Say when, or press Wake-up at the top of Home.",
            "Choose how it wakes you, and what it does once you're up.",
        ],
        "where": {"page": "home", "label": "Home → Wake-up"},
        "needs": "",
        "tips": [
            "The computer has to be on: Abdoh offers to keep it awake.",
            "It isn't made for emergencies: don't rely on it alone.",
        ],
    },
    {
        "id": "speaks-up",
        "section": "claude",
        "title": "Before events, and a brief of the day",
        "icon": "calendar",
        "line": "It tells you before a meeting, and briefs you in the morning.",
        "what": "Abdoh speaks up by itself a few minutes before an event in your calendar, and "
        "your phone gets it too. With a brief of the day on, the first time you talk to it in "
        "the morning it tells you about today's events, reminders and new mail.",
        "say": ["What's my day?", "Remind me on the 17th of December to call my sister"],
        "steps": ["Settings → Email and calendar: Tell me before events, Brief of the day."],
        "where": {"page": "settings", "label": "Settings → Email and calendar"},
        "needs": "claude",
        "tips": ["Reminders set here also come to your phone."],
    },
    # ----- screen -----
    {
        "id": "look",
        "section": "screen",
        "title": "Look at my screen",
        "icon": "eye",
        "line": "“What does this error mean?”: Claude looks at the screen you're using.",
        "what": "When what you say is about your screen, Claude asks to see it and Abdoh sends a "
        "picture of the screen with the window in front. It also translates and summarizes "
        "what's on screen.",
        "say": [
            "What does this error mean?",
            "Read this to me",
            "Translate my screen to Arabic",
            "Summarize my screen",
        ],
        "steps": ["Ask about what you see."],
        "where": {"page": "permissions", "label": "Permissions → Look at your screen when you ask"},
        "needs": "claude",
        "setting": "claude.allow_screen",
        "tips": ["Abdoh always says when it looks."],
    },
    {
        "id": "watch",
        "section": "screen",
        "title": "Watch me while I work",
        "icon": "eye",
        "line": "Abdoh watches your screen as you work: it tells you about mistakes, and gives tips if you want.",
        "what": "Ask Abdoh to watch you do something. It says it's watching, looks whenever your "
        "screen changes, stays quiet while you do fine and tells you when you make a mistake, are "
        "about to, or get stuck. Ask for suggestions too (“watch while I shop and give me "
        "suggestions”) and it also speaks up when it sees a better choice or a useful tip; when you "
        "don't say, it picks what suits the task. Meanwhile just talk, no wake word: ask about "
        "what's on screen, or say “stop suggesting for now”. “Stop looking at the screen” ends it "
        "all.",
        "say": [
            "Watch me fill in this form and tell me if I get anything wrong",
            "Watch while I shop and give me suggestions",
            "Is this one better than the last one?",
            "Stop suggesting for now",
            "Okay, you can stop looking at the screen",
        ],
        "steps": [
            "Ask Abdoh to watch you (“watch me do this and tell me if I'm wrong”, or “… and give "
            "me suggestions”).",
            "Work as usual; talk to it any time, about anything on screen.",
            "Say “stop watching” (or press ✕ on the red chip) to end it.",
        ],
        "where": {"page": "settings", "label": "Settings → Conversation → Watching your screen"},
        "needs": "claude",
        "setting": "claude.allow_screen",
        "tips": [
            "“You can suggest things too” or “just tell me about mistakes” changes it mid-watch.",
            "Each look uses a little of your plan; a still screen costs nothing.",
            "It ends by itself after 20 quiet minutes.",
        ],
    },
    {
        "id": "draw",
        "section": "screen",
        "title": "Draw on your screen",
        "icon": "sparkles",
        "line": "Abdoh points, circles and draws arrows right on your screen to show you where to click.",
        "what": "When your AI looks at your screen, it can fly a glowing pointer to a button, "
        "circle or box things, draw arrows, underline text, number steps and leave short notes "
        "on any of your monitors. Clicks go straight through the marks, and they stay out of "
        "screenshots. Click where it points to move to the next step; press Esc twice to clear.",
        "say": [
            "Where do I change the language here?",
            "Show me how to make a pivot table",
            "Which one should I pick?",
        ],
        "steps": [
            "Ask where something is or ask Abdoh to teach you on screen.",
            "Click where the glowing pointer lands to see the next step.",
            "Press Esc twice to clear the marks.",
        ],
        "where": {"page": "settings", "label": "Settings → Conversation → Draw on your screen"},
        "needs": "claude",
        "setting": "draw_on_screen",
        "tips": [
            "Press Show me in Settings to preview the marks.",
            "Pick your ink colour and how long marks stay in Settings → Conversation → Ink.",
        ],
    },
    {
        "id": "control",
        "section": "screen",
        "title": "Use my mouse and keyboard",
        "icon": "monitor",
        "line": "Turn on Control Mode (or ask while watching) so any AI clicks, types and scrolls for you.",
        "what": "Say “control my laptop” or click Control in the header to turn on hands-free "
        "Control Mode: no wake word needed, follows whichever monitor you use, sends your screen "
        "immediately on Turn 1, and finishes fast without cluttering the chat. Also works while "
        "Abdoh is watching your screen. Touch your mouse or keyboard to interrupt a step, or "
        "press Esc twice / say “stop controlling” to exit. Always asks you first before anything "
        "that sends, deletes, pays or installs.",
        "say": [
            "Control my laptop",
            "Write a shopping list in Notepad",
            "Turn on dark mode in this app",
            "Stop controlling",
        ],
        "steps": [
            "Say “control my laptop” or press Control in the header (or ask while Watch Mode is on).",
            "Just talk directly: tell Abdoh what to click, type or scroll.",
            "Move your mouse to take over a step, or say “stop controlling” / press Esc twice to exit.",
        ],
        "where": {"page": "permissions", "label": "Permissions → Use your mouse and keyboard"},
        "needs": "claude",
        "setting": "claude.allow_control",
        "tips": [
            "Needs “Look at your screen” turned on in Permissions.",
            "Works with any AI account that can see pictures.",
            "Windows blocks input into Administrator windows.",
        ],
    },
    # ----- roles -----
    {
        "id": "roles",
        "section": "roles",
        "title": "Act as",
        "icon": "role",
        "line": "A German teacher, a math tutor, a chef: Abdoh plays the role.",
        "what": "Give Abdoh a role with its own instructions, speed and answer length. It stays "
        "in the role until you say to stop, in any words. Lamps can set the mood.",
        "say": ["Act as my German teacher", "Act as a friendly chef", "You can stop acting now"],
        "steps": ["Act as → Suggestions or New role.", "Say “act as my …”."],
        "where": {"page": "roles", "label": "Act as"},
        "needs": "claude",
        "tips": ["You can also just say “act as a pirate”, no role needed."],
    },
    {
        "id": "board",
        "section": "roles",
        "title": "Lessons on the board",
        "icon": "board",
        "line": "A role explains with code, math, diagrams and pictures, and listens without the wake word.",
        "what": "With the window open, a teaching role writes on the board: steps, equations, "
        "code, state machines and charts, photos and drawings. During the lesson just talk, no "
        "“Hey Abdoh”. “Save the board” keeps it as a PDF.",
        "say": ["Show me on the board how binary search works", "Save the board"],
        "steps": [
            "Start a role with the board on.",
            "Keep the window open.",
            "Ask; just talk to go on.",
        ],
        "where": {"page": "roles", "label": "Act as → the board"},
        "needs": "claude",
        "setting": "lesson_listen_seconds",
        "tips": ["AI pictures on the board need an OpenRouter key."],
    },
    # ----- modes and lamps -----
    {
        "id": "modes",
        "section": "home",
        "title": "Modes",
        "icon": "layers",
        "line": "“Movie mode”: screens, volume, theme, apps and lamps at once. “Back to normal” undoes it.",
        "what": "A mode switches several things together and puts them back afterwards: which "
        "screens are on, brightness, volume, the speakers, dark mode, night light, apps to open, "
        "a role and the lamps. Start one by its phrase, at a time of day, or from the window.",
        "say": ["Movie mode", "Work mode", "Back to normal", "Which mode is on?"],
        "steps": ["Modes → Templates or New mode.", "Say its phrase."],
        "where": {"page": "modes", "label": "Modes"},
        "tips": [],
        "try": "Which mode is on?",
    },
    {
        "id": "lamps",
        "section": "home",
        "title": "Smart lamps",
        "icon": "lamp",
        "line": "WiZ lamps on your Wi-Fi: on, off, dim, colours, whites and scenes.",
        "what": "Abdoh switches WiZ lamps directly on your network, no cloud: brightness, warm or "
        "cool whites, any colour, and WiZ scenes like ocean, party or fireplace, fast or slow.",
        "say": [
            "Lights off",
            "Desk lamp blue",
            "Lights party fast",
            "Dim the lights to 30 percent",
        ],
        "steps": [
            "Set the lamps up in the WiZ app.",
            "Settings → Lamps → Find lamps, and name them.",
        ],
        "where": {"page": "lamps", "label": "Lamps"},
        "needs": "lamps",
        "tips": ["Newer lamps: allow all controls in the WiZ app (Settings → Security)."],
    },
    # ----- pages of your own -----
    {
        "id": "pages",
        "section": "pages",
        "title": "My pages",
        "icon": "list",
        "line": "Say what you want to keep, and Abdoh makes a page of it.",
        "what": "A to-do list, goals, habits, a budget, a trip, a little app: ask for it, and "
        "the page is written while you watch. It has lists, tables, boards, charts, calendars, "
        "countdowns and more, in the look you like. Abdoh knows your pages in every "
        "conversation, and changes them when you ask.",
        "say": [
            "Make me a page for my goals this year",
            "Add milk to my shopping list",
            "What's still open on my to-do page?",
            "I read two more books",
            "Put my news on Home",
        ],
        "steps": [
            "Open My pages and say or type what the page should be, or take a ready-made one."
        ],
        "where": {"page": "pages", "label": "My pages"},
        "tips": [
            "Click anything on a page to change it. Ctrl+Z takes it back.",
            "A private page isn't read by your AI.",
            "A page, or one part of it, can be a card on Home: it's in its menu.",
            "To-dos take dates as you type: “call Sam @tomorrow 9 !high every week”.",
        ],
    },
    {
        "id": "pages_change",
        "section": "pages",
        "title": "Abdoh and your pages",
        "icon": "sparkles",
        "line": "Your AI reads and changes your pages, and reminds you of what's due on them.",
        "what": "A page that fits what you say goes along with your message, so Abdoh can talk "
        "about it, tick things off, count a goal up or write something new. A to-do with a time "
        "reminds you. A part can answer a question again and again: the weather, your mail, the "
        "news. Everything has Undo and earlier versions.",
        "say": [
            "I'm done with the invoice",
            "Make my trip page prettier",
            "Put the weather of every morning on my page",
        ],
        "steps": ["Talk about what's on a page, or open it and use the box at the bottom."],
        "where": {"page": "permissions", "label": "Permissions"},
        "setting": "claude.allow_pages",
        "needs": "claude",
        "tips": ["With the switch off, your pages stay yours alone."],
    },
    # ----- memory -----
    {
        "id": "memory",
        "section": "memory",
        "title": "Memory",
        "icon": "memory",
        "line": "Tell Abdoh things about you; it remembers them across conversations.",
        "what": "“My sister is called Lina”, “remember that I start work at 9”. Abdoh keeps short "
        "facts about you, and lessons about what works on this computer. See, change or forget "
        "them on the Memory page.",
        "say": [
            "Remember that I like jazz",
            "What do you know about me?",
            "Forget that I like jazz",
        ],
        "steps": ["Tell it, or add it on the Memory page."],
        "where": {"page": "memory", "label": "Memory"},
        "setting": "memory",
        "tips": ["It stays on this computer and goes to Claude with your requests."],
    },
    {
        "id": "recall",
        "section": "memory",
        "title": "Your earlier conversations",
        "icon": "calendar",
        "line": "“What did we talk about yesterday?”: Abdoh finds it.",
        "what": "Today's chat stays until the next morning, also when you quit Abdoh. What you "
        "said and what Abdoh answered is kept word for word for a week, as text on this computer, "
        "and when a day is over the AI writes a summary of it, kept for a year. Ask about an "
        "earlier conversation and Abdoh answers from them.",
        "say": [
            "What was that recipe you told me on Monday?",
            "Yesterday we talked about my lamps, what did we decide?",
            "What was the price of that flight we looked at last month?",
        ],
        "steps": ["Just ask about it."],
        "where": {"page": "memory", "label": "Memory → Conversations"},
        "needs": "claude",
        "setting": "keep_conversations",
        "tips": [
            "Every day with its headline is on the Memory page: open one, search them, or "
            "delete a day or everything.",
            "There you also choose how long the words and the summaries are kept.",
        ],
    },
    {
        "id": "self-edit",
        "section": "memory",
        "title": "Abdoh changes its own settings and commands",
        "icon": "pencil",
        "line": "“Talk faster”, “switch to dark mode”, “add Spotify to work mode”: done.",
        "what": "Ask Abdoh to change its own settings (voice speed, theme, languages, wake-word "
        "media pausing, proactive Codoh alerts, and more) or to create and edit your commands, "
        "modes and roles. Security-sensitive permissions always ask you to confirm first, and "
        "“undo that” puts command/mode/role edits back.",
        "say": [
            "Talk a bit faster",
            "Switch to dark mode",
            "Add Spotify to work mode",
            "Make the German teacher speak slower",
            "Undo that",
        ],
        "steps": ["Just ask, from your laptop or your phone."],
        "where": {
            "page": "permissions",
            "label": "Permissions → Change its own commands, modes, roles and settings",
        },
        "needs": "claude",
        "setting": "claude.allow_self_edit",
        "tips": [
            "API keys stay private in Settings → AI and can never be read or changed by voice."
        ],
    },
    {
        "id": "your-look",
        "section": "memory",
        "title": "Your look",
        "icon": "layers",
        "line": "Other colours, or your own, rounder or square corners, and bigger text.",
        "what": "Customize in the sidebar opens a bar under the window. Its Look has seven looks, each "
        "for light and dark, and a colour of your own that Abdoh makes a whole look of. The window "
        "changes while you try them, Undo takes a change back, and your phone wears the same "
        "colours. Text stays easy to read in every one.",
        "say": [
            "Make yourself ocean blue",
            "Use the twilight look",
            "Bigger text, please",
            "Round corners",
            "Reset the look",
        ],
        "steps": [
            "Press Customize at the bottom of the sidebar (or Ctrl+Shift+E).",
            "Press Look, then pick one, or Your own and a colour.",
            "Press Done.",
        ],
        "where": {"page": "home", "label": "Customize, in the sidebar"},
        "tips": [
            "Ctrl + and Ctrl − change the text size too, and Ctrl 0 is the usual one.",
            "The text size on your phone stays the phone's own.",
        ],
    },
    {
        "id": "home-cards",
        "section": "memory",
        "title": "Cards on Home",
        "icon": "board",
        "line": "Your timers, music, lamps, modes and more beside the conversation.",
        "what": "Small cards for what you use every day: the clock, timers and reminders, "
        "music and volume, your lamps, your modes, your commands, the next wake-up call, a note, "
        "and your own pages. None is there until you add one. They stand beside the conversation or above it, "
        "and in the order you drag them to.",
        "say": [
            "Put the timers card on Home",
            "Show the music card on Home",
            "Put the cards above the conversation",
            "Take the lamps card away",
            "Undo that",
        ],
        "steps": [
            "Press Customize at the bottom of the sidebar (or Ctrl+Shift+E), then Cards.",
            "Tap a card to add it, then drag it where you want it.",
            "Press Done.",
        ],
        "where": {"page": "home", "label": "Customize → Cards"},
        "tips": ["The music card works whatever is playing on your computer."],
    },
    {
        "id": "undo-delete",
        "section": "abdoh",
        "title": "Undo after deleting",
        "icon": "refresh",
        "line": "Deleted the wrong thing? One click brings it back.",
        "what": "After you delete a command, mode, role, memory or day here, Undo brings it back as it "
        "was. Codoh keeps deleted chats for two weeks (its Settings, General, Recently deleted).",
        "say": ["Undo that"],
        "steps": ["Delete something on its page.", "Press Undo in the line at the bottom."],
        "where": {"page": "commands", "label": "Commands, Modes, Act as and Memory"},
        "tips": ["What Abdoh changed for you by voice goes back with “undo that”."],
    },
    {
        "id": "describe",
        "section": "abdoh",
        "title": "Describe it, Abdoh fills it in",
        "icon": "sparkles",
        "line": "Commands and modes from your own words. You only press Save.",
        "what": "Say what a command or a mode should do, and its editor is filled in for you to look "
        "over. A command can also end with a question, like what's on your calendar today, and Abdoh "
        "answers it each time.",
        "say": ["Make a command: when I say work time, open Slack and set the volume to 30"],
        "steps": [
            "On Commands or Modes, press New.",
            "Write what it should do, and press Fill in.",
            "Look it over and press Save.",
        ],
        "where": {"page": "commands", "label": "Commands → New"},
        "tips": ["Open a command that's there and say what should change."],
    },
    {
        "id": "message-buttons",
        "section": "abdoh",
        "title": "Buttons on messages",
        "icon": "say",
        "line": "Copy, ask again, edit, hear it again, or make it a command.",
        "what": "Point at a message in the conversation and its buttons show up beside it. What you ask "
        "often becomes a command from there. On the phone, hold a message.",
        "say": [],
        "steps": [
            "Point at a message on Home, or press Tab to reach it.",
            "Press the lightning to make what you said a command, then Fill in.",
        ],
        "where": {"page": "home", "label": "Home"},
        "tips": ["Say it again works with voice replies off too."],
    },
    {
        "id": "find-anywhere",
        "section": "abdoh",
        "title": "Search on every page",
        "icon": "search",
        "line": "Ctrl+F in the conversation, and a search over every long list.",
        "what": "Long lists have a search on top. On Memory, searching your days shows what was said, and "
        "a click opens the day right there. Ctrl+F on Home finds words in today's conversation.",
        "say": [],
        "steps": [
            "Press Ctrl+F on Home and type a word.",
            "Enter goes to the next one, Esc closes it.",
        ],
        "where": {"page": "home", "label": "Home"},
        "tips": ["On the phone: Menu → Search the conversation."],
    },
    {
        "id": "own-keys",
        "section": "abdoh",
        "title": "Keys for your commands and modes",
        "icon": "keyboard",
        "line": "Ctrl+Alt+W for work, in any app.",
        "what": "Give a command or a mode keys of its own. They work in every app, also while Abdoh's "
        "window is closed. The keys of the mode that's on switch it off again.",
        "say": ["Put Work mode on Ctrl+Alt+W"],
        "steps": [
            "Open a command or a mode.",
            "At Keys, press Set keys and then the keys you want.",
            "Press Save.",
        ],
        "where": {"page": "modes", "label": "Modes"},
        "tips": ["All of them are listed in Settings → Shortcuts."],
    },
    {
        "id": "starts",
        "section": "abdoh",
        "title": "Commands and modes that start by themselves",
        "icon": "bolt",
        "line": "Work mode when VS Code opens, movie mode when the TV is connected.",
        "what": "A command or a mode can start at a time, when an app opens, or when a screen, "
        "headphones or a speaker are connected or gone. A mode can go off again when its app closes. "
        "A small note says what started and why, with Not today and Turn off. In a call and while the "
        "computer is locked, it waits.",
        "say": [
            "Switch to work mode when I open VS Code",
            "Run good morning on weekdays at 7:30",
            "What starts by itself?",
        ],
        "steps": [
            "Open a command or a mode.",
            "At Starts by itself, press Add and choose when.",
            "Press Save.",
        ],
        "where": {"page": "modes", "label": "Modes"},
        "tips": ["The phone's controls have the list, with a switch for each."],
    },
    {
        "id": "ctrl-k",
        "section": "abdoh",
        "title": "Find anything with Ctrl+K",
        "icon": "keyboard",
        "line": "Pages, commands, modes, lamps, settings: a few letters and Enter.",
        "what": "Enter runs a command, switches a mode or a lamp, or shows a setting. The last line "
        "asks Abdoh what you typed.",
        "say": ["Change the shortcut for search to Ctrl+P"],
        "steps": ["Press Ctrl+K in Abdoh's window.", "Type a few letters.", "Press Enter."],
        "where": {"page": "home", "label": "Ctrl+K, on every page"},
        "tips": ["Codoh has the same, for chats and files."],
    },
    {
        "id": "shortcuts",
        "section": "abdoh",
        "title": "Your shortcuts",
        "icon": "keyboard",
        "line": "Every key in one list. Change one by pressing the new keys.",
        "what": "The list has every shortcut of the window, and the hotkey to talk from any app. New "
        "keys work at once. When they're taken, Abdoh says by what and asks. ↺ brings the usual "
        "ones back.",
        "say": [
            "Change your hotkey to Ctrl+Alt+J",
            "What's the shortcut for bigger text?",
            "In Codoh, change the shortcut for the terminal to Ctrl+J",
        ],
        "steps": ["Press Ctrl+/.", "Press Change, then the new keys."],
        "where": {"page": "settings", "label": "Settings → Shortcuts"},
        "tips": ["Codoh has the same list, also with Ctrl+/."],
    },
    {
        "id": "quiet-hours",
        "section": "abdoh",
        "title": "Quiet hours",
        "icon": "wake",
        "line": "Routine news waits until you want it. You pick the times.",
        "what": "What your routines find in your quiet hours comes as one summary afterwards. Urgent "
        "news still comes through, and timers, reminders and wake-up calls ring.",
        "say": [
            "Quiet hours from 11 to 8",
            "Quiet from 9 to 5",
            "Turn off quiet hours",
        ],
        "steps": ["In Settings, General, switch Quiet hours on.", "Pick from when to when."],
        "where": {"page": "settings", "label": "Settings → General"},
        "tips": ["Switching them off keeps your times."],
    },
    {
        "id": "quick-box",
        "section": "abdoh",
        "title": "Type to Abdoh from any app",
        "icon": "keyboard",
        "line": "A small box over whatever you're doing. Type, read the answer, Esc.",
        "what": "Your app has the keyboard again as soon as you press Enter, so “close this window” or "
        "“what's this on my screen?” mean that app. The answer appears in the box as it's written.",
        "say": ["Set the keys for the quick box to Ctrl+Shift+Space"],
        "steps": [
            "In Settings, Shortcuts, press “Use Ctrl+Shift+Space” or choose your own keys.",
            "Press them in any app, type, and press Enter.",
            "Esc closes it.",
        ],
        "where": {"page": "settings", "label": "Settings → Shortcuts"},
        "tips": ["“Type to Abdoh” is in the menu of Abdoh's icon beside the clock too."],
    },
    {
        "id": "backup",
        "section": "abdoh",
        "title": "Backup",
        "icon": "file",
        "line": "Everything you set up, in one file.",
        "what": "Settings, commands, modes, roles, your layout, shortcuts and routines go into one "
        "file, for another computer or just in case. Your memory only when you tick it; keys and "
        "sign-ins never. Loading shows what's in a file first, and Undo takes it back.",
        "say": ["How do I move my settings to another computer?"],
        "steps": ["Open Settings, General.", "Press Save… or Load… beside Backup."],
        "where": {"page": "settings", "label": "Settings → General → Backup"},
        "tips": ["Codoh has its own backup, in its Settings, General."],
    },
    {
        "id": "find-setting",
        "section": "abdoh",
        "title": "Search in Settings",
        "icon": "search",
        "line": "Type a word, and go straight to the setting.",
        "what": "The search on top of Settings finds every setting by its name, by what it does, or by "
        'another word for it ("headset" finds the microphone).',
        "say": ["Where can I change the voice speed?"],
        "steps": [
            "Open Settings and press Ctrl+F, or click the search.",
            "Type a word; ↑↓ to choose, Enter to go there.",
        ],
        "where": {"page": "settings", "label": "Settings, on top"},
        "tips": ["Codoh's settings have the same search, across all of its tabs."],
    },
    {
        "id": "layout",
        "section": "memory",
        "title": "Your layout",
        "icon": "layers",
        "line": "Drag pages and cards where you want them, name them, and hide what you don't need.",
        "what": "Press Customize and the window stays as it is, with a dashed line around everything "
        "you can change: the pages in the sidebar, the page's name, its cards and your lists. Drag "
        "one where you want it, click its name to give it your own, hide it with the eye. Every "
        "change is saved at once, and Undo and Reset take it back. What you hide still works: by "
        "voice, from the Catalog, and with “Show” at the bottom of its page. Or just ask.",
        "say": [
            "Put Modes above Browser",
            "Hide the Lamps page",
            "Call the Modes page Scenes",
            "What have I hidden?",
            "Open on Connectors",
            "Reset the sidebar",
        ],
        "steps": [
            "Open the page you want to change and press Customize (in the sidebar, or on the page).",
            "Drag what has a dashed line, click a name to change it, or press its eye to hide it.",
            "Press Done.",
        ],
        "where": {"page": "home", "label": "Customize, in the sidebar"},
        "tips": [
            "Home and Settings always stay in the sidebar.",
            "Your suggestions in an empty chat can be your own words: Customize on Home.",
            "Pages in the bar says which page Abdoh opens on.",
            "On your phone, the Controls have a layout of their own.",
        ],
    },
    # ----- Codoh -----
    {
        "id": "codoh",
        "section": "codoh",
        "title": "Codoh, your separate coding app",
        "icon": "code",
        "line": "Open a folder and code with Claude, ChatGPT (Codex), Gemini (Antigravity) or OpenRouter.",
        "what": "Codoh is an optional, separate coding app (run it with python -m codoh; its own "
        "phone app is on port 8443) that Abdoh connects to when it's running. A full coding "
        "workspace for any folder on your own plans: models read, search, "
        "edit and run commands with clear tool cards, inline diffs, and approvals before risky "
        "steps. Switch models with the model chip, point at files and folders with @, and Abdoh "
        "proactively speaks up when Codoh finishes or needs your OK while you are in another app. "
        "New chats are named by AI from what you asked.",
        "say": [
            "Abdoh, open Codoh",
            "Make a new chat in my portfolio folder and tell Codoh to add a dark mode",
            "Tell Codoh to run the tests too",
            "Yes, allow it",
            "Give Codoh full access and switch it to Opus with high effort",
            "Turn off Codoh's spoken notices",
            "Codoh quiet from 10 to 7",
            "What is Codoh doing?",
        ],
        "steps": [
            "Open the Codoh app (it has its own installer) and pick a project folder.",
            "Ask it to build, fix, review or test your code.",
            "Allow or deny risky edits and commands as they appear.",
        ],
        "where": {"page": "settings", "label": "Settings"},
        "needs": "tools",
        "tips": [
            "“Ask first” asks before every change; “Auto-edit” only before commands; “Plan only” changes nothing.",
            "Codoh says out loud when it's done or needs your OK, and hears what you answer: just "
            "say “yes, allow it” or “now add tests”, without its window or a call.",
            "Ask Abdoh “what is Codoh doing?” or “what's left?” any time, even from your phone.",
            "Abdoh can change a chat's model, mode or effort, open, rename or mute a chat, and change "
            "Codoh's own settings: just say it.",
            "Removing a project deletes its chats after asking; the folder and its files stay.",
        ],
    },
    {
        "id": "codoh-cloud",
        "section": "codoh",
        "title": "Codoh in the cloud",
        "icon": "globe",
        "line": "A chat's task runs in the cloud, on a branch, even with your computer off.",
        "what": "Set a chat to run in the cloud (the place pill under the message box, or ask "
        "Abdoh) and Claude Code or Codex works on a branch there, with the chat's model, effort "
        "and mode. Bring back puts its changes into your folder. Stop stops it there when the "
        "agent allows that; when it doesn't, Codoh shows where to stop it.",
        "say": [
            "Run this Codoh chat in the cloud",
            "Bring back the cloud's changes",
            "Make a cloud chat in my app folder and have it fix the tests",
        ],
        "steps": [
            "In a Codoh chat, pick Cloud on the place pill.",
            "Send the task: the card shows its progress and a link to its page.",
            "When it's done, press Bring back.",
        ],
        "where": {"page": "settings", "label": "Settings"},
        "needs": "tools",
        "tips": ["Follow-ups in the same cloud task keep the settings it started with."],
    },
    {
        "id": "codoh-customize",
        "section": "codoh",
        "title": "Change how Codoh looks",
        "icon": "pencil",
        "line": "Ask your AI to hide, rename or move things, or add a button: each change can be switched off.",
        "what": "In Codoh's Settings, Customize, say what you'd like different and your own AI "
        "makes it in a chat: a mod. It shows as soon as the reply is done. Each mod can be "
        "switched off, renamed or deleted, and a mod that breaks is switched off by itself. "
        "Only what you see and touch changes: how Codoh works inside is part of the app.",
        "say": ["Tell Codoh to hide the Run chip", "Ask Codoh to add a Fork button to its top bar"],
        "steps": [
            "Open Codoh's Settings, then Customize.",
            "Say what you want and press Change it.",
            "Switch a change off there any time, or ask to change it again.",
        ],
        "where": {"page": "settings", "label": "Settings"},
        "needs": "tools",
        "tips": [
            "Hold Shift while Codoh opens (or use the tray's Open without mods) to start "
            "without your changes."
        ],
    },
    {
        "id": "codoh-talk",
        "section": "codoh",
        "title": "Talk to Codoh while it works",
        "icon": "chat",
        "line": "Add to the task, ask on the side or send after: your message never waits in the dark.",
        "what": "Write while Codoh works and it reacts at once: 👀 when the agent takes it into "
        "the running task, 💬 when it answers a quick question on the side without disturbing "
        "the agent, 🕒 when it keeps it for after this reply, 👍 for a plain “ok”. Auto picks "
        "for you; you can always pick yourself, move a message later, or stop and send.",
        "say": ["Tell Codoh to run the linter too", "What is Codoh doing?"],
        "steps": [
            "While Codoh works, type in the composer: the chips above it pick where it goes.",
            "Ctrl+Enter adds it to the task now; Alt+Enter keeps it for after.",
            "Tap “Change” under a message to move it, or “Tell the agent too” on a side answer.",
        ],
        "where": {"page": "settings", "label": "Settings"},
        "needs": "tools",
        "tips": [
            "A message written while an approval waits goes with your Allow or Deny.",
            "Stop keeps what's queued: Send next or Clear it. Queued messages can be edited, "
            "reordered or sent now.",
        ],
    },
    {
        "id": "codoh-git",
        "section": "codoh",
        "title": "Source control and history in Codoh",
        "icon": "branch",
        "line": "Stage, commit with an AI message, push and pull, and see the commit graph.",
        "what": "The Changes tab is a full source control panel: stage, unstage or discard files "
        "and single hunks (with Undo), write the commit message with ✨, commit and push, pull, "
        "fetch and switch or create branches. History shows the commit graph with branches and "
        "tags; click a commit for its message, files and diffs.",
        "say": [],
        "steps": [
            "Open a chat in Codoh, then the Changes tab in the right pane.",
            "Stage what should go in, press ✨ for a message, then Commit or Commit & Push.",
            "Open History to see the graph; search by message, author or hash.",
        ],
        "where": {"page": "settings", "label": "Settings"},
        "needs": "tools",
        "tips": [
            "Codoh never force-pushes or hard-resets; pull follows your repo's own setting.",
            "When a push is refused because the remote moved on, “Pull, then push” fixes it.",
        ],
    },
    {
        "id": "codoh-agents",
        "section": "codoh",
        "title": "Multi-agent parallel & chained workflows",
        "icon": "layers",
        "line": "Run two or more agents side by side or in stages: plan, verify, combine and implement.",
        "what": "Just describe how you want models to collaborate — different models or multiple "
        "instances of the same model — like “use Opus for the backend and GPT for the frontend, "
        "then combine them with Sonnet” or “plan with Opus, verify with Gemini, then implement "
        "with Sonnet”. Watch parallel agents live side-by-side or in tabs with real-time status.",
        "say": [
            "Use Opus for the backend and GPT for the frontend, then combine with Sonnet",
            "Plan with Opus, verify with GPT, then implement with Sonnet",
            "Have two Sonnet agents work in parallel: one on auth and one on billing",
        ],
        "steps": [
            "Describe the agents and their tasks in one message in Codoh.",
            "Review or tweak the plan card (models, tasks, parallel vs sequential), then click Run.",
            "Toggle Side-by-side or Tabs on the live stage board to watch every agent at once.",
        ],
        "where": {"page": "settings", "label": "Settings"},
        "needs": "tools",
        "tips": [
            "In Codoh, check “Next time, run steps without asking” to start multi-agent runs immediately.",
            "You can also let two or three models discuss a design until they reach AGREED.",
        ],
    },
    {
        "id": "codoh-workspace",
        "section": "codoh",
        "title": "Files, terminal, panes, links and voice in Codoh",
        "icon": "folder",
        "line": "Folder tree, terminal, resizable panes, file:line links, Markdown documents and voice.",
        "what": "Browse and filter your project's folder tree, click short file:line links anywhere "
        "to preview the exact line in place or open it in VS Code, and run commands directly in the "
        "built-in project terminal. Markdown files open as documents with an outline, photos as "
        "pictures you can zoom. Select part of a file to add it to your message. Drag any pane's "
        "border to resize it, hide the chats list with Ctrl+B, dictate prompts with the mic "
        "button, and attach or paste files and images.",
        "say": [],
        "steps": [
            "Click Files or Terminal in the Codoh header to open the file tree or bottom terminal.",
            "Click any short file:line chip to preview and highlight that line in place.",
            "Use the paperclip (or paste/drop) to attach files, or the mic button for speech-to-text.",
            "Type @ in the composer to point Codoh at a file or folder of the project.",
        ],
        "where": {"page": "settings", "label": "Settings"},
        "needs": "tools",
        "tips": [
            "Clicking + on a file in the tree or preview attaches it directly to your message.",
            "Selected words in a previewed file: Add to message, or Ctrl+L.",
            "Ctrl+B hides the chats list, Ctrl+` the terminal; Esc shrinks a full-window pane.",
        ],
    },
    # ----- Abdoh itself -----
    {
        "id": "logs",
        "section": "abdoh",
        "title": "Abdoh reads its own log",
        "icon": "log",
        "line": "“Why did you stop talking?”: Abdoh checks its log and explains.",
        "what": "Abdoh keeps a log of what it heard, did and why (today and yesterday). Ask what "
        "happened and Claude reads the log of that time, knowing how Abdoh should work, and "
        "explains. You can read it too, under Settings → Advanced → Log.",
        "say": [
            "Why did you stop talking just now?",
            "Did you hear me a minute ago?",
            "Check your logs, did anything go wrong today?",
        ],
        "steps": [
            "Ask about what happened.",
            "Or Settings → Advanced → Log → Ask Abdoh what happened.",
        ],
        "where": {
            "page": "settings",
            "label": "Settings → Advanced → Log",
            "anchor": "#advanced-card",
        },
        "needs": "claude",
        "setting": "claude.allow_logs",
        "tips": ["Keys and tokens are never in what it reads."],
    },
    {
        "id": "about",
        "section": "abdoh",
        "title": "It knows everything about itself",
        "icon": "info",
        "line": "“Which speech model do you use?”, “what can you do?”, “change my theme to dark”.",
        "what": "Abdoh knows its version, AI accounts, speech models, voices, theme, Codoh "
        "workspace, modes, commands, lamps and settings. Ask how anything works or ask it to "
        "change a setting directly, and browse this Catalog for examples.",
        "say": ["Which speech model do you use?", "What commands do I have?", "What can you do?"],
        "steps": ["Just ask."],
        "where": {"page": "catalog", "label": "Catalog"},
        "needs": "claude",
        "tips": [],
        "try": "What can you do?",
    },
    {
        "id": "appearance",
        "section": "abdoh",
        "title": "Theme and clean collapsible Settings",
        "icon": "monitor",
        "line": "Switch between Light, Dark, or Windows theme, with focused collapsible Settings cards.",
        "what": "Pick Same as Windows, Light, or Dark under Settings → General (or ask Abdoh by "
        "voice). The theme updates the desktop window, titlebar, and paired phone app live. "
        "Settings keeps AI and General open at the top while secondary sections stay neatly "
        "collapsed until you expand them.",
        "say": ["Switch to dark mode", "Use light theme for Abdoh"],
        "steps": ["Settings → General → Appearance."],
        "where": {"page": "settings", "label": "Settings → General"},
        "tips": ["Clicking any feature link in the Catalog automatically opens its Settings card."],
    },
    {
        "id": "models",
        "section": "abdoh",
        "title": "Choose the models",
        "icon": "chip",
        "line": "Other speech recognition models and voices, under Settings → Advanced.",
        "what": "Abdoh comes with the recommended models (Parakeet, natural voices). Under "
        "Advanced you can pick Whisper or Canary models for more languages or accuracy, and other "
        "voices; each says what it's good at and downloads with a progress bar.",
        "say": [],
        "steps": ["Settings → Advanced.", "Pick a model: it downloads, then switches."],
        "where": {"page": "settings", "label": "Settings → Advanced", "anchor": "#advanced-card"},
        "tips": ["“Back to recommended” undoes it and deletes downloads you don't use."],
    },
    {
        "id": "privacy",
        "section": "abdoh",
        "title": "What stays on this computer",
        "icon": "shield",
        "line": "Hearing, the wake word and voices run offline; only Claude's requests leave.",
        "what": "The wake word, speech recognition and the voices run on this computer. What you "
        "ask Claude goes to Claude (with your own plan). Memory, conversations and the log stay "
        "here; the log keeps two days. Permissions decide what Claude may do and see.",
        "say": [],
        "steps": ["Permissions: what Claude may do and see.", "Memory: what's remembered."],
        "where": {"page": "permissions", "label": "Permissions"},
        "tips": [],
    },
    {
        "id": "updates",
        "section": "abdoh",
        "title": "Updates and starting with Windows",
        "icon": "refresh",
        "line": "Abdoh checks for a new version once a day and can start when you sign in.",
        "what": "When a new version is out, Home shows a banner: Install now downloads it, "
        "installs it quietly and opens the new Abdoh. Abdoh can start in the tray when you sign "
        "in to Windows.",
        "say": [],
        "steps": ["Settings → General."],
        "where": {"page": "settings", "label": "Settings → General"},
        "setting": "check_updates",
        "tips": ["Run the first-start setup again from Settings → General."],
    },
    {
        "id": "phone",
        "section": "abdoh",
        "title": "Abdoh on your phone",
        "icon": "phone",
        "line": "Talk and type to Abdoh from your phone, at home or anywhere, and hear its answers there.",
        "what": "A home-screen app on your phone for the Abdoh on this computer: the conversation, "
        "a microphone button, a call (talk back and forth, hands-free, until you hang up), "
        "Abdoh's steps live, pictures of the screen, files both ways, the clipboard, the board "
        "and Codoh, and controls for music, volume, your modes, your commands, the lamps, your "
        "timers and locking the computer. Notifications while the app is closed, timers that "
        "ring on the phone, tapping and typing on the live screen, the phone's camera, and Siri "
        "and the share sheet. "
        "Tailscale (free) connects your phone and this computer privately; nothing is open to the "
        "internet, and only phones you pair can use it. Replies play on the phone; actions happen "
        "on the computer.",
        "say": [
            "Find my CV and send it to me",
            "Show me my screen",
            "Explain merge sort on the board",
            "Send me the board as a PDF",
            "Tell Codoh to run the tests too",
            "Set a timer for 10 minutes",
            "What am I looking at?",
        ],
        "steps": [
            "Settings → Phone: turn on “Use Abdoh from your phone”.",
            "Install Tailscale on this computer and your phone, signed in with the same account.",
            "Press Share, then Pair a phone, and scan the code with your phone's camera.",
            "iPhone: Share → Add to Home Screen, then open Abdoh from there.",
        ],
        "where": {"page": "settings", "label": "Settings → Phone"},
        "setting": "phone",
        "tips": [
            "The computer must be on and awake: plugged in, let it never sleep.",
            "Remove a phone in Settings → Phone, or “Unpair this phone” in its menu.",
            "“Speak replies” in the phone's menu: off, the answers are only shown.",
            "On a call, switch between Hands-free (with voice-band noise isolation) and Tap to talk for noisy public places.",
            "Menu → Camera during a call always sends what your phone camera sees — never falls back to the laptop screen.",
            "Swipe down from the top or tap × on any phone menu, controls or settings sheet to close it.",
            "The paperclip sends a photo or a file to the computer with your next message.",
            "Codoh has its own phone app (port 8443); Abdoh can still tell you what Codoh is doing.",
            "Menu → Notifications: answers, questions and timers come when the app is closed.",
            "Menu → Add to Siri: “Hey Siri, Ask Abdoh”, “Send to Abdoh”, and “Abdoh, look” for your phone screen.",
            "Tap and type on the screen: allow it in Permissions, then Control in the live view.",
            "Say “where is my phone?” or “ring my phone” on your laptop to find a paired phone.",
        ],
    },
    {
        "id": "find-phone",
        "section": "abdoh",
        "title": "Find my phone & look at phone screen",
        "icon": "phone",
        "line": "Ring or locate a paired phone from your laptop, or ask Abdoh about your phone screen.",
        "what": "Lost your phone around the house? Ask Abdoh to ring it or tell you where it was "
        "last seen. On iPhone, add the “Look at my screen” Shortcut (great on Back Tap) to ask "
        "Abdoh questions about whatever is currently on your phone screen.",
        "say": ["Where is my phone?", "Ring my phone"],
        "steps": [
            "Pair your phone in Settings → Phone.",
            "On iPhone, open Menu → Look at my screen to install the Shortcut.",
        ],
        "where": {"page": "settings", "label": "Settings → Phone"},
        "setting": "phone",
        "tips": ["You can forget a phone's last saved location anytime in Settings → Phone."],
    },
]

# Settings a feature can depend on: off when False, or a number that is off at 0.
NEEDS_TEXT = {
    "claude": "Connect an AI",
    "claude_code": "Needs Claude Code",
    "tools": "Needs Claude Code, or an AI's agent",
    "chatgpt": "Connect ChatGPT",
    "two_ais": "Connect a second AI",
    "openrouter": "Needs an OpenRouter key",
    "lamps": "Find your lamps",
}


def setting_value(cfg: Config, name: str):
    """A setting by its dotted name ("memory", "claude.allow_screen")."""
    target = cfg
    for part in name.split("."):
        target = getattr(target, part)
    return target


def _ready(cfg: Config) -> dict[str, bool]:
    """What's connected right now (cheap: files and settings only)."""
    from abdoh.claude.code import find_claude_code

    exe = None
    try:
        exe = find_claude_code(cfg.claude.code_path)
    except Exception:
        exe = None
    try:
        from abdoh.claude.chatgpt import Account

        chatgpt = Account.of(cfg).plan_usage
    except Exception:
        chatgpt = False
    try:
        from abdoh_core.ai.agents import agy_setup

        gemini = agy_setup.shared(cfg.app_dir).usable()
    except Exception:
        gemini = False
    try:
        from abdoh_core.ai.agents import codex_setup

        codex = chatgpt and codex_setup.shared(cfg.app_dir).exe() is not None
    except Exception:
        codex = False
    lamps = Path(cfg.app_dir / "lamps.json")
    ais = (exe, cfg.has_api_key, cfg.has_openrouter_key, chatgpt, gemini, cfg.has_gemini_key)
    return {
        "claude_code": bool(exe),
        # Files and the web: Claude Code's own tools, or an account's agent (claude/work.py).
        "tools": bool(exe) or codex or gemini or cfg.has_gemini_key or cfg.has_openrouter_key,
        "chatgpt": chatgpt,
        "openrouter": cfg.has_openrouter_key,
        "claude": cfg.claude.backend != "off" and any(ais),
        "lamps": lamps.exists() and lamps.stat().st_size > 4,
        "two_ais": sum(map(bool, ais)) > 1,
    }


def status(feature: dict, cfg: Config, ready: dict[str, bool]) -> dict:
    """{"state": "on" | "off" | "needs", "text": ...} for a feature right now."""
    need = feature.get("needs")
    if need and not ready.get(need, False):
        return {"state": "needs", "text": NEEDS_TEXT.get(need, "Needs setting up")}
    name = feature.get("setting")
    if name:
        value = setting_value(cfg, name)
        if not value:
            return {"state": "off", "text": "Off"}
    return {"state": "on", "text": "On"}


# Features only Claude does (its own limit, its files and mail tools, how to connect it): they
# say "Claude" whatever AI answers.
CLAUDE_ONLY = frozenset({"plans", "fallback", "files", "codoh"})
# "Claude" in these stays: it's Claude itself, not the AI that answers.
_KEEP = re.compile(r"Claude(?= Code|'s limit|'s usage| plan| account| or ChatGPT|, keys)")


def ai_in_use(cfg: Config) -> str:
    """The name of the AI that answers: "Claude", "ChatGPT", what OpenRouter's model is
    ("Gemini"), or "Claude" before any is connected (the one Abdoh is made for)."""
    from abdoh.claude.brain import maker_name
    from abdoh.claude.code import find_claude_code
    from abdoh.claude.setup import using

    try:
        via = using(cfg, find_claude_code(cfg.claude.code_path))
    except Exception:
        return "Claude"
    if via == "chatgpt":
        return "ChatGPT"
    if via in ("gemini", "gemini_key"):
        return "Gemini"
    if via == "openrouter":
        return maker_name(cfg.claude.openrouter_model) or "the AI"
    return "Claude"


def named(feature: dict, ai: str) -> dict:
    """The feature with "Claude" as the AI in use, where it means the AI that answers."""
    if ai == "Claude" or feature.get("id") in CLAUDE_ONLY:
        return feature

    def swap(text):
        if isinstance(text, str):
            out = re.sub(
                r"\bClaude\b", lambda m: "\0" if _KEEP.match(text, m.start()) else ai, text
            )
            out = out.replace("\0", "Claude")
            return out[:1].upper() + out[1:] if out.startswith("the AI") else out
        if isinstance(text, list):
            return [swap(t) for t in text]
        if isinstance(text, dict):
            return {k: swap(v) for k, v in text.items()}
        return text

    return {k: (v if k in ("id", "section", "icon", "setting", "needs", "page") else swap(v))
            for k, v in feature.items()}  # fmt: skip


def catalog(cfg: Config) -> dict:
    """The Catalog for the page: sections, the start steps, and every feature with whether it
    is on right now, naming the AI in use."""
    ready = _ready(cfg)
    ai = ai_in_use(cfg)
    features = [named({**f, "status": status(f, cfg, ready)}, ai) for f in FEATURES]
    sections = [named(s, ai) for s in SECTIONS]
    return {"sections": sections, "start": [named(s, ai) for s in START], "features": features,
            "ai": ai}  # fmt: skip


def for_log(words: list[str], limit: int = 4) -> str:
    """How the features a log question is about are meant to work, for Claude ("" when none
    matches): the best `limit` of them by the words they share."""
    scored = []
    wanted = {w.lower() for w in words if len(w) > 3}
    for f in FEATURES:
        text = " ".join([f["title"], f["line"], f["what"], *f.get("say", [])]).lower()
        score = sum(1 for w in wanted if w in text)
        if score:
            scored.append((score, f))
    scored.sort(key=lambda pair: -pair[0])
    return "\n".join(f"- {f['title']}: {f['what']}" for _, f in scored[:limit])
