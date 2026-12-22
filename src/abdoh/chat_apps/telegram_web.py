# ruff: noqa: E501  (the page scripts are JavaScript: their lines stay whole)
"""Telegram through Telegram Web K (story 324): the page's selectors and scripts, all here.

Telegram Web K anchors used: `#column-left` (the chat list), rows `.chatlist-chat` with their
`data-peer-id` (above 0 a person, below 0 a group or a channel), names `.peer-title`, the open
chat `.chat.active` with its bubbles `.bubble[data-mid]` (`is-out`: the user's own; `is-sent`,
`is-read`: sent; `is-sending`: not yet) and `data-timestamp`. The QR code's class carries a
generated suffix, so it's matched by the part that stays ("qrCanvas").
"""

from __future__ import annotations

from abdoh.chat_apps.web import Site

STATE = r"""() => {
  if (document.querySelector('canvas[class*="qrCanvas"], .auth-image canvas')) return 'qr';
  if (document.querySelector('#column-left .chatlist, #column-left .chatlist-container')) {
    const bar = document.querySelector('.connection-status-bottom, .connection-status');
    if (bar && /waiting for network|connecting/i.test(bar.innerText || '') && bar.offsetParent) return 'loading';
    return 'linked';
  }
  if (document.querySelector('#auth-pages, .has-auth-pages, .preloader')) return 'loading';
  return 'unknown';
}"""

CHATS = r"""() => {
  const left = document.querySelector('#column-left');
  if (!left || !left.querySelector('.chatlist, .chatlist-container')) return null;
  const rows = left.querySelectorAll('.chatlist .chatlist-chat');
  const out = [];
  for (const row of rows) {
    const title = row.querySelector('.peer-title, .user-title');
    if (!title) continue;
    const name = (title.textContent || '').trim();
    if (!name) continue;
    const id = row.getAttribute('data-peer-id') || (title.getAttribute && title.getAttribute('data-peer-id')) || name;
    const badge = row.querySelector('.dialog-subtitle-badge.unread, .dialog-subtitle-badge-unread, .badge-unread');
    let unread = 0;
    if (badge) {
      const n = parseInt((badge.textContent || '').replace(/\D/g, ''), 10);
      unread = isNaN(n) ? 1 : n;
    }
    const last = row.querySelector('.user-last-message') || row.querySelector('.dialog-subtitle');
    const preview = last ? (last.textContent || '').trim() : '';
    const peer = parseInt(id, 10);
    let kind = isNaN(peer) ? 'unknown' : (peer < 0 ? 'group' : 'private');
    if (/^saved messages$/i.test(name)) kind = 'self';
    out.push({id: String(id), name, unread, preview, kind});
  }
  if (rows.length && !out.length) return null;
  return out;
}"""

CURRENT = r"""() => {
  const chat = document.querySelector('.chat.active') || document.querySelector('#column-center .chat');
  if (!chat) return null;
  const title = chat.querySelector('.chat-info .peer-title, .top .peer-title');
  if (!title) return null;
  const name = (title.textContent || '').trim();
  const peer = parseInt(title.getAttribute('data-peer-id') || '', 10);
  let kind = isNaN(peer) ? 'unknown' : (peer < 0 ? 'group' : 'private');
  if (/^saved messages$/i.test(name)) kind = 'self';
  const box = chat.querySelector('.input-message-input[contenteditable="true"]:not(.input-field-input-fake)');
  return {name, kind, composer: !!box};
}"""

MESSAGES = r"""(limit) => {
  const chat = document.querySelector('.chat.active') || document.querySelector('#column-center .chat');
  if (!chat) return null;
  const bubbles = [...chat.querySelectorAll('.bubbles-inner .bubble[data-mid]')].filter(b => !b.classList.contains('service'));
  const title = chat.querySelector('.chat-info .peer-title, .top .peer-title');
  const name = title ? (title.textContent || '').trim() : '';
  const out = [];
  for (const b of bubbles.slice(-limit)) {
    const mine = b.classList.contains('is-out');
    const holder = b.querySelector('.translatable-message') || b.querySelector('.message');
    let text = '';
    if (holder) {
      const copy = holder.cloneNode(true);
      copy.querySelectorAll('.time, .reactions, .bubble-name-forwarded, .name').forEach(e => e.remove());
      text = (copy.innerText || copy.textContent || '').trim();
    }
    let kind = 'text';
    if (!text) {
      if (b.querySelector('.is-voice, audio-element, .audio-waveform')) kind = 'voice';
      else if (b.querySelector('video, .video-time')) kind = 'video';
      else if (b.querySelector('.media-photo, img.media-photo')) kind = 'photo';
      else if (b.querySelector('.document, .document-container')) kind = 'file';
      else if (b.querySelector('.media-sticker-wrapper, .sticker')) kind = 'sticker';
      else kind = 'other';
    }
    const who = b.querySelector('.name .peer-title, .colored-name .peer-title');
    const ts = parseInt(b.getAttribute('data-timestamp') || '', 10);
    const at = isNaN(ts) ? '' : new Date(ts * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
    out.push({id: b.getAttribute('data-mid'), from_me: mine, sender: mine ? 'me' : (who ? who.textContent.trim() : name), at, text, kind});
  }
  return out;
}"""

SENT = r"""(text) => {
  const chat = document.querySelector('.chat.active') || document.querySelector('#column-center .chat');
  if (!chat) return '';
  const mine = [...chat.querySelectorAll('.bubbles-inner .bubble.is-out[data-mid]')];
  const last = mine[mine.length - 1];
  if (!last) return '';
  const got = (last.innerText || '').replace(/\s+/g, ' ');
  const want = String(text).replace(/\s+/g, ' ').trim().slice(0, 40);
  if (!got.includes(want)) return '';
  if (last.classList.contains('is-sending') || last.classList.contains('is-outgoing')) return 'pending';
  if (last.classList.contains('is-sent') || last.classList.contains('is-read')) return 'sent';
  return 'pending';
}"""

WATCH = r"""() => {
  const list = document.querySelector('#column-left .chatlist-container, #column-left .chatlist');
  if (!list) return false;
  if (window.__abdohWatch && window.__abdohList === list) return true;
  if (window.__abdohWatch) window.__abdohWatch.disconnect();
  let timer = 0;
  const obs = new MutationObserver(() => {
    clearTimeout(timer);
    timer = setTimeout(() => window.abdohChanged && window.abdohChanged(), 400);
  });
  obs.observe(list, {subtree: true, childList: true, characterData: true});
  window.__abdohWatch = obs;
  window.__abdohList = list;
  return true;
}"""

MARK = r"""(name) => {
  document.querySelectorAll('[data-abdoh-target]').forEach(e => e.removeAttribute('data-abdoh-target'));
  const left = document.querySelector('#column-left');
  if (!left) return false;
  for (const row of left.querySelectorAll('.chatlist-chat')) {
    const t = row.querySelector('.peer-title, .user-title');
    if (t && (t.textContent || '').trim() === name) {
      row.setAttribute('data-abdoh-target', '1');
      return true;
    }
  }
  return false;
}"""

SITE = Site(
    id="telegram",
    name="Telegram",
    url="https://web.telegram.org/k/",
    qr='canvas[class*="qrCanvas"], .auth-image canvas',
    composer='.chat.active .input-message-input[contenteditable="true"]:not(.input-field-input-fake)',
    search="#column-left .input-search input, #column-left input.input-search-input",
    js={
        "state": STATE,
        "chats": CHATS,
        "current": CURRENT,
        "messages": MESSAGES,
        "sent": SENT,
        "watch": WATCH,
        "mark": MARK,
    },  # fmt: skip
)
