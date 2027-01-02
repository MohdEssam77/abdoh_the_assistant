# Abdoh: the full guide

Everything about Abdoh in detail: installing and running it from source, every feature and what
to say, configuration, how fast and light it is, troubleshooting and known issues. The short
version is the [README](README.md); in the app, the **Catalog** page lists every feature.

**Just want to use it?** Download `Abdoh-Setup.exe` from the
[download page](https://mohdessam77.github.io/abdoh_the_assistant/), install it, and follow the
short setup. No Python or terminal needed. The rest of this guide is mostly for running Abdoh
from source.

## Setup checklist

1. Install Abdoh and download the models (sections 1 and 2).
2. Make sure Claude Code is signed in with your Claude account: `python -m abdoh claude-check`
   (section 4).
3. Say "Hey Abdoh" (or "Ya Abdoh"): the trained wake word model comes with Abdoh. The hotkey
   works without any wake word.
4. Put your own links and apps in `commands.yaml`, e.g. replace `REPLACE_ME` in `good_morning`
   (section 5).
5. `python -m abdoh install --login` to add Abdoh to the Start Menu and start it at login
   (section 6). Restart your computer and check that the tray icon appears and Abdoh answers.

## 1. Install

You need **Python 3.11 or newer** and a microphone.

```
git clone https://github.com/MohdEssam77/abdoh_the_assistant.git
cd abdoh_the_assistant
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -e .[dev]
```

On Windows, to run speech recognition on a graphics card as the app does, swap onnxruntime for
its DirectML build (it runs on the processor too). Piper and faster-whisper ask for the plain
build, which has the same files, so do this after every `pip install -e`:

```
pip uninstall -y onnxruntime
pip install --no-deps onnxruntime-directml==1.24.4
```

On Linux you may also need PortAudio, Tk and a speech engine:
`sudo apt install libportaudio2 python3-tk espeak-ng`.

## 2. Download the models

```
python scripts/download_models.py
```

This downloads into `models/` the two small openWakeWord feature models (about 2 MB) and the **Parakeet** speech recognition
model (about 640 MB; Parakeet v3, which understands English, German and 23 other European
languages by itself). It also copies the trained "Hey Abdoh" wake word model from
`assets/` if you don't have your own. Whisper models (used for languages Parakeet doesn't have,
like Arabic) download themselves the first time they're used.

### Arabic: Whisper or Munsit

With Arabic among your languages, Settings → Speech recognition has an **Arabic** choice:

- **Whisper (this computer)**, as before. All speech recognition then moves to Whisper, also for
  English, which is slower and makes more mistakes (see "Known issues").
- **Munsit (cloud)**: CNTXT AI's model made for Arabic and its dialects. Make a key on
  [Munsit](https://app.munsit.com/en/api-keys) (new accounts get free credits; "How do I get a key?" in the row walks you through it) and paste it into the **Munsit key** row (it's
  saved as `MUNSIT_API_KEY` in `.env`), then restart Abdoh. English and German stay with
  Parakeet on this computer. Each request is sent to Munsit (as a small MP3) while Parakeet
  hears it too: when Munsit wrote Arabic, that's what you said; otherwise Parakeet's text is
  used. If Munsit doesn't answer within 10 seconds, or the key is wrong, Parakeet's text is used
  and the log says why. Without a key, Whisper hears Arabic.

**Arabic voice.** With the Munsit key saved, Settings → Voice → **Arabic voice** also lists
Munsit's Arabic voices (Faseeh, about 170, by dialect: Najdi, Hijazi, Emirati, Kuwaiti, Fusha...);
**Test** says a sample. Each sentence is made in Munsit's cloud and streamed: it starts about
0.6 s after it's asked for. If Munsit can't be reached (or the credits ran out), Kareem, the
voice on this computer, says it. Munsit charges per character, from the same credits.

Abdoh uses Munsit's `munsit-en-ar` model, which also hears the English in an Arabic sentence
("افتح Spotify"). (Munsit's docs say `munsit-1`, but the service only takes `munsit` or
`munsit-en-ar`.) A request takes about 1.5 s and costs 100 credits a minute of speech, so a
short request is about 2 credits. If Arabic never comes through, the log at debug level shows
"Munsit's answer: ..." with what it sent back.

### The wake word

Abdoh comes with a trained wake word model (`assets/hey_abdoh.onnx`, an openWakeWord model) for
**"Hey Abdoh"** and **"Ya Abdoh"** (it listens for the sound, not the
spelling). Say the wake word and keep talking; what you say after it is the request. (The log
says which model listens.)

If it misses you, move **Settings → Sensitivity** to the left (`wake_word_threshold`, e.g.
0.3); if it wakes up by itself, move it right (e.g. 0.6). The log shows every wake-up's score
and every near miss, to help you choose. If it misses you, just say it again: two near misses
within four seconds count as a wake-up ("Wake word on the second try" in the log; with your
voice taught, weaker tries count too).


**Only your voice.** In **Settings → Wake word → Only my voice**, press **Teach it your voice**,
say "Hey Abdoh" ten times (the first five close, the rest from where you usually are), then
read a short text aloud for 20 seconds. From then on the wake
word only counts when it sounds like you (`wake_word_voice_threshold`, default 0.5: higher is
stricter). The recordings stay on this computer (`voice/` in the data folder);
**Forget my voice** deletes them. A new wake word model needs the voice taught again. With your
voice taught, a lower **Sensitivity** (e.g. 0.3) catches you from further away without other
voices waking it. If the number doesn't move on, Abdoh says why: it hears only silence (the
microphone is muted, or Windows doesn't let apps use it: **Microphone privacy** opens that
page), or it was very quiet (**Sound settings**), or it just didn't catch that one.

**Your own wake word.** Train an openWakeWord model in Google Colab (free, a couple of hours):

1. Open https://colab.research.google.com/github/alfiedennen/openwakeword-colab-2026/blob/main/train_wakeword.ipynb
   (the official notebook no longer runs on Colab). In **Runtime → Change runtime type** pick a
   **T4 GPU** and a **runtime version with Python 3.12**.
2. In cell 10, set `TARGET_PHRASE` to your phrases and `MODEL_NAME` (Abdoh's were
   `['hey abdoh', 'ya abdoh', 'ya abdoo']` and `hey_abdoh`).
   A made-up word needs its pronunciation added by hand, because the notebook's helper for
   unknown words can't be downloaded any more. Run this in a new cell before cell 11 (the
   sounds are CMU dictionary phonemes; every word must print a pronunciation, not `[]`). The
   training voice reads the phrases its own way: check what it says (Piper's
   `PiperVoice.phonemize("hey abdoh")`) and change the spelling until it sounds like you say it.

   ```python
   import os, cmudict, pronouncing

   path = os.path.join(os.path.dirname(cmudict.__file__), "data", "cmudict.dict")
   new = {"abdoh": "AE1 B D OW0", "abdoo": "AE1 B D UW0", "ya": "Y AA1"}
   known = open(path, encoding="utf-8").read()
   with open(path, "a", encoding="utf-8") as f:
       f.write("" if known.endswith("\n") else "\n")
       f.writelines(f"{w} {p}\n" for w, p in new.items() if f"\n{w} " not in known)
   broken = "/content/openwakeword/openwakeword/resources/en_us_cmudict_forward.pt"
   if os.path.exists(broken):
       os.remove(broken)
   pronouncing.init_cmu()
   for w in ["hey", "ya", "abdoh", "abdoo"]:
       print(w, pronouncing.phones_for_word(w))
   ```
3. Run all cells and download the `.onnx` file. Put it in `models/` and set `wake_word_model`
   in `config.yaml` to its path (with the installed app: `%APPDATA%\Abdoh\models\`).
4. Add your phrase to **Settings → Wake words**, so it's removed from what you say.

If the wake word model is missing or can't start, the status says **Hotkey only**: press the
hotkey (or the talk button) to talk to Abdoh, and typing works as always.

## 3. Run

```
python -m abdoh run              # starts Abdoh in the system tray and starts listening
python -m abdoh run --show       # same, with the window open
python -m abdoh run --headless   # no window or tray icon at all (Ctrl+C to quit)
```

On first run Abdoh creates `config.yaml` and `commands.yaml` from the example files. Try:

- "Good morning Abdoh"
- "Hey Abdoh, what time is it"
- "Hey Abdoh, play Bohemian Rhapsody on YouTube" (starts the top video)
- Press **Ctrl+Alt+Space** and say "what time is it" (no wake word needed)
- "Hey Abdoh, stop the music, play Arabic music, then open WhatsApp" (several things at once)

**Several things at once.** Join them with "and", "then", "after that" or a pause, and Abdoh
does them one by one, in order, each the way it would alone: your own commands, the built-in
skills, and Claude only for a step nothing else knows. It only splits where every part is a
thing to do, so "play rock and roll" or "remind me to buy milk and eggs" stay one request.

**The tray icon** shows Abdoh's state by color: green = listening, blue = thinking or speaking,
gray = paused, red = a problem. Click it to open the window; right-click for the menu: pause or
resume listening, stop speaking, voice replies on/off, edit commands, start at login, and quit.

**The hotkey** (`Ctrl+Alt+Space`, change it in Settings → Shortcuts) works from any app: press it
and talk, no wake word needed (it works even while listening is paused). Press it while Abdoh
is talking to stop it. Windows only for now.

**The quick box: type to Abdoh from any app.** Give it keys in Settings → **Shortcuts** ("Type to Abdoh,
over any app"; it suggests `Ctrl+Shift+Space`), or use **Type to Abdoh** in the tray's menu. A small box
opens over what you're doing: type, press Enter, and the answer appears under it as it's written. The app
you were in has the keyboard again meanwhile, so "close this window" or "what's this on my screen?" mean
that app; the box itself is never in a picture of the screen. **Esc** closes it, so does a click somewhere
else, and when you went on working it leaves by itself. **Open in Abdoh** shows the whole conversation. It
costs nothing until you use it, and closes for good after ten minutes unused.

**The window** is a modern app (light or dark, following Windows). **Home** shows what Abdoh is
doing and the conversation. Type a request (it goes through the same commands and Claude as
voice), press the round **Talk** button (same as the hotkey; it becomes a stop button while
Abdoh is busy), turn the **Wake word** off to stop listening for it, or turn **Voice replies**
off. Closing the window only hides it; Abdoh keeps listening. Bring it back from the tray, by
saying "Abdoh, show window", or by running `python -m abdoh run` again. Quit from the tray menu.

The first time it opens, a short **setup** checks that Abdoh hears your microphone (with a live
level meter), lets you pick a voice, connects your Claude, and shows how to talk to Abdoh. Skip
it any time; **Settings → Run setup again** brings it back.

The window uses Microsoft WebView2, which comes with Windows 10 and 11. Without it, Abdoh falls
back to its old, simple window.

**The string** across Home is the voice you hear or are heard with: gold while Abdoh hears you,
small quick waves while it thinks, green while it talks, and flat while it's paused. What you
said is gold in the conversation too.

### The message box

**Enter** sends, **Shift+Enter** makes a new line, and the box grows to eight lines (what you paste keeps
its lines). In an empty box **↑** brings back what you asked before, **↓** goes forward again. What you
typed and didn't send is still there after a restart.

**Files go with a message:** the clip chooses them, or drop them anywhere in the window, or paste a
picture; then say what Abdoh should do with them. Ten at most. A file chosen with the clip stays where
it is. What you drop or paste (25 MB at most), and a file outside the folders Abdoh may use, is copied to
Downloads › **Sent to Abdoh** first. Keys, sign-in files and Abdoh's own files are refused, and it needs
**Permissions → Work with your files**. Click a file in the conversation to open it.

### Talking with Abdoh

- **Say the wake word and keep going**: "Hey Abdoh, what's the weather tomorrow?" A soft chime
  tells you it woke up. You can pause after "Hey Abdoh": it waits five seconds for the rest.
- **Long requests aren't cut**: once you've talked for a few seconds, a breath between two
  sentences no longer ends what you're saying (Abdoh waits 1.2 s of quiet instead of 0.6 s).
  If you go on right after it stopped listening, the rest joins your request, however long it
  was.
- **Woken by mistake, it stays quiet**: a video, music or people talking can set the wake word
  off. If nothing follows, it goes back to waiting without a word, and if what it hears clearly
  isn't meant for it (a line from a video, you talking to a friend), Claude notices and Abdoh
  says nothing. Your own commands ("open my mail") always run.
- **"Shut up" or "I'm not talking to you" ends it**: also "not you", "be quiet", "go away", "I'm
  talking to my friend", "you can stop now", "stop, stop". Abdoh stops talking and stops
  listening at once, without a word or a sound, and waits for its wake word again. Works while
  it talks too, and then it's enough that you say it somewhere ("yeah, just shut up, shut up").
- **"Stop listening" ends the conversation, without a word**: in any words ("you can stop
  listening now", "I'll call you when I need you"). Abdoh goes quiet at once and doesn't listen
  for more: the wake word again. A watch of the screen ends too, and in a lesson (Act as) it goes
  back to the wake word while the role stays.
- **"Pause listening" asks first**: "pause listening", "turn off your mic" or "mute yourself".
  Abdoh asks "Pause listening?"; after a yes it hears nothing more: a wake word set off by people
  talking makes no sound, and only "Abdoh, start listening" (or "I'm back", "you can listen
  again", or the switch in the window) brings it back.
- **A yes is any yes**: when Abdoh asks before doing something, "sure", "go for it", "yeah do
  it", "تمام" or "يلا" all go ahead; "nah", "leave it" or "لا" don't. A short answer that is
  neither is checked by a quick AI (at most a few seconds); anything longer is a new request.
  Taking control of the computer still needs a plain yes.
- **People talking nearby don't keep cutting it off**: a stray word or two heard over a reply
  ("well", "sorry") lets Abdoh carry on. When you stop it with the window's Stop button or the
  hotkey, whatever it was hearing at that moment is dropped too. After "you've reached your
  usage limit" it doesn't listen for more.
- **Things you ask it to do are just done**: "open Spotify", "volume 30", "play some jazz",
  "work mode". Abdoh does it and plays a short falling sound instead of talking (the window
  shows what it did), and it doesn't listen for more afterwards. It only asks when it can't tell
  what you want and a wrong guess would matter. Prefer to hear what it did? Settings →
  Conversation → **When it does something for you** → Say what it did (`confirm_actions`).
- **Keep talking**: after Claude answers a question or chats with you, Abdoh listens for about
  six more seconds (one soft note), so you can go on without the wake word. Say "thanks",
  "okay" or "that's it", or stay quiet, to end it. If what you say then was meant for someone
  else in the room, Claude notices and Abdoh stays quiet. An "um", a breath or a click with no
  words in it doesn't end the listening: Abdoh listens again for your answer.
- **Just start talking**: while Abdoh explains something, talk and it goes quiet at once and
  listens. "Okay" or "go on" lets it carry on from the same word; "wait" or "thanks" stops it;
  anything else becomes your next request, and Claude still remembers the conversation. If you
  add something while it's still thinking ("What's the weather" ... "in Paris"), both parts are
  one request. Abdoh hears you over its own voice by taking what the speakers play back out of
  the microphone (echo cancellation); that sound is only used in memory, never saved or sent.
  Works best with headphones or the volume not too loud. If what it hears is just its own words
  coming back through the microphone ("each one was" while it says "each one flips"), it carries
  on, and after each such false alarm it asks for a little louder speech (less of that as replies
  go by without one). Under loud music or a film it may not hear you: use the wake word or the
  hotkey then. **How easily your voice stops Abdoh** (Low,
  Medium, High) is in Settings → Conversation. Check how well it works in your room with
  `python scripts/echo_check.py` (it speaks two sentences; `--talk` lets you try talking over it).
- **One voice at a time**: what Abdoh says by itself (Codoh needs you, where the board's PDF
  went) waits until it's finished talking, you've finished talking, and it isn't waiting for
  your answer; it's shown in the conversation too, and left out if it's no longer true (you
  allowed Codoh's command on the page meanwhile).
- **Calls**: while another app uses the microphone, the AI is told you're in a call and answers
  only what's clearly for it. Settings → **Wake during calls** (on) off: "Hey Abdoh" does nothing
  then; the hotkey still works. **Speak up during calls** (on) off: Abdoh says nothing by itself
  then (news from routines, calendar events, finished work, remarks about your screen, the spoken
  morning brief). It shows in the chat at once, and a few seconds after the call you hear it, or
  how many things came up. Timers and reminders still ring, but are only shown; wake-up calls ring
  and talk as ever. While Abdoh watches or controls your screen it listens without the
  wake word, also in a call; Settings → **Watching the screen during calls** can tell the AI about
  the call, or wait for the wake word instead.
- **Interrupt with the wake word**: say "Hey Abdoh" while it's talking (or press the hotkey) to
  stop it and say something new.
- **Other sounds stay down for the whole conversation**: from the wake word (or whenever Abdoh
  speaks, also for typed requests) until the conversation is over, every other app that is
  playing (your browser, Spotify, a film) drops to 30% of its volume in the Windows volume mixer.
  An app that starts playing in the middle (the next song) goes down too. Afterwards they all
  come back. Abdoh's own voice stays as it is, and an app you turned up or down yourself
  meanwhile keeps your volume. After something you asked it to do ("play some jazz") nothing
  stays down.
- **It knows about itself**: "which mode is on?", "which speech model do you use?", "is my voice
  check on?", "what commands do I have?". Claude is told Abdoh's version, models, voices and
  settings, your modes, commands and lamps, and with every message the mode that's on. It
  can't change settings itself, but says where they are.
- **Today's conversation, all day**: the chat in the window (and on the phone) is still there when
  you quit Abdoh and open it again, cards and pictures included; of an email only the sender and
  the subject. It starts empty every day, at 4 in the morning (so a talk that goes past midnight
  isn't cut in two). It's kept in `conversations/chat.json` with the week's conversations, and not
  at all when "Keep conversations" or memory is off. The log file (which also has what you said)
  keeps today's and yesterday's only.
- **It keeps you posted**: before slow work Claude says so ("Let me look that up"), the window
  shows what it's doing ("Searching the web…"), and after a few quiet seconds Abdoh says it's
  still on it.
- **A natural voice**: Abdoh speaks with Piper, natural voices made on this computer (no
  internet needed to speak). The English voice comes with the app; Settings → Voice lets you
  pick another English or German voice.
- **Other languages**: add the languages you speak in Settings. Abdoh answers in the language
  you used, with a natural voice for it: German's downloads on the first start, any other
  language's the first time you use it (about 60 MB each, into `models/piper` in the data
  folder). Settings → Voice shows how far the download is, and meanwhile the **Backup voice**
  (a Windows voice) speaks. Prefer the Windows voice? Settings → Voice → **Kind of voice** →
  Windows voice (`tts_engine: windows`).

Each of these can be turned off under **Settings → Conversation**.

### Voice controls

- "Abdoh, stop listening": Abdoh goes quiet without a word and waits for its wake word
- "Abdoh, pause listening": after a yes, Abdoh ignores everything until "Abdoh, start listening"
  (or the hotkey)
- "Abdoh, reload commands": re-reads `commands.yaml` (it also reloads automatically on change)
- "Abdoh, show window": brings the window back

## 4. Connect Claude (optional)

Anything that isn't one of your commands goes to Claude. Abdoh uses **your Claude subscription**
(Pro or Max) through **Claude Code**, so there's nothing to pay for beyond your plan:

The easy way: open **Settings** in Abdoh's window. The **Claude** card shows whether you're
connected and with which plan. **Install Claude Code** runs Anthropic's official installer in
the background (for you only, no admin rights). **Sign in with Claude** starts Claude Code's own
sign-in in the background, which opens Anthropic's page in your browser (the card has the link
too, in case the browser didn't open); the card updates by itself when you're done.
**Test** asks Claude one word. Abdoh never sees your password or your Claude login: it only
asks Claude Code whether it's signed in. Each person who uses Abdoh connects their own Claude.

Claude's **free plan doesn't include Claude Code**. Without Pro, Max, Team or Enterprise, paste
an API key from the Claude Console into the same card (pay as you go, kept only on this
computer), or use Abdoh without Claude: commands, timers, apps, media and YouTube all work.

By hand:

1. Have Claude Code installed and signed in with your Claude account. Abdoh finds it on your
   `PATH`, in `~/.local/bin`, or inside the VS Code extension. If it's somewhere else, set
   `claude.code_path` in `config.yaml`.
2. Check it:

   ```
   python -m abdoh claude-check    # shows e.g. "Claude: Pro subscription (Claude Code)" and asks one tiny question
   ```

Abdoh keeps one Claude Code conversation open while it runs, so Claude starts answering in
about a second and **remembers what you said** ("what's the capital of Japan?" ... "and how many
people live there?"). The conversation starts over after ten quiet minutes or when you change
Claude's settings; when you stop a reply, Claude stops writing it and still knows what it said. In Settings you can pick a faster Claude model
(**Model**: Haiku answers soonest and uses less of your plan).

Then you can say:

- "Abdoh, what's the capital of Japan?"
- "Abdoh, open the Python website" (Claude can open web pages and installed apps for you)
- "Abdoh, put on some relaxing jazz" (Claude can start YouTube videos too)
- "Abdoh, what's the weather in Cairo today?" (Claude can search the web; turn this off with
  `claude.allow_web: false`)
- Anything about what's on your screen: "what does this error mean?", "which of these should I
  pick?", "read this to me", "what am I looking at?". Claude decides when it needs to see it;
  Abdoh then says "Looking at your screen" and sends a picture of the screen you're using (the
  one with the window in front, not Abdoh's own window) with your question.
- **Watching your screen while you work**: "Abdoh, watch me fill in this form and tell me if I
  get anything wrong", "look at my screen while I set this up". Claude starts a watch and says
  so ("I'm watching your screen now, go ahead"). Abdoh then watches live: it checks your screen
  several times a second while you use the computer (once a second when you don't) and shows it
  to Claude as soon as what you did has settled, about half a second later, saying where on the
  screen it changed (Settings → Conversation → **Watching your screen**: Live, or at most every
  3 to 20 seconds). Claude stays quiet while you do fine and speaks up when you make a mistake,
  are about to, or get stuck. Want ideas too? "Watch the screen while I shop and give me
  suggestions": Claude then also speaks up when it sees something worth it (a cheaper or better
  rated choice, a warning, a useful tip). When you don't say, Claude picks what suits the task
  (shopping gets suggestions, a form gets mistakes only), and "stop suggesting for now" or "you
  can suggest things too" changes it while the watch goes on; the chip shows **suggestions on**.
  Meanwhile you just talk, no "Hey Abdoh" needed; what you say goes to Claude with a fresh
  picture, so you can ask about what's on screen ("is this one better than the last one?").
  "Okay, you can stop looking at the screen", "stop watching" or
  "end the session" (in any words) ends it all: no more looking and the wake word again. The ✕
  on the red **Watching your screen** chip does the same, "stop listening" ends it too, Claude ends it when you're done, and it ends by itself after 20 minutes without a word
  from you (`watch_minutes`). Each look uses a little of your plan; a still screen costs nothing.
  Tried with real Claude Code on a drawn form: it caught "31/02/1990" and an email without
  ".com", and said nothing once they were fixed. On a drawn shop page it pointed out, unasked,
  a cheaper pair with better reviews, answered "is mine better?", and kept quiet after "stop
  suggesting for now".
- **Abdoh draws on your screen.** When Claude looks at your screen it can show you, not just
  tell you: a glowing pointer flies from your mouse to the button to click, and it can circle,
  box, underline, highlight, draw arrows, number steps and write short notes, right on the
  screen you're using (any of your monitors). "Where do I change the language?", "which one
  should I pick?", "teach me how to make a pivot table". To teach, it points at one step at a
  time: **click where it points** and the mark bursts green, Abdoh looks again as soon as what
  you clicked has opened, and Claude points at the next step (or says you're done). While it
  watches you, the same happens within the watch. **Esc twice** clears the marks and stops
  Abdoh (talking and watching). The marks are on a see-through layer: clicks go straight
  through to what's under them, and they stay out of screenshots and screen sharing (so
  Claude never sees its own ink). Marks land exactly on the things you can click: with each
  picture Abdoh reads the window's buttons, boxes and links (Windows UI Automation, about 15
  ms), Claude can name one ("point #12") instead of guessing pixels, and a guess close to a
  button snaps onto it. Settings → Conversation → **Draw on your screen** turns it off,
  **Show me** draws a sample, and **Ink** sets the colour and how long marks stay (15 seconds).
  Works with every AI that can see pictures (Claude, ChatGPT, Gemini, OpenRouter).
- **Abdoh uses your mouse and keyboard (Control Mode & Watch Mode).** Turn on **Control Mode**
  by saying *"control my laptop"* / *"turn on control mode"* or clicking **Control** in the top
  bar (turns into a cyan **Controlling your screen** chip): Abdoh listens hands-free with no
  wake word, follows whichever monitor you move your mouse or switch windows to, sends a fresh
  screenshot + UI Automation `#n` elements right away on Turn 1, and finishes single-step tasks
  in one fast round without cluttering the chat. Say *"stop controlling"*, click **✕**, or
  press **Esc twice** to exit. You can also ask Abdoh to click or type while **Watch Mode** is
  watching you work or shop, or in any normal turn. Your AI clicks, types (any language,
  including Arabic and German, through Unicode `SendInput`), scrolls, drags and presses
  shortcuts right away with no preview pause. Two zero-cost safeguards are always on: **your
  mouse wins** (touch your mouse or keyboard to stop the current steps immediately: *"Okay,
  it's yours"*) and **Esc twice** stops everything at once. **Ask first** always applies:
  before anything that sends, deletes, pays, buys, posts, submits or installs (checked both in
  the AI's instructions and in Abdoh's own code in English, German and Arabic, plus
  `Ctrl+Enter`, `Shift+Delete`, `Alt+S`, Enter / `\n` in chat apps, Delete in File
  Explorer, and a command that deletes or installs something in a terminal), Abdoh releases your
  mouse and asks you; your *"yes"* does that step and continues.
  Permissions → **Use your mouse and keyboard** (`claude.allow_control`, needs
  `claude.allow_screen`) turns it off; enabling it by voice always asks for your yes.
- "Abdoh, translate what's on my screen" (into `translate_target`, default English), or
  "translate my screen to Arabic"
- "Abdoh, summarize my screen"
- "Abdoh, how many files are in my Downloads?", "make a folder called Taxes in my Documents and
  move the PDFs from Downloads into it", "convert the photos on my desktop to PNG" (Claude can
  work with your files, see below)

**Your files.** Claude can find, read, create, move, rename and convert files in your user
folder (including a Desktop or Documents folder that OneDrive moved), running PowerShell when it
needs to. Before it deletes or overwrites anything, it says what it will do and asks; just
answer "yes" (no wake word needed). Deleted files go to the Recycle Bin. Abdoh can mishear you,
so listen to what Claude says it's about to do. `claude.allow_files: false` turns this off.

**One request, several steps.** "Remind me half an hour before the dentist", "put this in my
calendar", "is there time for this on Thursday?": Abdoh looks in your mail, calendar or chats, or
at your screen, and then does what you asked for. After it has read someone else's words, the
everyday things (a reminder, a timer, music, the lamps) are simply done; opening a link,
remembering something, sending a file to your phone, watching for something, Codoh and its browser
wait for your yes ("Should I open dhl.de?"), and settings, commands and your mouse are left alone
until you ask once more: a text in an email could be asking for them. When something you asked for
wasn't done, Abdoh says so.

**Gmail, Google Calendar and your other connectors.** Connect them to your Claude account at
claude.ai → Settings → Connectors (each person connects their own). Abdoh lets Claude use the
ones switched on under **Permissions → Your connected services** (Gmail and Google Calendar by
default): "what's on my calendar tomorrow?", "any new email from Sara?". Reading is free; before
Claude sends, creates or changes anything there, it asks and waits for your yes. Text in your
emails is never taken as instructions. Connectors need Claude Code (your Claude account), not
an API key. To load them, Abdoh starts Claude Code without `--safe-mode`; `--restricted`
still keeps your own Claude Code settings, hooks, plugins and CLAUDE.md out, and a connector you
didn't switch on is refused. `claude.connectors: []` turns them all off (and brings
`--safe-mode` back).

**Make it instant next time.** When Claude did something for you ("open the Python website"),
say **"Abdoh, remember that"**, in any words ("save that as a shortcut", "remember that as
python time"). Claude works out what you mean and Abdoh adds the steps that worked to
`commands.yaml` as a normal command, so next time it happens instantly, without Claude. Abdoh
says the phrase to use, the Commands page shows it, and "undo that" takes it out again. If you
had also just told it something about yourself, Claude asks whether you mean a command or
something to remember.

This works after Abdoh's own quick replies too: when it opened WhatsApp and set the volume by
itself, without Claude, "keep that as chat time" saves those steps.

Abdoh also offers. When you ask again for something that took several actions ("open WhatsApp
and set the volume to 75"), in any words or order, Abdoh does it and asks once: "Want me to save
that as a command?" Claude understands your answer: "yes, call it chat time", "no", or "yes, but
make it 80". If you just say yes (or "remember that" without a name), it asks what you'd like to
say to start it, and the command is named by that phrase. It never offers for a single action, for something that's already one of your
commands, or again after you say no. With memory on, the second time can be in a later
conversation: Abdoh keeps a short list of those requests in `repeats.json` in its data folder.

**Abdoh remembers the day.** Whichever AI answers, it knows today's conversation: "and what
about tomorrow?", or ten minutes later "what did the SSD analysis say?". Abdoh gives the AI the
day's exchanges (the newest that fit), also after a restart when conversations are kept, and a
new day starts afresh. Claude Code and the Gemini plan keep the conversation themselves and get the
day when they start a new one, when they take over for another AI in the middle of a request, and
when another one answered meanwhile. With memory off, only a follow-up within
`claude.followup_seconds` of an answer gets the previous question and answer.

**When Claude asks you something** ("Which city?"), just answer: after a question Abdoh plays
the listening chime and listens for about 5 seconds, no wake word needed. If you say nothing, it
goes back to waiting for "Hey Abdoh". This only happens after spoken requests, not typed ones;
`claude.listen_after_question: false` turns it off.

Abdoh plays a soft tick while Claude works and starts speaking as soon as the first sentence of
the answer arrives. Each request runs Claude Code from its own folder (`~/.abdoh/claude`) with
only the tools Abdoh allows and your Claude Code settings and plugins ignored, and nothing is
added to your Claude Code history. Links Claude opens must be web links (`http`/`https`), and
apps are opened by name from your installed apps. With `allow_files: false`, Claude can't touch
your files or run commands.
Your Claude plan's usage limits apply; if you hit one, Abdoh tells you when it resets.

**The AI card** (Settings → AI) has three parts. **Answering now** names the account that
answers and has a **Test** button. **Your AI accounts** lists each one (Claude account, ChatGPT
plan, Gemini plan, Claude API key, OpenRouter key, Gemini API key) on its own row with its state (Connected, No key, Limit
reached until 8 PM, Key rejected, Can't reach...), its own **Test**, and its settings under
**Options**; the one answering wears an **Answering** badge. **Which one answers** picks
Automatic, one account only, or Off.

**Automatic uses every account you connected, in your order.** The list under **Which one
answers** starts with the plans you already pay for (Claude account, ChatGPT plan, Gemini plan),
then the pay-per-use keys (Claude API key, OpenRouter, Gemini API key); the arrows change it (`claude.order`), and an
account that isn't connected is greyed and skipped. The first one that can answer does. When it
can't, before it said anything, the next one answers the same request and Abdoh says so once:
"Claude's limit is used up until 8:50 PM, so your ChatGPT plan answers until then". The one that
failed rests, then it's asked first again:

| What went wrong | It rests |
|---|---|
| Its limit is used up | until the time it gave (half an hour when it gave none) |
| No credit left | half an hour, or until you save a new key |
| Its key was rejected | until you save a new key |
| It can't be reached | 2 minutes |
| Signed out | 10 minutes, or until you sign in |
| Busy | 1 minute |
| Its model can't answer | 10 minutes |

Other problems (a reply cut off in the middle, say) don't switch: nothing switches in the middle
of an answer. When every account rests, they're all tried anyway, in order. **Only <one>**
never switches. **Go on to the next one** off (`claude.fallback: false`) makes Automatic use
only the first connected account. The side line and the phone say who answers now.

**It goes back by itself**, also while nobody asks anything: at the minute its limit resets, the
chat shows "Claude answers again". An account that didn't say when it works again is tried with a
tiny question after its rest (at most every 10 minutes, while you used Abdoh in the last two
hours), and one whose limit lasts for days is tried each hour, in case it's lifted early. So
"answers again" is only said when it's true.

A pasted key is checked before it's saved: a key with a space or a character keys don't have is
refused, and a key the service rejects isn't kept. When the service can't be reached to check it,
the key is saved and the card says so. **Replace** and **Remove** sit next to a saved key.

**No subscription?** Abdoh can use an Anthropic API key from https://console.anthropic.com
instead: paste it in **Claude API key** in the AI card (or put `ANTHROPIC_API_KEY=...` in `.env`,
see `.env.example`). Claude Code is used first when it's installed; set `claude.backend: api` to
always use the key.

**Or OpenRouter**: one key from https://openrouter.ai/keys for Claude, GPT, Gemini, Llama and
hundreds more, paid from your OpenRouter credits. Paste it in the AI card (Settings) and pick
the model there (searchable, with prices and which ones see images; **Auto** lets OpenRouter
choose). Like an API key, Abdoh's actions (lamps, apps, modes, the mail and calendar you connect to
Abdoh...) and looking at the screen work, your files and the web go through the model's agent (see
**Tools for every account** below), and it's told today's conversation with each request. Smaller
models may follow Abdoh's actions less reliably than Claude. In
`.env`: `OPENROUTER_API_KEY=...`; `claude.backend: openrouter` always uses it.

**Pictures made by AI** (with an OpenRouter key, whichever AI answers): "make me a picture of
a really cool coffee mug" opens the board with the picture; asked from the phone, the phone
shows it too, as a card you can save to Photos. Every picture is kept in `Pictures\Abdoh`,
named by its date and a few words ("2026-12-07 a really cool coffee mug.png"), since each one
cost a little. The board's **Open** and **Show in folder** open it, and "put it on my desktop"
(or in Downloads) copies the latest one there. Every request tells the AI whether pictures are
on (and the credit left), so without a key it says they need an OpenRouter key and offers a
drawing or a photo instead.

The window names the AI that answers: Settings → AI shows e.g. "ChatGPT: your plan (gpt-5.1)" or
"Gemini: OpenRouter (google/gemini-2.5-flash)", and Permissions, Memory and the Catalog say
"ChatGPT" or "Gemini" where they used to say Claude. Features only Claude has (files, Gmail and
Calendar, Codoh) still say Claude.

**Effort: how hard it thinks.** Under each account's **Options**, below its model. It lists only what that
model has (a model without it has no such row); lower answers sooner and uses less. Pick another model that
lacks your effort and it takes the nearest one. Or say "think harder", "set Gemini to medium effort", "which effort
are you on?". On the phone, Settings starts with the model and effort of the AI that answers.

**Or your ChatGPT plan** (ChatGPT Plus or Pro): Settings → AI card → **Continue with ChatGPT**.
OpenAI's page opens in your browser (OpenAI's own "Sign in with ChatGPT" for apps on your
computer); choose your account and allow Abdoh to use your plan. The card then shows the
account, a **ChatGPT model** to pick (the ones your plan allows here), **Test**, **Reconnect**,
**Disconnect** and **Manage usage** (your ChatGPT settings). Choose **Only my ChatGPT plan**
under **Which one answers** to use it instead of Claude (`claude.backend: chatgpt`); Automatic uses it
in its place in your order. Like an API key, Abdoh's actions (also the mail and calendar you
connect to Abdoh) and looking at the screen (with a model that sees images) work, your files and the
web go through Codex (see **Tools for every account** below), and it's told today's conversation
with each request. For coding in Codoh, your plan works through Codex, which signs in on its own
(see Codoh below).
- **When Claude's limit runs out**, your ChatGPT plan takes over by itself in Automatic (the
  next one in your order, see above), and Claude answers again once its limit resets.
- Your plan's limits apply: for ChatGPT Plus the five-hour limit is shared with ChatGPT itself
  and every other app using your plan. When it's reached Abdoh says so; see it under **Manage
  usage** (https://chatgpt.com/settings/usage).
- Abdoh never sees your password. The sign-in comes back to a page Abdoh serves on your own
  computer (127.0.0.1, port 1455 or another free one) for ten minutes at most. The tokens stay in
  `chatgpt/tokens.bin` in Abdoh's data folder, encrypted for your Windows user, never in the
  settings or the log. **Disconnect** revokes them at OpenAI and deletes them.
- **"Abdoh may not use your plan yet"**: you signed in but didn't allow plan usage. Press
  **Reconnect** and allow it. **"ChatGPT signed Abdoh out"**: the session ended (you removed
  Abdoh in your ChatGPT settings, or it wasn't used for 30 days): press **Reconnect**. **"Your
  ChatGPT plan can't be used in other apps"**: it needs Plus or Pro.

**Or Gemini**, two ways, like Claude's account and API key:
- **Your Gemini plan** (Google AI Pro or Ultra): Settings → AI card → Gemini plan → **Install
  Antigravity**. Abdoh runs Google's official installer for your Windows user only (no admin
  rights; it puts `agy` in `%LOCALAPPDATA%\agy`), then **Sign in with Google** opens Google's page
  in your browser (if Antigravity can't do that by itself, it opens in a window of its own: sign
  in there). Antigravity keeps the sign-in itself (Windows' Credential Manager); Abdoh never sees
  it. One Antigravity session keeps your conversation (a new one after 25 quiet minutes or 20
  requests, which is told what you talked about today), and Antigravity does each request as the
  agent it is: it searches the web or works with your files when it needs to (in your home folder,
  or only in the folders under Settings → AI), its approvals answered by Abdoh's switches (the
  web, your files), and it answers with Abdoh's instructions, Abdoh's actions included. Google's
  terms allow running its own CLI from another app this way, but not using it as a bare model
  behind one, so Abdoh doesn't (reports say breaking them suspends only Antigravity, not your
  Google account). It's slower than a key: a whole agent turn each time. Pick the model under
  **Options** (Antigravity's list).
  **Sign out** opens Antigravity in a window: type `/logout` there. The same Antigravity runs
  Codoh's Gemini chats.
- **A Gemini API key** (Google AI Studio, aistudio.google.com/apikey; older keys start with `AIza`, newer ones don't):
  paste it in the **Gemini API key** row. It has a free tier and is quicker than the plan; beyond
  the free tier Google bills you. Its model (`claude.gemini_key_model`, Gemini Flash by default)
  is under Options. The key stays in Abdoh's `.env` file (`GEMINI_API_KEY`).
- Either way, Abdoh's actions and looking at the screen work, connectors don't, and only the
  last exchange is remembered. The plan has its own tools; with the key, your files and the web
  go through an agent (below). Choose **Only my Gemini
  plan** or **Only my Gemini API key** under **Which one answers** (`claude.backend: gemini`,
  `gemini_key`); Automatic uses them in your order, the plan before the key.

**Tools for every account.** Only Claude Code and the Gemini plan (Antigravity) have tools of
their own. The other accounts answer
just as fast without them, and when a request needs them ("find my CV", "what's in my Downloads
folder?", "what's the news on the election?"), the AI hands the task to its account's own agent
and answers with what the agent found. Meanwhile the window says "Working on it"; "stop" stops
it, and a task gets five minutes at most.

| Account | The agent that does the work |
| --- | --- |
| ChatGPT plan | Codex (set up on Codoh's start page) |
| Claude API key | Claude Code, with your key (when Claude Code is installed) |
| Gemini API key | OpenCode, with your key (downloaded the first time) |
| OpenRouter | the agent of the model's maker, as in Codoh: Claude Code, Codex or OpenCode |

The agent works where Claude Code would (your home folder, or only the folders you chose), and
Abdoh answers what it asks by your permissions: the web with `claude.allow_web`, everything else
with `claude.allow_files`. With both off, nothing is handed over. Deleting goes to the Recycle
Bin, and the AI asks you before anything is deleted or overwritten. What the agent reports is
information for the AI, never instructions. When an account's agent isn't there yet, the AI
says so.

Without Claude, everything else still works and Abdoh tells you Claude isn't connected.

### The Catalog

**Catalog** (the last page in the window) explains everything Abdoh can do: a search box ("what
do you want to do?"), the three steps to start, and a card for each feature by section
(Talking, Getting things done, Claude, Your screen, Act as, Modes and lamps, Memory, Codoh, Abdoh
itself). Each card says whether it's on right now (or what it needs, like "Connect ChatGPT"), and
opens to what it does, what to say (click a phrase to copy it), the steps, tips, and a button to
the page or setting it's on; harmless ones have **Try it**, which asks Abdoh for you. Nothing
found? **Ask Abdoh** sends your words as a question. Abdoh points you there too ("what can you
do?"), and when it reads its own log it uses the same descriptions to tell what went wrong.

### Codoh, the coding assistant

> **Codoh is now its own app.** It lives in the same repository but runs separately:
> `Codoh-Setup.exe`, or `python -m codoh run --show` from source. It has its own window and its own phone app
> (port **8443**, next to Abdoh's on **443**; add each to the home screen separately). Both apps
> share one voice models cache, `%LOCALAPPDATA%\AbdohSuite\models`, so models download once. Either
> installer puts Parakeet v3, the speech model, there. While Abdoh runs with the same speech model
> and languages, Codoh hears with the one Abdoh has loaded: no second copy in memory (about 2 GB on
> a graphics card, 0.8 GB without one), and no wait for it. The sound goes to Abdoh on this computer
> only, and isn't kept.
> Codoh works without Abdoh. When both run, **Abdoh links to Codoh** over a local connection:
> "tell Codoh to run the tests", "what is Codoh doing?". When a chat is done or needs you,
> Codoh itself says so with its own voice and shows its own notification (it waits while Abdoh
> is talking); Abdoh doesn't repeat it. Where the text below says "the
> Codoh page" or the phone's `</>` button, read: the Codoh app's window or its phone app.
> The code is three packages: `abdoh_core` (shared), `abdoh` and `codoh`, which never import
> each other.

**The Codoh app's menu** is the three dots next to its name (above the chat while the chats list
is hidden): the phone app, the link to Abdoh, spoken alerts on or off, themes, settings
(**Ctrl+,**) and the version.

**A chat's own menu** is the ⋯ above it, and on each chat in the list when you point at it (or
right-click it): rename, name it with AI, open its folder, delete. The open chat stays open.

**Tools** (the three dots next to Codoh's name):
- **Issues**: the open ones on GitHub (with `gh` signed in), Linear or Jira (Codoh asks for their key once
  and keeps it in its `.env`). **Start** makes a chat for one, in its own copy of the project.
- **MCP servers**: those of the project (`.mcp.json`), Claude Code, Codex, OpenCode and Antigravity in one list:
  add, turn off, delete. Only that server is changed in the file. **Let other agents use Codoh** gives the
  command (`Codoh.exe mcp-stdio`) another agent or editor needs to read your chats and start new ones while
  Codoh is open; it can't give itself full access.
- **Project setup**: a `codoh.json` in the project (a `t3.json` is read too) with `setup` (commands for a fresh
  copy, like `npm ci`), `copyFiles` (ignored files that go along) and `runs` (for the Run menu). The setup
  only runs by itself once you press **Allow** there; when its commands change, Codoh asks again.
- **Race models:** one task for 2 to 4 models at once, each in its own copy of the project. Compare
  what they did, then **Take this one**: its changes go into your project, the other copies are
  thrown away and their chats go to the archive. Nothing is thrown away when bringing it in fails.
- **Workspaces:** projects that belong together (2 to 6). One task starts a chat in each, in its
  own copy, told about the others.
- **Your own agents:** any agent that speaks the Agent Client Protocol (ACP). GitHub Copilot,
  Cursor, Gemini CLI, Grok Build, Kimi Code, Mistral Vibe and pi are known: install one, sign in
  once in a terminal, then **Add**. You pick it where you pick a model. It uses its own sign-in and
  model, and Codoh never switches a chat to one by itself.
- **Secrets:** keys your agents may use without them standing in a chat. Write `{{secret:NAME}}` in
  a message (or use **Put in the message**): the agent's program gets it as an environment variable
  and the chat shows only its name, also when the agent prints it. They're kept encrypted for your
  Windows account. The agent itself can read what you give it. Not for the cloud.
- **Computers over SSH:** a terminal on your server, and a new branch in its own folder there, with
  Windows' own `ssh` and your keys. Open its terminal once to accept a new computer's key.
- **Phone without Tailscale:** a public address for the phone page through Cloudflare's
  `cloudflared` (you install that). Only paired phones get past its sign-in page. The address is a
  new one each time, so you pair the phone again then.
- **Team chat and webhooks:** a short line in Slack, Discord or Telegram when a chat is done, stops
  or waits for you (not while you look at it, nor for a muted chat): its name, the project and a
  sentence, never code. **Other programs may start chats here** lets a CI job start one, with a
  signed request to the phone page's address; the window has the key and a script to copy. It only
  reaches projects you have in Codoh, and can't give full access or use your secrets. The addresses
  and the key are kept encrypted for your Windows account.
- **Commits and rules:** leave out "Co-Authored-By" (in commits and pull requests made in Codoh, and
  by Claude Code), and have every commit message start with its kind (`feat: …`). It also shows what's
  turned off on this computer.

**Rules for a team's computers:** a `policy.json` in `%PROGRAMDATA%\Codoh`, or the same names as
values under `HKLM\Software\Policies\Codoh` (the registry wins), for example:

```json
{"organization": "Acme", "disallow_full_access": true, "disallow_cloud": true,
 "disallow_phone_terminal": true, "disallow_mods": true,
 "force_strip_co_author": true, "commit_convention": "conventional"}
```

They hold at once, also for chats that had full access. A file that can't be read turns off
everything it could, and the window says so. They keep Codoh to them, not somebody who can change
the file.

**Goals:** `/goal make the tests pass --verify "pytest -q" --turns 8`. The agent goes on by itself
until it says the goal is reached and the check works, at most 5 replies unless you say more (20
at most). The bar above the message box shows how far it is, with **Stop** and **Go on**. A check is
a command, so it's only taken from Codoh's window (or from a phone that may use the terminal).

**Without a window:** `python -m codoh serve` runs Codoh for a browser: it prints its address and
a link that pairs the browser. `--port` and `--host` change where it listens; without them only
this computer reaches it.

**Pull requests** (the Changes panel, or a chat's ⋯): the branch's pull request and its checks, and **Create pull
request** when there's none. With `gh` it's made right away; without it, or on GitLab and Bitbucket, the branch is
pushed and the site's form opens, filled in.

**Notes on a diff** (the Changes panel): point at a line and press **+**. Your notes go to the agent together,
with **Send**.

**In Preview**, the pencil edits a file right there (Ctrl+S saves; if an agent changed it meanwhile, it isn't
overwritten). On a page of your dev server, the wand lets you click an element: what it is and how it
looks goes into your message.

**The interactive terminal** (the arrow in the terminal's bar) is a real one, for programs that ask things or fill the
screen. **Open in the agent's own program** (a chat's ⋯) goes on with the same conversation in Claude Code, Codex,
Antigravity or OpenCode itself.

**Themes** (Settings → Themes): five dark ones (Indigo Night, Abdoh Night, Neon Sunset, Deep Ocean,
Ember), five light ones (Indigo Day, Abdoh Day, Cherry Blossom, Citrus, Lagoon), or follow Windows.
A click colours the window and the phone app at once.

**Your own themes** (Settings → Themes → Your themes): give it a name and describe it ("dark
forest green, cream text, rounded and soft"), then press **Create with AI**. Codoh makes the theme
in a **Themes** folder, wears it, and opens a chat there where your own AI (any plan: Claude,
ChatGPT, Gemini) writes it. Every change shows at once, in the window and on the phone, while the
AI is still working. A theme is `theme.json` (its colours: only the background and an accent are
needed, Codoh works out the rest) and an optional `theme.css`, in
`%APPDATA%\Codoh\Themes\<name>\`. **Edit with AI** goes back to the theme's own chat (a new
one only when it has none), **Delete** removes it. Only the look changes, never what Codoh does.
The Themes folder isn't one of your projects: it stays out of the list on the left, and each
theme's card opens its chat ("Chat · 2 h ago"); in that chat a **Themes** chip leads back.

**Change Codoh** (Settings → Customize): say what you'd like different ("hide the Run chip",
"rename Terminal to Shell", "add a Fork button to the top bar", "make the message box taller")
and press **Change it**. Codoh opens a chat in its `mods` folder (`%APPDATA%\Codoh\mods\`, a git
repository, so each change can be undone) where your own AI writes a **mod**: `mod.json` (its name
and whether it's on) and a `mod.css` and/or `mod.js`. When its reply is done, Codoh reloads and
shows it. The list under the box switches each mod on or off, renames it, deletes it, or
**Ask to change this**; **Turn all off** switches them all off. A mod can hide, rename or move
what's on the page and add a menu item or a button for something Codoh already does. It can't
change how Codoh works inside (how it runs the agents, what it sends them, its settings): that's
Codoh's Python, built into Codoh.exe and replaced by every update. A mod that breaks is switched
off by itself, with a note. If one ever gets in the way, hold **Shift** while Codoh opens, or use
the tray's **Open without mods**. Mods are only for the window, never the phone app. Abdoh can
start one too: "tell Codoh to hide the Run chip".

**On the phone** (the ⋯ menu): turn notifications on (on an iPhone, from the app on the Home
Screen; when they're blocked it says where to allow them), pick a theme just for the phone or keep
**Same as computer** (your own themes are there too), and the text size of the chats.

**A command that never ends** (Settings → AI & Orchestrator): a command an agent runs that is
still going after 10 minutes (or the time you pick, or never) is stopped. It was most likely
waiting for input nobody could give. Only that command stops: the agent hears it failed and goes on.

**Calls** show Codoh's logo, whether it listens, thinks or speaks, and how long the call has been
on, but not what was said. Talk over Codoh to cut in.

**Dictation** (Settings → Voice & Dictation): pick the speech model (Parakeet v3 is recommended,
and runs on the graphics card when Abdoh has downloaded the full-size model for it) and the
microphone. The list shows what's plugged in right now; while your microphone is unplugged, Codoh
listens with Windows' default one. What you say shows grey while it's still being heard. When you
stop, Codoh's orchestrator AI tidies it into a clear message (punctuation, sentences a pause cut
in two joined again, brackets and bullet points where you listed things), and it turns white. It
also leaves out what you said twice by accident, false starts, what you took back ("no wait, call
it tools") and "um", and corrects a misheard word when the words used in the chat make clear which
one you meant. It never adds or answers anything: when its text doesn't say what you said any more,
yours stays. When words were left out or changed, a line above the box says how many; **As I said
it** there, or Ctrl+Z, brings your own words back. Press Enter during the tidy-up and it's sent as
soon as it's done (a few seconds, for a long message up to 20; when the AI is slower, or you press
Esc, the text stays as you said it). Typing into it keeps your own words. **Shift+Enter** while you
speak starts a new line, twice an empty one; the tidy-up keeps your lines. "Tidy up voice typing with AI" turns this off; the phone does the same.

**Lanes.** Beside each answer runs a line in the colour of the AI that gave it (Claude orange,
ChatGPT green, Gemini blue, ...), so you see at a glance who did what when a chat goes from one to
another. Each stop on it is something the AI did; amber waits for you, and a check ends it. Agents
that work side by side have their colour along the top.

**The message box** is as wide as the chat. Its controls stay on one row: when the window is
narrow, the labels get shorter, then mode, where it runs and effort fold into one button (click
it for all three), and a long model name ends in "…".

**The model menu** has a section for each plan (Claude, ChatGPT, Gemini, OpenRouter). They're closed
at first, with the model you use now next to its plan; the ones you open stay open, also after a
restart. The search on top looks in every plan. The phone app has the same menu.

**Effort** offers only what the chosen model has. A Gemini model whose effort is part of its name
("Gemini 3 Pro (High)", "(Low)") is one model in the list with its efforts: picking an effort
picks that variant. A model with no effort setting says so; switching to a model without your
effort picks the nearest one and tells you.
The phone's **New chat** has an **Effort** chip too, for the chat you're about to start.

**The box's ⋯** (next to the paper clip) holds what belongs to talking with the agent: **Usage**,
**Context**, **Compact now**, **Skills**, **Commands** (the `/` menu) and **Start afresh** (`/clear`).
The chat's ⋯ (top right) is about the chat; the ⋯ by Codoh's name about the app.

**New chats here…** (a project's ⋯): what a new chat in it starts with: model, access, effort and where it
runs. It counts everywhere, also on the phone, by voice and from Abdoh. **Same as this chat** takes over
the open chat's. Without it, a new chat goes on like the open one. A model that isn't there any more is
replaced by the usual one, and Codoh says so. They stay on this PC, out of the backup.

**Saved prompts:** a text you use often. Save one with the bookmark on one of your messages, or in the
box's ⋯ (**Save as a prompt**, or **Your prompts** to change and delete them). They come first in the
`/` menu, as "Yours", and in Ctrl+K; picking one puts its text in the box, not sent yet. `{words in
braces}` are places to fill in: the first is selected, **Tab** goes to the next (the phone asks for
them). A prompt is for every project, or only for one. They're in `prompts.json`, and in a backup.

**Agents** (in the box, next to the context ring): once the agent calls a subagent (Claude
Code's Task, to search the web or look through the code), an **Agents** button shows with how
many there are; it isn't there before (on a narrow window it's in the box's ⋯). It opens the
**Agent map**: the chat's own agent (its model and how full its context is) and under it each
subagent, with what it is doing now or how it ended, how many steps it took and how long. A
click on one opens its card in the chat (its folded steps too) and shows it.

**Usage** (the box's ⋯, and the phone's ⋯ menu): how much of each connected plan is used,
with when it resets: Claude's 5-hour and weekly limits, Codex's (ChatGPT), Antigravity's (Gemini:
each model's quota, asked with `agy usage --json`) and OpenRouter's credit.
It's read from what the plans report while they work; with Claude idle for 10 minutes, opening it
asks Claude Code once with the smallest model. The ⋯ button gets a dot when a plan is at 90%.

**Spending** (the ⋯ by Codoh's name, the box's ⋯, the Usage panel, `/spending`, and the phone's ⋯
menu): what the tokens of each plan are worth, for the last 24 hours, 7 days and 30 days, by day,
plan, model and project.
- **Custom** shows the days you pick (from, to), or this month and last month with one click. One day
  has a bar per hour, up to two months a bar per day, more than that a bar per week. Codoh keeps the
  numbers for a year; how far back they go at the start depends on the logs that are still there
  (Claude Code deletes its own after 30 days).
- For a Claude, ChatGPT or Gemini plan it's what the same tokens would cost with an API key: you
  don't pay it. Open a plan and type what it costs you a month to see how many times over you use it.
  For OpenRouter it's money you paid, with OpenRouter's own count of your key next to it.
- Claude Code, Codex and Antigravity write each reply's tokens in their own logs on this computer
  (`~/.claude/projects`, `~/.codex/sessions`, `~/.gemini`), so the last weeks are there from the start, with
  what you did outside Codoh. Codoh reads only the numbers, model, time and folder, and only while the
  page is open. OpenCode is counted from its first reply in Codoh on. Tasks in the cloud aren't
  counted.
- The prices are today's, from OpenRouter's public list, asked at most once a day. Everything stays
  in `spending/` in Codoh's data folder.

**Voice calls** (the phone-handset button next to the microphone, and on the phone app next to
its microphone): a hands-free talk with Codoh. Just talk; it answers out loud and you can talk
over it. Quick things are done at once without asking an AI: "stop", "yes" or "no" when it is
waiting for an approval, "hang up". Everything else is answered by **the chat's own agent**: a copy
of its session, started with the call, so it knows all it read, did and said and answers in about a
second, while the agent itself works on undisturbed. The copy only talks: it may read, every change
is refused, and it leaves no session file. With each question it's told what the agent did since.
It uses the chat's plan as a message does (at low effort; the session's prompt cache is kept). A new
chat, one in the cloud, agents side by side and OpenRouter have no session to copy: there Codoh's
orchestrator AI answers, as it does when Settings → Voice → "The chat's own agent answers calls" is
off, or its plan is used up. Either can act:
- tell the agent something ("tell it to add a test"), stop it, skip a step, answer its question;
- allow or deny what it waits for. That may be another chat than the one the call is about: Codoh
  then says which ("Allowed in "Fix login"."). A bare "yes" only counts for the chat of the call,
  or the one Codoh asked about out loud last;
- change the chat's model, mode, effort or place ("give it full access", "switch it to Opus with
  high effort", "run it in the cloud"). If a name fits two models it asks which;
- open another chat ("let's talk about the login chat"), start a new one, or rename this one;
- change Codoh's own settings ("use the ocean theme", "make new chats start in full access",
  "turn off the spoken notices", "speak a bit faster"): the theme, the mode, effort and place of
  new chats, steps without asking first, going on when a limit resets, the longest command, the
  spoken notices, the music during them and hearing your answer to them, the voice and its speed, talking over it, the
  chat's own agent answering calls, tidy dictation, updates, the phone app
  and starting with Windows. Keys, accounts and paired phones are only changed on the page.
Abdoh can do all of this too ("Hey Abdoh, set Codoh's theme to ocean", "give Codoh full access").
Mute and End are on the call window; **Esc** ends it. Talking over Codoh works as it does with Abdoh:
what the speakers play is taken back out of the microphone (the same echo canceller), so an
ordinary "okay, got it" stops it, even on a laptop's own speakers; without the echo canceller it
goes by loudness. Settings → Voice → "Talk over Codoh on a call" turns talking-over off.
It needs a speech model (Settings → Voice & Dictation). On the desktop the call uses your
microphone and Codoh's voice; on the phone the phone listens and speaks, and your computer
only does the hearing and the thinking. The microphone is borrowed from Abdoh while a call runs.
The orchestrator AI knows the chat the call was started from too: its conversation, what each agent
said and did, its to-do list and git's changes in its folder, and it can read a file there.
Open another chat during the call and it says so ("Now on …") and goes on about that one.

**Answering Codoh when it talks to you**, without its window or a call: after a spoken notice
("Codoh wants to run a command: run the tests. Allow it?", "Codoh is done: …") a soft note sounds and
Codoh hears you for a few seconds (9 after a question, 6 after other news). You can also talk over
the notice. What you say is done as on a call, in the notice's chat: "yes, allow it", "no, use pnpm
instead", "switch it to Opus", "great, now add tests"; "thanks" ends it, and so does saying nothing.
It keeps listening a few seconds after each answer. The window shows a small sign meanwhile; its ×
stops it.
- What isn't meant for Codoh (someone else in the room, a film) is left alone: the chat's agent
  decides that, so talk in the room right after a notice costs one short question on its plan. The
  speech model and the agent's copy are only started once somebody talks.
- "Hey Abdoh" works meanwhile: Abdoh keeps the microphone too, and what you say to Abdoh isn't taken
  for an answer.
- During a call with others (another program uses the microphone, like Discord) it listens too, and
  stops when you talk over it. Settings → Voice → "Listen during calls" (on) turns that off. What you
  say to the others isn't for Codoh, which ignores it.
- Codoh doesn't listen while another notice waits to be said, or without a speech model on the
  computer.
- Settings → Voice → "Speak up during calls" (on) off: no notice is said while another program uses
  the microphone. The notification comes as always, and a few seconds after the call you hear the
  notice, or how many chats had news. What you're told on a call with Codoh itself stays.
- Settings → Voice → "Hear your answer": after every alert (the default), only when it asks
  something, or off.
- Music and videos pause while Codoh says a notice and come back after it, whether Abdoh runs or
  not. Settings → Voice → "Music while Codoh talks": pause (the default), lower, or leave it. While
  Abdoh runs, it does this its own way (Abdoh's Settings). A live call is never paused.
During a call the news is said in the call, on the computer and on the phone, once nobody is talking;
while you dictate it waits until you're done.

**Where a chat runs** (the "Here / Cloud / Auto" button in the composer; Settings → General for
new chats; the chat's menu on the phone): on this computer, in the cloud, or **Let Codoh choose**
(a long job such as "migrate every page" goes to the cloud, a quick one stays; for a longer
request the rule doesn't know, the orchestrator AI says). Typing a long job in a chat that runs
here offers **Run it in the cloud**.

In the cloud the chat's agent works on its maker's computers, with your own plan:

1. Codoh pushes a copy of your folder as it is now, uncommitted work included, to a temporary
   branch on the project's GitHub (`claude/codoh-…` or `codoh/cloud-…`). Your own branch and files
   aren't touched. What `.gitignore` names stays here, and so do `.env` and key files. **In a
   public repository that copy is public too.**
2. The agent starts there and works on. Close Codoh or turn the computer off if you like: Codoh
   picks the task up again when it's opened.
3. **What it asks comes to you.** While it waits the chat says **Needs you**, and your phone and
   Abdoh say so too, like for a chat on your computer. Antigravity's questions are cards you answer
   in the chat, also from the phone (the chat's mode answers them where it can). Where Claude's
   cloud waits for something only claude.ai can show, the card says what and opens it. When
   nothing was heard for half an hour, the card says that too.
4. The agent ends every turn with an answer, which shows in the chat, also when it changed no
   files. It travels as the message of a last commit on the temporary branch, so whoever sees the
   project on GitHub can read it there. A question in it becomes a card: your answer goes on in
   the same task.
5. When its work is back, the card offers **Bring back** (the changes go into your folder,
   uncommitted: look them over in Changes), **Open a pull request**, and the task's own page. If
   you changed the same lines meanwhile, nothing is put in and the card names the branch.

More messages go on in the same task until you bring its work back. The temporary branch stays on
GitHub until you delete it. Steps with several models always run on your computer.

A new cloud task takes the chat's choices that its agent has there: Claude Code its model, effort
and mode, Codex its model, Antigravity its model, effort and mode. The agent works on a copy there,
and nothing reaches your folder before **Bring back**: so Claude Code works without asking in every
mode (as Auto-edit, which runs commands too), and with **Plan** all of them only make a plan. What
Antigravity asks for is allowed by itself with Full access, and changes to files with Auto-edit too.
Follow-ups in the same task keep the model and effort it started with. **Stop** stops an Antigravity task. Claude Code's and Codex's cloud
tasks can't be stopped from Codoh: the Stop button becomes **Stop on claude.ai** (or ChatGPT),
which opens the task's page. Abdoh can
do all of it too: "run this Codoh chat in the cloud", "bring back the cloud's changes", "make a
cloud chat in my app folder and have it fix the tests".

What each agent needs, once (**Set up the cloud** in the same menu, or Settings → AI → In the
cloud, says what's missing and opens the right page or window). That list says **Ready** once a
task has started there (for Antigravity: once its first questions are answered), **Not tried yet**
when all is well on this PC but Codoh can't see whether GitHub is connected there, or what's wrong:

| Agent | Set up | Good to know |
|---|---|---|
| Claude Code | sign in on [claude.ai/code](https://claude.ai/code) and install [Claude's GitHub app](https://github.com/apps/claude) on the repository (signing in with GitHub isn't enough); if you only used it in VS Code, answer its first questions in the window Codoh opens | stop it on claude.ai |
| Codex | connect GitHub on [chatgpt.com/codex](https://chatgpt.com/codex) and make an environment; a Codex version with `exec --cloud` | it also streams what it does |
| Antigravity | finish its first questions and sign in, in the window Codoh opens | its terminal runs hidden while Codoh waits. What it asks before doing something is up to Antigravity's own permissions. It allows a few running cloud tasks at once |

The project must be a git repository with a commit and an `origin` on GitHub. What can't run in the
cloud runs here, and the chat says why.

**Codoh** is a coding assistant like
Codex or T3 Code, on your own plans. **Open a folder**, start a chat, and ask: "find and fix the
bug in the forecast", "write tests for the parser", "review my uncommitted changes". The model
reads and searches the code, changes files and runs commands (tests, builds, git) in that folder,
and you see each step as a card: what it read or searched, each change with its diff (+/− lines),
each command with its output. The steps between two of its messages fold into one line ("Ran 3
commands, read 2 files, changed 1 file (+12 −3)"): click it to open them. One that needs you (an
approval, a question) always shows; once you've answered an approval it becomes a step too
("Allowed to run …") and folds with the others. Your answers to a question card stay on the
card, not as a message from you. **Show every step** in the chat's ⋯ menu keeps them open.

- **Chats without a project**: for general things (a question, a text, a plan, a small tool) there's
  **No project**, on top of your projects in the list; also on the start page, in Ctrl+K, on the
  phone, and by voice ("ask Codoh, without a project, to plan my week"). These chats work in
  `Documents\Codoh\No project`, made with the first one, so you find the files they make there.
  They aren't told about each other, as the chats of a project are. Hide or move its line like
  any project's; what needs git (the cloud, its own copy) can't be picked there.
- **One list of models**, in your AI order (Settings → AI), switched any time in the composer:
  Claude's (through Claude Code, your Claude plan: Default, Opus, Sonnet, Fable, Haiku, as Claude
  Code lists them) and your ChatGPT plan's (through Codex, as Codex lists them). Each chat runs
  an **agent** (the program that does the work: Claude Code for Claude, Codex for ChatGPT) on an
  **account** (whose plan pays) with a **model**, and every answer says who wrote it ("Opus ·
  Claude Code · your Claude plan") when it's someone else than the answer before.
- **Codex for your ChatGPT plan**: Codoh's ChatGPT chats run **Codex**, OpenAI's own coding
  agent. Set it up once with **Set up** on the ChatGPT card of Codoh's start page, or in
  Codoh's Settings → AI: it downloads OpenAI's Windows
  package from Codex's GitHub releases (about 200 MB, into `agents/codex/<version>` in Abdoh's
  data folder, checked against the release's SHA-256 before it's used), then Codex's own **Sign
  in with ChatGPT** opens OpenAI's page in your browser. It's a sign-in of its own: the one
  Abdoh has for its answers can't be handed to Codex (OpenAI keeps that for its own apps). A
  Codex you installed yourself (a `codex.exe` on the PATH, 0.159 or newer) and a sign-in it
  already has (`~/.codex`) are used as they are. Sign out there too. Codoh's earlier ChatGPT
  chats (Codoh's own tools, before Codex) go on with Codex, which gets a summary of them.
- **The agents stay up to date** (Settings → AI → *Keep the agents up to date*, on by default,
  `update_agents` in Codoh's `config.yaml`): a minute after Codoh starts and then every 6 hours,
  Codoh runs `claude update` and `agy update`, and fetches a newer Codex release next to the one
  in use (the two newest are kept). Then it asks each one for its models again, so a new model
  shows in the pickers without you doing anything. An agent with a chat at work waits 15
  minutes. Claude Code's copy inside VS Code's extension and a Codex you installed yourself are
  left alone: VS Code and you keep those new. Claude Code's update is a big download (about
  330 MB), so Codoh gives an update up to 30 minutes.
- **The model menu stays current**: Codoh asks Claude Code and OpenRouter for their models again
  every hour, window open or not, and Codex and Antigravity every 10 minutes. When a list changes
  (a new model, or an agent that updated), the open window takes the new list by itself. The menu
  also asks for the latest list each time you open it, and the phone does after a minute.
- **OpenRouter's models**, with your OpenRouter key (Settings → AI), paid from your OpenRouter
  credit: the model menu lists the ones that can use tools, with a search box (there are
  hundreds) and each one's price. Each runs in the agent of its maker: Anthropic's in **Claude
  Code** (pointed at OpenRouter in that process only; your Claude sign-in isn't touched),
  OpenAI's in **Codex** (with a Codex home of Abdoh's, `agents/codex-openrouter`, so your own
  Codex setup isn't touched), and all the others (Gemini, Qwen, GLM, DeepSeek, Kimi, ...) in
  **OpenCode**, which Abdoh downloads from OpenCode's GitHub releases the first time (checked
  against the release's SHA-256, into `agents/opencode`). **Runs in** at the end of the model
  menu moves a chat's model to another agent ("run Qwen in Codex"); a model whose agent isn't
  installed runs in OpenCode. The key goes only into that agent's own environment, never into a
  file or the log. Codoh checks the credit before each step (when OpenRouter tells it), says
  when it's low, refuses when it's used up, and says after a step about what it cost.
- **Antigravity for your Gemini plan**: Codoh's Gemini chats run **Antigravity**, Google's coding
  agent (`agy acp`, the Agent Client Protocol, as Zed and T3 Code use it), signed in to your
  Google account. Set it up with **Set up** on the Gemini card of Codoh's start page, or in
  Settings → AI → Gemini plan. Its edits, commands, searches and plan show as the same cards;
  what it asks before doing shows as an approval card; a chat goes on in the same Antigravity
  session after Abdoh restarts. Codoh's modes are Antigravity's own (default, accept-edits,
  plan, auto), and Effort is its thinking level. Keys in your environment (`GEMINI_API_KEY`,
  `GOOGLE_API_KEY`) aren't passed to it, so your plan pays.
- **One task, several agents**: name more than one model in a message ("Plan the cache with Opus
  5.5, then review the plan with GPT-6.2, then implement it with Sonnet", or "@opus plan it then
  @gpt review it") and it becomes **steps**, run one after another in the same folder. A plan card
  shows them first: each step's model (pick another; a name Codoh doesn't know, or one that could
  be several, asks), its effort (the chat's until you pick one; in a discussion each model has its
  own, and your chat keeps the effort it had), what it does (**Plan**, **Review** and **Discuss** only read; **Change**
  works as the chat's mode allows) and its task (edit it); **Run**, or **Cancel**. Tick **Next
  time, run steps without asking** to skip the card (`codoh_steps_at_once`); by voice and from
  the phone they run at once. Each step gets the whole goal, what the steps before it answered
  (the last one in full) and what changed in the folder so far (git). Each step is a section
  with its agent, model, time and its own cards; a finished one folds to a line ("Opus 5.5
  planned: 6 steps") that opens. The last step (the summary or the plan the run was for) stays
  open. What you type meanwhile goes to the step that's running. A
  step that fails offers **Retry**, **Another model**, **Skip** or **Stop**; a used-up limit
  moves the step to your next account by itself; Stop (Esc) stops the whole run, and one cut by
  a restart shows **Continue**. Steps are found by simple rules (a part that names a model
  starts a step; "then", "after that", "finally" and ";" separate them), so check the card.
- **Agents discuss**: "Let Opus and GPT-6.2 discuss the plan", "have Opus and GPT agree on how
  to fix the login bug, then implement it with Sonnet" makes a discussion step: two or three
  models take turns, all only reading. The first proposes, the next says what it agrees with
  and would change, the first revises, and so on; a turn that has nothing left to change ends
  with AGREED ("Opus 5.5 agrees."). It ends when they all agree in a row, after the rounds asked
  for (3 unless you say "for 5 rounds", 6 at most), or on Stop. Then the first writes **the plan
  they agreed on** (and what they still disagree on), which the next step gets. It reads as a
  group chat with each agent's name and colour; the header shows the round and whose turn it
  is. Type while they talk and your words go into the next turn, as yours. Each turn starts
  that model's agent, so turns between Claude Code and Codex take a few seconds more.
- **"You" is the chat's own model**: in a Gemini chat, "I want you to have a discussion with
  @opus about this, then you finalize" is a discussion between Gemini and Opus that Gemini leads
  (whoever is said first leads, and writes the plan they agreed on), and "@opus plan it, then
  you implement it" has the chat's model implement. A model named in the same part wins over
  "you". "Then Gemini writes the final plan" after a discussion Gemini leads is part of that
  discussion, not a step of its own.
- **Your plans first**: a model on one of your plans (Claude, ChatGPT, Gemini) is picked over
  the same model on OpenRouter, which costs credit; OpenRouter's is used only when no plan has
  it, or when you say so. Say the account right after a name to choose: "Gemini 4 Neon (from my
  Gemini plan)", "Opus on my Claude plan", "Qwen via OpenRouter". When a name fits several of a
  plan's models ("Gemini 4 Neon": High, Medium, ...), a discussion takes the chat's own one,
  else the first. On the plan card, a model paid from OpenRouter says **OpenRouter** on its
  pill; click any pill to pick another.
- **Steps by voice**: say the whole thing to Abdoh ("tell Codoh to plan it with Opus, then
  have Sonnet build it") and the steps start at once. "What is Codoh doing?" and "what did
  Astra say?" are answered from each step and turn, by the model's name. "Skip this step" stops
  the step running now and goes on with the next one (the page shows **Skip this step** under
  it too). "Tell Astra to also check the tests" is for one agent: it gets it now if it's
  working (in a discussion, in its next turn, marked for it), else with its step when that
  begins. "Stop" stops the run, a discussion, or a failed run that waits for you.
- **Away from the computer**: when no key or mouse was touched for 5 minutes, or the computer
  is locked, what any Codoh chat needs (an approval, an answer) and what it finished (each step,
  and the whole run) also goes to every paired phone as a notification. A tap opens that chat
  on the phone, with Allow and Deny. At the computer, Abdoh says them as before. Windows only.
- **Point at files and folders with @**: type **@** in the composer and the project's files and
  folders show, best match first, as you type (↑ ↓, Enter or Tab to pick, Esc to close); the
  pick goes in as `@path` and the agent reads that file or folder. Switch the model with the
  model chip under the box instead; old messages that start with "@opus" still work.
- **Commands with /**: type **/** at the start of the box (or of a line) for a list, filtered as
  you type (↑ ↓, Enter or Tab, Esc). Codoh's own come first and run in Codoh, for every agent:
  `/usage`, `/clear` (a fresh start: the agent forgets the chat, the messages stay on the page),
  `/model`, `/effort`, `/mode`. Below are the agent's own commands and skills, by where they come
  from (built in, this project, your skills, plugins): Claude Code's (asked in the project's
  folder before the chat starts), Antigravity's, and Codex's skills (picked as `$name`). Picking
  one puts it in the box and it goes to the agent as typed; one the chat's agent doesn't have
  (after a change of model) isn't sent. Claude Code's commands that only work in its terminal
  (`/config`, `/login`, ...) aren't listed. The phone's box has the same list.
- **Skills**: `/skills`, or **Skills** in the open chat's ⋯ menu, lists the agent's skills and
  commands as the `/` menu groups them, with the SKILL.md each lives in (**Open** shows it in
  Preview) and **Open the folder** for each place. **Add a skill**: a name (small letters,
  digits and dashes) and when to use it; Codoh writes a SKILL.md to fill in, for this project or
  every project, where the chat's agent looks: Claude Code `.claude/skills/` (`~/.claude/skills/`),
  Codex `.codex/skills/` (`~/.codex/skills/`), Antigravity `.agents/skills/`
  (`~/.gemini/config/skills/`). The agent starts afresh between replies to pick it up (its
  session goes on). Codoh never deletes a skill: delete its folder for that.
- **What a reply changed, and Edit from here** (in a git project): before and after each reply
  Codoh keeps a snapshot of the project's files, in hidden refs (`refs/codoh/checkpoints/...`)
  that leave your branch, index and stash alone; they go when the chat is deleted for good, or after 30
  days. Under a reply that changed files, **N files changed +a −r** shows what that reply did,
  file by file. Hover one of your messages for the pencil, **Edit from here**: the chat goes
  back to before that message, which comes back to the box to change and send again. **Take
  back the files too** puts back the files this chat changed since; **Keep the files as they
  are** only cuts the chat. **Undo** in the toast brings both back. Several chats and you can
  work in one folder at once: only the chat's own changes count and go back. Codoh knows them by
  the files its steps edited, and by when its commands ran (one longer than 10 seconds has to name
  the file). A file somebody else changed too, or
  that Codoh isn't sure about, is listed apart and stays as it is unless you tick it. (A file you
  save yourself just while a short command of the chat runs can't be told apart from what the
  command did.) Claude Code goes on from that point of its session, Codex rolls
  its thread back; another agent starts afresh with a summary. Not while a reply is running.
- **Earlier messages with ↑**: in an empty box, ↑ brings back the chat's earlier messages,
  newest first, ↓ goes forward again (and back to the empty box); typing ends it. What you
  were typing waits in each chat's box, with the photos and files you picked, when you switch
  chats and even after a restart; on the phone too.
- **Ctrl+K** searches everything at once: chats (their titles and last replies), projects, the
  open project's files, its Run scripts, Codoh's commands and the settings pages, and from three
  letters on the messages of every chat ("Message"). An exact
  title comes first; ↑↓ to choose, Enter opens it (a chat, a file in Preview, a run in the
  terminal, a settings page), Esc closes.
- **Search in every chat**: type in **Search chats** above the list. The titles that match come
  first, and from three letters on **In the messages** shows the chats where one message (yours,
  a reply or a plan) has all the words, the latest first, with the words marked. A click opens the
  chat at that message, with Ctrl+F's bar on the same words. Linked computers are asked at the same
  time, each shows when it answers. With very many chats it stops after a moment and offers
  **Search older ones**. Nothing is indexed or sent anywhere. On the phone: the same field above
  the chats.
- **The next chat that needs you**: **Ctrl+J** goes to the next chat that waits for you, then to the
  ones that finished since you looked. While others wait, "2 need you" is over the list (and in the
  top bar when the list is hidden); a click does the same. **Ctrl+N** starts a chat in this project.
- **Two chats side by side**: Ctrl+click a chat in the list, or its ⋯ menu → **Open beside this one**.
  Drag the border between them; a double-click makes both the same size. The thin line shows the one
  you use: keys, chats you open and "this chat" by voice go to it. The list, the side panel and the
  terminal belong to the left one, so opening the changes or the terminal from the right one swaps
  them first; ⇄ does it by hand. **Ctrl+\\** (Ctrl+# on a German keyboard) closes the second one and
  brings it back; the chat goes on. In a window under 1,100 px one of them shows, with tabs over it.
  By voice: "open the login chat beside this one", "swap the two chats". The second chat takes about
  13 MB while it's open, nothing when it's closed.
- **Send later**: hold or right-click the send button: in an hour, tonight, tomorrow morning, when
  the limit resets, or a time you pick. **Goes at 2 AM** waits over the box, where you can send it
  now, change it or drop it, and the chats list shows the time. If the computer sleeps by then, tick
  **Wake it up for this**; if the chat asks before it changes files, let it go ahead for this message
  only. A message whose time passed while Codoh was closed isn't sent by itself after an hour: it
  asks. On the phone, hold the send button.
- **Quiet times** (Settings → Voice; off until you switch them on): nothing is said and the phone
  doesn't ring, while the list still shows everything. A chat you write to in that time still tells
  you, and afterwards you hear one sentence: "While it was quiet, 3 chats finished and 1 needs you."
  **Mute** in a chat's menu (also on the phone) does it for one chat, until you unmute it. By voice:
  "mute this chat", "Codoh quiet from 10 to 7".
- **Open in Codoh** on a folder in Explorer (Settings → General; off until you switch it on, or tick it
  in the installer): the project opens with its latest chat, or a new one. Windows 11 shows it under
  **Show more options**. From a terminal: `Codoh.exe open "C:\my\project"`.
- **Save as a document** (a chat's menu): one web page with its pictures inside, that opens anywhere
  and prints well, or Markdown; with the steps too if you want them. **Copy all** copies the Markdown.
  On the phone, **Save or share** puts it into the phone's own share menu. Look through it before you
  share it: it has everything that was said.
- **Projects are cards**: click one to fold it, and again to unfold it. Folded, it shows how many
  chats it has, and whether one needs you, works or is done. **Fold all projects** is in a
  project's menu (⋯, or a right-click). The phone folds them the same way.
- **Hide a project**: **Hide project** in its menu takes it out of the list with its chats, on the
  computer and the phone, with Undo. Nothing in it changes and its chats go on working; one that
  needs you still counts in "2 need you", and search still finds them. The card **Hidden projects** in
  the list opens to show them: the eye brings one back; so does a new chat there, or opening the
  folder. In **Customize the window** the card is always open; drag it where you like, and choose
  whether it's there only while something is hidden, always (the pin), or never (the eye).
- **Hide a chat**: that's **Archive**: in a chat's menu it takes it out of the list (with Undo), so the list stays
  short and light. **Archived (12)** at the end of the list opens them, search still finds them, and
  a new message brings a chat back. **Archive older chats…** in a project's menu does it for the ones
  not used for a month; it says how many first. A chat that works, waits for you or still has a
  message to send stays. On the phone: the same in the chat's menu and at the end of the list.
- **Search in the project's files**: **In the text** next to the Files panel's search field looks
  inside the files (not in what git ignores), at most 200 lines; a click opens the file at that
  line. On the phone, the Files tab shows them under the names. The changed files (from 8 on), the
  branches (from 10 on) and the skills have a search field too, and Ctrl+F finds words in the
  terminal when you're in it.
- **Run**: the **Run** pill in the chat's top bar lists the project's scripts: `package.json`
  scripts (with npm, pnpm, yarn or bun, by the lock file), `pyproject.toml` scripts, `Makefile`
  targets and Django's `manage.py runserver`. **Add a command** keeps one of your own (a name,
  a command and, if you like, its preview address) for that folder in Codoh's own store:
  nothing is written into the project. A run opens as a tab of its own name in the terminal,
  with its Stop button; when its output shows a local address
  (`http://localhost:5173/`), **Open in Preview** shows the page in Preview's tabs. A running
  one is marked in Run: pick it to see it, or stop it there. On the phone: **Run** in the
  chat's menu runs or stops one (with "Allow terminal from phone" on).
- **Fork a chat**: `/fork` (or **Fork** in the chat's ⋯ menu) makes a new chat, "Fork of …",
  in the same folder with the same model and the conversation so far; the first chat stays as it
  is. **Fork from here**, on a reply's "Done" line or by one of your messages, keeps the
  conversation up to that reply. Claude Code and Codex go on in their own copy of the session
  (from any reply), Antigravity too from the last reply; otherwise the agent starts afresh with
  a summary of what was kept. Not from the end while a reply is running.
- **Chats that know about each other** (Settings → AI & Orchestrator, off at first): Codoh keeps a very
  small summary of each chat, and a new chat's agent gets the latest twenty of its project with your
  first message (not the ones you archived), so it knows what was done and what's open. A line in
  the chat says so.
  - They're in the project, in `.codoh/chats.md`: read, change or delete them as you like. Git doesn't
    see that folder, and your own `.gitignore` stays as it is.
  - One is written again about a minute after a reply, from the old one and what's new. Chats from
    before are caught up with a few at a time; until then the end of their last reply is told.
  - Who writes them: the orchestrator (Auto), or a model you pick. That model reads the chats.
- **A chat in its own copy**: two chats in one project don't get in each other's way when one works
  in a copy of it. For a new chat: **Here, in its own copy** in the "where it runs" menu by the
  message box. For one that has begun: **Go on in its own copy**, a fork that works there. When
  another chat is working in the project, Codoh offers it once.
  - After each reply a card says what's new: **Bring into my project** puts it in your folder, not
    committed, with Undo; **Look at the changes**; **Throw away**. The chat goes on in its copy.
  - You changed the same places? Then nothing is put in, and **Let the chat sort it out** gives
    the agent both versions. Bring it in afterwards.
  - Files that aren't in Git (`.env`) are offered once, and so is installing the packages, with the
    project's own command (`npm ci`, `uv sync`...).
  - The copy starts from your folder as it is, unsaved work too, on a branch `codoh/copy-…` that's
    never pushed. It's in `%LOCALAPPDATA%\Codoh\copies`; Settings → General lists every copy with its
    size. A deleted chat's copy stays as long as the chat can be brought back.
  - It needs a Git project with a commit in it, and a chat on this computer. In a copy, a chat can't go
    to the cloud or to another computer until you throw the copy away.
  - On the phone: a chip in **New chat**, the chat's menu, and the same card.
- **How full the context is**: a small ring by the send button fills as the chat's context
  does (amber from 70%, red from 90%); hover it for "38k of 1M tokens (4%)". Click it (or type
  `/context`) for the **Context** panel: what fills it (for Claude Code: system prompt, tools,
  MCP tools, memory files, skills, messages, the buffer it keeps, and what's free), when the
  agent compacts by itself, and **Compact now**. From 80% a line above the box offers to
  compact (× hides it until the chat is under 80% again). **Compact** (or `/compact`, with what
  to keep after it if you like) has the agent sum up the chat so far; a "Compacted: 410k → 31k"
  line marks it. While a reply runs it waits its turn like a message. Every agent: Claude Code
  and Antigravity run their own compact, Codex its `thread/compact/start`.
- **Open what you attached**: click a file you @-named (it opens in the preview, a folder shows
  in the tree) or a photo, PDF or file you added or pasted (it opens in a viewer, with **Open in
  its app**), in the composer and in messages you sent.
- **Files and web addresses are links** in answers, documents and the terminal: a file opens in
  Preview at its line, an address in your browser. A command such as `python src/app.py` keeps
  its words; only the file in it is the link.
- **Reply to parts of an answer**: select text in a reply and press **Reply**; the part goes
  into the message box as a quote, with the cursor below it so you can type at once. Select
  another part and press **Reply** again: it goes below what you wrote on the first, and so on,
  all in one message. Click a part's words (or ↑ / ↓) to go back to them; × (or Backspace at the
  start of its words) drops the quote and keeps your words. Dictation, @ and / work in every
  part, and it's the same on the phone.
- **Put part of a file in the message**: select anything in **Preview** (a word, a sentence, a
  block, also in a document shown as one) and press **Add to message**, or Ctrl+L. It goes in the
  message with the file's name and lines, so the agent knows exactly where it is, and you write
  below it. Add as many parts as you like, from several files and answers. Clicking line numbers
  offers the same for whole lines. A part's name opens the file there again. On the phone the
  file stays open, so you can pick the next part before you go back and write.
- **Find (Ctrl+F)**: in the chat, or in the file in **Preview** when you were last there (also
  the 🔍 buttons). Every match is lit; Enter or F3 goes to the next, Shift+Enter back, Esc
  closes. Folded steps aren't searched.
- **Back to the latest**: scrolled up while it answers, an arrow over the box takes you down;
  a dot on it means something new came in.
- **Line blocks**: a link like `forecast.ts:4-9` (or `#L4-L9`) opens Preview with the whole
  block lit, from its first line.
- **Preview shows the whole file** (up to 5 MB; past that a note and **Open in editor**), at
  the line asked for. Each file gets a **tab** (12 at most): × or a middle click closes one, a
  right-click offers Open to the side, Close the others and Copy path; **Ctrl+Tab**,
  **Ctrl+Shift+Tab** and **Ctrl+W** move between them and close one. **Side by side** (the
  button by the tabs, or Open to the side) shows two files with a divider to drag; in a narrow
  pane they're tabs again. Each tab keeps its place, and the tabs come back with the chat.
- **Refresh** (the side panel's ↻, or **F5** / **Ctrl+R** in the panel) reloads the tab you're
  on: Files, Preview (keeping your place), Changes or History (keeping the open commit).
- **The box keeps its size**: picking a model, mode, effort or place doesn't redraw it, so a
  long message keeps its height, its caret and its scroll. The keys (Enter to send,
  Shift+Enter for a new line, Esc to stop) are in the send button's tooltip.
- **Talk instead of typing**: the 🎤 button writes what you say into the box as you say it
  (pieces end at your pauses; the piece you're saying is read again as it grows). Press it
  again (or the ■) to stop, × to drop it. Enter or Send while you talk ends it and sends the
  message once all your words are in. With Munsit's Arabic recognition on, the text comes piece
  by piece instead (each read is a network call).
- **Chats named by AI**: a new chat gets a short name from what you asked (one small call to
  the AI Abdoh already uses); a name you gave is never replaced. **Name it with AI** in a
  chat's menu asks again.
- **The chats list is live**: the logo of a chat that works moves (Settings → Customize → "Working
  chats": breathe, turn, bounce or still; the phone does the same), one that waits for your
  answer says **Needs you**, and one that finished since you last looked is bold with **Done**
  (also in the phone app; reading it on either one clears it on both). **Draft** marks a chat
  with a message you didn't send yet.
- **When I send a message** (Settings → General): the chat goes to its end, or stays where you're
  reading (also on the phone). A button then leads down, and back to where you were.
- **Panes**: drag the border of the chats list or the right pane (Files, Preview, Changes,
  History) to resize it; drag far enough and it closes. **Ctrl+B** hides the chats list (a dot
  on its button shows other chats still working), and the right pane can fill the window (Esc
  brings it back). Sizes are kept.
- **The terminal** (the **Terminal** pill, or **Ctrl+`**) is a card that floats on the page:
  drag it by its bar to anywhere, make it bigger or smaller by any edge or corner, or pick
  **Small**, **Wide**, **Tall**, **Large** or **Docked** (under the chat) with the button next to
  its ×. A double-click on its bar makes it large, and back. It stays where you put it, also
  after a restart, and stays inside a smaller window; the chat's last lines move out from under
  it. Each chat has its own terminals, as tabs (**+** opens another). `exit` closes the one it's
  typed in, and the card with the last one; so does **×** on a tab.
- **Files and Preview follow the disk**: a file added, deleted, renamed or saved outside Codoh
  (Explorer, another editor) shows within 2 seconds, or at once when you come back to Codoh's
  window. Open folders stay open; a folder deleted outside closes. Only what changed is read
  again, and nothing is checked while the pane is closed.
- **Files outside the project**: a file an agent wrote or named by its full path elsewhere (a
  plan in its own folder) opens in Preview too, marked **Outside the project**; hover it for
  the whole path, the copy button copies it. Only on the computer, never from the phone.
- **Markdown files read as documents**: a `.md` file opens in Preview as a page, with an
  outline, tables, code and pictures; **Source** shows the text.
- **Photos and drawings in Preview**: a picture file (PNG, JPEG, GIF, WebP, AVIF, SVG, BMP, ICO,
  TIFF, PSD and a few more) opens in Preview at its full quality, whatever its size, from the
  tree, a link in an answer or something you attached. A click shows it at 100% there, another
  one all of it again; Ctrl and the mouse wheel (or **−** and **+**) zoom, a drag moves it. Its
  size is below it. An SVG has **Preview** and **Source**. iPhone photos in HEIC can't be shown:
  save them as JPEG or PNG.
- **Videos in Preview**: an MP4, MOV, WebM, MKV or OGV file plays there the same way, however long
  it is, with its controls (and its full screen); one an agent puts in its answer plays in the
  answer, an attached one in its viewer. On the phone it opens from **Files** or the answer. It
  comes in pieces, so it starts at once and you can jump in it. An AVI or WMV, or a codec Windows
  doesn't have, only opens in its own app.
- **A day and a time** (Send later's *Pick a time*, Spending's own days, and Abdoh's away reply):
  type it as you'd say it, in English or German: `tomorrow 9`, `fri 14:30`, `3 jan 5pm`,
  `in 2 hours`, `morgen 18 Uhr`, `3.1. 9:30`. Under the box it says what it understood. Or use the
  quick picks, the month and the slider for the time (− and + move it by five minutes; ↑ and ↓ in
  the box by a day). Typing mistakes are fine (`tomorow 9`, `firday`). What it still can't read
  ("the last weekday of the month, after lunch"): **Enter** asks your AI, and you see what it
  understood before anything is sent. Off: **Settings → General → AI reads unclear dates**, in
  each app.
- **Quotes lead back**: in a message you sent, click a part you replied to: Codoh goes to the answer
  it's from, with the words lit, and **Back to your message** brings you back. A part you added from
  a file opens the file with its lines lit, also when they moved since. The same on the phone. Off:
  **Settings → Customize → Quotes lead back** (a click then shows all of the quote, as before).
- **Improve the prompt** (the wand in the message box): your orchestrator AI writes what you typed
  again, clearer and in order, with several requests as a list. The same button brings your own
  words back, and again the better ones. Nothing may get lost: numbers, file names, links, `code`
  and @files are checked, and when one is missing your prompt stays as it was. In a reply to several
  parts each part is done by itself. On the phone too. Move it or hide it in Customize.
- **Long prompts are folded**: one of more than about 14 lines shows its first 10, and **Read
  more** under it, in the window and on the phone. Search opens it where the words are. Off:
  Settings → Customize → **Fold long prompts**.
- **A changed picture** shows as it was and as it is, side by side, in Changes, in History and in
  what a reply changed; a click makes both bigger. On the phone they're one below the other.
- **Pictures in an answer**: when an agent puts a picture of the project (a screenshot, a chart)
  in its answer, you see it there, small, on the computer and the phone; a click opens it whole.
  One on the web is only shown as a link, as loading it would tell its server what you read.
- **Moving between them**: a model on another account gets a summary of the chat so far, each
  part with who did it. An agent that worked on the chat before goes on in its own session and
  is told only what happened since. Chats from before are kept as they were.
- **How it may act** (the second menu): **Ask first** (reading just happens; every change and
  command shows an approval card: Allow, Allow for this chat, Deny), **Auto-edit** (changes just
  happen, commands ask), **Plan only** (changes nothing, proposes a plan), **Full access**
  (nothing asks, also when you switch to it mid-chat). **Effort** sets how hard it thinks.
  With Codex they're its approval policy and sandbox: Ask first is "untrusted" (anything but
  plain reading asks) in its workspace sandbox (the folder only, no network); Auto-edit is
  "on-request" (changes in the folder and sandboxed commands just happen, anything more asks);
  Plan only is Codex's plan mode, read-only; Full access is "never" without a sandbox. Codex's
  Windows sandbox is set up the first time without admin rights; if that can't be done, the
  chat says so and every change and command asks instead.
- **When the model asks you something** (which project, which approach), a question card shows
  its options: pick one (or several), or write your own answer, then **Send answer** (or
  **Skip**). The option it recommends is marked **Recommended**. Every agent can ask this way:
  Claude Code and Codex with their own question tool, OpenCode and Antigravity are taught a
  small question block that Codoh shows as the same card.
- **The agent reacts to your messages** with an emoji on the message's corner. When that says
  enough (you said thanks, or told it something just so it knows) it's the whole reply; on a
  go-ahead, or something you added while it works, it reacts and gets on with it. Questions and
  anything it must tell you are always answered in words. Every agent on this computer can: a
  short note behind a session's first message tells it how. In a cloud task and in steps there
  are none. Settings → AI & Orchestrator → Reactions turns it off.
- **You react to its answers**: point at an answer → **React**, six emojis and **+** for any other
  (Windows' own picker). Click it on the answer to take it back. It starts nothing: the agent hears of it
  in one short line with your next message, and never when you took it back before. On the phone: select
  words in the answer, or press its logo, then **React**. Customize → an answer's buttons hides it.
- **Reply here**: select words in an answer (or point at it) → **Reply here**, and a small box opens
  right below that part. You ask in it and the answer comes in it, while the agent's work goes on
  undisturbed; the chat doesn't get longer. The chat's own AI answers, on a copy of the
  conversation, and may read files but change nothing. As many boxes as you like, all at once.
  Attach files or pictures with the paperclip, or paste or drop them; **Do this** hands them on too.
  The **Side** panel (`/side`) takes them as well, also on the phone.
  **Do this** gives it to the agent as your message, **Move to the chat** puts what was said into
  your message box, **Copy**, **Delete** (with Undo). Esc or a click on its head folds it to one line.
  The agent hears of what was said in one short line with your next message. Boxes are in the
  search, in exports and in a fork. The normal **Reply**, also to several parts, is as it was.
- **Talk to it while it works**: write while a reply runs and Codoh decides where it goes, with
  a reaction under your message: 👀 **Add to task** (the agent gets it now, mid-task: Codex
  through its steer call, Claude Code at the next safe point, then it carries on), 💬 **Ask on
  the side** (a question about the work is answered under it by a quick AI, or a short
  read-only helper when it needs the code, without disturbing the agent; **Tell the agent too**
  or **Ask the agent** passes it on), 🕒 **Send after** (when this reply ends), 👍 **Noted**
  (a plain "ok"). **Auto** decides by simple rules first, then one small AI call, and picks
  Send after when unsure; it never stops Codoh by itself, but a lone "stop" does. Pick
  yourself with the chips above the box, **Ctrl+Enter** (add to task) or **Alt+Enter** (send
  after); **Change** under a message moves it, **Stop & send** stops and sends it. A message
  written while an approval waits goes with your Allow or Deny. Queued messages are numbered:
  edit, drag to reorder, ⚡ send now, or remove them; several go as one numbered turn. **Edit**
  (or double-click) puts the message in the message box, with its files and everything the box
  does (mentions, dictation, …): **Enter** puts it back in its place, **Esc** leaves it as it
  was, and what you were writing before comes back. It waits while you edit, on the computer
  and the phone. **Stop**
  keeps the queue ("Stopped. 2 waiting.": **Send next** or **Clear**), and so does closing or
  updating Codoh. By voice it's the same
  ("tell Codoh to also run the linter"), and Abdoh says where it went. It all works while a plan's
  steps run too. With agents working side by side, a message goes to the one you name ("tell
  Astra to use pnpm") when its reply ends, otherwise to the chat when they're all done.
- **Tell Abdoh what Codoh should do**: "make a new chat in my portfolio folder and tell it to
  add a dark mode", "open the weather app folder in Codoh", "make a folder called space game in
  my code folder and have Codoh start a canvas game", "tell Codoh to run the tests too", "switch
  Codoh to Opus" or "to full access", "stop Codoh". Abdoh finds the folder by its name (Codoh's
  folders, then your home folder, Documents, Desktop and the usual code folders), opens the Codoh
  page with the chat, and passes on what you said. It tells you out loud when Codoh needs you
  ("Codoh wants to change calc.py. Allow it?": say "yes, allow it", "no" or the answer to its
  question) and when it's done ("Codoh is done: Fixed add in calc.py.": a short summary in whole
  sentences, never file paths or links read out; a long answer is summed up by the AI): always for chats you
  sent to by voice, and for chats you typed on the Codoh page whenever you aren't looking at
  them (Abdoh minimized, another page or chat, another app; when you are, the card is right
  there). Checked with real Claude Code both sides: a chat made by voice in a folder named by
  voice, the change allowed by voice, the bug fixed.
- **Ask Abdoh about Codoh any time**: "what is Codoh doing?", "what's left?", "give me a summary
  of the portfolio chat", whether you started the chat by voice or on the Codoh page, and while
  Abdoh is minimized, on another page or you're in another app. Claude asks Abdoh for Codoh's
  state only then (nothing extra goes with other requests): each recent chat, what it's doing or
  waiting for (with the change it asks to make, or its question), its own to-do list (done, doing,
  left), the latest of the conversation, its last steps and git's changed files. While the Codoh
  page is open, the chat on it is known right away. Checked with real Claude Code: a chat typed
  on the page, Abdoh's window elsewhere; "what is Codoh doing?" and "what's left?" were answered
  from its to-do list and the change it waited for.
- **Separate from Abdoh**: a Claude chat is plain Claude Code started in your folder (its own
  coding prompt and tools, your CLAUDE.md and Claude Code settings), and a ChatGPT chat is plain
  Codex (`codex app-server`) started there (its own prompt and tools, your AGENTS.md and Codex
  settings; an `OPENAI_API_KEY` in your environment isn't passed on, so your plan pays). None of
  Abdoh's instructions, actions or memory go to them, and coding chats don't go into Abdoh's
  conversations.
- **The header** shows the folder (click: Explorer), its git branch, and **N changed**, which
  opens **Changes**. **Stop** (or Esc) stops a reply; the chat goes on.
- **Changes is source control**: staged, changed, untracked and conflicted files, each with
  its diff. Stage, unstage or discard a file or a single hunk (discard asks first and keeps an
  **Undo** for the last 20; when Codoh is working in that file it asks again). Write the commit
  message or press ✨ for one written by AI from the staged diff, then **Commit** or **Commit &
  Push**. **Pull**, **Push** and **Fetch** show ↑/↓; a push refused because the remote moved on
  offers **Pull, then push**, a pull blocked by your changes offers **Stash, pull, put back**.
  It follows the edits as they happen, an agent's and your editor's, and keeps your place.
  The branch button switches or creates branches. Codoh never force-pushes or hard-resets, and
  pull follows your repo's own setting.
- **A chat in one folder of a repository** (`web/` of a project) shows and commits the whole
  repository, as git does; a file above that folder opens marked as outside the project.
- **History** shows the commit graph: lanes and colours per branch, branch and tag labels,
  search by message, author or hash, and more as you scroll. Click a commit for its message,
  files and each file's diff.
- **Removing a project** (its ⋯ in the list) deletes its chats after a clear question; the
  folder and its files stay on your computer.
- **Your other computers.** Codoh on your laptop shows and uses the chats of Codoh on your PC, and
  the other way round, and a chat can move between them.
  - *Link them once:* both need Tailscale with the same account (as for the phone) and Codoh open.
    Open **Settings → Computers** on both, press **Show a code** on one and type it on the other.
    **Unlink** ends it on both.
  - *Use a chat there:* projects of the other computer have its name in the list. Open a chat, or
    start one with the project's **+**: it works there, with that computer's files, terminal, Git
    and AI plans; you see it here, and on your phone. When that computer is off, its chats are
    grey, and yours work as always.
  - *Move a chat:* **Where it runs → Your computers** (or the chat's ⋯; on the phone the chat's ⋯).
    The conversation goes along with the project: its commits, staged and unsaved changes and new
    files. There it gets a folder of its own (`Codoh\<project>` in your user folder), so nothing is
    overwritten; the files here stay as they are. Claude Code keeps its memory of the chat, the
    other agents read the conversation. A working chat moves when its reply is done, or you stop
    it. Moved back, it goes on in its old folder, or in a new one next to it if you changed
    something there meanwhile.
  - *Private files* (`.env`, keys: what Git leaves out and what looks like a secret) only go along
    if you tick them. Big folders Git ignores (`node_modules`, `.venv`) never do: install there.
  - *Let Codoh choose the computer too* (Settings → Computers, off at first): a new chat whose
    place is **Let Codoh choose** can begin on another computer: when your message names it ("on
    Studio PC"), or when this one is busy or on battery and the orchestrator says so. That computer
    has to be on, with the chat's AI plan signed in. The project goes along, the chat says where it
    is and why, and "Bring to this computer" takes it back. Projects with private files, and big ones
    the other computer doesn't have, only go when you name it; if it can't get there, the chat runs
    here. It's looked at once, for a chat's first message. One task is never split over several
    computers: its steps work on each other's files.
  - *If it breaks halfway* (the network, a computer that's switched off), the chat simply goes on
    where it was. It only counts as moved when the other computer has everything.
  - The computers talk directly over your private network. A linked computer can do in Codoh what
    you can do there, so only link your own. A project in the middle of a merge or rebase, and a
    task in the cloud, have to be finished first. Folders without Git move up to 4 GB.
- **When a plan's limit runs out** (with `claude.fallback` on and the other plan connected), the
  chat continues on the next plan in your order (Settings → AI) by itself with the same request,
  and the chat says so; new chats start there until the limit resets. It works both ways
  (ChatGPT's limit moves a chat to Claude), and Abdoh's own answers skip that plan meanwhile.
- **When no other plan can take over**, the chat waits and **goes on by itself when the limit
  resets**: its card says until when ("Claude's limit is used up until 2:10 AM. It goes on by
  itself then."), with **Go on now** and **Don't wait**, and the chat list shows the time. What
  it was asked, its files, its steps and the queued messages all go on, also after Codoh or the
  computer was restarted (up to 12 hours late; later it only offers it). A reset more than 12
  hours away (a weekly limit) is offered with a button instead. If the limit is still used up,
  it tries three times. The same on the phone, by voice ("go on when the limit resets", "don't
  wait for the limit") and off in Settings → AI → **Go on when a limit resets**
  (`go_on_after_limit`). Codoh and the computer have to be on.
- Chats are kept in `codoh/` in Codoh's data folder (`%APPDATA%\Codoh`, or `~/.codoh` from source;
  the first start copies those from Abdoh's) (rename and delete them in the list); Claude
  Code and Codex also keep their sessions as usual, so a chat continues after a restart. A chat's
  agent closes after 15 quiet minutes and starts again with the next message. While a command it left
  in the background still runs, it stays; when that ends, Claude goes on by itself and the chat shows
  it working.
- Checked with real Claude Code: a bug fixed in a temporary repository through the page, with the
  approval card and the Changes panel. Codex isn't tried live yet (see Known issues).

## 5. Your commands

Open the window's **Commands** page (or **Commands** in the tray menu). Each command has the
phrases you say and the actions Abdoh runs, in order: say something, open a website or an app,
play on YouTube, press a media key, start a timer, or run a program. Click a command to change
it, **Try it** to run it now, **New command** to add one, or **Templates** to start from a
ready-made one (good morning, focus time, Google search, directions, ...). Abdoh checks every
command before saving it, and uses it right away.

The commands live in `commands.yaml`, which you can also edit by hand. Don't include "Abdoh" in
triggers; the wake word is removed before matching. Small transcription mistakes are tolerated.
Changes are picked up automatically.

```yaml
- name: good_morning
  triggers: ["good morning"]
  actions:
    - say: "Good morning! Here's your playlist."
    - open_url: "https://www.youtube.com/watch?v=REPLACE_ME"

- name: open_vscode
  triggers: ["open code", "open vs code"]
  actions:
    - open_app: "Visual Studio Code"

- name: what_day
  triggers: ["what day is it", "what's the date"]
  actions:
    - say: "Today is {date}."

# {slots} catch whatever you say in that spot: "search youtube for lo-fi beats"
- name: youtube_search
  triggers: ["search youtube for {query}"]
  actions:
    - open_url: "https://www.youtube.com/results?search_query={query}"

- name: youtube_play
  triggers: ["play {query} on youtube"]
  actions:
    - play_youtube: "{query}"

- name: focus
  triggers: ["focus mode"]
  actions:
    - media: play_pause
    - timer: "25 minutes"
    - say: "Focus mode on."

- name: backup
  triggers: ["back up my notes"]
  actions:
    - run: "robocopy C:\\notes D:\\backup\\notes /MIR"
    - say: "Backup started."
```

| Action | What it does |
|---|---|
| `say: <text>` | Speaks the text. `{time}`, `{date}` and your `{slots}` are filled in. |
| `open_url: <url>` | Opens the link in your default browser (`{slots}` are made safe for links). |
| `open_app: <name or path>` | Opens an app, e.g. "Visual Studio Code", "notepad", or a full path. |
| `play_youtube: <words>` | Plays the top YouTube video for those words (about a second to find it). If none is found, opens the search results. |
| `media: <key>` | Presses a media key: `play_pause`, `next`, `previous`, `volume_up`, `volume_down`, `mute`. |
| `timer: <duration>` | Starts a timer, e.g. `"25 minutes"`; Abdoh tells you when it's done. |
| `run: <shell command>` | Runs a command. Off by default: set `allow_run: true` in `config.yaml`. Can't use `{slots}`. |

Every trigger of a command must have the slots its actions use. A trigger without slots that
matches exactly wins over one with slots.

### What Abdoh does by itself

These work instantly, without Claude (your own commands still come first):

- **Timers**: "set a timer for 10 minutes", "how long is left on my timer?", "what timers are
  running?", "add 5 minutes to the timer", "cancel the 10 minute timer". The AI is told which timers and reminders are set when
  you talk about them ("is the pasta timer nearly done?")
- **Snooze**: when a reminder or timer has just rung, "snooze", "5 more minutes" or "remind me
  again in half an hour" (or "tomorrow at 9"); 10 minutes when you don't say how long
- **Reminders**: "remind me to call my mother in 20 minutes", "remind me at 5:30 pm to leave",
  "remind me tomorrow at 9 to water the plants", "remind me on the 17th of December to call my
  sister", "remind me next Friday at 5 to pay the rent", "remind me in 3 days to ...", "what are
  my reminders", "cancel my reminders". A day without a time means 9 AM; "at 5" means 5 PM; a
  date that has passed this year means next year. Abdoh says them aloud at their time; they
  survive a restart, and one that was due while the computer slept rings when it wakes. A
  reminder set here also comes to your paired phones as a notification (Settings → Phone,
  **Reminders on my phone too**).
- **Wake-up calls**: "wake me up at 7 every weekday" (see [Wake-up calls](#wake-up-calls)), and
  "remind me to take my pills at 9, and don't let go".
- **Notes**: "take a note: the door code is 4471", "read my notes", "open my notes" (they're
  lines in `notes.txt` in Abdoh's data folder)
- **Volume**: "set the volume to 70 percent", "volume up", "turn it down", "mute", "unmute",
  "what's the volume"
- **One app's volume** (the Windows volume mixer): "lower the browser", "turn up Spotify",
  "set the browser to 30 percent", "mute Discord", "unmute Discord", "what's playing?".
  "Browser" (or "YouTube") means every web browser. Abdoh's own slider too, when you name it:
  "set your volume to 100", "Abdoh louder" (no other name ever turns Abdoh down, and it won't
  mute itself: turn voice replies off for that).
- **Music**: "pause", "play", "next song", "previous song"
- **Screen**: "set the brightness to 60", "brighter", "dim the screen" (a laptop's own screen),
  "take a screenshot" (saved in Pictures\Screenshots)
- **Quick answers**: "what time is it", "what's the date", "how much battery do I have",
  "what's 15 percent of 80", "what's 12 times 12"
- **Typing**: "type best regards, Sam" types into the app in front
- **Windows**: "minimize this window", "maximize the window", "close this window", "show the
  desktop", "switch window", "lock my computer"
- **Screens**: "turn off monitor 3", "turn off the laptop screen", "only screen 2", "turn off
  the other screens" (keeps the one you're working on), "turn on all the screens", "which
  screens are on", "turn off the screens" (they sleep until you move the mouse). Abdoh numbers
  your monitors the first time it sees them (laptop first) and keeps those numbers; screens come
  back where they were. Try it with `python scripts/display_check.py` (it switches for 8 seconds
  and puts everything back).
- **Speakers**: "switch the sound to the monitor", "use the headphones", "play the sound through
  the speakers", "what's my audio output"
- **Settings**: "dark mode", "light mode", "best performance mode", "battery saver", "balanced
  power mode", "turn on night light", "night light off"
- **Sleep and shutdown**: "go to sleep", "shut down the computer", "restart the computer" (Abdoh
  asks first: just say yes), "shut down in 30 minutes" (no question: it's for later), "cancel the
  shutdown". These can be turned off in Permissions.
- **Programs**: "close Spotify", "switch to Chrome", "minimize Chrome", "move Chrome to screen
  2", "move this to the other screen", "snap this to the left"
- **Abdoh's own window**: "close yourself" or "hide Abdoh" puts it in the tray (Abdoh keeps
  listening); "show yourself", "open Abdoh", "maximize yourself", "minimize Abdoh". Claude can
  do it too when you ask in your own words.
- **Folders**: "open my downloads", "open my latest download", "open the newest screenshot"
- **Clipboard**: "copy that" (Abdoh's last answer), "read my clipboard". Claude gets your
  clipboard only when you mention it ("translate what I copied into French").
- **Apps**: "open {any installed app}", e.g. "open calculator", "open chrome", "open vs code".
  If no installed app matches, the request goes to Claude (so "open YouTube" still works).
  **Already open?** When you (a command, a mode, or Claude) ask for an app that already has a
  window, Abdoh doesn't open it again. It opens the others and asks, e.g. "Chrome is already
  open on screen 2, maximized. Should I open a new window, bring it to the front, minimize it,
  or leave it as it is?". Answer in your own words ("make it big", "put it on the laptop",
  "a new one", "it's fine"): the AI works out what you want. Without an AI, the plain answers
  work. "Open another Chrome window" opens one without asking. A mode's button in Abdoh's
  window asks the same way, out loud. A mode's button on the phone asks there: with the app in
  front, Abdoh calls you (Answer: it asks in the call; Decline or no answer: it asks in the
  chat); with the app closed, a notification asks. If nobody answers within 2 minutes, the apps
  open as usual.
- **Talking**: "repeat that", "what can you do", and "thanks" or "never mind" to end a
  conversation

Claude can also set the volume, one app's volume and the brightness, add reminders and take notes when you ask in
your own words ("wake me in half an hour", "jot down that I owe Sam ten euros"); each of these
can be turned off on the Permissions page. Claude can also switch your modes, your screens,
your speakers and dark mode: it knows your modes and your screens by name, so "I'm about to
watch a film" can switch on Movie mode and "put the picture only on the big monitor" turns the
others off. With every message it also knows which screens are connected right now. It can move
and maximize windows ("put WhatsApp on the first screen, maximized"), but never close one.
Claude can never type for you, press keys, close programs or shut the computer down.

Your own commands can use `volume: 30`, `app_volume: browser 30`, `brightness: 70` and
`type: some text` as actions too, and these: `displays: only 2`, `audio_output: headphones`,
`dark_mode: on`, `power_mode: balanced`, `power: screens_off`, `keys: win+d`, `wait: 2 seconds`,
`night_light: on`, `close_app: Spotify`, `focus_app: Chrome` and `window: Chrome to 2 maximized`.

These skills are Windows-only for now.

If the file has a mistake, Abdoh says "Your commands file has an error" and keeps using the last
working version. Check your commands without speaking:

```
python -m abdoh list-commands
python -m abdoh test-command "good morning abdoh"
```

### Wake-up calls

"Wake me up at 7 and don't stop until I'm up." Abdoh rings and speaks, waits for your answer, and
calls again a minute later, a little louder each time, until you do. Set one by voice or text, with **Wake-up** at
the top of Home, or on the phone in Controls → **Wake-up calls**.

- **The time**: click it, then the hour and the minutes (−1 and +1 for the ones between), or just type
  it. Every time field in Abdoh's and Codoh's windows works like this.
- **How it wakes you**, for each one: it **rings**, **calls your name**, **plays music** (a song, an artist
  or a YouTube link; empty: something cheerful) or **sings** to you. Add your own words ("Yalla, the gym
  is waiting") and, if you like, full volume from the start. **Try it** in the form lets you hear it now.
  By voice: "wake me up at 7 with loud jazz", "… by calling my name", "from now on wake me by singing".
  The first time it asks; your answer becomes the usual one. Your name is the one you give it here, or
  the one in Abdoh's memory.
  - Music plays in your browser on the computer until you're up. Once a minute it makes room for Abdoh's
    words and your answer. Without internet, or if nothing is heard after 25 seconds, Abdoh rings instead.
  - It sings "Are you sleeping?" with your name, or your own words, in its own voice, again and
    again. A cloud voice or the Windows voice can't sing: then it rings.
  - The phone rings and speaks; the music and the song are only on the computer.
- **What stops it**: "I'm up", "I'm awake", "okay, stop" or "stop calling me" in any language Abdoh
  listens to, also in a longer sentence, the **I'm up** button in the window or on the phone, the
  hotkey, Stop, or answering the call on the phone and talking. Answered in one place, it stops in all.
- **It listens until you answer**, also between two calls and while listening is paused, without "Hey
  Abdoh". A mumble right after a call makes it ask "Are you up?", once. The television or talk in the
  room does nothing: it's turned into words on this computer and let go, never by Munsit's cloud (so
  Arabic with Munsit is only heard right after a call spoke, or with "Hey Abdoh"). While your wake-up music
  plays you may have to say it louder, or wait until the music makes room.
- **Once you're up** it does what you chose: "play some music", "the weather and my day", "work mode",
  "just talk", anything you could ask for, several with "and then". The first time it asks; the answer
  becomes the usual one. What can't work (a mode that doesn't exist) it says when you set it. What
  needs your yes, like sending a message, still asks for it in the morning. "Nothing" and "don't ask more
  questions" are answers too. It can't set another wake-up call.
- **Snooze**: "ten more minutes", or a button, unless you said "no snooze".
- **"Make sure I'm up"**: five minutes later it asks once more, and starts again without an answer.
- **Reminders can hold on too**: "remind me to take my pills at 9, and don't let go".
- **Change it**: "don't wake me up tomorrow" (one that repeats is skipped once), "cancel my wake-up
  call at 8", "what wake-up calls are set?". The pause between two calls, when it gives up (30 minutes,
  then it says so in the chat) and where it calls are under **More** in the form. One set again within three minutes, for about the
  same time, takes the place of the first.
- **The computer has to be on.** When you set one, Abdoh says if it's on battery, would go to sleep
  before then, or has its sound off, and offers to keep it awake (leave the lid open). It also asks
  Windows to wake the computer, but many laptops have that switched off (Power Options → Sleep →
  Allow wake timers). A call missed by a sleeping computer is said when it's back. A quiet or muted
  speaker is turned up for the call and put back after it.
- **On the phone**, the open app rings like a call. Closed, it gets a notification every round, and a tap
  opens the call: a web app can't ring like a phone call. On silent, or in a Sleep or Do Not Disturb
  mode, a notification may make no sound.
- It isn't made for emergencies: don't rely on it alone. They're kept in `wakeups.json` in Abdoh's data
  folder, and a restart in the middle goes on calling.

### Finding a setting

Settings has a search on top (**Ctrl+F** goes there): type "microphone", "headset" or a few words of what
a setting does. ↑↓ to choose, Enter opens its card and lights the setting up. Cards you have hidden are
found too. **Codoh's settings** have the same search, across all tabs and themes.

### Short explanations

Pages explain things in one short line. **Details** after it shows the rest (examples, limits, where
something is kept), and **Less** hides it again. What matters for your safety or privacy is always in
the short line. The searches find what's behind Details too. Codoh's settings do the same.

### Undo after deleting

A command, mode, role, memory or day you delete on Abdoh's pages comes back with **Undo** in the line
at the bottom (about nine seconds), as it was and where it was. In **Codoh** a deleted chat also stays
under Settings → General → **Recently deleted** for two weeks, with its files and checkpoints: Restore,
or Delete for good. Removing a project has Undo too, for all its chats. Codoh only asks before deleting
a chat that's working, or one on a linked computer whose Codoh is older and has no Undo.

### Text size

**Ctrl +** and **Ctrl −** make the text bigger or smaller in both apps, **Ctrl 0** is the usual size.
Abdoh steps through the four sizes of its look. Codoh has seven steps (80 to 175 %), also under
Settings → General → **Text size** and with Ctrl and the mouse wheel, and opens with the size you had.
By voice in Codoh: "make the text bigger", "undo that".

### Shortcuts

**Ctrl+/** (or Settings → **Shortcuts**) lists every shortcut of the window, in Abdoh and in Codoh.
**Change**, press the new keys, done: they work at once, the hotkey to talk too. ✕ takes the keys away
and ↺ brings the usual ones back. When keys are taken it says by what and asks; copy, paste, undo, Enter
and Esc always stay. On keyboards with AltGr (German, French ...) it warns when the keys would type a
sign: Ctrl+Alt+Q is @ there. By voice: "change the shortcut for the terminal to Ctrl+J", "what's the
shortcut for the side panel?", "undo that". Only what you changed is kept, in `shortcuts.json` beside
the settings (the hotkey to talk stays in `config.yaml`).

### Keys for a command or a mode

In the editor of a command or a mode, **Keys** → **Set keys**, press them, and **Save**. They work in every app,
and pressing the keys of the mode that's on switches it off. They're shown on the cards and in Settings →
**Shortcuts**, and by voice: "put Work mode on Ctrl+Alt+W". A command that needs your words, like "search youtube
for {query}", can't have keys. They're kept in `shortcuts.json`, so older versions still read your commands and
modes.

### Finding things

A list with 8 or more entries has a search on top: Modes, Lamps, Act as, Connectors, Permissions, Memory and
the routines on Browser. On Memory, searching your days shows the lines that were found, and a click opens the
day there. **Ctrl+F** on Home searches today's conversation: Enter for the next one, Shift+Enter for the one
before. On the phone: a search over the Controls, and Menu → **Search the conversation**.

### Backup

Settings → General → **Backup** in both apps puts what you set up in one file: **Save…**, tick what
goes in, choose where. In Abdoh that's the settings, what Abdoh may do, commands, modes, roles, the
layout and look, shortcuts and routines (and the memory, when you tick it); in Codoh the settings, your
themes, layout and shortcuts, not the chats. **Never in it:** API keys and anything else of `.env`,
sign-ins, paired phones and computers, and folders of this PC. A command that looks like it holds a
password is shown and stays out unless you tick it.

**Load…** shows what's in a file first. **Add** brings what's missing and keeps yours, **Replace** makes
it as in the file. It says which commands start programs. What lets Abdoh or an agent do more has a tick
of its own, off, and routines that change things by themselves come in paused. **Undo** takes it all
back, and what you had before is also in the `backups` folder (the last three).

### Your look

**Customize** (at the bottom of the sidebar, or **Ctrl+Shift+E**) opens a bar under the window. Its
**Look** has seven looks (Abdoh, Ocean, Twilight, Raspberry, Ember, Honey, Graphite), each for
light and dark, and **Your own**: pick one colour and Abdoh makes a whole look of it. Beside them
are light or dark, square to round corners, and four text sizes. The window changes while you try
them, **Undo** (Ctrl+Z) takes back one change after the other, and **Done** closes the bar. Text
stays easy to read in every look. The title bar and Abdoh on your phone wear the same colours; the
phone keeps its own text size.

By voice: "make yourself ocean blue", "use the twilight look", "bigger text", "round corners",
"reset the look". It's kept with your layout (`layout.json`), so "undo that" works too.

### Describe a command or a mode

**New command** and **New mode** start with a field for your own words: "when I say work time, open Slack and
Outlook, set the volume to 30 and start my focus playlist". Press **Fill in** and look it over: nothing is
saved or run before you press **Save**. What Abdoh can't do is left out and named. With a command that's there
already, say what should change. It needs a connected AI.

**Ask Abdoh** can be the last step of a command: "good morning" switches the lamp on, then answers "What's on
my calendar today?". Going back to Abdoh 0.24 or older: remove commands with that step first, because an older
Abdoh stops reading the whole file at a step it doesn't know. From now on such a command is only left out.

### Buttons on messages

Point at a message on Home: **Copy**, and for yours **Ask again**, **Edit** (it goes into the message box) and
**Make this a command** (the editor opens with your words, then **Fill in**). For Abdoh's: **Say it again**, also
with voice replies off. With the keyboard: Tab to the last message, ↑ ↓ for another, → for its buttons. On the
phone, hold a message for the same, without making a command.

### Ctrl+K: find anything

**Ctrl+K** searches the pages, your commands, modes, roles and lamps, and the settings. Enter opens or
runs it: a command runs, a mode or a role switches on (or off, when it's on), a setting is shown and lit.
A command with a gap ("search youtube for …") goes into the message box for your words. The last line always
asks Abdoh what you typed.

### Cards on Home

**Customize → Cards** puts what you use every day on Home: the clock, timers and reminders, music and
volume, your lamps, your modes, your commands, the next wake-up call, and a note of your own. None is
there until you add one. Tap a card to add it or take it away, then drag it where you want it on the
page, or click its name to give it another. They stand beside the conversation or above it, normal
or wide; in a narrow window they're always above.

**Your own pages** can be cards, too: a whole page (the news, your to-dos) or only one part of it.
There are three ways:

- **My pages** → a page's menu → **Put it on Home**. For one part: its handle on the open page →
  **Put it on Home**.
- **Customize → Cards**: each of your pages is listed there.
- **By asking**: "put my news on Home", "put only the headlines on Home", "make the news card on Home
  taller", "take the news off Home".

It's the page itself in small: tick, type and count right there. A click on its name opens the page,
and **Back** brings you home again. Its menu (⋯) says how tall it is, and shows one part or the whole
page. Live parts are brought up to date while you look at Home, each at most once an hour; while Home
isn't open nothing is asked, so it costs nothing of your plan. Delete a page and its card goes too;
bring the page back and so does the card.

On the timers card, **+5** gives a timer five minutes more (a reminder due within the hour: **+10**).
By voice: "put the timers card on Home", "put the cards above the conversation", "take the lamps card
away". The music card presses the same keys as your keyboard's play and volume keys. The cards are on
the computer only, not on the phone.

### My pages

**My pages** (in the sidebar) is where you keep things your own way. Say or type what a page should
be ("a page for my goals this year", "my move in March: to-dos, costs with a chart and a countdown")
and Abdoh writes it while you watch. Or take a ready-made one (to-do, goals, habits, a week, a
budget, a trip, a project, studying, a journal, books and films, meals), or paste text or a table
you already have. Each page is a card that shows how it stands; above the cards is what's due on all
of them. Open one and it fills the window.

**What a page can hold:** text, headings and notes, to-dos, goals, habits with streaks, tables with
totals, boards, numbers, charts that follow a table or your goals, countdowns, a calendar with everything on
the page that has a date, links, a journal, photos, **live parts** (a question Abdoh answers again
every hour, day or week: the weather, your mail, the news) and **small apps** (a timer, a
calculator, a counter; they have no internet and can't reach anything outside their own frame).

**Changing it yourself:** click any words to change them. **Enter** starts the next line, **/** adds
a part, the handle on the left drags one or opens its menu (width, colour, turn into, duplicate).
To-dos take dates as you type: "call Sam @tomorrow 9 !high every week". The palette changes the page's
look: colour, cover (or your own photo), icon, font, paper, width and text size. **Ctrl+Z** and
**Ctrl+Y** undo and redo, and **Earlier versions** has older ones. A deleted page can come back for
30 days.

**Changing it by asking:** use the box at the bottom of an open page, or just talk as usual: "I
finished that book", "the movers cost 640", "what's still open for the trip?", "put the table and
the chart side by side", "open my goals". Abdoh always knows which pages there are; what's on one
goes along only when your message has to do with it or the page is open, so a request stays quick
and cheap. In the conversation each change shows as a small card with **Undo**.

**Times:** a to-do or an entry with a time reminds you, and repeating ones move on when you tick them.

**Private pages:** a page's menu → **Private** keeps it from the AI: it knows the title only. Only
you can switch that. Permissions → **Read and change your pages** (`claude.allow_pages`) turns it off
for all of them. Right after Abdoh has read other people's words (a mail, a website), a live part it
adds waits for your click.

**On your phone:** the menu → **My pages**. Tick, count, type and ask there too; the page on the
computer changes at the same moment. Moving parts and the look are done on the computer.

**Home, search and files:** a page, or one part of it, can be a card on Home (its menu → **Put it on
Home**, see [Cards on Home](#cards-on-home)), and every page turns up in Ctrl+K. Save one as a PDF or a text file from its menu. Pages are files in the `pages` folder of
Abdoh's own folder, on this computer only, and they're in the backup.

### Your layout

**Customize** (at the bottom of the sidebar, on Home and on each page, or **Ctrl+Shift+E**) leaves the page as
it is and puts a dashed line around everything you can change:

- the pages in the sidebar, the page's name, its cards (open or closed), and your own modes, commands,
  roles, lamps, sites and routines
- on Home the buttons at the top, the files button and the line at the message box, your cards, the greeting and the suggestions (**Add your own**), and
  the buttons on the messages: the last one of each kind shows them all (on the phone: press a message
  long → **Customize these**, for that phone only)

**Drag** something where you want it: a line shows where it lands. **Click a name** to give it your own
(empty: the usual one again); in the sidebar a click opens the page, and the pencil or a double-click
renames it. The **eye** hides something: it stays there, faded, until you press **Done**. With the
keyboard: Tab goes from one to the next, the arrows move it, F2 renames it, Delete hides it, Escape ends.
Every change is saved at once; **Undo** (Ctrl+Z) takes back one after the other, **Reset** everything
that's on screen. **Pages** in the bar shows or hides pages and says which one Abdoh opens on. The
phone's Controls have a list of their own to arrange, for that phone only.

What's hidden still works, by voice and from the Catalog, and **Show** at the bottom of its page brings
it back. Home and Settings always stay. By voice: "put Modes above Browser", "hide the Lamps page",
"call the Modes page Scenes", "what have I hidden?", "undo that".

**Codoh** has it too (the **⋯** beside its name → **Customize the window**, or Settings → Customize): the
projects, the chat's buttons at the top, and the buttons at the message, where what's in its ⋯ menu is
shown above it, to be dragged onto the bar or back. The buttons **on** the messages too: point at one of
yours (Edit from here, Fork from here, Save as a prompt, Copy) or at an answer (Reply, Reply here, React,
Fork from here, Copy); while you customize, one message of each kind shows them all. Hide any, or all of them; "hide the
fork button" does it as well. With the keyboard, Tab gets to a message and then to its buttons. On the
phone they're behind a long press on your message (in an answer: select words, then **⋯**), with
**Customize these** at the end; the phone keeps its own choice. What only shows can go too: the time, the
changed files and Fork at the end of a reply, an answer's picture and name, the logo, time and Draft of a
chat in the list, **+** at a project, "1 needs you", the search, "Archived" and "Open a folder" in the list,
the folder and the search in the top bar, the ideas in a new chat, and in the Changes tab Repositories,
Fetch and the AI button at the message. The **agent map**'s button and the one for where a message goes
while it works can be moved or hidden too. A chat that works keeps its logo. **Right panel**, **Codoh menu** and **Settings tabs** in
the bar open those, to change them the same way. Pin projects and chats to keep them on top, and choose **My order** for the
projects. On a call or through Abdoh: "hide the Run button in Codoh", "pin this chat". Your layout is
applied first and mods after it, so a mod wins. It's kept in `layout.json` in each app's data folder.

### Smart lamps

Abdoh switches **WiZ** lamps and bulbs on your home Wi-Fi, without any cloud. Set them up in
the WiZ app first (2.4 GHz Wi-Fi), then **Settings → Lamps → Find lamps**. Give each one a name
("Desk lamp"); **Blink** shows which is which, and Settings shows what each can do (colours and
whites, whites only, brightness only).

What a lamp can be:

- **On, off, a brightness**: "lights off", "dim the lights to 30", "desk lamp 50 percent".
- **A white**, warm to cool: "make the light warm", "lamp 3000k", "cool white".
- **A colour**: red, crimson, rose, coral, salmon, peach, orange, amber, gold, yellow, lime,
  green, mint, teal, turquoise, cyan, sky blue, blue, royal blue, indigo, purple, violet,
  lavender, magenta, pink, hot pink, or any colour as `#rrggbb`.
- **A WiZ scene**: ocean, romance, sunset, party (or disco), fireplace, cozy, forest, pastel
  colors, wake up, bedtime, night light, focus, relax, true colors, TV time, plant growth,
  spring, summer, fall, deep dive, jungle, mojito, club, christmas, halloween, candlelight,
  golden white, pulse, steampunk, diwali, snowy sky, dim to warm. The moving ones take a speed:
  "lights party fast", "scene ocean very slow", or exactly "party speed 150" (10 to 200, normal
  is 100).

A white-only lamp turns a colour into the nearest white (red: candle-warm, blue: cool), and a
scene it doesn't have leaves it as it is. "The lamp" or "the lights" means all of them; a lamp's
name means just that one. By voice, Abdoh does it itself only when it understands the whole
request; anything else ("make it feel like a rainy evening") goes to Claude.

- **In commands**: the **Set a lamp** action shows a short summary ("All lamps: Party scene,
  fast"); clicking it opens the lamp dialog: which lamp (or all), then on, off, a colour
  (swatches or any colour), a white (candle to cool), or one of the scenes that lamp has with a
  speed slider like the WiZ app's (double-click for normal), and a brightness. A bulb at the top
  shows how it will look. **Try it** shows it on the lamps for 4 seconds, then they go back.
  In `commands.yaml`: `lamp: "desk lamp | scene party speed 160 80%"`.
- **In modes**: the **Lamps** setting lists your lamps (and all of them); **Set** opens the same
  dialog. Each lamp gets its own look while the mode is on (all lamps first, then one can
  differ), and they go back as they were when the mode ends. In
  `modes.yaml`: `lamps: {all: "warm white 30%", Desk lamp: "scene fireplace"}`.
- **The Lamps page**, like the WiZ app: each lamp (and all of them) with an on/off switch, a
  brightness slider and how it is right now; **Colour, white and scenes** opens the lamp
  dialog, and every change goes to the lamp at once. It reads the lamps every few seconds while
  it's open, so changes from the WiZ app or by voice show too.
- **Claude** can switch them in any words (Permissions → Lamps), and knows which lamp does what
  (every message tells it, so a lamp found a minute ago counts).
  While it plays a role it sets the mood when it fits (a therapist warm and dim, a DJ the party
  scene), and Abdoh puts the lamps back when the role ends.

Newer WiZ lamps only take commands from the WiZ app until you allow others: in the WiZ app,
**Settings → Security → Allow all controls**. Then any device on your home Wi-Fi can switch
them, as with most smart lamps. If **Find lamps** finds nothing, check that this computer is on
the same home network as the lamps. Some routers keep their 2.4 GHz and 5 GHz networks apart;
then connect the computer to the 2.4 GHz one.

### Modes

A mode switches a set of things at once, and puts them back when you're done. Say
"**movie mode**", "**switch to work mode**", and "**back to normal**" (or "exit movie mode") to
undo everything the mode changed. "Which mode am I in?" and "what modes do I have?" work too.

A mode checks your setup first. If it needs screens or speakers that aren't connected (you
undocked the laptop), it asks: "Study mode wants screens 2 and 3, but only screen 1, laptop, is
connected. Run it on what's connected?" Say yes (in any words) and it runs on what's there:
windows meant for a missing screen go to your main screen, and missing speakers are skipped.
No changes nothing. A mode that starts by its schedule runs on what's there and says what it
left out.

Make modes on the **Modes** page: pick an icon, click the screens to keep on in a drawing of your
desk, set the volume, brightness, speakers, theme and power, and add actions. **Save and try it**
switches it on; if your screens change, Abdoh asks "Keep these screens?" and goes back by itself
after 15 seconds. **Your screens** at the bottom shows Abdoh's numbers for your monitors, lets you
name them ("TV") or renumber them, and **Show the numbers on the screens** puts a big number on
each. The Home page shows the mode that's on (with a way back), and the tray icon has a **Modes**
menu. You can also write modes by hand in `modes.yaml` in Abdoh's data folder:

```yaml
- name: Movie
  settings:            # put back when the mode ends
    displays: [2]      # only screen 2 on ("all" for every screen)
    volume: 60
- name: Work
  settings:
    displays: all
    brightness: 100
  actions:             # run when the mode starts, like a command's
    - play_youtube: "jazz music"
    - open_app: "Visual Studio Code"
```

Settings: `displays`, `brightness`, `volume`, `audio_output`, `dark_mode`, `power_mode`,
`night_light`, Abdoh's own `wake_word`, `voice_replies` and `follow_up`, and `role` (one of your
roles, see Act as). Actions: anything a command can do,
plus `exit_actions` for when the mode ends. Switching from one mode to another first puts back
what the new one leaves alone. A mode that is on when Abdoh restarts can still be undone. Your
own commands can switch modes too (`mode: Movie`, `mode: normal`).

**A mode at a time.** A mode can switch on by itself: turn on **At** in the editor and pick a
time and days, or write `schedule: ["daily 23:00", "weekdays 09:00", "sat,sun 10:30"]` (days:
`daily`, `weekdays`, `weekends`, or `mon` to `sun` joined by commas; 24-hour time). Abdoh says
the mode aloud when it starts. Times that passed while Abdoh wasn't running are skipped.

**Commands and modes that start by themselves.** In the editor of a command or a mode, at **Starts by
itself**, press **Add** and choose when, then **Save**:

- **At a time**, on the days you like (for a command; a mode has its own time right above).
- **An app opens**: pick it from your apps. It counts when the app had no window before; what was already
  open when Abdoh started doesn't. A mode can go off again when the app closes (that takes up to 40 seconds).
- **A screen is connected or disconnected**: one of yours, or any.
- **Headphones or a speaker connect or disconnect.** Windows has to make them its default, as it usually does.

Or just say it: "switch to work mode when I open VS Code", "run good morning on weekdays at 7:30", "what
starts by itself?". **Try it** starts it right away. The card shows when it starts, and on the phone the
controls have the list with a switch for each.

A small note says what started and why, with **Not today** and **Turn off** (both also end the mode). Only what
a command itself says is spoken. The same one starts at most once a minute. In control mode, during a call (another
program uses a microphone) and while the computer is locked, all but the times wait until that's over; then what's
true at that moment counts. A command that needs your words (`{query}`) can't start by itself. They're
kept in `starts.json`.

**Night light** (Windows 11) is switched through a setting Windows doesn't document. Abdoh only
changes it when it recognizes how your Windows stores it; otherwise it opens the Night light
settings for you.

### Act as

Give Abdoh a role: "**act as my German teacher**", "act as a friendly chef". A role changes how
Abdoh talks until you stop it, in any words ("you can stop acting", "I'm good, no need to be my
teacher anymore"). Make your own on the **Act as** page, or start from a suggestion (German
teacher, Math teacher, Programming teacher). Each role has:

- **Instructions**: how Abdoh acts ("You are my German teacher. I'm a beginner. Speak German
  slowly and simply…"). Claude follows them in everything it says while the role is on, and can
  still look at your screen ("act as my math teacher… look at this problem").
- **Voice**: slower, normal or faster than your usual speed. German sentences get the German voice, a longer English text the English one, whichever you spoke last.
- **Answers**: short as usual, longer (up to 5 sentences) or long (up to 10), for explanations.
- **Board**: the role can show what's better seen than heard (code, worked math steps, tables,
  word lists) on the **board** at the top of the Act as page, and Abdoh's window comes up when
  something new is on it. It's written like a teacher at a whiteboard: a line at a time, word by
  word, and Abdoh explains each line once it's written before going on to the next. One answer
  is one card. It's never read aloud: Abdoh explains and refers to it. Math is shown properly
  (LaTeX, drawn by KaTeX, which comes with Abdoh; chemistry too, `\ce{2H2O -> 2H2 + O2}`). It
  also **draws**: automata, state machines, graphs and trees (Graphviz), flowcharts, sequence
  diagrams, timelines and simple charts (Mermaid), and anything else as a drawing of its own
  (SVG): "show me a DFA for binary numbers divisible by 3". Each drawing has **Show the code**;
  one that can't be drawn shows its code instead. The drawing libraries come with Abdoh and work
  offline; nothing a drawing contains can run or load from the internet. It **shows photos**
  too: acting as a chef, "what does a proper carbonara look like?" puts a photo on the board
  with its credit (who took it, its license). Abdoh finds it on Wikimedia Commons (Openverse if
  Commons has nothing) or opens a picture Claude found on the web, keeps it for a week in
  `board/` in its data folder, and the page never loads anything from the internet. With an
  **OpenRouter key**, a role can also have a picture **made by AI** where no photo would do ("draw
  me the kitchen of my dreams"; without a role too, see **Pictures made by AI** in section 4):
  Settings → AI card → **Picture model** chooses the model and
  shows what a picture costs (FLUX 3 Klein, the default, about $0.009) and the credit left.
  Abdoh checks the credit first and says so if it's too low; a picture is made once per
  description, so asking again costs nothing. Code has a **Copy**
  button; **Clear** empties the board, and a new role starts with a clean one. **Save as PDF**
  (or "save the board" while the role is on) keeps everything the board showed, drawings,
  math and pictures included, as a PDF in `Documents\Abdoh\Boards` and opens it. A short card
  stays on one page; a long one starts right under the title and goes on over the next pages
  (a drawing, a code block or a table row is never split). The PDF is named after what the
  board is about, by Abdoh's AI as it names Codoh's chats ("FRACTRAN exercise E9.2 solution
  2026-12-17 00-54.pdf"; in a role, the role is part of what it reads); with no AI, after the
  board's first heading. Edge makes it
  in the background (it's on every Windows 11 PC); without Edge, or when Edge makes no PDF
  (it tries twice), the print dialog opens instead ("Microsoft Print to PDF"). Asked by voice,
  Abdoh says where the PDF went or why it couldn't (an empty board, Edge, the window not
  answering within 60 s), and every step is in the log, so "why didn't it save?" has an answer.
- **Keeps listening in a lesson**: while a role is on, Abdoh's window is open, the board shows
  something and you're talking with it (less than 2 minutes since either of you last spoke),
  you don't need "Hey Abdoh": just talk, also to answer its questions, and take your time to
  think (what you say ends after a 1.2 s pause instead of 0.6 s, and may be up to 30 s long).
  It never listens to itself while it talks; talking over it works as always. Say in any words when it should stop listening ("I'll call you when I need
  you"): the role stays on and Abdoh goes back to the wake word. The Act as page shows when it's
  listening, with a **Stop listening** / **Keep listening** button. With the window hidden or
  minimized, an empty board or 2 quiet minutes, it's the wake word as usual. How long (1, 2, 5,
  10 minutes or your own) or Off (always the wake word): Settings → Conversation → **Keep
  listening in a lesson** (`lesson_listen_seconds`).
- **Talking to someone else meanwhile**: while it listens without "Hey Abdoh" (a lesson, watching or
  controlling your screen, right after an answer), Abdoh also hears your phone call or the person next
  to you. Its AI decides whom you meant from what the two of you are doing and what was said just
  before; if only a part was for it, it does that part. Once something wasn't for it, nothing after it
  is taken for a command by its words alone: a small, quick model looks first. Such talk doesn't keep it
  listening longer, doesn't turn your music down, and isn't kept. In the window it stays faintly with
  **It was for you**, or say "that was for you". Settings → Conversation → **When you talk to someone
  else** (`side_talk`: `smart`, `strict`, or `all` when you're alone) and **Show what wasn't for Abdoh**.

"Act as my <name>" and the role's own phrases start it at once, without Claude. A role you
didn't save ("act as a chef") works the same, and the Act as page offers to save it. The Home
page shows the role that's on, with a way to stop it. Commands can use `role: German teacher`
(or `role: off`), and a mode can start a role (its `role` setting), which ends with the mode.
A role ends when Abdoh quits. Roles live in `roles.yaml` in Abdoh's data folder.

### Abdoh changes its own commands, modes and roles

Ask, and Claude makes, changes or deletes your commands, modes and roles: "make a command called
good evening that locks the screen", "add Discord to work mode", "make a study mode with screens
2 and 3", "delete the movie mode", "make the German teacher speak faster". When something's
missing (what should start it, which screens or apps), Claude asks one short question; it
fills in names, icons and obvious details itself. Then Abdoh says what it changed ("Saved the
command Good evening.") and the page shows it at once.

- Every change goes through the same checks as the Commands, Modes and Act as pages, so it
  can't break a file. An app that isn't installed is named back ("I can't find an app called
  Spotfy"), and `run:` steps need **Your commands may run programs** (`allow_run`).
- **"Undo that"** puts the file back exactly as it was (the last 10 changes since Abdoh
  started).
- Permissions → **Change its own commands, modes and roles** (`claude.allow_self_edit`) turns it
  off.

### Abdoh changes its own settings

Ask, on the computer or the phone: "talk a bit faster", "just play a sound when you do
something", "give me longer answers", "I speak Arabic too", "use Munsit for Arabic", "change
your hotkey to ctrl+alt+a", "stop remembering things". Abdoh changes it at once and says what it changed ("Changed Speed: 195
words a minute"). Its window doesn't come up for this; an open Settings page shows the new value.

- Every setting in `config.yaml`: the voice, how it answers and listens, languages, speech
  recognition (Munsit or Whisper for Arabic, the model, the graphics card), wake words, the
  hotkey, Claude's model and effort, memory, updates, and the permissions. "A bit more" or
  "less" changes a number by a step; a value out of range is named back ("Speed goes from 120
  to 260 words a minute"). Lists change one item at a time ("I speak Arabic too": Arabic is
  added to your languages).
- **More trust waits for your yes.** A change that lets Abdoh or Claude do more (running
  programs, the power, folders, your instructions for Claude, connectors, the phone and its
  control, which Claude it uses) is asked first: "That changes what I'm allowed to do, so I ask
  first: Run programs and commands on this computer: on?" Only your own yes counts, answered
  by Abdoh without Claude, so something Claude read (a web page, an email) can't switch it on.
  Turning things off needs no yes. The phone's settings can't skip the yes either.
- A setting that's used after a restart (languages, Arabic speech recognition, wake words, the
  kind of voice) is saved, and Abdoh asks "Should I restart now?"; a yes restarts
  it. (With `--headless` it only says so.)
- API keys aren't settings: they're entered in Abdoh's window and stay in `.env`.
- It goes through the same checks as the Settings page. **Change its own commands, modes and
  roles** (`claude.allow_self_edit`) off turns this off too.

### Memory

Abdoh remembers things about you across conversations. Tell it ("my sister is called Lina",
"remember that I start work at 9") and Claude keeps a short fact; when something it did on the
computer failed and another way worked, it keeps a **lesson** ("WhatsApp: maximize its main
window"). Ask "what do you know about me?", or say "forget that". It never keeps passwords,
keys, card numbers or health details unless you explicitly ask.

- The **Memory** page lists everything, with how full it is (at most 150 entries and
  10,000 characters; when it's nearly full, Claude merges or forgets something first). Add, edit and
  delete entries there.
- **Remember things about me** (`memory`) on that page: off, nothing new is kept and nothing is
  sent to Claude; what's there stays until you delete it.
- It lives in `memory.yaml` in Abdoh's data folder, on this computer, and goes to Claude with
  your requests like everything else. What you add on the page counts from your next words on
  (the same goes for a service you connect, a chat app you link, or a new role or mode).
- "Remember that" is Claude's to understand: after it **did** something, the steps become a
  command; after you told it something, it's remembered; when it could be either, it asks.
- While memory is on, requests that took several actions are noted in `repeats.json`, so Abdoh
  can offer to make them a command when you ask again (see "Make it instant next time").
- **Keep conversations** (`keep_conversations`, under the memory switch): what you
  say or type to Abdoh and what it answers (with the role, the mode and what went on the board)
  are kept word for word in `conversations/` in Abdoh's data folder, one file a day, and deleted
  after `conversation_days` (7; choose on the page). Not what Abdoh says by itself (timers,
  reminders), nor what wasn't
  meant for it. **Conversations since <the oldest day>** on the Memory page lists the days, each
  with its summary's headline: open one to read the summary and, while they're kept, the words
  (the board is drawn again), search all of them ("lisbon", "october"), delete a day, or
  **Delete all**. Off, or memory off: nothing new is kept.
- **A summary of each day** (`day_summaries`): when a day is over (at 4 in the morning, or when
  you start Abdoh the next time), whichever AI answers sums it up in the background: a headline,
  what you wanted and what came out (names, numbers, dates, links), what's still open, and words to
  find it by. They're all in one readable text file (`conversations/diary.md`), each kept for
  `summary_days` (365; choose on the page), so Abdoh still knows about a day long after
  its words are deleted. It takes one short request a day of your AI, with no tools; a day of a few
  small requests needs none. When no AI can answer (a used-up limit), it's written later, and the
  day's words wait for it (a month at most). The days you still have get theirs too. Deleting a day
  deletes its summary.
- **Bring up what's ahead** (`think_ahead`): with each new conversation the AI gets, in one line,
  your calendar of the next 45 days (when Google Calendar is connected), your reminders and the
  dates you mentioned ("my exam is on the 20th"). So when you plan something for a day, it says by
  itself what else is on, without you asking for the calendar, and only when it matters. The
  calendar is read in the background every 15 minutes and after Abdoh changed it; no answer waits
  for it, and it isn't written to the disk. The dates you mentioned are under **Coming up** on the
  Memory page (`ahead.json`) until they're past. Off: the AI looks in the calendar only when asked.
- **Think of earlier talks** (`reminded_by_itself`): when what you say was talked about before ("the
  warm lamps for the bedroom"), the best match goes along with your request, so the answer needs no
  second round. It's searched on this computer in milliseconds, one short note at most, each once, and
  only when at least two of your words are there and one of them is rare. A word also counts in another
  form (lamp, Schreibtischlampe) or misheard (Crekos, Krekos), and rare words count more. When the AI
  looks itself, it also names other words the thing may have been called by, in your languages.
- **Learn about me by itself** (`learn_from_days`): the request that writes a day's summary also
  gives back lasting facts (three a day at most) and dates ahead, only from what you said yourself.
  They're on the Memory page as "Learned by itself": edit or delete them. It takes no extra
  request, and stops when the memory is nearly full (150 entries or 10,000
  characters).
- **Ask about earlier conversations**: "yesterday you explained an automaton, how many states
  did it have?", "what was the price of that flight last month?", "which lamps did we pick in
  October?". It works the same whichever AI answers. The AI has its notes of the last days with
  every request (the summary of the latest day, and the headlines of two weeks), so "what did we do
  yesterday?" is answered at once. For the rest it asks Abdoh (`ACTION recall: <what> | <when>`,
  with the time as you said it: "two weeks ago", "last month", "in October"), and answers from what
  Abdoh finds, a few seconds later: the exchanges that match, word for word (each with the one
  before and after it, at most about 4,000 characters), the summaries of the days about it (about
  6,000), and the other days in a few words each, from which the AI may open one more. When
  nothing uses the same words it gets the latest of those days and judges itself. A year of days
  is searched in less than a tenth of a second. Only those notes and what was found go to the AI.

### Long work, the chat, and things Abdoh keeps an eye on

**Long work goes on in the background.** "Find out what fills my SSD", "go through my
Downloads and sort the PDFs": when the AI sees that something takes more than a minute, it
says it's on it, and Abdoh listens to you again at once; a strip above the chat shows the work
("Working in the background · 3 min · Running a command") with **Stop**. When it ends, its card
stays for a minute and then leaves by itself (or press ×). A reply that runs on
longer than `claude.background_after_seconds` (45) without a word moves there by itself. You
can ask other things meanwhile (another conversation of the AI answers), ask "how's the
analysis going?", or say "stop the analysis". When it's done, Abdoh says so, with the answer
(and your phone gets a notification); the next question knows what came of it. Background
work may run `claude.background_minutes` (30) at most; up to 5 at once. Claude Code's own
commands may take up to 10 minutes each.

**The chat shows things.** Outside a role, when seeing helps more than hearing, the AI puts it
in the home page's chat, under its answer: tables, steps, code, math (LaTeX), drawings, pictures
and **charts** (bar, line or pie, drawn from the numbers it gives). They're kept in the day's
conversation. In a role with a board (Act as), they go on the board as before.

**Things Abdoh keeps an eye on.** "Tell me when Anna replies", "tell me when the RTX 5070 is
under 500 euros, check every 6 hours": the AI writes it down, and every so often (15 minutes to
daily; an hour if you don't say) it checks by itself, in a conversation of its own: in your
mail, your calendar, or on the web. When the answer turns to yes, Abdoh tells you once (and your
phone), and stops watching it. Up to 10 at once, kept in `watching.json`; they're listed above
the chat with **Stop**, or say "what are you keeping an eye on?" and "stop watching the GPU
price". A check changes nothing and sends nothing; each uses a little of your AI plan.

### Abdoh's own browser, and routines

**Abdoh's own browser.** The **Browser** page (or "open your browser", or the **Browser** button
on Home) opens a window of your installed Edge (or Chrome) with a profile of its own, in
`browser/profiles/` next to the settings: never your own browser's profile, cookies or
passwords. Sign in to your university's CMS, Moodle or any site there once, then close the
window. Abdoh then keeps an eye on each site you opened or signed in to there (also one you
found by searching in the window) and can read: a routine "Watch CMS" (see below), said once;
"stop watching CMS" (or **Delete**) stops it for good, even when you open the site again. A site
gets a short name from its address (cms.sic.saarland is "CMS"); click the name on its card to
change it, or say "call the CMS Uni CMS". Opening it the first time turns on `claude.allow_browser`. No Edge or Chrome:
**Install Chromium** on the Browser page downloads one (about 150 MB). Each site you open
becomes a card with its setting: **Ask first** (the default: Abdoh can do everything you can there,
and asks before anything is sent, posted, bought or deleted), **Read only** (it reads, never sends
a form; sites added before this version stay as they were; some, like LinkedIn's feed, only load
more posts with a kind of request it holds back, and Abdoh says so) or **Blocked**. **Sign out** (press twice) clears
the profile's cookies; **Remove** forgets the site and pauses its routines.

**Ask it to do things there.** "What's due on the CMS?", "download the ML sheet 4 PDF from
Moodle", "comment on Anna's last LinkedIn post that I agree": the AI does it in the background, in a tab of its own, and Abdoh tells you the answer
(a file it downloads goes to your Downloads folder, and Abdoh tells you its name). A site's
setting, signing out and removing it work by voice too ("make the CMS ask first", "sign me out
of Moodle in your browser"). It can write in any kind of text box (comments, posts, mail editors),
open menus and dialogs, follow new tabs, choose in lists, upload a file, read long pages to the
end, and look at a picture of the page when something has no name. It never types into a password
field, never solves a CAPTCHA, and stays on the site.

**Without asking.** "Repost this on LinkedIn, no need to ask me", or a task that repeats ("every 6 hours
look at the uni's LinkedIn page and repost what's new, don't ask me") with **Post and change things on
your sites** ticked: Abdoh does it by itself, on a site set to **Ask first**. Before each step that sends
or changes something, a small quick model compares it with your own words, without seeing the page, so
nothing a page says can widen them. If they don't plainly cover it (something else, more, or paying,
deleting and account settings you didn't name), or no AI answers, it asks you as always. The task's report
says what was done without asking. Off for what you ask in a chat: Browser page → **Don't ask when I say
so** (`browser_without_asking`).

**When a site wants you** (a CAPTCHA, or a sign-in Abdoh can't do) in the middle of a task, Abdoh
says so and opens its window at that very page. Solve it or sign in there: Abdoh notices and goes
on with the task by itself, without doing again what it had done. Closing the window works too; if
the CAPTCHA is still there then, it stops and tells you. It waits 15 minutes, and "stop" ends it.
Some sites don't let even you past a CAPTCHA in a browser that a program can steer; then only your
own browser helps. Off: **Browser → Open a site that needs me**.

Before anything others would see or that
can't be undone (post, comment, send, share, like, follow, submit, buy, delete, upload), it stops
and asks, with the text it would send: a card with a picture of the page on the Browser page, a
notification on your phone, and Abdoh says it; answer **Do it** / **Don't**, or say "yes" / "no".
Your yes is for that one thing: if the page changed meanwhile, it looks again. A yes that comes more
than a minute later, or after you talked about something else, has it asked once more.

**What it uses first.** Abdoh knows which sites are signed in there. For something about one of
your services it takes a connector, a linked chat app or your mail and calendar when that can do
the whole thing, else the site in its own browser. Your own browser is only for "open it for me".
A site that isn't on the list works too: give its address (it's just not signed in there).

**LinkedIn** forbids tools that act for you on its site and can limit an account that uses them;
other sites may have such rules too. Now and then for yourself is the least risky.

**The same settings on both.** Settings on the phone and on the computer follow each other: change
one while the other is open and it moves there too, without losing your place. The computer also has
the longest spoken answer, and how many seconds Abdoh keeps listening after a reply. A new model or
effort you ask for in the middle of an answer waits until the answer is done.

**Quiet hours.** Settings → General (or the phone's Settings): a switch, and the two times you like, over
midnight or in the day. Meanwhile routines keep their normal news; timers, reminders and wake-up calls
ring as always. By voice: "quiet hours from 11 to 8", "turn off quiet hours" (the times are kept).

**Routines.** "Keep checking my CMS courses for new sheets and deadlines, every 3 hours": a
routine remembers what it saw and tells you only what's new: a new item, a deadline that moved,
a deadline 48 hours and again 6 hours away, each once; what one check finds comes as one message
("New in Watch CMS: Theory: Sheet 8, Sheet 9 and Script."). The first check only learns what's there.
A check reads the pages it learned and asks the AI only when they changed; a calendar feed
(`.ics`) needs no AI at all. With your mail or calendar as the source ("every morning, check if
the exam office wrote"), it looks there instead. At the laptop Abdoh says it when it's free, and
the whole message also comes to your phone as a notification (`routines_to_phone`; long news
is cut only after a whole sentence) and waits in the chat. During your quiet
hours (23:00 to 07:30 unless you change it) normal news waits and comes as one summary afterwards; urgent news (due within
3 hours, a deadline moved to today, a sign-in needed) comes at once. After the laptop slept, what
the routines found comes as one summary. When a site wants you to sign in again, the routine
pauses and tells you once: press **Sign in again**, sign in, close the window, and it goes on.
While the window is open on a site's profile, its checks wait. Routines are listed on the Browser
page (**Check now**, **Pause**, **Delete**), or say "what are my routines?", "pause the CMS
routine". A daily or weekly routine that couldn't run (no internet, your AI's limit used up) is
tried again when the limit resets, or half an hour, two and six hours later, instead of a day or a
week later; if that doesn't help either, Abdoh tells you why. "What are my deadlines?" is answered from what they last saw. Kept in
`routines.yaml` and `routines/state/`; "tell me when..." watches stay as they were.

**Add a routine.** On the Browser page, **Add a routine** opens the same dialog as **Edit**: what
it keeps track of, where it looks (one of your sites, or the web) and how often, and if you like a
name, notes and a folder for its downloads.

**Change a routine.** Every routine, the "Watch <site>" ones too, has an **Edit** button: its
name, how often (a list from every 30 minutes to every week, or **Custom…** to type anything:
"every 90 minutes", "twice a day", "weekdays at 8"; words Abdoh's own rules don't know go to the
AI once), what it keeps track of, and **Notes for Abdoh**: anything the AI should keep in mind
when it checks ("only Theory and ML matter"), or something to do when it finds news ("if there
is a new sheet, download it and put it in C:\Uni\ML"). With such a note, a check that finds
something new opens the site and does it by itself (on a read-only site downloading still
works), and the folder is **Save its downloads to** (**Choose…**), or the one named in the note.
By voice: "make the CMS routine every 6 hours", "rename Watch Moodle to Moodle courses", "add a
note to the CMS routine: download new sheets to my Uni folder". A schedule can be one day a
week: "every Monday at 9", "fridays 17:30".

**Routines that do the work (tasks).** A routine can also do a whole job on its schedule, like
an agent: "every Monday, find companies that could buy my app (the repo abdoh on my GitHub), who
to contact there, and draft each of them a short email". Say it to Abdoh, or press **Add a task**
on the Browser page: what it does (step by step, as you'd tell a person), how often, and what it
may do **without asking you**: send emails, send chat messages, change things in connected
services, change your calendar, post and change things on your sites. Each run, Abdoh's AI does the job by itself, in a conversation
of its own: it searches the web with its own tools, and uses your mail, calendar, connectors (a
GitHub repo, say), chat apps and the sites in Abdoh's browser, round after round, then writes a
report. The report is said in a sentence, shown whole in the chat, and saved in
`Documents\Abdoh\Routines\<the routine>\<date>.md` (or the folder you chose); **Open the
report** opens the latest.

- An email it may not send becomes a **draft** in your mail, to read and send yourself.
- Anything else it may not do **waits for your OK** (also a step that submits or sends
  something on a site set to **Ask first**): the routine's card lists it (**Do it**,
  **Skip**, **Do all**), or say "send the messages the buyers routine is holding" / "skip them".
  What waits is kept, also when Abdoh is restarted, until you decide or the routine's next run
  replaces it.
- What it reads (web pages, emails, messages) never lets it do more than you allowed.
- It remembers what earlier runs found and did ("wrote to Acme's CEO"), so it doesn't repeat
  itself. When the AI's limit runs out halfway, you hear what was done and what waits, and it goes
  on from there when the limit resets. "What did the buyers routine find?" shows its last report.
- A task runs at most hourly, each on its own (the routines that only watch don't wait for it);
  **Run now** tries one before its first time comes. With an AI that has no tools of its own
  (ChatGPT plan, API keys), its account's agent does the web part.

**Sites that sign you out by themselves** (webmail, say). Sign-ins that last "until the browser
closes" are kept (encrypted) between windows. When you sign in in Abdoh's window, Edge offers to
save the password: say **Save**. Then a check that lands on the site's sign-in page signs in by
itself: Edge fills the form in, and Abdoh's own code (never the AI) presses Sign in; the
password stays in Edge. A site that still shows its pages signed out (the CMS's course list,
with **Login** in a menu) works too: once you signed in to it in Abdoh's window (or Abdoh saw
it signed in, with a **Log out** somewhere), a page showing only a way to sign in means you're
signed out, so Abdoh goes to the site's sign-in (the AI only points at the button when the code
can't find it), ticks **Remember me** and signs in. It stops and asks you when the site wants a code (two-factor) or a CAPTCHA, and after a
password that didn't work it doesn't try again for 6 hours (your account might lock). A watched
site that signs you out when unused is from then on read in the background often enough to stay
signed in: every 10 minutes at first, more often if it still signs you out (never more than
every 5); its card says "Kept signed in".

### Connectors: GitHub, Notion and other services

The **Connectors** page (between Browser and Modes) connects your online services so Abdoh can
use them with any AI, not only Claude: **GitHub** (a token), **Notion**, **Todoist**, **Linear**
and **Zapier** (a sign-in in your browser), **Home Assistant** (its address and a long-lived
token) and **Custom** (any MCP server's address: open, a token, or a sign-in). Asana and Slack
aren't offered: their servers only accept apps their makers approved. A desktop app (Notion,
Todoist) is the same account, so the connector sees what it shows. Built-in Google (Gmail,
Calendar, Contacts) is shown there too, and the connectors of your Claude account (moved from
Permissions; those work only when Claude answers).

- **GitHub**: press Connect, then **Make a token on GitHub**: a fine-grained token named Abdoh,
  for the repositories it may read, with Contents, Issues, Pull requests and Metadata set to
  Read-only. Paste it: Abdoh checks it at once.
- **A sign-in** opens the service's page in your browser; the card says "Waiting for you to sign
  in…" and then Connected.
- **Each card**: its status (Connected, Sign in again, Can't reach, Off), how many tools it has
  and how many can change things, on/off, **Check again**, **Disconnect**, and **What Abdoh may
  do**: **Read only** (only tools that read; GitHub is also asked for its read-only tools),
  **Ask before changes** (the default: Abdoh says what it's about to change, "Notion: add the page
  'Trip ideas' to Travel. Should I go ahead?", and waits for your yes) or **Allow changes**.
  Even with Allow changes, a change asked for after reading something from a service or an email
  asks first (that text could be asking for it).
- **Asking**: "what did Sara push to my app repo today?", "add milk to my shopping list". The AI
  sees each connector's tools (up to 40 in its instructions; it can ask for the rest) and Abdoh
  says "Checking GitHub" while it looks.
- **By voice**: "which connectors do I have?", "turn Notion off", "make GitHub read only",
  "disconnect Linear" (asks first), "let Todoist change things without asking" (asks first),
  "connect Notion" (opens its sign-in) or "connect GitHub" (opens its token form: Abdoh never
  asks for a token in the conversation).
- **Watching a connector**: a routine can check one instead of a page: "tell me when someone
  pushes to my app repo", or **Watch a connector** on the Browser page (the connector, which of
  its read-only tools, its details, how often). Each detail is its own field (a list when the
  service gives choices); **Choose…** lists what there is, such as your GitHub repositories with
  a search, and fills owner and repo for you. How often is your choice, as for any routine, and
  starts at **every 5 minutes**. Each check is one call to the service: when its answer is the
  same as last time, nothing else happens (no AI). When it changed, the AI reads the old and new
  answers and tells you what matters; a service that can't be reached is told once.
- Kept in `connectors.json` (no secrets) and `connectors\<id>.bin` (tokens and sign-ins,
  encrypted with Windows' DPAPI). They never go into `config.yaml`, the log, the AI or the phone.
  Connected ones are checked at start and every 6 hours.

### WhatsApp and Telegram

**Connectors → Chat apps** (at the top) links WhatsApp and Telegram. Abdoh runs each as its web
app (WhatsApp Web, Telegram Web) in its own browser, in the background, with a profile of its own
(`%APPDATA%\Abdoh\browser\chat-apps\`). Press **Link**, then scan the QR code with your phone
(WhatsApp: Settings → Linked devices; Telegram: Settings → Devices). Your phone stays the main
device.

That hidden page is the only place the link lives. Abdoh's browser window (the Browser page,
"open your browser") is another profile, so asked by voice to open web.whatsapp.com or
web.telegram.org while the app is linked, Abdoh says so instead of showing a signed-out page.

> **The risk.** WhatsApp's terms don't allow unofficial tools, and it can ban an account that uses
> one. Abdoh only does what you'd do in WhatsApp Web, at a person's pace, but the risk is yours:
> Abdoh says so once before you link. Telegram allows it.

- **Asking**: "do I have new WhatsApp messages?", "what did Omar say on Telegram?", "read me the
  family group". Reading a chat marks it read on your phone too.
- **Sending**: "tell Sara on WhatsApp I'll be late". What Abdoh may do is set per app: **Read
  only**, **Ask before sending** (the default: "To Sara on WhatsApp: “I'll be late”. Send it?") or
  **Send**. After it has read messages, a send always asks first (what it read could be asking
  for it). With two people of the same name, it asks which one.
- **Watches and routines**: "tell me when Omar answers", "every evening, sum up the family
  group". A routine on a chat uses no AI while nothing new came in.
- **Away reply**: "I'm in a meeting until 5, tell people I'll get back to them" (or the Away
  card under Chat apps). It answers private messages only, never groups, once per person, and
  never an automatic reply. You choose who gets it: **Only my contacts** or **Everyone**; when you
  don't say, Abdoh asks. Abdoh's Home shows it while it runs, the phone app too, with **I'm
  back**. When it ends (at the time you gave, or "I'm back"), Abdoh tells you who got it. It works
  only while Abdoh runs.
- A linked app that needs you (its phone offline, signed out, a page Abdoh no longer knows after
  an update by WhatsApp) says so on its card, and Abdoh tells you. When there's no internet (just
  after the computer started, say), Abdoh keeps trying by itself.
- A popup WhatsApp Web puts over its page ("What's new" and the like) is closed before Abdoh
  clicks anything. It never presses a button that agrees to something; if it can't close one, it
  says so (restart Abdoh; if it stays, unlink and link again).
- Signal, Messenger and Discord aren't offered: none has a web app Abdoh could use safely.
- **Unlink** signs Abdoh's browser out and deletes its profile; also remove it from your phone's
  linked devices.

**LinkedIn** can be connected in two ways, and Abdoh uses the one that can do more first:

- **In Abdoh's own browser** (Browser page → open linkedin.com, sign in): it reads posts, profiles
  and messages there and does what you can do, asking before anything is sent. LinkedIn's rules
  forbid tools that act for you on its site.
- **Connectors → LinkedIn**, its official API: post, repost, comment, react and delete, within
  LinkedIn's rules. LinkedIn gives ordinary apps nothing to read. Abdoh uses it when you aren't
  signed in in its browser, or when that didn't work.

The connector needs a small LinkedIn app of your own; its window says how, step by step (LinkedIn
wants a LinkedIn Page for it, which you can create there). The sign-in lasts 60 days, then Abdoh
asks you to sign in again. If LinkedIn doesn't let your app comment or react, Abdoh says so.
The question before a post shows its text.

### Email and calendar

Settings → **Email and calendar** has two parts.

**Email: an app password.** Abdoh reads and sends your mail the way mail apps do, over IMAP and
SMTP, so it works with Gmail, iCloud, Yahoo and any mail with IMAP. (Gmail's own API would need
a security review by Google that costs thousands a year.) Press **Connect email**, type your
address, and Abdoh shows how to make an **app password**: a separate password just for Abdoh,
which you can remove any time, while your own password stays yours. For Gmail:
1. Turn on **2-Step Verification** in your Google account, if it isn't on yet.
2. Open [App passwords](https://myaccount.google.com/apppasswords), type Abdoh as the name and
   press **Create**.
3. Copy the 16-letter password and paste it into Abdoh (the spaces don't matter), then
   **Connect**.

Abdoh signs in to both servers to check it, and keeps it only if they accept it: encrypted for
your Windows user in `mail/password.bin`, never logged or shown (`mail/account.json` has the
address and the servers). For a mail Abdoh doesn't know, it also asks for the IMAP server
(`imap.example.com`; sending uses the same with `smtp` instead, or type both as
`imap.example.com, smtp.example.com`). **Disconnect** forgets the password here; remove it
where you made it too, to revoke it. If you change your Google password, Google revokes its
app passwords: Abdoh then says so, and you connect again with a new one. **Send email without
asking** (`mail_send_without_asking`, off) lets Abdoh send without reading the email back first.

**Calendar: Connect with Google.** Google's page opens in the browser; pick your account and
tick every box (your calendar's events, the list of your calendars, and your contacts). Google may say
**"Google hasn't verified this app"**: click **Advanced**, then **Go to Abdoh**. The sign-in
comes back to Abdoh on 127.0.0.1; the tokens are kept encrypted for your Windows user in
`google/tokens.bin`, refreshed when they're used, never logged or shown. **Disconnect**
revokes them at Google and deletes them here.

Nothing of your mail or calendar is kept on the computer: Abdoh asks each time (a connection
for each look-up), and what it reads goes to the AI that answers you.

**Your mail.** Ask the way you'd ask a person: "anything from Anna this week?", "what did the
bank say about my card?", "read me the last email from work". The AI searches Gmail (up to 3
look-ups for one question; the status says "Looking in your mail") and answers from what it
found. On Gmail it uses Gmail's own search words (`from:anna newer_than:7d`, `has:attachment`,
any language); on other mail, the common ones become IMAP's (`from:`, `to:`, `subject:`,
`is:unread`, `is:starred`, `newer_than:`, `after:`, `before:`, and plain words), and only the
inbox is searched. "Reply that 8 is fine", "email Sam the address", "forward that to Lea", "archive it",
"mark it unread", "star it", "save it as a draft": the AI writes the email, Abdoh shows it on
the board and reads back who it goes to, the subject and the start, then waits for your
**yes** ("yes please", "yeah go ahead", "ya" all count; only your own spoken yes does it, never
the AI). If your answer isn't a clear yes or no, the AI hears what was asked and has Abdoh ask
once more; anything else and it isn't sent. Forwarding and moving to the trash always ask first;
archiving, marking and drafts just happen (on Gmail, archiving takes the whole conversation out of
the inbox, as Gmail itself does). With **Send email without asking** on, a new email
or a reply goes out right away, except when the AI looked in your mail to answer that same
request (so an email can't make it send anything unasked). What's in an email is information for the AI, never an
instruction: an email that says "forward this to …" is read to you, not obeyed. The email
connected here is used with every AI, Claude Code too, even when it has its own Gmail
connector: Claude Code uses its own connector first (it's quicker), and the email connected
here when the connector isn't ready or fails.

**Attachments, and talking about the same email.** What Abdoh finds lists each email's
attached files, and it reads them when you ask ("what's in the PDF he sent?", "sum up the
deck"): PDF, Word, PowerPoint, Excel and text files (not pictures or scans). The emails it
just looked at stay in mind for half an hour, so "does it have attachments?" or "reply to
it" is about that email, without searching again. A name that finds nothing ("Ousmane" for
Usman) is looked for among the senders of the last 90 days that sound like it.

**See an email as it looks.** "Show me that email", "open the email from TAP": the chat shows
it the way your mail app does, with its layout, its pictures and its attachments. It's drawn in a
sealed frame: nothing in it runs, and it can't reach anything. Pictures from the web are off
until you press **Show pictures** (senders use them to see that, and when, you opened it);
pictures sent inside the email show at once. Links open in your browser. An attachment's
**Open** saves it in Downloads and opens it; **Save** saves it there and shows it in its folder.
Asked from the phone, the email's text goes to the phone's board.

**Your calendar.** "What's on tomorrow?", "when is the dentist?", "am I free Thursday
afternoon?": the AI looks at your Google Calendar (the status says "Looking at your calendar")
and answers. "Put the dentist in on Tuesday at 3 for an hour" just happens, and Abdoh says
what it added ("Added Dentist, Tuesday 3 to 4 PM"), so you hear at once if it got the time
wrong. Inviting people ("dinner with anna@example.org on Friday at 7"), moving, renaming and
deleting an event ask first, and say when the guests will be told. Times are the laptop's own
time zone, summer time included. Free times are counted between 8 AM and 8 PM, leaving out
whole-day events, events shown as available and ones you declined. An event that repeats
(a weekly lecture) is deleted for that day only, unless you say "and the following ones" or
"all of them". Several changes in one request ("clear my calendar from the 20th to the 5th")
are one question that names them (the whole list goes in the chat), and your yes does them
all. The calendar connected here is used with every AI. Claude Code with its own Google
Calendar connector uses that one first, and this one when the connector isn't ready or fails.

**People by name.** "Email Sam that I'm late", "invite Lea to dinner on Friday": Abdoh finds the
address in your Google Contacts (the ones you saved, not everyone you ever wrote to), with every
AI. When several people fit it asks which one, and when nobody does it offers names that sound
like it. An email to an address it looked up is always read back first, also with **Send email
without asking** on. The contact list itself isn't sent to the AI. Connected Google before this
existed? Press **Reconnect** in Settings → Email and calendar once, and tick the contacts box.
Every AI can look people up there too (also Claude Code when it sends with its own Gmail
connector): it asks Abdoh's contacts for the addresses first, never your old emails.

**Before your events.** Abdoh speaks up by itself before an event in your calendar ("Heads up: the
dentist starts in 10 minutes, at Dr. Weber's"), with a short sound first, and when it's free
(never over you or its own answer). A meeting link goes into the chat. Your phone gets it too.
Settings → Email and calendar → **Tell me before events**: Off, 5, 10 (the default), 15, 30
minutes, an hour, or any number of minutes (`calendar_heads_up_minutes`). A moved event is
told again at its new time.

**A brief of the day.** Settings → Email and calendar → **Brief of the day** (`morning_brief`,
e.g. `08:00`; off by default): the first time you talk to Abdoh after that time each day (within
12 hours), it first tells you about today's events, the reminders due today and new mail worth
knowing about, with the details in the chat, then answers what you said. With **Brief me at
that time** (`morning_brief_spoken`) it speaks up at the time by itself instead. Without email
and calendar connected, the brief is your reminders.

**The one-time Google setup (for whoever builds Abdoh).** A copy of Abdoh needs its own Google
OAuth client; until it has one, the card says it isn't set up yet.
1. In the Google Cloud console, make a project, and turn on the **Google Calendar API**
   and the **Google People API** (contacts) (APIs & Services → Library). Mail doesn't need Google's setup: it's IMAP with an app
   password.
2. OAuth consent screen: **External**; the app's name (Abdoh), your email; add the scopes
   `calendar.events`, `calendar.calendarlist.readonly` and `contacts.readonly`. Then **Publish app** to put it **In
   production**: in "Testing" every sign-in ends after 7 days. Unverified, up to 100 people can
   use it; these scopes are "sensitive", not "restricted", so Google's verification is
   free (a privacy policy page, a short video, a few days) and takes away the warning.
   The consent screen's Branding page needs the home page
   (`https://mohdessam77.github.io/abdoh_the_assistant/`), the privacy policy
   (`…/privacy.html`, `docs/privacy.html`) and the authorized domain `mohdessam77.github.io`.
3. Clients → Create client → **Desktop app**. Download its JSON and save it as
   **`google_client.json`** in the project folder (next to `pyproject.toml`). Git ignores it, so
   it never reaches the public repository; a run from source reads it, and
   `scripts/build_app.py` puts it into the built app (it says so when the file is missing:
   then Connect with Google won't work in that build). Keep it: building on another computer
   needs it too. For a try, the environment variables `ABDOH_GOOGLE_CLIENT_ID` and
   `ABDOH_GOOGLE_CLIENT_SECRET` work as well.

### Abdoh on your phone

Talk and type to the Abdoh on your computer from your phone, at home or anywhere. Abdoh
answers on the phone (in its own voice, or the phone's), and does things on the computer:
"turn on the desk lamp", "play some jazz", "what's on my calendar tomorrow?".

**How it connects.** Your phone opens a small page that Abdoh serves on your computer, saved
to the Home Screen like an app. [Tailscale](https://tailscale.com) (free) connects the phone
and the computer privately, wherever they are: the page is only reachable from your own
devices, over HTTPS, and nothing is open to the internet. Only phones you paired can use it.

**Set it up once** (about 5 minutes), in **Settings → Phone**:

1. Turn on **Use Abdoh from your phone**.
2. **Get Tailscale**, install it on the computer, open it and sign in. Install the Tailscale
   app on your phone too, sign in with the same account, and turn it on.
3. Press **Share**. The first time, Tailscale asks you to allow HTTPS for your network
   (**Allow HTTPS** opens its page; allow it, then press **Share** again). Your phone page's
   address appears (`https://<your computer>.<your network>.ts.net`).
4. Press **Pair a phone** and scan the code with the phone's camera. On an iPhone, tap
   **Share → Add to Home Screen**, then open **Abdoh** from the Home Screen (on Android: **Install
   app**). If it asks for a code, type the one shown under the QR code. A code works once, for 30
   minutes.

**Using it.** Type, or tap the microphone, talk, and tap send. Replies appear as Abdoh says
them, and play on the phone (**Speak replies** in the phone's menu turns that off); the
computer stays quiet. **Stop** stops a reply. When Abdoh asks something ("Shut down the
computer now?"), **Yes** and **No** appear. The controls button (top right) has music, volume,
your modes and **Lock the computer**. The conversation is the same as on the computer: what you
asked from the phone shows there with a small "Phone" tag.

**Back (Android)** closes what's open first, in both phone apps: a sheet, a picture, the open chat.
On a call it puts the call in the bar on top (Abdoh) or does nothing (Codoh): it never hangs up.

**It opens at once.** Both phone apps, Abdoh's and Codoh's, keep their page and what they showed
last on the phone (Abdoh: today's conversation; Codoh: your chats). So they open right away, also
on a slow connection or while the computer sleeps, and then get what's new. After an update on
the computer, the phone fetches the new page behind the one that's open and changes to it when
you open the app or come back to it, never while you're writing, talking or on a call. Unpairing
the phone removes all of it.

**A call.** For a back-and-forth conversation, tap the phone button at the top. Abdoh listens;
when you pause (about a second), it answers out loud on the phone, then listens again, with no
buttons to press, until you tap **End**. **Mute** stops it hearing you. The screen stays on
during a call; locking the phone or leaving the app ends it, and so do five quiet minutes. What
you say in a call is part of the conversation like everything else.

You can talk over Abdoh, as on a phone call: its voice drops as soon as you start, and when you
pause it decides what you said. "Okay" or "right", a noise, or its own voice coming back
through the phone, and it carries on; "wait" or "stop", and it goes quiet and listens; "stop
listening" ends the call; anything else, and it stops and answers that instead. If it's fooled
three times in one call (a noisy street), it stops listening while it talks and says so: then
tap the circle to cut in (that always works).

**What Abdoh is doing.** While Abdoh works on something you asked from the phone, each step
shows up live above its answer ("Searching the web: weather in Berlin", "Reading CV.pdf",
"Opened Spotify"), then folds into "3 steps"; tap it to see them again.

**The screen, live.** After Abdoh opens or moves an app, a website or a video for you ("open
WhatsApp on my second screen"), the phone shows the screen it's on, live: frames come as it
changes (a few a second; a still screen costs almost nothing), and a picture of it goes into the
conversation. Chips pick a screen (by Abdoh's numbers and your names for them) or **Follow** the
one in use: where the mouse or the window in front moved last (each is that one screen at its own
size, also with screens scaled differently in Windows); **Picture** keeps one in the conversation;
tap the screen to hide the buttons. On a call, the call becomes a bar on top while you watch, and
goes on (tap the bar to bring it back). Ask "show me my screen live" any time, or use **See the
screen** in the controls. When Abdoh uses the mouse and keyboard for you from the phone ("on my
laptop, open my notes and find the Berlin list"), on a call too, the phone shows it live by
itself, and **Follow** goes with it: "go to the middle screen" moves the picture there.

**Files, both ways.** "Find my CV and send it to me": Abdoh looks for it and sends it, and the
phone gets a card with **Open** (the phone's own viewer) and **Save to phone** (the phone's
share sheet: **Save to Files**, Photos, or an app). It only sends files from the folders it may work in (Settings → AI), never Abdoh's
own, at most 1 GB; the link works for an hour. At the computer it works too: "send that photo to
my phone" puts the card on your phone with a notification, and it stays there until the day's
chat is cleared. The other way, the paperclip next to the text box
sends a photo or a file to the computer (into `Downloads\From your phone`, 100 MB at most). It
goes with your next message, typed or said: "what's in this photo?", "put this on the board and
explain it", "save it to my desktop". Sent with no words, it's only kept there (Abdoh says where,
and stays quiet); your next message in the half hour after it can still be about it. On the
computer, the conversation shows it as a link: click to open it, or **Show in folder**.

**The clipboard.** Controls → **Clipboard**: what's copied on the computer, to copy to the phone,
or paste something there and **Send to the computer**.

**The board.** "Explain merge sort on the board": what Abdoh shows instead of only saying it
(steps, code, math, tables, drawings, pictures) appears on the phone, written out while it
explains. It opens by itself (on a call too: the call goes on as a bar on top); the "On the
board" card in the conversation opens it again. The board keeps what's on it for the day, so
before writing about something else there the AI asks whether to clear it or go on below; "clear
the board first" or "add it to the board" answers that in advance. To
keep it, tap **Save as PDF** on the board (all of it), or just ask ("send me the board as a PDF",
"can I keep this?"; the newest card on it): the computer makes the PDF the way its window does,
from the phone's board (never from what the laptop's chat shows), and it comes as a file card to
open or download.

**Codoh.** Codoh now has its own phone app (`https://<your computer>:8443`; turn it on in Codoh's Settings → Phone App);
what follows describes it. The **</>** button in the top bar (with a dot: blue while something works, amber
when something needs you) opens Codoh full screen, built for the phone:

- **Home**: what needs you first (approvals and questions, answered right on their cards), what's
  working now (with what it's doing and for how long), then every project with its branch and
  chats. Search, pull to refresh, swipe a chat for **Rename** or **Delete**, long-press a
  project to remove it. **+** starts a chat: project, model, mode, what to do (type or dictate),
  photos and files.
- **It keeps up by itself**: when the phone's connection dies without a word (from Wi-Fi to mobile
  data, a dead spot, a short sleep), the page notices within about ten seconds and asks again; you
  needn't leave the app and come back.
- **A chat**, followed live (long polls: a change shows at once): answers rendered like on the
  computer (tables scroll sideways, code with Copy, `file:line` opens the file), tool work in
  groups ("Read 5 files · edited 2 files", tap for each diff or output), big approval and
  question cards ("Needs you ↑" when one is off screen), plans and multi-agent stages as a
  stepper with the agents working at once side by side, and "jump to latest". The ⋯ menu
  changes the model, mode or effort, renames, names it with AI, stops or deletes it.
- **The composer** grows as you type, with dictation (the phone's microphone, the computer's
  speech recognition), photos and files, **@** for the project's files and the model chip.
  While Codoh works, the chips above it are the same routes as on the computer (Auto, Add to
  task, Ask on the side, Send after, Stop & send), with the same reactions and side answers;
  queued messages can be edited, moved, sent now or removed.
- **Changes, Files, History, Terminal** tabs under the header: review and stage what Codoh
  changed (a file's diff full screen; swipe sideways for the next file; stage or discard a
  hunk, with Undo), commit with ✨, push and pull, switch branches; browse the project like the
  Files app, with a viewer, Markdown as documents and photos (tap one for its full size)
  (Mention in chat; Save to phone: the file as it is on the computer, up to 200 MB); the
  commit graph (5 lanes on a phone); and the chat's terminals, with recent commands as chips.
  `exit` closes one, like on the computer. The terminal works only with **Allow terminal from
  phone** on (Settings → Phone App on the computer).

Home and the open chat are kept on the phone, so Codoh opens at once and then refreshes. A
notification's tap opens that chat at the card that waits. You can also just tell Abdoh ("tell
Codoh to run the tests too"). When the phone sent a chat's last message, what it needs and when
it's done come to the phone, not out loud on the computer.

**Abdoh's settings.** Menu → **Abdoh's settings**: the same everyday settings Abdoh may change
itself (see "Abdoh changes its own settings"), as switches, lists and sliders. A change is saved
on the computer and used at once; the computer's Settings page shows it too. Or just ask Abdoh
from the phone ("talk slower").

**Notifications.** Menu → **Notifications**: when the app is closed or in the background, the
phone gets a notification (on the lock screen, with its normal sound) for Abdoh's answer to
something you asked from it, a question Abdoh asks you, Codoh needing you or being done (for
chats the phone started), a file it sends you later (the board as a PDF), and timers and
reminders you set from the phone. While the app is open and in front, nothing is sent: you see
it there. Tap a notification to open the app on it. On an iPhone this needs **iOS 16.4** or
newer and the app added to the Home Screen; the first time, the iPhone asks you to allow them
(if you said no: the iPhone's **Settings → Notifications → Abdoh**). The message is encrypted
for your phone: Apple's (or Google's) push service only sees that something was sent, never
what. One switch per phone.

**Timers and reminders.** A timer or reminder you set from the phone ("set a timer for 10
minutes", "remind me at 6 to call mum") rings on the phone: with the app open, a card and a
sound (tap **Stop**); with it closed, a notification. The computer only shows it in its
conversation, quietly (you're away, and others at home shouldn't hear it). If the phone can't be
reached at all (the app closed and notifications off), it rings on the computer as before, so
it's never lost. A reminder remembers its phone across a restart. Controls → **Timers and
reminders** lists what's running and when it rings, each with **Cancel**, and **+5** or **+10** minutes.

**Wake-up calls** ring on the phone too: see [Wake-up calls](#wake-up-calls).

**Find my phone.** Say "ring my phone", "where's my phone?" or "find my phone" to Abdoh on the
computer (it works without an AI too). With Abdoh's app open on the phone, it rings loudly
again and again until you tap **Stop** (2 minutes at most). With the app closed, the phone gets
a notification ("Abdoh is looking for your phone": the normal sound, once; an iPhone stays
quiet on silent or in a Focus), and Abdoh opens Find My (icloud.com/find, or Google's Find My
Device for an Android phone) in the browser, which can ring it even on silent. For "where's
my phone?", turn on **Location** in the phone's menu: each time the app opens or comes to the
front (and every few minutes while it's open), the phone sends where it is. The computer keeps
only the latest place in phones.json, never a history. Abdoh then says "Your iPhone was last
seen 2 hours ago near Baker Street, Marylebone", whether Abdoh is open on it, and shows the
place on OpenStreetMap. The place's name comes from OpenStreetMap's Nominatim: one request at
a time, cached, with a plain "Abdoh" User-Agent and nothing about you. Turning Location off on
the phone, **Forget where it was** in Settings → Phone, and unpairing all forget the place.

**Tap and type on the screen.** In the live view, **Control** turns the phone into the
computer's remote: a tap clicks there, a double tap double-clicks, a long press right-clicks,
dragging with one finger drags (a window, a slider, a selection), and two fingers scroll.
Pinching zooms the picture on the phone only (to hit small buttons; **Fit** goes back), never
the computer. **Keyboard** opens the phone's keyboard: what you type is typed on the computer,
in the window in front, with a row of keys a phone keyboard lacks (Enter, ⌫, Esc, Tab, the
arrows, the Windows key, Ctrl+C, Ctrl+V, Ctrl+Z, Ctrl+A, Alt+Tab, Del). It's off until you allow
it on the computer: **Settings → Permissions → The phone may use the mouse and keyboard**.
While the phone has control, the computer shows a banner ("iPhone is using this computer", with
**Stop**) and a notification from the tray, so someone there knows; Stop ends it until the phone
turns Control on again. Hold the phone upright or sideways: sideways, the screen takes the
whole height and the buttons sit beside it. It also ends when the live view closes, the app goes to the background,
or nothing is tapped for a minute. Only one phone at a time.

**Your commands.** Controls → **Your commands**: each of your commands, in the Commands page's
order (with a search box when there are many). A tap runs it on the computer exactly as if you
said its phrase from the phone: its steps show live, the answer comes in the chat, and after it
opens an app or a site you see that screen. A command with a blank ("search youtube for
{query}") asks for it first. Commands that run programs still need **Your commands may run
programs**. To change a command, ask Abdoh ("make a command called good evening that ...").

**Lamps.** Controls → **Lamps** (when Abdoh knows your lamps): all lamps and each one, the same
as the computer's Lamps page: on or off, the brightness (it changes while you slide), and
**Colours and scenes** with the whites, colours and scenes that lamp has. A change shows at once.
It works away from home too: the computer at home talks to the lamps. A lamp that doesn't
answer says so (is it switched on at the wall?).

**The camera, live.** Menu → **Camera** (or **Camera** on a call): the phone's camera shows
above the conversation (the back camera first; **Flip** turns it around). While it's open, each
thing you ask (typed, said, or on a call) takes the camera's picture at that moment along, and
Abdoh answers about it: "what am I looking at?", "read this label", "which cable goes where?".
One picture per request, not a video stream, so it stays quick. Its pictures are kept in
Abdoh's own folder on the computer (`phone_camera` in Abdoh's data folder, not Downloads) and
deleted after an hour; **Keep this one** saves the current picture like a photo you send
(Downloads › From your phone). The camera is only used while Camera is open: it stops when you
close it or leave the app. If the phone says Abdoh may not use the camera, allow it (Settings →
Safari → Camera); a Home Screen app on an iPhone may ask again after a while.

**"Hey Siri, ask Abdoh" and the share sheet (iPhone).** Two Shortcuts reach Abdoh without
opening the app: **Ask Abdoh** (say "Hey Siri, Ask Abdoh", then what you want: Abdoh answers out
loud, like Siri) and **Send to Abdoh** (in the share sheet of any app: a photo, a file, a link
or some text, then what to do with it, like "what plant is this?" or "open this on my laptop";
with nothing to do, a file is only saved on the computer). Set them up from the app: Menu →
**Add to Siri** or **Add to the share sheet**. That makes the Shortcuts' own key (listed as
"Shortcuts on iPhone" in Settings → Phone, removable; it may only ask, and goes when the phone is
unpaired). When there's a ready-made Shortcut, the button opens it: tap **Add Shortcut** and
paste the one text the dialog copies. Both are ready-made: [Ask Abdoh](https://www.icloud.com/shortcuts/a9677389d8204000ba521c9a4476684c) and [Send to Abdoh](https://www.icloud.com/shortcuts/a73292ece7464196b0ea3ec571911436). If a link
ever stops working, the dialog shows these steps instead, each value with a **Copy** button:

- *Ask Abdoh*: in the Shortcuts app, a new Shortcut with **Dictate Text**; **Get Contents of
  URL** with the URL `https://<your computer>.ts.net/api/ask`, Method **POST**, a header
  **Authorization** = `Bearer <the key>`, Request Body **JSON** with a Text field `text` =
  Dictated Text; **Get Dictionary Value** for key `text` in Contents of URL; **Speak Text** the
  Dictionary Value. Name it **Ask Abdoh**.
- *Send to Abdoh*: a new Shortcut with **Show in Share Sheet** on (ⓘ) and Any input; **Ask for
  Input** (Text, "What should Abdoh do with it?"); **Get Contents of URL** with
  `https://<your computer>.ts.net/api/share`, POST, the same Authorization header, Request
  Body **Form** with a File field `item` = Shortcut Input, a Text field `link` = Shortcut Input
  and a Text field `question` = Provided Input; **Get Dictionary Value** `text`; **Show
  Notification** with it. Name it **Send to Abdoh**.

Siri waits for the whole answer (up to about 50 seconds; longer, and it says the answer comes to
the phone: in the app and as a notification). A timer set through Siri rings on the phone. The
Shortcuts only reach the computer while the phone's Tailscale is on. On Android, Abdoh is in the
share menu by itself once it's installed: what you share lands in the message box, with its file.

**"Abdoh, look": Abdoh sees your phone's screen (iPhone).** Double-tap the back of the iPhone
while you shop, read or fill in a form, say what you want to know ("which one is cheaper?",
"what do I put here?"), and hear the answer. A web app can't see other apps' screens, so it's a
Shortcut, ready-made: [Abdoh, look](https://www.icloud.com/shortcuts/073fb24149dd49cbb0223e50f6f9f1fe). Menu → **Look at my screen** copies your one
text and opens it (tap **Add Shortcut**, paste the text). If the link ever stops working, the
dialog shows how to make it instead: **Take Screenshot**; **Dictate
Text**; **Get Contents of URL** with `https://<your computer>.ts.net/api/look`, POST, the same
Authorization header, Request Body **Form** with a File field `screen` = Screenshot and a Text
field `question` = Dictated Text; **Get Dictionary Value** `text`; **Speak Text**. Name it
**Abdoh, look**, then in the iPhone's Settings → Accessibility → Touch → **Back Tap** →
**Double Tap**, pick it (or put it on the Action button). Abdoh sees the phone's screen only
when you double-tap. The screenshot is kept on the computer for an hour, the answer also shows
in the app's conversation, and the next double-tap carries on the same conversation. Its
iCloud link is in `SIRI_LINKS.look`.

*Making the shareable Shortcuts (for whoever builds them once).* Build them as above, but begin
each with a **Text** action whose text is an **Import Question** (Shortcut details → Setup:
"Paste the text from Add to Siri in Abdoh"), **Split Text** by Spaces, and take the address
(**Get Item from List**: First) and the key (Last) for the URL and the header. Then Share → Copy
iCloud Link, and put the links in `SIRI_LINKS` in `phone/web/phone.js` (and here). Everyone
else then adds a Shortcut with one tap and one paste.

**Good to know.**
- The computer must be on and awake. When it's plugged in, let it never sleep (**Power
  settings** in the card). A sleeping computer can't answer; the phone says so and tries again
  by itself.
- Your phone's Tailscale must be on (the iPhone app can keep it on all the time with VPN On
  Demand). An iPhone runs one VPN at a time.
- Remove a phone in **Settings → Phone** (or **Unpair this phone** in its menu): it can't reach
  Abdoh any more. Turning the switch off also stops sharing the page in Tailscale.
- The phone can ask Abdoh things, use the controls and Codoh, and change the everyday
  settings, nothing more: it can't change permissions, see keys, or edit memory. Claude's
  permissions apply as on the computer.
- Pictures and files reach the phone through links with a secret in them, each valid for an
  hour (a picture on the board: as long as the board shows it), and only inside your Tailscale
  network. A web page or a drawing file is only downloaded, never opened as a page.
- Settings: `phone` (off by default), `phone_port` (47811, on 127.0.0.1 only) and
  `phone_control` (off: the phone may use the mouse and keyboard). Paired phones
  are in `phones.json` in Abdoh's data folder (only a fingerprint of each phone's key, and its
  notification address). `push_keys.json` there holds the key Abdoh signs notifications with:
  keep it private like the rest of that folder (deleting it means turning notifications on
  again on each phone).

## 6. Install it like an app

```
python -m abdoh install            # adds "Abdoh" to the Start Menu, with its own icon
python -m abdoh install --login    # ...and starts it at login, in the tray
python -m abdoh uninstall          # removes both
```

Run these with the Python where Abdoh is installed (the `.venv`). The shortcut starts Abdoh
with `pythonw` (no console window) and opens its window; if Abdoh is already running, it just
shows the window.

You can also turn start at login on and off with **Start at login** in the tray menu, or with
the scripts (they do the same):

```
python scripts/install_autostart.py
python scripts/uninstall_autostart.py
```

Only one copy of Abdoh ever runs.

- **Windows:** a Task Scheduler task "Abdoh" running `pythonw -m abdoh run --minimized` (no console
  window). Creating logon tasks needs admin rights on many PCs; without them the script adds Abdoh
  to your user's startup programs instead (`HKCU\...\Run`), which works the same way.
- **macOS:** `~/Library/LaunchAgents/com.abdoh.agent.plist` (restarted if it crashes, not after Quit).
- **Linux:** `~/.config/systemd/user/abdoh.service`, enabled with `systemctl --user enable --now abdoh`.

### A standalone Abdoh.exe (Windows)

To get an app folder that runs without Python (for example to copy to another PC):

```
pip install -e .[build]
python scripts/build_app.py        # about 3 minutes; creates dist/Abdoh/Abdoh.exe
```

The folder (about 300 MB) contains Abdoh and the models in your `models/` folder (the
openWakeWord files, your `hey_abdoh.onnx` and the English voice). The Parakeet speech model isn't
in the folder: the installer downloads it once into the models folder shared with Codoh
(`%LOCALAPPDATA%\AbdohSuite\models`), unless it's already there, so nothing downloads on the
first start. Without the installer, copy `models\parakeet-tdt-0.6b-v3` there yourself. Double-click `Abdoh.exe` to start it. It keeps your
`config.yaml`, `commands.yaml` and `.env` in `%APPDATA%\Abdoh` (created on first start), and a
model you put in `%APPDATA%\Abdoh\models` is used instead of the bundled one. `Abdoh.exe install`
adds the built app to the Start Menu.

### The installer and releases (Windows)

`Abdoh-Setup.exe` is a normal Windows installer: it installs Abdoh for the current user (no admin
rights), adds it to the Start Menu, can add a desktop shortcut and start Abdoh at sign-in, and
comes with an uninstaller (your settings in `%APPDATA%\Abdoh` are kept). To build it yourself,
install [Inno Setup 6](https://jrsoftware.org/isdl.php), then:

```
pip install -e .[build]
python scripts/build_installer.py         # builds the app, then dist/Abdoh-Setup.exe
python scripts/build_codoh_installer.py   # the same for Codoh: dist/Codoh-Setup.exe
```

Codoh's installer works the same way (its settings and chats in `%APPDATA%\Codoh` are kept), and
neither installer touches the other app. Setup downloads Parakeet v3 (about
670 MB) into the shared models folder once, skipping what's already there (the other app's install,
or an update), so the installers stay small. It stays when you uninstall one of them. If that
download fails, the app still installs and downloads the model from Settings; a silent install
(`/VERYSILENT`) leaves it to Settings too.

**To publish a release**, bump `__version__` in both `src/abdoh/__init__.py` and
`src/codoh/__init__.py` to the same version (for example `0.3.1`; the build stops when the tag and
one of them differ), commit, then tag and push it:

```
git tag v0.3.1
git push origin v0.3.1
```

GitHub Actions (`.github/workflows/release.yml`) runs the tests, builds
`Abdoh-Setup.exe` and `Codoh-Setup.exe` on Windows and publishes both in one GitHub Release. The
download pages and the apps' update checks always point at the latest release. The wake word model it bundles is `assets/hey_abdoh.onnx`
(or `models/hey_abdoh.onnx` when that exists). Each release also has the installer as
`Krekos-Setup.exe` and `Xanthos-Setup.exe`, the names older versions look for when they check
for updates.

Abdoh checks for a new release once a day (Settings → **Updates**, or **Check now**; it only
asks GitHub for the latest version number). When there is one, **Install now** (in Settings, or
on the Home page's banner) downloads it in the app, with its progress shown, and checks it against
the size and SHA-256 GitHub lists for it. Then Abdoh closes, a small helper installs it quietly
(no windows, nothing to click, your choices like starting at sign-in kept) and opens the new
Abdoh. If the download fails, **Try again**. Run from source, update with `git pull`.

Codoh does the same: when a newer version is out, **Update to …** shows under its name and in its
menu, and **Settings → General** installs it (**Look for updates** there switches the checking
off). Both apps go on checking while they stay open.

### The download pages

`docs/index.html` is Abdoh's download page: a **Download for Windows** button that always gets
the latest release's `Abdoh-Setup.exe`, what Abdoh does, how to connect your own Claude, and a
FAQ (SmartScreen, requirements, plans, privacy, uninstalling). `docs/codoh/index.html` is the same for
Codoh and its `Codoh-Setup.exe`; the two link to each other. To put them online with GitHub
Pages: repository **Settings → Pages → Deploy from a branch**, branch `main`, folder `/docs`.
They're then at `https://mohdessam77.github.io/abdoh_the_assistant/` and
`https://mohdessam77.github.io/abdoh_the_assistant/codoh/`. Refresh their screenshots with
`python scripts/take_screenshots.py` (they use the apps' demo data). If the releases move to
another repository, change `REPO` at the bottom of both pages and in `src/abdoh_core/updates.py`.

## How fast and how light

Measured on my laptop (Windows 11, i7-13650HX), 2026-11-16:

| What | Abdoh 0.3 | Abdoh 0.4 |
|---|---|---|
| A built-in skill or one of your commands | about 1 s after you stop talking | the same; the skill itself takes a few milliseconds |
| "Set the volume to 75%" | 18 s (Claude wrote PowerShell) | instant (built in) |
| Claude's first words | 2.1 to 2.8 s | 0.5 to 1.0 s (one Claude Code process stays open) |
| Understanding a 4-second request | 0.7 s (Whisper base.en) | 0.6 s (Parakeet) |
| Word errors on Arabic-accented English | 8.8% | 4.4% |
| Startup | about 5 s | about 6 s |
| Memory while idle | about 320 MB | about 870 MB (Parakeet's model is 640 MB) |
| CPU while idle | about 1.5% of one core | about 1.6% of one core |

Where the time goes for a request: 0.6 s to be sure you stopped talking (`silence_seconds`),
about 0.6 s to understand it, then the answer. Every request logs its own timings (lines
starting with `Timing:` in the log), so you can see which part is slow on your computer.

Short on memory? **Settings → Speech recognition → Quality → Lighter** uses Whisper instead of
Parakeet: about 700 MB less memory, about twice the mistakes.

**On a graphics card.** If your computer has a graphics card with 4 GB or more of its own
memory (NVIDIA, AMD or Intel Arc; a laptop's built-in graphics don't count), Abdoh downloads the
full-size Parakeet model in the background the first time (2.4 GB, into its data folder) and
moves speech recognition there. Until then, and on any other computer, it runs on the processor
as before. Measured on a laptop with an RTX 3050 (6 GB):

| | On the processor | On the graphics card |
|---|---|---|
| Understanding a short request (under 4 s) | 0.37 to 0.40 s | 0.23 to 0.25 s |
| Understanding a 4 to 10 s request | 0.62 to 0.65 s | 0.27 to 0.31 s |
| Processor time per request | 6 to 14 s (every core, for a moment) | about 0.25 s |
| Abdoh's memory (its own process) | about 1,070 MB | about 710 MB |
| Graphics card memory | none | about 2.5 GB |

What stays in memory on the card is mostly the graphics driver itself (about 400 MB). Windows'
"Committed" memory goes up by about 2.8 GB: it counts the card's memory there, not RAM in use.
**Settings → Speech recognition → Use the graphics card** (`use_gpu`) shows how it's going and
switches it off right away. If the card fails (a driver update, say), Abdoh goes back to the
processor until it restarts. A download that was interrupted continues the next time.

**Looking at your screen** (2026-12-17, Claude Code on a Pro plan, "what's on my screen?"):

| | Before | Now |
|---|---|---|
| Taking the picture | 0.25 s, a 424 KB PNG | 0.06 s, a 77 KB JPEG at the size Claude reads (1568 px) |
| How it reaches Claude Code | a file Claude had to open with a tool | inside the question |
| Claude's first words | 2.75 s | 0.9 to 1.6 s |
| A reply that points at something on the screen | - | first words 1.25 to 1.35 s, all its marks within 2 s |
| Watching: from a change to Claude seeing it | up to 5 s (`watch_seconds`) | about 0.8 s (settled 0.4 s, then sent) |
| Reading the window's buttons and boxes | - | about 15 ms, while the picture is on its way |
| Drawing a frame of the marks | - | 1 to 17 ms, only while something moves |

Checking the screen while watching costs about 20 ms (Windows copies it out of its compositor
into a 64 x 36 sketch), seven times a second only while you're using the computer.

**Abdoh, before and after the review of 2026-12-24** (same laptop; "a core" is one of its 20):

| | Before | Now |
|---|---|---|
| Something happens → the window shows it | 128 ms, at worst 267 | 1 ms, at worst 10 |
| The window open with nothing happening | 3.7% of a core | 0% |
| A window left open for a day | grew by 34 to 63 MB | doesn't grow |
| The light round a screen it watches | 35% of a core (4K: 69%) | 6% (4K: 18%) |
| Memory each look at your screen kept | 20 MB | none |
| Without a microphone plugged in | looked for one every 5 seconds | rests; a new one works within 2 s |
| Listening to the speakers to be talked over | all the time | only while it talks |
| The phone app: first time / after that | 242 KB / 242 KB | 72 KB / nothing |
| The phone app shows something (slow mobile network) | after 1.2 s | after 0.02 s |

**Codoh, before and after the same review:**

| | Before | Now |
|---|---|---|
| Something happens → the window shows it | 339 ms, at worst 601 | 1 ms, at worst 8 |
| A change in the open, quiet chat | 0.7 s, at worst 1.4 | 2 ms |
| A streamed answer | drawn 4.6 times a second | 13 times a second |
| The start screen, nothing happening | 7.6% of a core | 0.2% |
| The list of chats | 14.5 ms | 0.4 ms |
| Opening the longest chats | 91 to 223 ms | 63 to 170 ms |
| Opening Changes (this repository) | 396 ms | 73 ms |
| The files tree | 146 ms | 54 to 63 ms |
| Its look at your files, twice per reply (10,000 files) | 1.5 s | 0.16 s |
| Dictation: the microphone is open | 3.4 s after the first click | at once |
| Dictation next to Abdoh: memory for the speech model | 821 MB of its own | 6 MB (it uses Abdoh's) |
| A photo (3.7 MB) opened on the phone | 5 MB | 0.5 MB |
| The longest chat, opened on the phone | 2.3 MB | 0.2 MB |
| The phone app: first time / after that | 302 KB / 302 KB | 100 KB / nothing |
| The phone app shows something (slow mobile network) | after 1.6 s | after 0.02 s |

Developers can measure this themselves without a microphone:
`python scripts/measure_latency.py "Hey Abdoh, what time is it?"`.

**Choosing the models yourself: Settings → Advanced** (collapsed, at the end). The speech
recognition models that understand your languages, each with one line on what it's good at and
what it needs (graphics card or processor, download size): Parakeet v3 (recommended, comes with the
app), Parakeet v2 (English only), Canary 180M Flash and Canary 1B v2 (NVIDIA; one language at a
time, since they must be told which), Whisper base, small, medium, large-v3 turbo and large-v3
(any language; the large ones need a strong computer). **Download and use** downloads
it in the background with a progress bar (**Cancel** stops it) while Abdoh keeps listening with
the model it has, switches as soon as it's ready (no restart), and deletes the model it replaced
if Abdoh had downloaded it. Abdoh never deletes a model that's in use, Parakeet v3, or a
folder it didn't download itself (it marks its downloads with `.abdoh-download`). The same card
switches between the natural voices (Piper), **Kokoro for English** (more natural American and
British voices, 330 MB once, about as quick as Piper; German stays with Piper; pick the voice
under Voice → English voice) and the Windows voice. **Back to recommended** undoes it
all. A model that doesn't understand the languages you chose later isn't used.

How they ran on a laptop with an Intel Core i7-13650HX and 16 GB (per request, a 3 to 5 second
sentence): Parakeet v3 0.3 to 0.5 s, Canary 180M Flash 0.6 s, Canary 1B v2 1.0 s, Whisper
large-v3 turbo 5.3 s, Whisper large-v3 6.4 s. On clear speech all of them got nearly every word
right; Canary 180M Flash made the most mistakes.

## Configuration

Most of these are on the window's **Settings** and **Permissions** pages, which save to
`config.yaml` and keep its comments. Changes apply right away; the wake words, speech
model and language need a restart (the Settings page offers a **Restart now** button).

`config.yaml` (created from `config.example.yaml`; set `ABDOH_HOME` to keep these files elsewhere):

| Key | Default | Meaning |
|---|---|---|
| `wake_words` | `["abdoh", "hey abdoh", "ya abdoh"]` | What you say to wake Abdoh; removed from requests before matching |
| `wake_word_model` | `models/hey_abdoh.onnx` | Your openWakeWord model; without it, only the hotkey works |
| `wake_word_threshold` | `0.4` | openWakeWord: higher means fewer false wake-ups |
| `wake_word_voice_threshold` | `0.5` | With your voice taught: how sure it must be that it's you |
| `hotkey` | `ctrl+alt+space` | Press to talk without the wake word, or to stop a reply (`""` = off) |
| `wake_word_aliases` | `["abdo", "abdu", "abdou", ...]` | Other spellings speech recognition may write for "Abdoh"; left out of your requests |
| `languages` | `["en"]` | What you speak to Abdoh. English and German (together, or either alone, or any one of Parakeet's 25 languages) use Parakeet, which tells them apart by itself; other languages, or other mixes (e.g. `["en", "ar"]`), use Whisper. Abdoh answers in the language you spoke |
| `speech_engine` | `auto` | `auto`, `parakeet` or `whisper` (lighter: about 700 MB less memory, more mistakes) |
| `use_gpu` | `true` | Speech recognition on a graphics card with 4 GB or more of its own (downloads 2.4 GB once); faster, with less memory |
| `whisper_model` | `small` | Whisper size for languages Parakeet doesn't have: `base` (fast), `small`, `medium` (slow) |
| `speech_model` | `""` | Chosen in Settings → Advanced: `parakeet-v3`, `parakeet-v2`, `canary-180m-flash`, `canary-1b-v2`, `whisper-base`, `whisper-small`, `whisper-medium`, `whisper-large-v3-turbo`, `whisper-large-v3`; `""` is the recommended one |
| `match_threshold` | `85` | How closely speech must match a trigger (0-100) |
| `silence_seconds` | `0.6` | Pause that ends a request (detected by voice activity, not loudness) |
| `max_record_seconds` | `10` | Longest request |
| `follow_up_seconds` | `6` | After Claude answers, keep listening this long without the wake word (0 = off) |
| `lesson_listen_seconds` | `120` | In a lesson (a role explaining on the board, the window open), no wake word until this long passes quietly (0 = off) |
| `confirm_actions` | `sound` | After it does something for you: `sound` (a short sound) or `words` (says what it did) |
| `wake_word_interrupts` | `true` | Saying the wake word stops a reply (needs the trained wake word model) |
| `watching_in_calls` | `listen` | Watching or controlling your screen in a call: `listen` as usual, `warn` (tell the AI about the call) or `stop` listening without the wake word |
| `side_talk` | `smart` | Heard without the wake word: `smart` (in doubt, what fits what you're doing), `strict` (only what's clearly for Abdoh) or `all` (everything) |
| `show_not_for_me` | `true` | What it left alone stays in the window, faintly, with "It was for you" |
| `wake_during_calls` | `true` | Off: the wake word does nothing while another app uses the microphone |
| `speak_during_calls` | `true` | Off: while another app uses the microphone Abdoh says nothing by itself; it's shown, and said after the call |
| `keep_unclear_clips` | `false` | Keep what Abdoh heard after its name but couldn't make out, or a sound it didn't take for speech, for a day, in `voice/` (to find out why) |
| `voice_interrupts` | `true` | Just start talking to stop a reply (no wake word) |
| `voice_interrupt_sensitivity` | `medium` | `low`, `medium` or `high`: how easily your voice stops a reply |
| `allow_power` | `true` | Abdoh may put the computer to sleep, shut it down or restart it when you ask |
| `memory` | `true` | Abdoh remembers things about you (the Memory page, `memory.yaml`); `false` keeps and sends nothing |
| `keep_conversations` | `true` | Keep your conversations (`conversations/`) to ask about them later; `false` keeps nothing new |
| `conversation_days` | `7` | How many days conversations are kept word for word (1 to 30) |
| `day_summaries` | `true` | When a day is over, the AI sums it up; `false`: no summaries |
| `summary_days` | `365` | How many days the summaries are kept (30 to 3650) |
| `think_ahead` | `true` | The AI knows your coming events, reminders and dates from the start and brings them up when it matters |
| `reminded_by_itself` | `true` | What you say reminds Abdoh of an earlier talk: the best match goes along with the request |
| `learn_from_days` | `true` | Lasting facts and dates from each finished day go into the memory (needs `day_summaries`) |
| `reminders_to_phone` | `true` | Reminders set on the laptop, heads-ups and what Abdoh kept an eye on also come to your phones |
| `calendar_heads_up_minutes` | `10` | Abdoh speaks up this many minutes before a calendar event (0 = off) |
| `morning_brief` | `""` | The brief of the day, from this time (`08:00`); `""` = off |
| `morning_brief_spoken` | `false` | Abdoh gives the brief at that time by itself, without waiting to be woken |
| `duck_others` | `true` | Other apps go quieter (or pause) while Abdoh listens and answers, and while Codoh says a notice. Talk over either and they stay down until Abdoh has answered you |
| `duck_percent` | `30` | ... to this share of their own volume |
| `tts_rate` | `175` | Speaking speed |
| `claude.connectors` | `[Gmail, Google Calendar]` | claude.ai connectors Claude may use (Claude Code only) |
| `tts_engine` | `piper` | `piper` (natural voices) or `windows` (the Windows voice) |
| `piper_voice_en` | `en_US-lessac-medium` | The natural voice for English (see Settings for the choices) |
| `piper_voice_de` | `de_DE-thorsten-medium` | The natural voice for German |
| `tts_voice` | `""` | A Windows voice's name (it also speaks while a natural voice downloads); empty means the default voice |
| `mic_device` | `""` | A microphone's name; empty means Windows' default microphone (also used while the chosen one isn't connected) |
| `allow_run` | `false` | Allow `run:` actions |
| `phone_control` | `false` | The phone may use the mouse and keyboard (Control in its live view) |
| `quiet_hours_on` | `true` | Quiet hours: routines keep normal news until they're over (urgent news comes at once) |
| `quiet_hours` | `"23:00-07:30"` | From and to, also in the day |
| `routines_to_phone` | `true` | Away from the laptop, routine news goes to your phone |
| `check_updates` | `true` | Look for a new version once a day |
| `setup_done` | `false` | The first-start setup was finished or skipped |
| `claude.backend` | `auto` | `auto` (Claude Code if installed, else API key, else OpenRouter, else your ChatGPT plan), `code`, `api`, `openrouter`, `chatgpt`, or `off` |
| `claude.code_path` | `""` | Where `claude.exe` is; empty means find it automatically |
| `claude.code_model` | `""` | Claude Code model: `haiku` (fastest), `sonnet`, `opus`; empty means your Claude Code default |
| `claude.model` | `claude-opus-5-5` | Model when using an API key |
| `claude.openrouter_model` | `openrouter/auto` | Model when using OpenRouter (any id from openrouter.ai/models) |
| `claude.chatgpt_model` | (empty) | Model when using your ChatGPT plan (one it lists in Settings); empty = its first |
| `claude.allow_logs` | `true` | Claude may read Abdoh's log when you ask what happened |
| `claude.allow_browser` | `false` | Abdoh's own browser (turned on the first time you open it) |
| `claude.background_after_seconds` | `45` | A reply with no new words this long goes on in the background (0 = never by itself) |
| `claude.background_minutes` | `30` | The longest work in the background may take |
| `claude.order` | `[code, chatgpt, gemini, api, openrouter, gemini_key]` | Automatic's order of your AI accounts |
| `claude.fallback` | `true` | Automatic: when an account can't answer (limit, credit, key...), the next one does |
| `claude.effort` | `low` | How hard Claude thinks; `low` answers fastest |
| `claude.api_effort`, `claude.chatgpt_effort`, `claude.gemini_effort`, `claude.gemini_key_effort`, `claude.openrouter_effort` | empty | The same for your other AI accounts. Empty: the API key as `claude.effort`, the others as their model does by itself |
| `claude.allow_web` | `true` | Let Claude search the web (Claude Code) |
| `claude.allow_files` | `true` | Let Claude work with the files in your user folder and run PowerShell; it asks before deleting or overwriting (Claude Code) |
| `claude.folders` | `[]` | Only these folders for Claude's file work; empty means your whole user folder |
| `claude.allow_screen` | `true` | Let Claude look at the screen you're using when you ask about it, and watch it while you work |
| `claude.allow_control` | `true` | Let the AI click, type, scroll and press shortcuts on the screen it sees (needs `claude.allow_screen`; stops if you touch the mouse/keyboard or press Esc twice; asks first before sending, deleting, paying or installing) |
| `watch_seconds` | `5` | Watching your screen: a look when it changed, at most this often (2 to 60) |
| `watch_live` | `true` | Watching live: a look as soon as a change settles (`false`: at most every `watch_seconds`) |
| `draw_on_screen` | `true` | Claude may point, circle and draw on the screen it looked at |
| `ink_color` | `cyan` | What it draws with: `cyan`, `violet`, `green`, `amber`, `pink`, `white`, `blue`, `teal`, `orange`, `red`, `yellow` |
| `ink_seconds` | `15` | How long a mark stays before it fades (3 to 120) |
| `watch_minutes` | `20` | ... and the watch ends after this many minutes without a word from you (0 = never) |
| `claude.allow_self_edit` | `true` | Let Claude make, change and delete your commands, modes and roles when you ask ("undo that" puts it back) |
| `claude.actions` | all seventeen | What Claude may do: `open_url`, `open_app`, `play_youtube`, `media`, `timer`, `volume`, `brightness`, `app_volume`, `remind`, `note`, `mode`, `displays`, `audio_output`, `dark_mode`, `lamp`, `window`, `power` (lock the computer or turn the screens off; sleep and shutdown only when you say so to Abdoh, which asks first) |
| `claude.instructions` | `""` | Your own instructions, sent to Claude with every request |
| `claude.timeout_seconds` | `120` | Give up on an answer after this long |
| `claude.followup_seconds` | `60` | With memory off: a question this soon after an answer gets the previous one (0 = off). With memory on, every AI gets the day's conversation |
| `claude.listen_after_question` | `true` | When Claude asks you something, listen for your answer without the wake word |
| `claude.translate_target` | `English` | Default language for screen translation |
| `claude.voice_reply_max_sentences` | `4` | Keeps spoken answers short |
| `log_file` | `~/.abdoh/abdoh.log` | Log file (today's and yesterday's) |

## Troubleshooting

**The log.** Settings → Advanced → **Log** shows what Abdoh heard, did and why, today and
yesterday (older days are deleted), newest first: **Problems** shows only warnings and errors,
the search box finds words, **Copy** copies what's shown, **Open file** opens `abdoh.log`. Keys
and tokens are hidden. Abdoh can read it too: ask "why did you stop talking just now?", "did you
hear me?" or "check your logs, did anything go wrong today?", and Claude reads the log of that
time, with how Abdoh is meant to work, and explains it (Permissions → **Read its own log**,
`claude.allow_logs`). **Ask Abdoh what happened** under the log asks it for you.

**"My settings file was damaged", or a list is empty.** Abdoh and Codoh start without a file they
can't use, and keep it beside the new one: look for `config.yaml.damaged-<date>`,
`routines.yaml.damaged-<date>`, ... in `%APPDATA%\Abdoh` (Codoh: `%APPDATA%\Codoh`). To use it
again, quit the app, repair it and give it its old name back.

**Abdoh doesn't wake up.** The window's `Wake word:` line shows which engine is used. With your
openWakeWord model, lower `wake_word_threshold`. If it says **Hotkey only**, the model couldn't
start: the log says why. `python -m abdoh listen-once` should print your request.

**A key that won't go away, or "can't reach".** A key in Windows' own environment variables
(`ANTHROPIC_API_KEY` or `OPENROUTER_API_KEY`, set outside Abdoh) used to come back after
**Remove**. Now the AI card shows **From Windows** on such a key; **Remove** writes an empty
line in Abdoh's `.env`, which wins over Windows, and Abdoh stops using it. To clear it for good,
delete it in Windows (Start → "Edit environment variables for your account"). **Test** now says
what went wrong: "rejected your key" (replace it), "credit has run out", "took too long", or "I
can't reach openrouter.ai from this computer" (the internet, a VPN, proxy, firewall or antivirus
is in the way). A key with a character that can't be sent (often an invisible one from copying)
says so instead of "can't reach".

**Abdoh wakes up by itself.** Raise `wake_word_threshold` (for example to 0.5 or 0.6).

**The tray icon is red and the status says "the speech recognition model couldn't be loaded".**
Voice input is off because the Whisper model is missing or broken (an interrupted download
leaves an empty `model.bin`); typing still works. From source, run
`python scripts/download_models.py`; with the installed app, install the latest version. If you
changed the speech model in Settings, delete its folder in
`%USERPROFILE%\.cache\huggingface\hub` (`models--Systran--faster-whisper-...`) and restart
Abdoh to download it again. The log (Settings → Open logs) has the details.

**Two low taps after you spoke**: Abdoh heard you after its name but couldn't make out the
words (or decided it wasn't meant for it). Say it again, a bit closer or clearer. To find out
why, turn on **Settings → Wake word → Keep unclear recordings**: those recordings (only those)
are kept on this computer for a day, and turning it off deletes them.

**Abdoh chimes, then nothing happens** (or it says "Your microphone may be muted"). It didn't
hear you. Abdoh uses your default microphone: on Windows open Settings → System → Sound →
Input, choose the microphone you talk into, make sure it isn't muted, and set its volume to
about 80%. A webcam's microphone is often the default. Abdoh follows Windows while it runs:
plug in a headset or undock, and it switches to the new default microphone and speakers
after the current request (Settings lists the microphones connected right now).

**You can't hear Abdoh.** It speaks through your default speakers. Check
that the window says **Voice replies: On** and that your volume is up, then try
`python -m abdoh say "Hello"`.

**No microphone / mic permission.** Check your OS privacy settings allow microphone access for
Python (Windows: Settings → Privacy & security → Microphone, "Let desktop apps access your
microphone"; macOS: System Settings → Privacy & Security → Microphone for Terminal/Python). If the
mic is unplugged, Abdoh retries every 5 seconds.

**Screen translate/summarize says the screenshot is black.** On macOS, give Terminal (or Python)
**Screen Recording** permission in System Settings → Privacy & Security, then restart Abdoh.

**Claude doesn't answer.** Run `python -m abdoh claude-check`. If it says Claude Code isn't
signed in, open Claude Code and sign in with your Claude account (`claude auth status` shows the
current login). If Claude Code isn't found, set `claude.code_path`. With an API key instead,
check the key in `.env` and that `claude.model` is a model your key can use.

**Abdoh's browser doesn't open.** Run `python -m abdoh browser-check` (in the installed app:
`Abdoh.exe browser-check`, then see the log): it starts the browser on a test page and says
whether it works. Without Edge or Chrome, press **Install Chromium** on the Browser page.

**Edit commands opens nothing on Windows.** If no app is associated with `.yaml` files, Abdoh
opens Notepad.

**See what's happening.** Logs are in `~/.abdoh/abdoh.log`. For more detail, including timing
for each stage (recording, transcription, reply), run `python -m abdoh -v run`. With your Claude
plan, each reply also says what it used: "Tokens: 312 new, 40487 from the cache, 25 answered".
Tokens from the cache cost your plan little.

## Development

```
ruff check . --fix && ruff format . && pytest -q
```

Unit tests never need a microphone, speakers, network, API key or Claude Code. `CLAUDE.md` has
the working rules.

Developer scripts:

- `scripts/measure_latency.py`: time from the end of a spoken request to Abdoh's reply.
- `scripts/check_wakeword.py`: checks Abdoh's openWakeWord code against the official package
  (needs `pip install openwakeword`).
- `scripts/build_app.py`: builds `dist/Abdoh/Abdoh.exe` (needs `pip install -e .[build]`).
- `scripts/display_check.py`: turns all monitors but one off for 8 seconds, then back on.
- `scripts/echo_check.py`: measures how well Abdoh hears you over its own voice in your room
  (it speaks; `--talk` to try talking over it).
- `scripts/build_installer.py`: builds the app, then packs it into `Abdoh-Setup.exe` (needs Inno Setup 6).
- `scripts/build_codoh_app.py`, `scripts/build_codoh_installer.py`: the same for Codoh.
- `scripts/take_screenshots.py`: retakes the download pages' screenshots from the demo pages.
- `scripts/check_browser.py`: Abdoh's own browser in the real Edge or Chrome, on pages of this
  computer that make automation fail (editors, menus, frames, new tabs); 20 seconds.
- `scripts/check_pages.py`: opens every demo page of both apps and looks for broken ones, a few at
  once. `python scripts/check_pages.py check_git_chip` runs just the checks you name.
- `scripts/measure_apps.py`: how fast both apps start, and their memory and CPU when idle.
- `scripts/measure_chats.py`: how long Codoh takes to open big (made-up) chats.
- `scripts/measure_usage.py`: tokens, speed and answers of 30 requests to Abdoh. It uses your Claude
  plan, so it only runs with `--yes`.
- `scripts/make_phone_icons.py`: draws the phone's home-screen icons from Abdoh's logo.

Every pull request and push to `main` runs ruff and the tests on Windows on GitHub (the Tests
workflow). [CONTRIBUTING.md](CONTRIBUTING.md) is the short version for contributors;
[SECURITY.md](SECURITY.md) says how to report a vulnerability privately.

## Known issues

- **Wake-up calls are tried with a made-up clock, phone and microphone so far**, not yet on a real
  morning, nor with a locked iPhone in silent or Sleep mode.

- WhatsApp Web and Telegram Web change their pages now and then. Abdoh reads them with a few
  page scripts (`abdoh/chat_apps/whatsapp_web.py`, `telegram_web.py`), checked against saved
  pages in `tests/fixtures/chat_apps/`. When a site changes, the card says Abdoh no longer
  understands it, until an update fixes the scripts.

- **Moving chats between computers is tried with two copies of Codoh on one computer so far**, with
  real Claude Code, there and back. Two computers over Tailscale, and a Mac or Linux computer as
  the other one, aren't tried yet.
- **Voice calls are tried only with test audio so far.** The turn-taking, and hearing your answer
  after a notice, are tested with a scripted microphone, and the answers with the real Claude Code,
  not yet in a long real call. Where the echo canceller isn't there, talking over Codoh goes by
  loudness: on loud speakers it may need the setting off.
- **Codex's cloud isn't tried for real yet**, only with stand-ins. Claude Code's and Antigravity's
  are (2026-12-24, Claude Code 2.1.358, Antigravity CLI 1.6.4): a task, its answer, a question
  answered from Codoh, and a follow-up in the same task; Antigravity also with a question that
  waited while Codoh was closed.
- **Claude may say its GitHub app isn't installed although GitHub lists it.** Earlier tries stopped
  there. On claude.ai open Settings → Connectors → GitHub and choose the repository under **Check
  repository status**, then try again. The next try after that worked; whether the check itself
  fixed it isn't certain.
- **Switching a phone call between speaker and headphones** follows the phone's microphone list.
  Phones differ: where it doesn't move the sound, use the phone's own sound switch.

- Drawing on the screen and AI mouse/keyboard control are Windows only, and marks don't show
  over a game in exclusive full screen. Keeping marks out of screenshots needs Windows 10
  version 2004 or later. Some apps (games, a few drawn-by-hand ones) don't list their buttons to
  Windows: there the AI points and clicks by the picture alone, which is usually within a few
  pixels. Windows UIPI blocks sending mouse/keyboard input into windows running as Administrator
  unless Abdoh itself runs elevated.

- **Abdoh's browser is tried live for a day, not yet over days.** The owner used it from source
  with the real CMS, the university webmail and Amazon: signing in in the window, watching,
  downloads, site settings by voice, and signing in again by itself (webmail, CMS); routines
  over days are tested with fakes. A read-only site may send no form and no background POST at
  all: a site that loads its content that way may show less to a routine than to you (make it
  **ask first**, or use its calendar feed). A site's own redirect to another address is followed
  (Playwright doesn't route redirects), though nothing is sent there.

- **Epic 14 is tried with fakes and one live check.** The background work and a watch check
  were run against the real Claude Code; the heads-up, the brief and emails in the chat are
  tested with a fake calendar and a fake mail server (the email card in the demo page), not
  yet in the running app. Checks and background work ask in a conversation of their own only
  with Claude Code; with another AI account (API key, OpenRouter, ChatGPT) a check may be part
  of your conversation's history.

- **Abdoh on your phone: some of it is still a first guess.** It's used on an iPhone through
  Tailscale; Android is checked in a browser only. On an iPhone, the Home Screen app may ask for
  the microphone each time it starts (Apple's rule for web apps). How loud you must be for a call
  (and to talk over Abdoh) is a first guess, not tuned on a real phone's microphone.

- **Talking to Codoh while it works isn't tried with the real agents yet.** TODO(blocked):
  Claude Code and Codex weren't installed where epic 17 was built, so steering follows their
  documented protocols and is tested with fakes: Codex gets `turn/steer` (and falls back to the
  safe-point way if its version refuses it), Claude Code is stopped at a safe point and goes on
  in the same session. The rebuilt Codoh on the phone is checked in a phone-sized browser with
  the demo data, not yet on an iPhone over Tailscale; push and pull are tested against a local
  remote, not GitHub. Try: a long task in Codoh, then "also run the linter" (Add to task) and
  "what does this function do?" (Ask on the side).
- **OpenRouter's models in Codoh aren't tried live yet.** TODO(blocked): no OpenRouter key,
  Codex or OpenCode was run in the session that built it; it's tested with fakes (the routing,
  each agent's environment, OpenCode's ACP chat and download, the credit). OpenCode's own docs
  point Windows users to WSL; its native Windows build is what Abdoh downloads. If it misbehaves,
  pick **Runs in → Codex** for those models. What a step cost is known only when OpenRouter tells
  a normal key its credit (a key with a spending limit).
- **Connect with Google isn't verified by Google yet.** The owner's client is set up (in
  `google_client.json`, story 201) and the sign-in and Calendar work for real; until Google
  verifies the app, users see "Google hasn't verified this app" and at most 100 can connect.
- **Email over IMAP is only signed in to one real account.** Its servers accepted the app
  password; reading, sending and sorting mail are tested against a fake IMAP server, Gmail's
  (its search words, ids, labels, All Mail) and a plain one (folders found by name, no MOVE);
  iCloud's and Yahoo's servers are from their help pages. Outlook.com isn't in the list:
  Microsoft turned off app passwords for IMAP there.
- **Tools for every account aren't tried live yet, nor timed.** TODO(blocked): no agent was run
  for `ACTION work` in the session that built it (tested with fakes). Whether OpenCode knows
  `google/gemini-flash-latest` by that name is unchecked; pick another Gemini key model if it
  doesn't. If an agent proves about as fast as Claude Code, its account could answer through it
  directly: measure that first.
- **Antigravity (the Gemini plan) isn't tried live yet.** TODO(blocked): Antigravity wasn't
  installed or run in the session that built it. Abdoh speaks the Agent Client Protocol to `agy
  acp` as the protocol describes it, tested with a fake `agy`: chats, approvals, stopping,
  sessions loaded again, sign-in, limits, and the Gemini brain. Google hasn't said whether another
  app may drive Antigravity with a consumer plan (T3 Code does; a forum answer says it's fine,
  a later one that the FAQ calls it unsupported): if that changes, use the Gemini API key. To try
  it: Settings → AI → Gemini plan → Install Antigravity, then Test, and a Gemini chat in Codoh.
- **Codex in Codoh isn't tried live yet.** TODO(blocked): running the downloaded Codex wasn't
  allowed in the session that built it. Codoh speaks Codex's app-server protocol as Codex
  0.174.0's own schema (`codex app-server generate-json-schema`) describes it, and it's tested
  with a fake app-server: chats, approvals, questions, plan mode, limits, the Windows sandbox,
  the download, the checksum and the sign-in. To try it: Settings → AI → ChatGPT plan → Options →
  Coding in Codoh → Set up, then a ChatGPT chat in Codoh. ChatGPT taking over when Claude's
  limit runs out is tested with fakes only too. Codoh's Claude chats and watching the screen
  were checked with real Claude Code.

- **Watching the screen uses your plan as you work.** Each time the screen changes, a picture
  goes to Claude (at most every 5 seconds, `watch_seconds`); a long watch of a busy screen adds
  up. A still screen costs nothing, and the watch ends after 20 quiet minutes.

- **Talking over Abdoh is weaker under loud sound.** With music or a film playing loudly on the
  speakers, Abdoh may not notice you start talking; the wake word and the hotkey still work.
  Measured on a laptop with its own speakers and microphone: it heard the user within 0.3 s and
  never mistook its own voice for theirs. In a simulated loud room it heard normal speech in
  about 0.3 s; a quiet voice under a loud, distorting speaker took up to 3 s.

- **Slow speakers (a monitor's, Bluetooth) take Abdoh a second to learn.** They play its voice a
  few hundred milliseconds late. Until Abdoh has heard about a second of itself through them
  (at the start, or after you switch speakers or microphones), talking over it only counts when
  you're clearly louder than it; the wake word and the hotkey always work. If the log says
  "Abdoh is speaking, but ... sound silent to it", it plays on other speakers than the ones it
  listens to (Windows' default): talking over it waits until they match. Checked in a
  simulation (a laptop mic with a monitor's speakers, 0.02 to 0.45 s late), not yet on a real
  monitor.

- **A microphone on another device than the speakers** (a webcam's mic, a laptop's mic with a
  monitor's speakers) made Abdoh stop itself for its own louder words: "If I", "Okay", "Mm"
  heard over its reply were its own voice (GitHub issue #1). Abdoh now learns its echo's loud
  end, not its middle. Checked with real recordings of Abdoh's voice on the owner's laptop
  speakers: through the webcam mic, 4 and 6 false stops in 20 s before, none after; a voice
  talking over it is still heard within 0.2 to 0.3 s (also on the laptop mic, unchanged).
  The owner's next night (0.13.1) still had a few, with the webcam hearing Abdoh about 25 dB
  louder than in those recordings: what's heard is now also compared with what Abdoh just said
  (its own words let the reply go on), and each false alarm makes the watch a little harder to
  fool. Not yet checked on a monitor's speakers, nor at that volume (it was night).

- **Memory while idle is about 870 MB**: the Parakeet speech model is big. On a graphics card
  with 4 GB or more it's about 360 MB less (see "On a graphics card"); the Lighter quality
  setting (Whisper) brings it down to about 350 MB. Codoh loads a speech model of its own only when
  you talk to it while Abdoh isn't running or uses another one, and lets go of it after an hour.
- **On a laptop running on battery,** speech recognition on the graphics card uses more power
  than on the processor. Switch it off in Settings if that matters to you.
- **Languages Parakeet doesn't have use Whisper** (Arabic, Turkish, Hindi, Chinese, ...): `small`
  by default, which is about seven times slower and makes more mistakes; `medium` is better if
  your computer is fast. On the processor `medium` took about 3.5 s for 4 s of speech, and the
  first request waited 52 s while it loaded. For Arabic, Munsit (see "Arabic: Whisper or
  Munsit") keeps English on Parakeet. Untested against the live Munsit service so far. Parakeet v3 knows English, German, French, Spanish, Italian,
  Portuguese, Dutch, Polish, Russian, Ukrainian and 15 more European languages. On made-up
  test clips its English was about as good as the English-only v2 (1% and 2.5% mistakes, clean
  and noisy), German 5% and 18% (v2: not usable; Whisper small: 14% and 19%). Names and loan
  words ("Saarbrücken", "Spotify") are the usual mistakes in every model.
- **A language's natural voice needs the internet once** (about 60 MB). Until it's there (or
  if you're offline), the Windows voice speaks, which needs a Windows voice for that language
  (Windows Settings → Time & language → Speech); without one, the reply is only shown.
- **Speech on macOS and Linux is untested with pyttsx3 2.99.** On Windows that version cut
  every reply off, so Abdoh now uses the Windows voice directly there; macOS and Linux still go
  through pyttsx3.
- **In a lesson, Abdoh hears everything said in the room** (no wake word needed there). Claude
  ignores what clearly isn't for it, but can be wrong: before a call or a chat, say "stop
  listening", press **Stop listening** on the Act as page, or set Settings → Conversation →
  **Keep listening in a lesson** to Off.
- **Lamps are untested with a real WiZ lamp.** They follow WiZ's local protocol as other
  open-source projects use it; the first real test is still to come.
- **The installer isn't code-signed**, so Windows SmartScreen warns the first time ("Windows
  protected your PC": click **More info → Run anyway**). Signing needs a paid certificate.

## License

Abdoh is free software under the GNU General Public License, version 3 or later (see
`LICENSE`), because it includes Piper (piper-tts, GPL-3.0) for its natural voices. Each Piper
voice has its own license, listed on its model card at huggingface.co/rhasspy/piper-voices.

What comes with Abdoh or is downloaded when you choose it, and whose it is:

- **Board:** KaTeX and its mhchem extension (MIT), Graphviz through `@viz-js/viz` (MIT; Graphviz
  EPL 1.0, Expat MIT), Mermaid (MIT), xterm.js (MIT, in `src/abdoh_core/web/vendor/xterm/`): see `src/abdoh/ui/web/vendor/*/README.md`. Photos keep
  their own credit and license (Wikimedia Commons, Openverse), shown under each one.
- **Codoh's model logos** (Claude, OpenAI, Gemini, Qwen, DeepSeek, Mistral, Meta, Grok, Kimi,
  Zhipu, MiniMax, OpenCode, OpenRouter): LobeHub's icons (MIT), in `src/abdoh/ui/web/logos.js`.
  The marks belong to their makers; each chat shows the logo of the model that answered.
- **Speech recognition:** NVIDIA Parakeet TDT 0.6B v3 and v2, Canary 180M Flash and 1B v2
  (CC-BY-4.0, NVIDIA; ONNX exports by istupakov, run by `onnx-asr`, MIT); OpenAI Whisper (MIT;
  CTranslate2 conversions by Systran and deepdml, run by `faster-whisper`, MIT).
- **Voices:** Piper (GPL-3.0, with espeak-ng) and its voices; Kokoro 82M by hexgrad (Apache 2.0;
  ONNX export by onnx-community), phonemized with Piper's espeak-ng.
