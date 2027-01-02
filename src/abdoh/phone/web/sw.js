/* The phone page's service worker: keeps the page itself on the phone (never the API), so the app
   opens at once, and says "can't reach your computer" when the computer is asleep.
   It also shows the notifications your computer sends while the app is closed (story 158). */
"use strict";

// The computer writes the page's version here: when any of its files changes, so does this one. The
// phone then fetches the new page whole, behind the one that's open (kept_page.js brings it in).
const VERSION = "0";
const CACHE = `abdoh-phone-${VERSION}`;
const SHARED = "abdoh-share"; // what Android's share sheet sent, until the page takes it
const PAGE = ["./", "index.html", "phone.css", "phone.js", "kept_page.js", "back.js", "arrange.js", "wakeup.js", "timerange.js", "looks.js", "find.js", "need.js", "yourpages.js", "manifest.webmanifest", "icon-180.png", "icon-192.png", "icon-512.png"];

self.addEventListener("install", (event) => {
  const page = PAGE.map((name) => new Request(name, { cache: "no-cache" }));  // each as it is now
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(page)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE && k !== SHARED).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

/* Android's share sheet sends a form here: it's kept, and the app opens to take it (the page
   sends it with your key, which this worker doesn't have). */
async function keepShared(request) {
  try {
    const data = await request.formData();
    const cache = await caches.open(SHARED);
    const text = [data.get("title"), data.get("text"), data.get("url")].filter((v) => typeof v === "string" && v).join(" ");
    await cache.put("/shared/text", new Response(text));
    const file = data.get("file");
    if (file && typeof file !== "string" && file.size) {
      await cache.put("/shared/file", new Response(file, { headers: { "X-Name": encodeURIComponent(file.name || "shared") } }));
    } else await cache.delete("/shared/file");
    return Response.redirect("./?shared=1", 303);
  } catch (error) {
    return Response.redirect("./?shared=0", 303);
  }
}

/* A notification from your computer: {title, body, tag, open, chat?}, encrypted for this phone.
   Every push is shown (a phone stops them for an app that shows nothing). */
self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (error) {
    data = { body: event.data ? event.data.text() : "" };
  }
  const alarm = data.open === "alarm" || data.open === "wake";
  event.waitUntil(self.registration.showNotification(data.title || "Abdoh", {
    body: data.body || "",
    tag: data.tag || "abdoh",
    renotify: true, // a new one with the same tag still makes its sound
    requireInteraction: alarm, // a timer stays until it's seen
    icon: "icon-192.png",
    badge: "icon-192.png",
    data,
  }));
});

/* A tap on it: the app, on what it's about (the chat, the alarm). */
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const query = data.open ? `?open=${encodeURIComponent(data.open)}${data.chat ? `&chat=${encodeURIComponent(data.chat)}` : ""}${data.item ? `&item=${encodeURIComponent(data.item)}` : ""}` : "";
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((open) => {
    for (const client of open) {
      if ("focus" in client) {
        client.postMessage({ open: data.open || "chat", chat: data.chat || "", item: data.item || "", text: data.body || "" });
        return client.focus();
      }
    }
    return self.clients.openWindow(`./${query}`);
  }));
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
  if (event.request.method === "POST" && url.origin === location.origin && url.pathname === "/share") {
    event.respondWith(keepShared(event.request)); // Android's share sheet (the manifest's share_target)
    return;
  }
  if (event.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/media/") || url.pathname.startsWith("/page-app/")) return; // never kept
  event.respondWith(fromPhone(event.request));
});
