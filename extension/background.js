// Background service worker for JobAppliesTracker.
// Kept intentionally small: sets defaults on install and provides a reliable
// bridge for injecting the content script (the popup can do it directly too).

"use strict";

const DEFAULTS = {
  origin: "http://127.0.0.1:43822",
  token: "",
};

async function prepareTrustedStorage() {
  try {
    if (chrome.storage.local.setAccessLevel) {
      await chrome.storage.local.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
    }
  } catch (_error) {
    // The content script never reads storage; older browsers can still use it.
  }

  const [current, legacy] = await Promise.all([
    chrome.storage.local.get(["origin", "token"]),
    chrome.storage.sync.get(["origin", "token"]),
  ]);
  const next = {};
  if (current.origin == null) next.origin = legacy.origin || DEFAULTS.origin;
  if (current.token == null && legacy.token) next.token = legacy.token;
  if (Object.keys(next).length) await chrome.storage.local.set(next);
  // Pairing tokens must never remain in the browser's cloud-synced settings.
  await chrome.storage.sync.remove(["origin", "token"]);
}

chrome.runtime.onInstalled.addListener(() => {
  void prepareTrustedStorage();
});
chrome.runtime.onStartup.addListener(() => {
  void prepareTrustedStorage();
});

// The popup injects content/content.js itself with chrome.scripting; this
// handler is a fallback for callers that reach the worker first.
chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message && message.type === "background:injectContent") {
    const tabId = message.tabId;
    chrome.scripting
      .executeScript({ target: { tabId }, files: ["content/content.js"] })
      .then(() => sendResponse({ ok: true }))
      .catch((error) => sendResponse({ ok: false, error: String(error && error.message ? error.message : error) }));
    return true; // async response
  }
  return false;
});
