"""What Abdoh's browser sees on a page, and how it types there: the same on every website.

A page's things to use are more than its links, buttons and form fields: comment boxes and mail
editors are rich text (contenteditable), many sites build theirs out of plain boxes, keep them in
shadow roots or in frames, and open menus and dialogs on top. SNAPSHOT_JS numbers all of them
(data-abdoh-id), those in an open dialog or menu first, then what's on the screen, then the rest.

Text is put in as if pasted, looked at, and typed key by key when the page didn't take it.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

FRAMES = 8  # the most frames of a page that are read
TEXT_CHARS = 40_000  # of a page's own text: what checks compare
ALL_CHARS = 160_000  # ... and what a task can read on in

# What finds an element's name and what it is; used by both scripts below.
_ABOUT_JS = r"""
  const clean = (s) => String(s || '').replace(/[\u200b\u200c\u200d\ufeff]/g, '')
    .replace(/\s+/g, ' ').trim();
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const s = window.getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const parent = (el) => el.parentElement || (el.getRootNode() && el.getRootNode().host) || null;
  const up = (el, selector) => {
    for (let at = el; at; at = parent(at)) if (at.matches(selector)) return at;
    return null;
  };
  const isEditor = (el) => el.isContentEditable
    && !(el.parentElement && el.parentElement.isContentEditable);
  const tagOf = (el) => el.tagName.toLowerCase();
  const isText = (el) => tagOf(el) === 'textarea' || (tagOf(el) === 'input'
    && !['button', 'submit', 'reset', 'image', 'checkbox', 'radio', 'file', 'range', 'color',
      'hidden'].includes(el.type));
  const isField = (el) => isEditor(el) || isText(el) || tagOf(el) === 'select';
  const byId = (el, name) => (el.getAttribute(name) || '').split(/\s+/).filter(Boolean)
    .map((id) => { const n = el.getRootNode().getElementById
      && el.getRootNode().getElementById(id); return n ? n.innerText || n.textContent : ''; })
    .join(' ');
  const nameOf = (el) => {
    const picture = el.querySelector && el.querySelector('img[alt]:not([alt=""]), svg[aria-label]');
    const drawn = el.querySelector && el.querySelector('svg title');
    const said = isField(el)
      ? [el.getAttribute('aria-label'), byId(el, 'aria-labelledby'),
        el.labels && el.labels[0] ? el.labels[0].innerText : '', el.getAttribute('placeholder'),
        el.getAttribute('aria-placeholder'), el.getAttribute('data-placeholder'),
        el.querySelector && isEditor(el) && el.querySelector('[data-placeholder]')
          ? el.querySelector('[data-placeholder]').getAttribute('data-placeholder') : '',
        el.getAttribute('title'), el.getAttribute('name')]
      : [el.innerText, el.getAttribute('aria-label'), byId(el, 'aria-labelledby'),
        el.labels && el.labels[0] ? el.labels[0].innerText : '', el.getAttribute('placeholder'),
        el.getAttribute('title'), picture ? picture.getAttribute('alt')
          || picture.getAttribute('aria-label') : '', drawn ? drawn.textContent : '',
        el.getAttribute('value'), el.getAttribute('name')];
    return (said.map(clean).find(Boolean) || '').slice(0, 120);
  };
  const valueOf = (el) => {
    if (isEditor(el)) return clean(el.innerText);
    if ((el.type || '') === 'password') return '';
    if (tagOf(el) === 'select') return clean(el.selectedOptions[0] && el.selectedOptions[0].text);
    return clean(isText(el) ? el.value : el.getAttribute('value'));
  };
  const isSearch = (el) => (el.type || '') === 'search' || el.getAttribute('role') === 'searchbox'
    || !!up(el, '[role="search"], search')
    || (isText(el) && (/^(q|query|search|search_query)$/i.test(el.getAttribute('name') || '')
      || /^(search|suche)/i.test(nameOf(el))));
  // A button that sends its form (one that only asks for a page, a search, doesn't)
  const submits = (el) => {
    if (!['button', 'input'].includes(tagOf(el))) return false;
    if (!['submit', 'image'].includes(el.type)) return false;
    if (!el.form) return el.getAttribute('type') === 'submit';
    return !((el.form.getAttribute('method') || 'get').toLowerCase() === 'get'
      && el.form.getAttribute('action')) && !isSearch(el);
  };
  const stateOf = (el) => {
    const say = [], attr = (n) => el.getAttribute(n);
    const box = ['checkbox', 'radio'].includes(el.type) ? el : el.control;
    if (box && ['checkbox', 'radio'].includes(box.type)) say.push(box.checked ? 'on' : 'off');
    else if (attr('aria-checked')) say.push(attr('aria-checked') === 'true' ? 'on' : 'off');
    if (attr('aria-pressed') === 'true') say.push('pressed');
    if (attr('aria-selected') === 'true') say.push('selected');
    if (attr('aria-expanded')) say.push(attr('aria-expanded') === 'true' ? 'open' : 'closed');
    if (el.disabled || attr('aria-disabled') === 'true') say.push('disabled');
    return say.join(', ');
  };
  const about = (el) => ({
    tag: tagOf(el), label: nameOf(el), value: valueOf(el).slice(0, 120),
    input_type: tagOf(el) === 'input' || el.getAttribute('type')
      ? (el.getAttribute('type') || '').toLowerCase() : '',
    role: (el.getAttribute('role') || '').toLowerCase(),
    name: (el.getAttribute('name') || '').slice(0, 80),
    href: tagOf(el) === 'a' && !/^\s*(?:#|javascript:|$)/i.test(el.getAttribute('href') || '')
      ? (el.href || '').slice(0, 300) : '',
    editor: isEditor(el), search: isSearch(el), submit: submits(el), state: stateOf(el),
    popup: !!el.getAttribute('aria-haspopup') && el.getAttribute('aria-haspopup') !== 'false',
    options: tagOf(el) === 'select' ? [...el.options].slice(0, 25).map((o) => clean(o.text)) : [],
  });
  // What's around a button: which post, mail or row it belongs to
  const near = (el) => {
    const label = nameOf(el);
    let at = parent(el);
    for (let n = 0; at && at !== document.body && n < 8; n += 1, at = parent(at)) {
      const text = clean(at.innerText);
      if (text.length > label.length + 12) return text.slice(0, 160);
    }
    return '';
  };
  const every = [];
  const walk = (root) => {
    for (const el of root.querySelectorAll('*')) {
      if (every.length > 40000) return;
      every.push(el);
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(document);
  // What's written in a text box and not sent yet, the one on top first
  const drafts = () => every.filter((el) => (isEditor(el) || tagOf(el) === 'textarea')
    && !el.readOnly && !isSearch(el) && valueOf(el) && visible(el));
"""

SNAPSHOT_JS = (
    r"""() => {"""
    + _ABOUT_JS
    + r"""
  const USE = 'a[href], button, input, select, textarea, summary, [role="button"], [role="link"], '
    + '[role="tab"], [role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"], '
    + '[role="option"], [role="checkbox"], [role="radio"], [role="switch"], [role="textbox"], '
    + '[role="searchbox"], [role="combobox"], [role="treeitem"], [role="slider"], [onclick]';
  const ON_TOP = 'dialog[open], [role="dialog"], [role="alertdialog"], [aria-modal="true"], '
    + '[role="menu"], [role="listbox"]';
  const high = window.innerHeight, wide = window.innerWidth;
  const pointer = (el) => window.getComputedStyle(el).cursor === 'pointer';
  const found = [[], [], []];
  for (const el of every) {
    if (el.hasAttribute('data-abdoh-id')) el.removeAttribute('data-abdoh-id');
    if (tagOf(el) === 'input' && el.type === 'hidden') continue;
    const r = el.getBoundingClientRect();
    const here = r.bottom > 0 && r.top < high && r.right > 0 && r.left < wide;
    let use = el.matches(USE) || isEditor(el);
    if (!use && tagOf(el) === 'label') use = !!el.control && !visible(el.control);
    if (!use && here && r.width > 0) {  // built out of plain boxes: it looks clickable
      const around = parent(el);
      use = pointer(el) && !(around && pointer(around)) && !el.querySelector(USE) && !!nameOf(el);
    }
    if (!use || !visible(el)) continue;
    found[up(el, ON_TOP) ? 0 : here ? 1 : 2].push(el);
  }
  const all = found.flat(), els = [];
  for (const el of all.slice(0, Math.max(0, __MAX__ - __START__))) {
    const id = __START__ + els.length + 1;
    el.setAttribute('data-abdoh-id', String(id));
    els.push({ id, ...about(el), near: isField(el) || tagOf(el) === 'a' ? '' : near(el) });
  }
  const written = drafts(), top = written.find((el) => up(el, ON_TOP)) || written[0];
  const front = every.filter((el) => el.matches(ON_TOP) && visible(el)
      && !(parent(el) && up(parent(el), ON_TOP)))
    .map((el) => (el.innerText || '').trim()).filter(Boolean).join('\n').slice(0, 4000);
  const password = [...document.querySelectorAll('input[type="password"]')].some(visible);
  const text = (document.body ? document.body.innerText : '').trim().slice(0, __CHARS__);
  const shadow = every.filter((el) => el.shadowRoot).map((el) => [...el.shadowRoot.children]
    .filter((n) => !['STYLE', 'SCRIPT', 'LINK'].includes(n.tagName))
    .map((n) => n.innerText || '').join('\n').trim()).filter(Boolean).join('\n').slice(0, 40000);
  // A way to sign in, or out, also out of sight (in a menu): signed out or in.
  const said = (el) => clean(el.textContent || el.value || el.getAttribute('aria-label'))
    .slice(0, 60);
  const path = (url) => { try { return new URL(url, location.href).pathname; } catch (e) {
    return ''; } };
  const OUT = /\b(?:log ?out|sign ?out|abmelden|ausloggen)\b/i;
  const IN = /^\W*(?:log ?in|sign ?in|anmelden|einloggen)\b/i;
  const OUT_PATH = /(?:log-?out|sign-?out|abmelden)/i;
  const IN_PATH = /\/(?:log-?in|sign-?in|anmelden)\b/i;
  const controls = [...document.querySelectorAll(
    'a[href], button, input[type="submit"], [role="button"], [role="menuitem"]')];
  const forms = [...document.querySelectorAll('form[action]')];
  const signOut = controls.some((el) => OUT.test(said(el)) ||
      OUT_PATH.test(path(el.getAttribute('href') || ''))) ||
    forms.some((f) => OUT_PATH.test(path(f.getAttribute('action'))));
  const signIn = !!document.querySelector('input[type="password"]') ||
    controls.some((el) => IN.test(said(el)) || IN_PATH.test(path(el.getAttribute('href') || '')));
  return { title: document.title || '', text, shadow, front, elements: els,
    more: all.length - els.length, writing: top ? valueOf(top).slice(0, 600) : '',
    hasPassword: password, signIn, signOut };
}"""
)

# What's at a point of the page (a click by position): the thing around it that can be used
AT_JS = (
    r"""([x, y]) => {"""
    + _ABOUT_JS
    + r"""
  let el = document.elementFromPoint(x, y);
  while (el && el.shadowRoot && el.shadowRoot.elementFromPoint(x, y)
      && el.shadowRoot.elementFromPoint(x, y) !== el) el = el.shadowRoot.elementFromPoint(x, y);
  if (!el) return null;
  if (tagOf(el) === 'iframe') return { tag: 'iframe', label: '' };
  for (let at = el; at; at = parent(at)) if (isEditor(at)) el = at;
  const use = up(el, 'a[href], button, input, select, textarea, summary, label, [role="button"], '
    + '[role="link"], [role="tab"], [role^="menuitem"], [role="option"], [role="checkbox"], '
    + '[role="switch"], [onclick]');
  const it = isEditor(el) ? el : use || el;
  const top = drafts()[0];
  return { ...about(it), near: near(it), written: !!top, known: !!use || isEditor(it) };
}"""
)

# Where typing would go now (deep inside shadow roots); null when nowhere
FOCUSED_JS = (
    r"""() => {"""
    + _ABOUT_JS
    + r"""
  let el = document.activeElement;
  while (el && el.shadowRoot && el.shadowRoot.activeElement) el = el.shadowRoot.activeElement;
  if (el && tagOf(el) === 'iframe') return { tag: 'iframe', label: '' };
  for (let at = el; at; at = parent(at)) if (isEditor(at)) el = at;
  return el && isField(el) ? about(el) : null;
}"""
)

# Done when the page has been still for a moment (or after `most` ms: some never are)
SETTLE_JS = """([still, most]) => new Promise((done) => {
  let quiet;
  const end = () => { watch.disconnect(); clearTimeout(quiet); clearTimeout(last); done(true); };
  const again = () => { clearTimeout(quiet); quiet = setTimeout(end, still); };
  const watch = new MutationObserver(again);
  const last = setTimeout(end, most);
  watch.observe(document, { childList: true, subtree: true, characterData: true });
  again();
})"""

# The middle of what scrolls: the dialog on top, or the page
MIDDLE_JS = """() => {
  const top = [...document.querySelectorAll('dialog[open], [role="dialog"], [aria-modal="true"]')]
    .map((el) => el.getBoundingClientRect()).filter((r) => r.width > 0 && r.height > 0).pop();
  return top ? [top.left + top.width / 2, top.top + top.height / 2]
    : [window.innerWidth / 2, window.innerHeight / 2];
}"""

# Fields a browser only takes whole ("2026-12-29"), not key by key
_SET_ONLY = ("date", "time", "month", "week", "datetime-local", "color", "range")

_VALUE_JS = "(el) => el.isContentEditable ? el.innerText : String(el.value ?? el.innerText ?? '')"
_END_JS = """(el) => {
  el.focus();
  const range = document.createRange(), marked = el.ownerDocument.defaultView.getSelection();
  range.selectNodeContents(el);
  range.collapse(false);
  marked.removeAllRanges();
  marked.addRange(range);
}"""


def snapshot_js(start: int, most: int) -> str:
    """SNAPSHOT_JS, numbering from `start` + 1, `most` in all."""
    return (
        SNAPSHOT_JS.replace("__START__", str(start))
        .replace("__MAX__", str(most))
        .replace("__CHARS__", str(ALL_CHARS))
    )


def focused(page: Any) -> dict | None:
    """The field that typing would go into now, also in a frame."""
    found = page.evaluate(FOCUSED_JS)
    if found and found.get("tag") == "iframe":
        for frame, _box in frames(page):
            try:
                inside = frame.evaluate(FOCUSED_JS)
            except Exception:
                continue
            if inside:
                return inside
        return None
    return found


def same_element(elements: list[dict], was: dict) -> dict | None:
    """The element `was` (its label, tag and what's around it, seen earlier) among those on the
    page now: numbers change when a page does, and another row's Delete has the same name."""
    named = [e for e in elements
             if e.get("label") == was.get("label") and e.get("tag") == was.get("tag")]  # fmt: skip
    around = str(was.get("near") or "")
    if around:
        scored = [(SequenceMatcher(None, around, str(e.get("near") or "")).ratio(), e)
                  for e in named]  # fmt: skip
        best = max((score for score, _e in scored), default=0.0)
        named = [e for score, e in scored if score >= 0.6 and score >= best - 0.02]
    if len(named) == 1:
        return named[0]
    return next((e for e in named if e.get("id") == was.get("id")), None)


def click(target: Any) -> None:
    """A click; when something lies over the thing, or it doesn't stand still, one by code.
    Never a second one after the first went through."""
    try:
        target.click(timeout=6000)
    except Exception as exc:
        why = str(exc)
        in_the_way = re.search(r"intercepts pointer events|outside of the viewport|not stable", why)
        if not in_the_way or "performing click action" in why.rsplit("retrying", 1)[-1]:
            raise
        target.evaluate("(el) => el.click()")


def squash(text: str) -> str:
    """Without spaces, line breaks and invisible characters: editors change those."""
    return re.sub(r"[\s\u200b\u200c\u200d\ufeff]+", "", str(text or ""))


class NotTyped(RuntimeError):
    """The field didn't take the text."""


def settle(page: Any, still: int = 250, most: int = 2000) -> None:
    """Wait until the page stopped changing (a dialog opened, the results came)."""
    try:
        page.evaluate(SETTLE_JS, [still, most])
    except Exception:  # it went to another page meanwhile
        try:
            page.wait_for_load_state("domcontentloaded", timeout=10_000)
            page.evaluate(SETTLE_JS, [still, most])
        except Exception:
            pass


def frames(page: Any) -> list[Any]:
    """The frames in the page that can be seen (an editor, a form, a player)."""
    seen = []
    for frame in list(getattr(page, "frames", None) or [])[1:]:
        try:
            box = frame.frame_element().bounding_box()
        except Exception:  # gone meanwhile
            continue
        if box and box["width"] > 40 and box["height"] > 20:
            seen.append((frame, box))
        if len(seen) >= FRAMES:
            break
    return seen


def element_at(page: Any, x: float, y: float) -> dict | None:
    """What's at this point, also in a frame."""
    found = page.evaluate(AT_JS, [x, y])
    if found and found.get("tag") == "iframe":
        for frame, box in reversed(frames(page)):
            inside = (box["x"] <= x <= box["x"] + box["width"]
                      and box["y"] <= y <= box["y"] + box["height"])  # fmt: skip
            if inside:
                try:
                    return frame.evaluate(AT_JS, [x - box["x"], y - box["y"]]) or found
                except Exception:
                    return found
    return found


def put_text(page: Any, target: Any, element: dict, text: str, replace: bool) -> None:
    """`text` in a field: `replace`: instead of what's there, else (an editor) after it. Checked:
    a page that didn't take it gets it key by key; NotTyped when it still isn't there."""
    editor = bool(element.get("editor"))
    if element.get("input_type") in _SET_ONLY:
        target.fill(text, timeout=8000)
        return
    before = "" if replace or not editor else str(target.evaluate(_VALUE_JS))
    if editor and before.strip():
        target.click(timeout=5000)
        target.evaluate(_END_JS)
        page.keyboard.insert_text(text)
    elif element.get("role") == "combobox" and not editor:  # suggestions come with the keys
        target.fill("", timeout=8000)
        target.press_sequentially(text, delay=15, timeout=20_000)
    else:
        target.fill(text, timeout=8000)
    if _took(page, target, text):
        return
    if editor and before.strip():
        now = str(target.evaluate(_VALUE_JS))
        if squash(now) != squash(before):  # something came: typing it again would double it
            raise NotTyped(f"The text isn't there as it should be; the box says “{now[:120]}”.")
        target.evaluate(_END_JS)
    else:
        target.click(timeout=5000)
        page.keyboard.press("ControlOrMeta+A")
        page.keyboard.press("Backspace")
    type_keys(page, text)
    if not _took(page, target, text):
        now = str(target.evaluate(_VALUE_JS))
        raise NotTyped(f"The field didn't take the text; it says “{now[:120]}” now.")


def type_keys(page: Any, text: str) -> None:
    """Key by key where the cursor is. A new line is Shift+Enter: Enter alone may send."""
    for n, line in enumerate(text.replace("\r\n", "\n").split("\n")):
        if n:
            page.keyboard.press("Shift+Enter")
        if line:
            page.keyboard.type(line, delay=4)


def _plain(text: str) -> str:
    return re.sub(r"\W+", "", str(text or ""))


def _took(page: Any, target: Any, text: str) -> bool:
    page.wait_for_timeout(120)  # some put back what they had when they draw themselves again
    now = str(target.evaluate(_VALUE_JS))
    return squash(text) in squash(now) or (  # (a phone number comes back as "(030) 12 34")
        bool(_plain(text)) and _plain(text) in _plain(now)
    )
