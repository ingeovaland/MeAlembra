const CACHE_NAME = "mealembra-shell-v1";
const APP_SHELL = [
    "/",
    "/index.html",
    "/style.css",
    "/app.js",
    "/manifest.webmanifest",
    "/assets/app-icon.svg"
];

self.addEventListener("install", (event) => {
    event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL)));
    self.skipWaiting();
});

self.addEventListener("push", (event) => {
    let message = {};
    try { message = event.data ? event.data.json() : {}; } catch { message = {}; }
    event.waitUntil(self.registration.showNotification(message.title || "MeAlembra", {
        body: message.body || "Tem um lembrete para si.",
        icon: "/assets/app-icon.svg",
        badge: "/assets/app-icon.svg",
        tag: message.tag || "mealembra-reminder",
        data: { url: message.url || "/" }
    }));
});

self.addEventListener("notificationclick", (event) => {
    event.notification.close();
    const target = new URL(event.notification.data?.url || "/", self.location.origin).href;
    event.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
        const existing = windows.find((client) => client.url === target && "focus" in client);
        return existing ? existing.focus() : clients.openWindow(target);
    }));
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys().then((keys) => Promise.all(
            keys.filter((key) => key.startsWith("mealembra-shell-") && key !== CACHE_NAME)
                .map((key) => caches.delete(key))
        ))
    );
    self.clients.claim();
});

self.addEventListener("fetch", (event) => {
    const request = event.request;
    const url = new URL(request.url);
    if (request.method !== "GET" || url.origin !== self.location.origin) return;

    const isAppShell = APP_SHELL.includes(url.pathname);
    if (!isAppShell) return; // Never cache private reminder or note data.

    if (request.mode === "navigate") {
        event.respondWith(fetch(request).catch(() => caches.match("/")));
    } else {
        event.respondWith(caches.match(request).then((cached) => cached || fetch(request)));
    }
});
