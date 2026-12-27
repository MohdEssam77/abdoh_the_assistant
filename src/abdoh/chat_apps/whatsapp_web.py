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

# What several scripts need. `textOf`: an element's text with its emoji, which WhatsApp draws as
# pictures. `rowsOf`: the open chat's messages. `mine`: whether one is the user's own (it has
# ticks, a tail on the right or "You:"; older pages said so in its `data-id`).
HELPERS = r"""
  const textOf = n => !n ? '' : n.nodeType === 3 ? n.textContent : n.nodeName === 'IMG' ? (n.getAttribute('alt') || '') : n.nodeName === 'BR' ? '\n' : [...n.childNodes].map(textOf).join('');
  const idOf = e => e.getAttribute('data-id') || (e.getAttribute('data-testid') || '').replace(/^conv-msg-/, '');
  const rowsOf = main => {
    const now = [...main.querySelectorAll('[data-testid^="conv-msg-"]')];
    return now.length ? now : [...main.querySelectorAll('[data-id]')].filter(e => /^(true|false)_/.test(e.getAttribute('data-id') || ''));
  };
  const ticks = el => {
    const meta = el.querySelector('[data-testid="msg-meta"]') || el;
    const icons = [...meta.querySelectorAll('[data-icon]')].map(e => e.getAttribute('data-icon'));
    const titles = [...meta.querySelectorAll('svg title')].map(e => e.textContent);
    return [...icons, ...titles].filter(t => /check|read|deliver|sent|pending|time|clock/i.test(t)).join(' ');
  };
  const mine = el => {
    const id = idOf(el);
    if (/^(true|false)_/.test(id)) return id.startsWith('true_');
    return !!(el.querySelector('[data-testid="tail-out"], [data-icon="tail-out"], span[aria-label="You:"]') || ticks(el));
  };
"""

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
    const group = !!row.querySelector('[data-icon="default-group"], [data-icon="default-community"]')
      || [...row.querySelectorAll('svg title')].some(t => /^(wds-)?ic-group-filled$/.test(t.textContent));
    out.push({id: name, name, unread, preview, kind: group ? 'group' : 'unknown'});
  }
  if (rows.length && !out.length) return null;
  return out;
}"""

CURRENT = (
    r"""() => {"""
    + HELPERS
    + r"""
  const main = document.querySelector('#main');
  if (!main) return null;
  const header = main.querySelector('header');
  const head = header && (header.querySelector('[data-testid="conversation-info-header-chat-title"]') || header.querySelector('span[dir="auto"][title]') || header.querySelector('span[dir="auto"]'));
  const name = head ? (head.getAttribute('title') || textOf(head)).trim() : '';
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
)

MESSAGES = (
    r"""(limit) => {"""
    + HELPERS
    + r"""
  const main = document.querySelector('#main');
  if (!main) return null;
  const out = [];
  let other = '';
  for (const el of rowsOf(main).slice(-limit)) {
    const own = mine(el);
    const pre = el.querySelector('[data-pre-plain-text]');
    const meta = pre ? pre.getAttribute('data-pre-plain-text') || '' : '';
    const m = /^\[([^\]]*)\]\s*(.*?):\s*$/.exec(meta);
    const label = [...el.querySelectorAll('span[aria-label$=":"]')].map(e => e.getAttribute('aria-label').slice(0, -1))[0] || '';
    if (!own) other = (m && m[2]) || label || other;
    const holder = el.querySelector('span.selectable-text, div.selectable-text') || (pre && pre.querySelector('span[dir]'));
    const text = textOf(holder).trim();
    let kind = 'text';
    if (!text) {
      if (el.querySelector('[data-testid^="ptt"], [data-icon*="audio"], [data-icon*="ptt"], [aria-label*="voice message" i]')) kind = 'voice';
      else if (el.querySelector('[data-testid*="video"], [data-icon*="video"]')) kind = 'video';
      else if (el.querySelector('[data-testid="image-thumb"], img[src^="blob:"], img[src^="data:"]')) kind = 'photo';
      else if (el.querySelector('[data-testid^="document"], [data-icon*="document"], [data-icon*="doc"]')) kind = 'file';
      else kind = 'other';
    }
    const time = el.querySelector('[data-testid="msg-meta"]');
    out.push({id: idOf(el), from_me: own, sender: own ? 'me' : other, at: m ? m[1] : textOf(time).trim(), text, kind});
  }
  return out;
}"""
)

SENT = (
    r"""(text) => {"""
    + HELPERS
    + r"""
  const main = document.querySelector('#main');
  if (!main) return '';
  const rows = rowsOf(main).filter(mine);
  const last = rows[rows.length - 1];
  if (!last) return '';
  const got = textOf(last.querySelector('span.selectable-text, div.selectable-text') || last).replace(/\s+/g, ' ');
  const want = String(text).replace(/\s+/g, ' ').trim().slice(0, 40);
  if (!got.includes(want)) return '';
  const state = ticks(last);
  if (/pending|time|clock/i.test(state)) return 'pending';
  return /check|read|deliver|sent/i.test(state) ? 'sent' : 'pending';
}"""
)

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
