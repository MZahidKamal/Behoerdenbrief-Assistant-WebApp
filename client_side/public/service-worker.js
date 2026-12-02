// Service worker of the Behördenbrief Assistant (MEMORY D-149). It only
// shows push notifications and opens the app on a click. No fetch handler
// and no cache: it never sees or stores an API request (API_DESIGN §1.3).

// Shown when a push message has no valid title and body. Generic text
// only: lock screens can be seen by others (PRD N-04, SECURITY §14a).
const FALLBACK_NOTIFICATION_TITLE = "Behördenbrief Assistant";
const FALLBACK_NOTIFICATION_BODY =
  "A deadline for one of your letters is coming up.";
const NOTIFICATION_ICON_PATH = "/icons/icon-192.png";
const DEFAULT_OPEN_PATH = "/";

// A new version takes over at once, without waiting for all app tabs to
// close. This is safe, because the worker keeps no cache that could mix
// old and new files.
self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

// Turns a URL from a push message into a path of this app, with query and
// hash. Another site ("https://example.com", "//example.com") or a URL
// that cannot be read gives "/".
function getSameOriginPath(url) {
  if (typeof url !== "string" || url === "") {
    return DEFAULT_OPEN_PATH;
  }

  // A relative path is read against our own origin; a full URL keeps its
  // own origin, so the check below catches other sites.
  let parsedUrl;
  try {
    parsedUrl = new URL(url, self.location.origin);
  } catch {
    return DEFAULT_OPEN_PATH;
  }
  if (parsedUrl.origin !== self.location.origin) {
    return DEFAULT_OPEN_PATH;
  }
  return parsedUrl.pathname + parsedUrl.search + parsedUrl.hash;
}

// Reads the JSON push message { title, body, url }. Title and body are
// used only as a pair; if one is missing or empty, both fallback texts
// are used, so a notification never mixes two languages.
function readPushMessage(pushData) {
  // Data that is missing, not JSON, or not an object counts as empty.
  let parsedMessage = null;
  if (pushData) {
    try {
      parsedMessage = pushData.json();
    } catch {
      parsedMessage = null;
    }
  }
  const isObject =
    parsedMessage !== null &&
    typeof parsedMessage === "object" &&
    !Array.isArray(parsedMessage);
  const message = isObject ? parsedMessage : {};

  const hasValidTexts =
    typeof message.title === "string" &&
    message.title.trim() !== "" &&
    typeof message.body === "string" &&
    message.body.trim() !== "";
  return {
    title: hasValidTexts ? message.title : FALLBACK_NOTIFICATION_TITLE,
    body: hasValidTexts ? message.body : FALLBACK_NOTIFICATION_BODY,
    openPath: getSameOriginPath(message.url),
  };
}

// Every push shows a notification. The browser requires this
// (userVisibleOnly), so even an empty or broken message shows the
// fallback text.
self.addEventListener("push", (event) => {
  const pushMessage = readPushMessage(event.data);
  event.waitUntil(
    self.registration.showNotification(pushMessage.title, {
      body: pushMessage.body,
      icon: NOTIFICATION_ICON_PATH,
      data: { openPath: pushMessage.openPath },
    }),
  );
});

// Brings the app to the front: focuses an open app window if there is
// one, otherwise opens a new window at the given path.
async function focusOrOpenAppWindow(openPath) {
  const appWindows = await self.clients.matchAll({
    type: "window",
    includeUncontrolled: true,
  });
  if (appWindows.length > 0) {
    return appWindows[0].focus();
  }
  return self.clients.openWindow(openPath);
}

// The path is checked again here, because notification data could come
// from an older version of this worker.
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const openPath = getSameOriginPath(event.notification.data?.openPath);
  event.waitUntil(focusOrOpenAppWindow(openPath));
});
