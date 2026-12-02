"use client";

import { useEffect } from "react";

/**
 * Registers the service worker (`public/service-worker.js`) once the page
 * has loaded, on every page and in every environment (MEMORY D-149). It
 * shows nothing.
 *
 * @returns Nothing; the component only starts the registration.
 */
export function ServiceWorkerRegistration() {
  useEffect(() => {
    // Old browsers, and HTTP pages other than localhost, have no service
    // workers. The app works without one; only push is not available.
    if (!("serviceWorker" in navigator)) {
      return;
    }

    // Scope "/" covers the whole app. updateViaCache "none" makes the
    // browser load the worker file from the network on every update
    // check, so a new version is found at once.
    navigator.serviceWorker
      .register("/service-worker.js", { scope: "/", updateViaCache: "none" })
      .catch(() => {
        // A failed registration only means push is not available; the
        // push settings (TASKS T-323) show that to the user.
      });
  }, []);

  return null;
}
