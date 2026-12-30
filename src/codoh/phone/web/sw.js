/* Codoh's phone page, kept on the phone (never the API): it opens at once, also when the computer is
   asleep. It also shows the notifications, which open their chat (./?chat=<id>). */
"use strict";

// The computer writes the page's version here: when any of its files changes, so does this one. The
// phone then fetches the new page whole, behind the one that's open (kept_page.js brings it in).
const VERSION = "0";
const CACHE = `codoh-phone-${VERSION}`;
const PAGE = [
  "./",
  "index.html",
  "app.css",
  "codoh.css",
  "app.js",
  "codoh.js",
  "markdown.js",
  "mentions.js",
  "replies.js",
  "prompts.js",
  "chatsearch.js",
  "later.js",
  "fold.js",
  "goto.js",
  "when.js",
  "owncopy.js",
  "find.js",
  "graph.js",
  "logos.js",
  "themes.js",
  "spending.js",
  "kept_page.js",
  "back.js",
  "arrange.js",
  "boxes.js",
  "manifest.webmanifest",
  "icon-180.png",
  "icon-192.png",
  "icon-512.png",
];

self.addEventListener("install", (event) => {
  const page = PAGE.map((name) => new Request(name, { cache: "no-cache" }));  // each as it is now
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(page)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (error) {
    data = { body: event.data ? event.data.text() : "" };
  }
  event.waitUntil(
    self.registration.showNotification(data.title || "Codoh", {
      body: data.body || "",
      tag: data.tag || (data.chat ? `codoh-${data.chat}` : "codoh"),
      renotify: true,
      icon: "icon-192.png",
      badge: "icon-192.png",
      data,
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const chat = data.chat ? String(data.chat) : "";
  const item = data.item ? String(data.item) : "";
  const query = chat
    ? `?chat=${encodeURIComponent(chat)}${item ? `&item=${encodeURIComponent(item)}` : ""}`
    : "";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((open) => {
      for (const client of open) {
        if ("focus" in client) {
          client.postMessage({ open: "codoh", chat, item, text: data.body || "" });
          return client.focus();
        }
      }
      return self.clients.openWindow(`./${query}`);
    })
  );
});

/* The page's own files come from the phone, at once. What isn't among them (the code that draws a
   diagram) is asked for the first time, then kept with them. */
async function fromPhone(request) {
  const cache = await caches.open(CACHE);
  const found = await cache.match(request, { ignoreSearch: true });
  if (found) return found;
  try {
    const response = await fetch(request);
    if (response.ok) cache.put(request, response.clone());
    return response;
  } catch (error) {
    const page = request.mode === "navigate" && await cache.match("index.html");
    if (page) return page;
    throw error;
  }
}

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/media/")) return;  // never kept
  event.respondWith(fromPhone(event.request));
});
