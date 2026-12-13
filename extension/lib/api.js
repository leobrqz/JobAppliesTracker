// Shared local API client for the JobAppliesTracker extension.
// Loaded by the trusted popup page. Strictly limits calls to a bare loopback
// origin so the bearer token can never be sent anywhere except the user's
// local API. Pairing data lives only in chrome.storage.local, and storage is
// restricted to trusted extension contexts (never page content scripts).

"use strict";

(function (global) {
  var DEFAULT_ORIGIN = "http://127.0.0.1:43822";
  var MAX_TOKEN_LENGTH = 512;
  var MAX_RESUME_BYTES = 10 * 1024 * 1024;
  var LOOPBACK_HOSTS = { "127.0.0.1": true, localhost: true, "::1": true };

  async function restrictStorage() {
    try {
      if (
        typeof chrome !== "undefined" &&
        chrome.storage &&
        chrome.storage.local &&
        chrome.storage.local.setAccessLevel
      ) {
        var pending = chrome.storage.local.setAccessLevel({
          accessLevel: "TRUSTED_CONTEXTS",
        });
        if (pending && typeof pending.then === "function") await pending;
      }
    } catch (e) {
      // Older browsers ignore setAccessLevel; the content script never uses
      // chrome.storage, so pairing data remains outside page contexts.
    }
  }

  var storageReady = restrictStorage();

  async function getSettings() {
    await storageReady;
    return chrome.storage.local.get({ origin: DEFAULT_ORIGIN, token: "" });
  }

  function normalizeHost(hostname) {
    if (!hostname) return "";
    var host = hostname.toLowerCase();
    if (host.length > 1 && host[0] === "[" && host[host.length - 1] === "]") {
      host = host.slice(1, -1);
    }
    return host;
  }

  // Returns a user-facing reason when the stored API origin is not a bare
  // loopback origin. Credentials, paths, queries, fragments and redirects are
  // all refused before any request is made.
  function originError(origin) {
    if (!origin || typeof origin !== "string") {
      return "Enter the local API URL, for example http://127.0.0.1:43822.";
    }
    var url;
    try {
      url = new URL(origin.trim());
    } catch (e) {
      return "Enter a valid local API URL, for example http://127.0.0.1:43822.";
    }
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return "The API URL must use http:// or https://.";
    }
    if (url.username || url.password) {
      return "Remove credentials from the API URL.";
    }
    if (url.pathname !== "/" || url.search || url.hash) {
      return "Use only the scheme, host and port — no path, query or fragment.";
    }
    if (!LOOPBACK_HOSTS[normalizeHost(url.hostname)]) {
      return "The API URL must be loopback: 127.0.0.1, localhost or ::1.";
    }
    return null;
  }

  function isLoopbackOrigin(origin) {
    return originError(origin) == null;
  }

  function normalizeError(status, body) {
    if (body && typeof body === "object") {
      if (typeof body.detail === "string") return body.detail;
      if (Array.isArray(body.detail)) {
        var messages = [];
        for (var i = 0; i < body.detail.length; i++) {
          var item = body.detail[i];
          if (item && typeof item.msg === "string") messages.push(item.msg);
        }
        if (messages.length) return messages.join("; ");
      }
      if (typeof body.message === "string") return body.message;
      if (typeof body.error === "string") return body.error;
    }
    return "Error " + status;
  }

  async function readError(res) {
    var body = null;
    try {
      body = await res.json();
    } catch (e) {
      try {
        var text = await res.text();
        if (text) body = { detail: text.slice(0, 500) };
      } catch (e2) {}
    }
    var err = new Error(normalizeError(res.status, body));
    err.status = res.status;
    return err;
  }

  async function authHeaders(settings, json) {
    var invalidOrigin = originError(settings.origin);
    if (invalidOrigin) {
      throw new Error(invalidOrigin);
    }
    if (
      typeof settings.token !== "string" ||
      !/^jat_ext_[A-Za-z0-9_-]{20,256}$/.test(settings.token)
    ) {
      throw new Error("Pair the extension first: add your token in Settings.");
    }
    var headers = { Accept: json ? "application/json" : "application/octet-stream" };
    headers.Authorization = "Bearer " + settings.token;
    if (json) headers["Content-Type"] = "application/json";
    return headers;
  }

  // path starts with "/api/..."; options.method/body.
  async function request(path, options) {
    options = options || {};
    var settings = await getSettings();
    var headers = await authHeaders(settings, options.body != null);
    if (typeof path !== "string" || !path.startsWith("/api/") || path.startsWith("//")) {
      throw new Error("This API path is not available to the extension.");
    }
    var target = new URL(path, settings.origin);
    if (target.origin !== new URL(settings.origin).origin || !target.pathname.startsWith("/api/")) {
      throw new Error("The API request must stay on the local JobAppliesTracker service.");
    }

    var body = options.body;
    if (body != null) body = JSON.stringify(body);

    var res;
    try {
      res = await fetch(target.href, {
        method: options.method || "GET",
        headers: headers,
        body: body,
        redirect: "error",
        credentials: "omit",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      });
    } catch (e) {
      throw new Error(
        "Could not reach " + settings.origin + ". Make sure JobAppliesTracker is running."
      );
    }

    if (res.status === 204) return { data: null, status: res.status };
    if (!res.ok) throw await readError(res);
    var data = null;
    try {
      data = await res.json();
    } catch (e) {
      data = null;
    }
    return { data: data, status: res.status };
  }

  function buildQuery(params) {
    var qs = new URLSearchParams();
    Object.keys(params || {}).forEach(function (key) {
      var value = params[key];
      if (value === undefined || value === null || value === "") return;
      qs.set(key, String(value));
    });
    var s = qs.toString();
    return s ? "?" + s : "";
  }

  async function saveSettings(values) {
    var origin = String((values && values.origin) || DEFAULT_ORIGIN).trim();
    var token = String((values && values.token) || "").trim();
    var error = originError(origin);
    if (error) throw new Error(error);
    if (!/^jat_ext_[A-Za-z0-9_-]{20,256}$/.test(token)) {
      throw new Error("Paste the pairing token from JobAppliesTracker Settings.");
    }
    if (token.length > MAX_TOKEN_LENGTH) {
      throw new Error("That token is too long. Generate a new pairing token.");
    }
    await storageReady;
    await chrome.storage.local.set({ origin: origin, token: token });
    return { origin: origin, token: token };
  }

  function filenameFromDisposition(value) {
    if (!value) return null;
    var star = /filename\*=(?:UTF-8'')?([^;]+)/i.exec(value);
    if (star && star[1]) {
      try {
        return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ""));
      } catch (e) {}
    }
    var quoted = /filename="([^"]*)"/i.exec(value);
    if (quoted && quoted[1]) return quoted[1];
    var plain = /filename=([^;]+)/i.exec(value);
    if (plain && plain[1]) return plain[1].trim().replace(/^"|"$/g, "");
    return null;
  }

  // Authenticated binary download for the application's linked resume.
  async function downloadResume(resumeId, fallbackName) {
    var id = Number(resumeId);
    if (!Number.isInteger(id) || id < 1) {
      throw new Error("Choose a saved resume first.");
    }
    var settings = await getSettings();
    var headers = await authHeaders(settings, false);
    var res;
    try {
      var target = new URL("/api/resumes/" + id + "/download", settings.origin);
      res = await fetch(target.href, {
        method: "GET",
        headers: headers,
        redirect: "error",
        credentials: "omit",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      });
    } catch (e) {
      throw new Error(
        "Could not download the resume from " + settings.origin + ". Check that the API is running."
      );
    }
    if (!res.ok) throw await readError(res);
    var blob = await res.blob();
    if (!blob.size) throw new Error("The resume file is empty.");
    if (blob.size > MAX_RESUME_BYTES) {
      throw new Error("Choose a resume file up to 10 MB.");
    }
    var filename =
      filenameFromDisposition(res.headers.get("content-disposition")) ||
      fallbackName ||
      "resume.pdf";
    return {
      blob: blob,
      filename: filename,
      mime: blob.type || "application/octet-stream",
      size: blob.size,
    };
  }

  var API = {
    DEFAULT_ORIGIN: DEFAULT_ORIGIN,
    MAX_RESUME_BYTES: MAX_RESUME_BYTES,
    request: request,
    originError: originError,
    isLoopbackOrigin: isLoopbackOrigin,
    getSettings: getSettings,
    saveSettings: saveSettings,
    downloadResume: downloadResume,

    // Extension endpoints require the pairing token. Health returns
    // { ok, paired, service } from backend/app/routes/extension.py.
    health: function () {
      return request("/api/extension/health");
    },

    // POST body: { description, resume_id? }. Response: score (0..100),
    // matched/missing terms, summary and source. This is read-only.
    match: function (payload) {
      return request("/api/extension/match", { method: "POST", body: payload });
    },

    listResumes: function () {
      return request("/api/resumes/?archived=false");
    },
    listPlatforms: function () {
      return request("/api/job-platforms/");
    },
    listProfileData: function () {
      return request("/api/profile-data/");
    },
    getAboutMe: function () {
      return request("/api/profile-about-me/");
    },
    listExperience: function () {
      return request("/api/profile-experience/");
    },
    listEducation: function () {
      return request("/api/profile-education/");
    },
    listSkills: function () {
      return request("/api/profile-skills/");
    },

    checkDuplicates: function (params) {
      return request("/api/job-capture/duplicates" + buildQuery(params));
    },
    createApplication: function (payload) {
      return request("/api/applications/", { method: "POST", body: payload });
    },
    updateApplication: function (id, payload) {
      return request("/api/applications/" + id, { method: "PATCH", body: payload });
    },
  };

  global.JAT_API = API;
})(typeof self !== "undefined" ? self : this);
