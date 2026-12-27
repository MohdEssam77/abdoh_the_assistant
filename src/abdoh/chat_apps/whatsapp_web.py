# ruff: noqa: E501  (the page scripts are JavaScript: their lines stay whole)
"""WhatsApp through WhatsApp Web (story 320): the page's selectors and scripts, all here.

WhatsApp Web anchors used: `#pane-side` (the chat list) and `#main` (the open chat), rows by
their ARIA role, names by their `title`, unread counts by their `aria-label` ("3 unread
messages"), messages by their `data-id` ("true_<chat>_<id>" for the user's own; the chat's id
ends in @g.us for a group, @newsletter or @broadcast for channels and lists), the sender and
time by `data-pre-plain-text` ("[12:30, 22/12/2026] Sara: "), ticks by `data-icon`.
"""

from __future__ import annotations

from abdoh.chat_apps.web import Site

STATE = r"""() => {
  if (document.querySelector('canvas[aria-label*="QR" i], canvas[aria-label*="scan" i], [data-ref] canvas')) return 'qr';
  const side = document.querySelector('#pane-side');
  if (side) {
    const top = (document.querySelector('#side') || document.body).innerText || '';
    if (/phone (is )?not connected|make sure your phone has an active internet/i.test(top)) return 'phone';
    return 'linked';
  }
  if (document.querySelector('progress') || /loading( your)? chats|end-to-end encrypted/i.test(document.body ? document.body.innerText : '')) return 'loading';
  return 'unknown';
}"""

CHATS = r"""() => {
  const side = document.querySelector('#pane-side');
  if (!side) return null;
  const rows = side.querySelectorAll('[role="listitem"], [role="row"]');
  const out = [];
  for (const row of rows) {
    const titled = [...row.querySelectorAll('span[title]')];
    const title = row.querySelector('span[dir="auto"][title]') || titled[0];
    if (!title) continue;
    const name = (title.getAttribute('title') || '').trim();
    if (!name) continue;
    const badge = row.querySelector('[aria-label*="unread message" i]');
    let unread = 0;
    if (badge) {
      const n = parseInt((badge.textContent || '').replace(/\D/g, ''), 10);
      unread = isNaN(n) ? 1 : n;
    }
    const rest = titled.filter(t => t !== title);
    const preview = rest.length ? (rest[rest.length - 1].getAttribute('title') || '') : '';
    const group = !!row.querySelector('[data-icon="default-group"], [data-icon="default-community"]');
    out.push({id: name, name, unread, preview, kind: group ? 'group' : 'unknown'});
  }
  if (rows.length && !out.length) return null;
  return out;
}"""

CURRENT = r"""() => {
  const main = document.querySelector('#main');
  if (!main) return null;
  const header = main.querySelector('header');
  const head = header && (header.querySelector('span[dir="auto"][title]') || header.querySelector('span[dir="auto"]'));
  const name = head ? (head.getAttribute('title') || head.textContent || '').trim() : '';
  const ids = [...main.querySelectorAll('[data-id]')].map(e => e.getAttribute('data-id') || '');
  const one = ids.find(i => /^(true|false)_[^_]*@/.test(i)) || '';
  const jid = one.split('_')[1] || '';
  let kind = 'unknown';
  if (/@g\.us$/.test(jid)) kind = 'group';
  else if (/@(newsletter|broadcast)$/.test(jid)) kind = 'channel';
  else if (/@(c\.us|lid|s\.whatsapp\.net)$/.test(jid)) kind = 'private';
  if (/\(you\)\s*$/i.test(name) || /message yourself/i.test(header ? header.innerText : '')) kind = 'self';
  return {name, kind, composer: !!main.querySelector('footer [contenteditable="true"]')};
}"""

MESSAGES = r"""(limit) => {
  const main = document.querySelector('#main');
  if (!main) return null;
  const rows = [...main.querySelectorAll('[data-id]')].filter(e => /^(true|false)_/.test(e.getAttribute('data-id') || ''));
  const out = [];
  for (const el of rows.slice(-limit)) {
    const id = el.getAttribute('data-id');
    const mine = id.startsWith('true_');
    const pre = el.querySelector('[data-pre-plain-text]');
    const meta = pre ? pre.getAttribute('data-pre-plain-text') || '' : '';
    const m = /^\[([^\]]*)\]\s*(.*?):\s*$/.exec(meta);
    const holder = el.querySelector('.selectable-text') || (pre && pre.querySelector('span[dir]'));
    const text = holder ? holder.innerText.trim() : '';
    let kind = 'text';
    if (!text) {
      if (el.querySelector('[data-icon*="audio"], [data-icon*="ptt"], [aria-label*="voice message" i]')) kind = 'voice';
      else if (el.querySelector('[data-icon*="video"]')) kind = 'video';
      else if (el.querySelector('img[src^="blob:"], img[src^="data:"]')) kind = 'photo';
      else if (el.querySelector('[data-icon*="document"], [data-icon*="doc"]')) kind = 'file';
      else kind = 'other';
    }
    out.push({id, from_me: mine, sender: mine ? 'me' : (m ? m[2] : ''), at: m ? m[1] : '', text, kind});
  }
  return out;
}"""

SENT = r"""(text) => {
  const main = document.querySelector('#main');
  if (!main) return '';
  const rows = [...main.querySelectorAll('[data-id^="true_"]')];
  const last = rows[rows.length - 1];
  if (!last) return '';
  const got = ((last.querySelector('.selectable-text') || last).innerText || '').replace(/\s+/g, ' ');
  const want = String(text).replace(/\s+/g, ' ').trim().slice(0, 40);
  if (!got.includes(want)) return '';
  if (last.querySelector('[data-icon="msg-time"]')) return 'pending';
  if (last.querySelector('[data-icon^="msg-check"], [data-icon^="msg-dblcheck"]')) return 'sent';
  return 'pending';
}"""

WATCH = r"""() => {
  const side = document.querySelector('#pane-side');
  if (!side) return false;
  if (window.__abdohWatch && window.__abdohSide === side) return true;
  if (window.__abdohWatch) window.__abdohWatch.disconnect();
  let timer = 0;
  const obs = new MutationObserver(() => {
    clearTimeout(timer);
    timer = setTimeout(() => window.abdohChanged && window.abdohChanged(), 400);
  });
  obs.observe(side, {subtree: true, childList: true, characterData: true});
  window.__abdohWatch = obs;
  window.__abdohSide = side;
  return true;
}"""

MARK = r"""(name) => {
  document.querySelectorAll('[data-abdoh-target]').forEach(e => e.removeAttribute('data-abdoh-target'));
  const side = document.querySelector('#pane-side');
  if (!side) return false;
  for (const t of side.querySelectorAll('span[title]')) {
    if ((t.getAttribute('title') || '').trim() === name) {
      const row = t.closest('[role="listitem"], [role="row"]') || t;
      row.setAttribute('data-abdoh-target', '1');
      return true;
    }
  }
  return false;
}"""

# A popup over the whole page: its overlay takes every click. The button marked is one that only
# closes it; "Continue" counts only when it's the popup's one button (an announcement).
POPUP = r"""() => {
  document.querySelectorAll('[data-abdoh-dismiss]').forEach(e => e.removeAttribute('data-abdoh-dismiss'));
  const overlay = [...document.querySelectorAll('[data-wds-dialog-overlay="true"]')].find(e => e.getClientRects().length);
  if (!overlay) return null;
  const box = overlay.querySelector('button, [role="button"]') ? overlay : (document.querySelector('[role="dialog"]') || overlay.parentElement);
  const buttons = [...box.querySelectorAll('button, [role="button"]')];
  const words = b => (b.innerText || b.textContent || '').trim().toLowerCase();
  const closes = buttons.find(b => /^close$/i.test(b.getAttribute('aria-label') || '') || b.querySelector('[data-icon="x"], [data-icon^="x-"], [data-icon^="ic-close"]'))
    || buttons.find(b => /^(not now|got it|ok|okay|dismiss|close|cancel|later|maybe later|no thanks|skip)$/.test(words(b)))
    || (buttons.length === 1 && words(buttons[0]) === 'continue' ? buttons[0] : null);
  if (closes) closes.setAttribute('data-abdoh-dismiss', '1');
  return {text: (box.innerText || '').replace(/\s+/g, ' ').trim(), button: !!closes};
}"""

SITE = Site(
    id="whatsapp",
    name="WhatsApp",
    url="https://web.whatsapp.com/",
    qr='canvas[aria-label*="QR" i], canvas[aria-label*="scan" i], [data-ref] canvas',
    composer='#main footer [contenteditable="true"]',
    search='#side [contenteditable="true"], #side input[type="text"], #side [role="textbox"]',
    js={
        "state": STATE,
        "chats": CHATS,
        "current": CURRENT,
        "messages": MESSAGES,
        "sent": SENT,
        "watch": WATCH,
        "mark": MARK,
        "popup": POPUP,
    },  # fmt: skip
)
