# ABDOH_EPIC_12: More from the phone

Epics 10 and 11 (stories 139 to 157, released in 0.14.0 and 0.14.1) made the phone a full way
to use Abdoh: typing, talking, a hands-free call, steps live, the screen live, files both ways,
the clipboard, the board, Codoh, Abdoh's settings. On 2026-11-28 the owner chose the next six
things to add (asked "what else can I use from the phone?"), all of them:

1. Notifications when the phone app is closed.
2. Tap and type on the live screen: the phone as the laptop's remote control.
3. Lamps on the phone.
4. Your commands with one tap, and timers and reminders set from the phone ring on the phone.
5. "Hey Siri, ask Abdoh" and sending things from any app (the share sheet).
6. The phone's camera, live: point it at something and talk about it.

And last: go through all of it and make sure everything works and nothing is broken.

What the owner already decided while choosing:
- A timer or reminder set from the phone rings **on the phone**, also when the app is closed
  (through 1). Without notifications it can only ring while the app is open (an iPhone doesn't
  run a web app in the background), so story 159 comes after 158.
- Commands are only **run** from the phone (one tap). No editor on the phone: changing them is
  done by asking ("make a command called good evening that ..."), which already works from the
  phone (story 157 and the self-edit actions).
- The notification is the phone's normal notification sound, once (not a repeating Clock
  alarm). A real Clock timer is possible through the Siri Shortcut (story 163), optional.

Not released by this epic: the owner merges the PR, then says when to release.

---

## 1. What's there already (read this first)

The owner's setup: Windows 11 laptop with three screens (Abdoh calls them "laptop", "mid
screen", "right screen"), an **iPhone** with the Tailscale app (VPN On Demand), a WiZ colour
bulb on the home network. The phone app is a home-screen web app; Abdoh on the laptop serves it.

**The phone stack** (`src/abdoh/phone/`):
- `server.py`: `PhoneApp.handle(method, path, headers, body)` is pure (tests call it directly);
  `PhoneService` runs it on a `ThreadingHTTPServer` at `127.0.0.1:47811`, shared into the
  tailnet by `tailscale serve` (HTTPS on the laptop's `*.ts.net` name). Every `/api/` route but
  `/api/pair` needs `Authorization: Bearer <key>` of a paired phone (`phones.py`, `phones.json`
  in Abdoh's data folder keeps only a fingerprint of each key). Routes are listed in `_ROUTES`.
- `hub.py`: `PhoneHub` listens to the bus and turns events into the phone's events, read by a
  long poll (`/api/events?after=`). It knows which phone's turn is being answered (`_waiting`,
  `_in_turn`), keeps state for a page that opens later (`/api/state`), and the media links.
  Bus events whose kind starts with `phone_` only go to listeners, never the window's queue.
- `media.py`: pictures and files reach the phone as secret links `/media/<32 hex>`, an hour each.
- `live.py`: `LiveScreen` (the screen live: `frame(which, after)` long poll, frames diffed on a
  small grey sketch, 5 a second while it changes, the screens' numbers and names as Abdoh's
  displays.json has them, `picture(app, which)`), `Grabber` (mss: monitors, grab, the front
  window's point).
- `files.py` (uploads into `Downloads\From your phone`), `codoh.py` (Codoh's routes).
- The page, `phone/web/`: `index.html`, `phone.js` (one file: the chat, the call with its own
  speech detection, the steps, media cards, the board via the window's `board.js`, Codoh, the
  live view, Abdoh's settings, `dockCall()` which turns a call into a bar on top of the board,
  the live view, Codoh and the settings), `phone.css`, `sw.js` (the service worker: the page
  network-first, a cached copy when the laptop can't be reached; never `/api/` or `/media/`),
  `manifest.webmanifest`, `demo.js` (fake answers for every route, used for screenshots: open
  the page with `?demo`; give each new route demo data).
- The Content-Security-Policy of the page is in `server.py`; new kinds of content (camera
  `blob:`, a push key) may need it changed.

**The laptop side** (`src/abdoh/`):
- `router.py`: `router.phone` is True while a phone request is handled; phone prompts start
  with `(From the phone) ` (`FROM_PHONE`); `claude/brain.py`'s PHONE section tells Claude what
  that means and which actions are only for the phone. Each action done is reported
  (`on_action` → the phone's steps).
- `daemon.py`: `_phone_turn`, `_phone_id`, `announce(text)` (a timer or reminder: the alarm
  earcon, then `say`), `change_setting`, `_show_screen`, `_send_screen`.
- Timers: `computer.Timers` (`start(duration_text)`, threading.Timer, in memory). Reminders:
  `desk.Reminders` (`reminders.json`, survive a restart). Both call `announce(text)`.
- Keyboard input: `desk.py` (`SendInput`, `type_text`) and `system.press_keys`. Nothing moves the
  mouse yet.
- Lamps: `lights.py` (WiZ over UDP, scenes, colours, kinds), the window's Lamps page
  (`ui/web/lamps.js`, its calls in `ui/api.py`).
- Commands: `commands/registry.py` (`commands.yaml`); modes in `modes/`. The phone's controls
  already have Music, Volume, **Modes**, Clipboard, See the screen, Lock
  (`hub.controls()` / `hub.control(kind, value, speak, phone)`, `/api/controls`, `/api/control`).
- Settings that Abdoh may change itself: `self_settings.py` (story 157). New settings in this
  epic go into `config.py` (with a config version bump if it migrates anything), `settings.py`
  (`_checked`), the window's Settings or Permissions page, and GUIDE.md's Configuration.

**Tests**: `tests/test_phone.py` has the helpers (`make_app(tmp_path)`, `paired(app, phones)`,
`call(app, method, path, key=, body=)`, `make_hub()`); `test_daemon.make_daemon`,
`test_router.FakeBrain`/`FakeAct`. Tests never need a microphone, speakers, a screen, network,
Tailscale, a phone or a push service: fake them.

## 2. Stories

### Story 158: Notifications on the phone (`story/158-phone-notifications`)
The phone gets a notification (lock screen, sound) when the app is closed or in the background.

- **How**: Web Push. An iPhone supports it for home-screen web apps from **iOS 16.4**, after the
  owner allows it with a tap in the app (`Notification.requestPermission()` must come from a
  tap). Android Chrome too.
- The page: Menu → **Notifications** (a switch). On: ask permission,
  `registration.pushManager.subscribe({userVisibleOnly: true, applicationServerKey})`, then
  `POST /api/push {subscription}`. Off: unsubscribe, `POST /api/push {off: true}`. On every
  open, `getSubscription()` and send it again (iOS can drop it). Say clearly when it can't
  (older iOS, not added to the Home Screen, permission denied: where to allow it).
- `sw.js`: `push` → `showNotification(title, {body, tag, data})`; `notificationclick` → focus
  or open the app on the right thing (the chat, a Codoh chat, the alarm).
- The laptop: a new `phone/push.py`. VAPID keys made once and kept in Abdoh's data folder
  (`push_keys.json`, a secret like the keys: never committed, never sent anywhere). Each phone's
  subscription is kept with the phone in `phones.json`, removed when the phone is unpaired or
  the push service answers 404/410. The message is encrypted for the phone (RFC 8291,
  aes128gcm) and signed (RFC 8292 VAPID, ES256), sent with `urllib` to the subscription's
  endpoint (for an iPhone `web.push.apple.com`): the push service sees that something is sent,
  never what.
- **Dependency**: `cryptography` (ECDH P-256, HKDF, AES-GCM, ECDSA), written into Abdoh
  directly (about 100 lines) rather than `pywebpush`, which would also bring requests, aiohttp
  and more. Commit message justification: "cryptography: Web Push encryption and VAPID signing
  need P-256 and AES-GCM, which the standard library lacks". Check the encryption against the
  example in RFC 8291 Appendix A in a test. The packaged app changes: build it and run it in
  isolation (a fake USERPROFILE and ABDOH_HOME) to see `cryptography` is in it.
- **What sends a notification** (only when no page of that phone is open and visible: the page
  tells the hub on `visibilitychange`, and the hub knows when its long poll stopped):
  - Abdoh's answer to a phone request that finished while the app was away (the first
    sentence; tap opens the chat);
  - Abdoh asks the phone something (a question waiting for an answer);
  - Codoh needs the owner (an approval, a question) or is done, for chats the phone sent;
  - a file or the board PDF it sent;
  - timers and reminders (story 159).
- Quiet hours and a per-kind choice are not needed; one switch per phone.
- Tests: the encryption (RFC vector), the VAPID header, subscriptions kept and removed, which
  events send (a fake sender), nothing sent while the page is visible.

### Story 159: Timers and reminders set from the phone ring on the phone (`story/159-phone-alarms`)
- A timer or reminder set during a phone request remembers that phone (`Timers.start(...,
  phone=id)`; reminders keep `"for": <phone id>` in `reminders.json`, so it survives a restart).
- When it rings: an `alarm` event for that phone (`phone_alarm` → `{"type": "alarm", "text"}`):
  the open app shows an alarm card and plays a sound (Web Audio, loud enough, a few seconds,
  **Stop** button), and a notification goes out (story 158) when the app is closed. The laptop
  only shows it in the conversation, without the alarm sound (the owner is away; others at home
  shouldn't hear it).
- If that phone can't be reached at all (no open page and no notifications on), it rings on the
  laptop as before, so it's never lost.
- The phone's controls get **Timers and reminders**: what's running and when it rings, each
  with **Cancel** (and the same on the laptop's existing places, if they show them).
- Claude's prompt (PHONE section) says that timers and reminders from the phone ring on the
  phone, so it can say so.
- Tests: the phone id kept (also across a restart for reminders), the alarm event to the right
  phone, the laptop quiet, the fallback, Cancel.

### Story 160: Tap and type on the live screen (`story/160-phone-remote`)
The live view (story 155) becomes a remote control for the laptop.

- A new permission, **off by default**: Permissions → **The phone may use the mouse and
  keyboard** (`phone_control`). Off: the live view only shows, and says where to turn it on.
- In the live view, a **Control** toggle. While on:
  - tap = left click at that point; long press = right click; double tap = double click;
  - drag with one finger = drag (mouse down, move, up); two fingers = scroll;
  - pinch zooms the picture on the phone only (to hit small buttons), never the laptop;
  - a **Keyboard** button opens the phone's keyboard: what's typed goes to the laptop
    (`desk.type_text`), with a row of keys the phone keyboard lacks: Enter, Backspace, Esc, Tab,
    arrows, the Windows key, Ctrl+C, Ctrl+V, Ctrl+Z, Alt+Tab.
- The laptop: `POST /api/input {screen, kind, x, y, ...}` with `x`, `y` as fractions of that
  screen's frame (0 to 1), turned into the monitor's real pixels (mss monitor left/top/width/
  height). Mouse moves and clicks with `SendInput` in a new small module next to `desk.py`'s.
  Check it on the owner's three screens with different scaling (Windows display scaling; the
  process's DPI awareness decides whether `SetCursorPos` takes real pixels).
- After each input, the live screen sends the next frame at once (no waiting for the diff).
- The laptop shows a small banner while the phone controls it ("Your phone is using this
  computer", with **Stop**), so someone at the laptop knows.
- Safety: only a paired phone, only with the permission, only while the live view is open on
  that screen. Inputs are checked (known kinds, coordinates in range, text at most a few
  thousand characters).
- Tests: the coordinate mapping (several monitors, negative left), each gesture's events (a
  fake sender), refused without the permission, the banner events.

### Story 161: Lamps on the phone (`story/161-phone-lamps`)
- The controls get **Lamps** (only when Abdoh knows lamps): each lamp (and each room or group,
  as the Lamps page has them) with on/off, a brightness slider, and its scenes and colours as
  chips, like the window's Lamps page. A change shows at once; the slider sends while dragging,
  not more than a few times a second.
- `GET /api/lamps`, `POST /api/lamp {id, on, brightness, scene, color}`, through the same
  functions the window's Lamps page uses (`ui/api.py`, `lights.py`), so both stay the same.
  A lamp that doesn't answer says so ("The desk lamp isn't answering").
- Works away from home: the laptop is at home and talks to the lamps.
- Tests: the lamp list, a change reaching a fake WiZ, a lamp that doesn't answer.

### Story 162: Your commands with one tap (`story/162-phone-commands`)
- The controls get **Your commands**: each command's name and icon, in the order of the
  Commands page (a search box when there are many). Tap: it runs on the laptop exactly as when
  said (its steps show live, the result in the chat), and the screen picture comes after an
  app or site opened, as for a phone request.
- Run it through the same path as saying its phrase (a phone request with the command's
  phrase, or the registry directly with the same reporting), so nothing behaves differently.
  A command that runs programs still needs **Your commands may run programs** (`allow_run`).
- Only running, no editor (the owner's choice; changing a command is done by asking).
- Tests: the list, a tap running it and reporting its steps, `allow_run` respected.

### Story 163: Siri and the share sheet (`story/163-phone-siri-share`)
- **"Hey Siri, ask Abdoh"**: an iPhone Shortcut that takes what the owner says (Dictate Text),
  sends it to Abdoh and speaks the answer (Speak Text). The laptop needs a route that waits
  for the whole answer: `POST /api/ask {text}` → `{"text": <the answer>}` (a phone request like
  `/api/text`, waited for up to about 50 s; past that it answers "Still working on it, I'll
  send it to the phone" and the answer arrives in the app and as a notification).
- **Setting it up, for every user** (the owner's choice, 2026-11-28: each user does it
  themselves from a dialog; building this story never waits for the owner). In the phone app,
  Menu → **Add to Siri** (and **Add to the share sheet**) opens a dialog with short, exact steps
  and what to paste:
  1. Open the Shortcuts app (a button) and make a new Shortcut.
  2. Add the actions, in order (Dictate Text → Get Contents of URL → Speak Text; for the share
     sheet, "Send to Abdoh" as below).
  3. In Get Contents of URL: the address, method POST, the header `Authorization: Bearer <key>`,
     each shown with a **Copy** button.
  4. Name it ("Ask Abdoh") and try it: "Hey Siri, Ask Abdoh".
  Opening the dialog makes the key: it pairs a "Shortcuts" device (its own key, listed with the
  phones in Settings → Phone, removable). The same steps are in GUIDE.md. The Shortcut only
  reaches the laptop while the phone's Tailscale is on.
- **One tap for everyone else** (the owner's choice, 2026-11-28): an iPhone only adds a
  ready-made shortcut file that Apple signed (that needs a Mac), but a shortcut someone built can
  be shared as an iCloud link, which Apple signs. So:
  1. Build the Shortcuts so one **Import Question** (Shortcut details → Setup) asks for a single
     pasted text holding both the address and the key (e.g. `<address> <key>`), which the
     Shortcut splits. The dialog's one **Copy** button copies exactly that text.
  2. The dialog takes the iCloud links from a place in the code (`SIRI_LINKS`, empty at first).
     With a link: **Add to Siri** opens it; the user taps Add Shortcut and pastes once. Without
     one: the steps above. The steps stay in GUIDE.md either way (a link can stop working).
  3. The build doesn't wait for the links. After the epic is built, the owner follows the
     dialog's steps once on their iPhone, tries the Shortcuts, and sends their iCloud links
     (Share → Copy iCloud Link); they go into `SIRI_LINKS`, GUIDE.md and docs/index.html in a
     small follow-up commit. When the Shortcut must change later, the owner shares new links.
- **The share sheet**: a second Shortcut, "Send to Abdoh", shown in the share sheet (accepts
  URLs, text, images, files): it asks "What should Abdoh do with it?" (may be left empty) and
  sends it (`/api/upload` for files, then `/api/text`, or the URL or text with the question).
  Empty: it's only kept, quietly, as with the paperclip (story 156). "Open this on my laptop"
  opens a shared link.
- Android: a `share_target` in the manifest does the same without a Shortcut (cheap to add).
- Optional: a real Clock timer. When a Siri request set a timer, `/api/ask` also answers
  `timer_seconds`, and the Shortcut can start the phone's own timer with it (works with the
  laptop off). Only if it stays simple to set up.
- Tests: `/api/ask` waiting for the answer and its time limit, the Shortcuts device's key,
  share uploads and quiet keeping.

### Story 164: The phone's camera, live (`story/164-phone-camera`)
- Menu (and a button on a call) → **Camera**: the phone's camera live in the app
  (`getUserMedia`, the back camera first, a flip button). On a call the call docks as a bar on
  top, as for the board and the live screen (`dockCall()`).
- While the camera is open, each request (typed, said, or on the call) takes the camera's
  picture at that moment along (a JPEG, at most about 1280 px): Claude is told "(They're
  showing you their phone's camera: <path>)" and answers about it: "what am I looking at?",
  "read this label", "which cable goes where?". Not a stream to Claude: one picture per request
  keeps it fast and cheap.
- The pictures are kept in Abdoh's own temporary folder (not Downloads), deleted after an hour.
  "Keep this one" saves it like a sent photo.
- The page asks for the camera only when Camera is opened, and stops it when closed or when
  the app goes to the background.
- The page's Content-Security-Policy and the manifest may need `blob:`/camera changes; an
  iPhone home-screen app may ask for camera permission again after a while: say so if it's
  refused.
- Tests: a request with a camera picture (the note for Claude, the file kept and removed after
  an hour), none when the camera is closed.

### Story 165: Everything works, nothing broken (`story/165-phone-review`)
The owner asked for this as the last step: go through the whole phone feature again (old and
new) and make sure everything works and nothing is broken.

- Two review passes over all of `phone/` and what it touches (as in story 152): races in the
  hub and the long polls, every route's checks (auth, sizes, bad input), what happens when the
  laptop sleeps, the network drops or a phone is unpaired mid-use, notifications to a dropped
  subscription, remote input on a screen that disappeared, the camera refused, a call over
  each view (`dockCall()` everywhere), the light and the dark look, small phones.
- Fix everything found, with a test for each bug.
- The full suite, ruff, and the built app run in isolation (packaging changed in 158).
- The real page through the real server (as in earlier stories): each new view with demo data,
  screenshots in light and dark.
- A checklist for the owner to try on the real iPhone (what can't be tested here): allowing
  notifications, a notification with the app closed, a timer ringing on the locked phone,
  tapping and typing on each screen, the lamps, a command, setting up Siri and the share sheet
  from the Add to Siri dialog, the camera. Then the owner sends the two iCloud links (story
  163) and they go into `SIRI_LINKS`.
- GUIDE.md (Abdoh on your phone: each new thing, the iOS 16.4 requirement, the Siri steps),
  docs/index.html (the phone feature and its question), this file's Results, README.md only if
  something big changed.
- One PR from `epic/12-phone-more` to `main` with what was built, screenshots (on an image-only
  branch, as for epic 11) and the checklist. The owner merges it, then says when to release.

## 3. Ground rules
- Branches: `epic/12-phone-more` from `main`; each story's branch from it, merged back with
  `--no-ff`; the PR is the epic branch. No release until the owner says so.
- One new dependency (`cryptography`, story 158). Nothing else new.
- Tests never need a microphone, speakers, network, a screen, Tailscale, a phone or a push
  service. The mouse, the keyboard, the lamps and the push sender are behind small interfaces
  with fakes.
- Remote control is off until the owner turns it on; the push keys stay in Abdoh's data folder.
- Keep it simple: one file for the page (`phone.js`) as now, small modules on the laptop.

## 4. Results (2026-11-29)

All eight stories are on `epic/12-phone-more` (158 to 165), for the owner to merge with one
PR; not released.

- **Built:** 1. to 6. of the owner's list, as designed in section 2, with these choices made
  while building:
  - Notifications (158): the VAPID subject is the app's public GitHub page (Apple refuses
    subjects that aren't a real https: or mailto: address). Subscriptions are only accepted at
    the phones' push services (Apple, Google, Mozilla, Microsoft), so a phone's subscription
    can't make the computer post anywhere else. The page also says on every long poll whether
    it's in the background (`hidden=1`), next to `/api/presence`.
  - Timers (159): an alarm that already went out as a notification doesn't ring again when the
    app comes back (`notified`). The window has no list of timers, so only the phone got one.
  - Remote control (160): a tap is held back 0.28 s to tell it from a double tap (one double
    click, not three); one phone at a time; the computer also shows a tray notification, and
    control ends when the app goes to the background, the phone is unpaired, the permission is
    turned off, or after a minute without input.
  - Commands (162): a tap asks the command's first phrase from the phone, as the window's
    "Try it" does; a {blank} is asked for first.
  - Siri and the share sheet (163): the share sheet's Shortcut sends one form to `/api/share`
    (a file, a link or text, and the question) instead of `/api/upload` then `/api/text`, so
    its manual steps stay one "Get Contents of URL". The Shortcuts key may only use `/api/ask`
    and `/api/share`. The optional Clock timer isn't done: a timer set through Siri already
    rings on the phone (159), with no more setup. `SIRI_LINKS` is empty until the owner shares
    the two iCloud links.
  - Camera (164): the picture reaches Claude the way a look at the screen does (as an image
    with the prompt), with the note "(They're showing you their phone's camera: <path>)".
- **Checked here, for real:** Web Push's encryption against RFC 8291's own example; the
  cursor placed through `mouse.py` at fractions of each of the owner's three screens (100% and
  125% scaling, negative left edges), every point exact; the built app in isolation (its own
  USERPROFILE and ABDOH_HOME) answering `/api/push` with keys made by the bundled
  `cryptography`; the new routes through the real server over a real connection (a 6 MB photo
  shared as a form, streamed to disk; Siri's answer; the camera; refusals); the real page
  through the real server and its Content-Security-Policy for every new view (demo data, a
  fake camera), light and dark, and at 320 px wide.
- **Review:** the epic's own code and the old phone feature it touches, twice. Found and fixed,
  each with a test: the controls sheet grew taller than the screen with its top out of reach
  (it scrolls now); the phone's text fields were 15 px, so an iPhone zoomed in on them; the
  keyboard box was focused while still hidden (the phone's keyboard wouldn't open); a phone
  taking over control from one that went quiet mid-drag left the mouse button held; unpairing
  didn't end control until the idle minute; a Shortcuts key could upload files.
- **Not tried:** a real iPhone, push service and Tailscale network (none here), so not: allowing
  notifications and getting one with the app closed, an alarm on a locked phone, touch gestures
  and the phone keyboard on real glass, Siri and the share sheet Shortcuts, the camera. The PR
  has the checklist for the owner.
- 2218 tests (from 2092).
