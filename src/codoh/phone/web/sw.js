/* Standalone Codoh Phone PWA service worker: caches the app shell + shared scripts so the PWA
   opens instantly, and handles Web Push notifications opening directly to ./?chat=<id>. */
"use strict";

const CACHE = "codoh-phone-9";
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
  "graph.js",
  "logos.js",
  "themes.js",
  "manifest.webmanifest",
  "icon-180.png",
  "icon-192.png",
  "icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(PAGE)).then(() => self.skipWaiting())
  );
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

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  event.respondWith(
    fetch(event.request)
      .then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(event.request, copy));
        }
        return response;
      })
      .catch(() =>
        caches.match(event.request, { ignoreSearch: true }).then((found) => found || caches.match("index.html"))
      )
  );
});
