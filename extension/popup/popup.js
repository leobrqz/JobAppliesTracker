// Popup controller for JobAppliesTracker.
// Orchestrates: capture -> review -> save, then apply (resume link, form fill,
// mark applied) and settings.

"use strict";

(function () {
  var API = JAT_API;

  // ---------------------------------------------------------------- dom refs
  function $(id) {
    return document.getElementById(id);
  }

  var views = {
    capture: $("view-capture"),
    apply: $("view-apply"),
    settings: $("view-settings"),
  };

  var state = {
    tab: null,
    platforms: [],
    resumes: [],
    profile: null,
    capture: null, // last extracted job
    savedApp: null, // application context for the current tab
    enterApplyFromCapture: false,
  };

  // ---------------------------------------------------------------- helpers

  function toast(message, isError) {
    var el = $("toast");
    el.textContent = message;
    el.classList.toggle("err", !!isError);
    clearTimeout(toast._t);
    toast._t = setTimeout(function () {
      el.textContent = "";
    }, 3500);
  }

  function setStatus(kind) {
    var el = $("status");
    el.classList.remove("ok", "bad");
    if (kind === "ok") el.classList.add("ok");
    else if (kind === "bad") el.classList.add("bad");
    el.title = kind === "ok" ? "Connected" : kind === "bad" ? "Not connected" : "Unknown";
  }

  function today() {
    var d = new Date();
    var m = String(d.getMonth() + 1).padStart(2, "0");
    var day = String(d.getDate()).padStart(2, "0");
    return d.getFullYear() + "-" + m + "-" + day;
  }

  function normalizeUrl(url) {
    try {
      var u = new URL(url);
      u.hash = "";
      return u.toString();
    } catch (e) {
      return url;
    }
  }

  function isWebPage(url) {
    try {
      var u = new URL(url);
      return u.protocol === "http:" || u.protocol === "https:";
    } catch (e) {
      return false;
    }
  }

  function setBusy(btn, busy, label) {
    if (busy) {
      btn.dataset.label = btn.textContent;
      btn.disabled = true;
      btn.innerHTML = '<span class="spin"></span>' + label;
    } else {
      btn.disabled = false;
      btn.textContent = btn.dataset.label || btn.textContent;
    }
  }

  function switchView(name) {
    Object.keys(views).forEach(function (key) {
      views[key].classList.toggle("is-active", key === name);
    });
    document.querySelectorAll(".tab").forEach(function (tab) {
      var active = tab.getAttribute("data-view") === name;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
    });
    if (name === "apply") loadApplyView();
    if (name === "capture") loadCaptureView();
    if (name === "settings") loadSettingsView();
  }

  // ---------------------------------------------------------------- content

  async function injectContent(tabId) {
    try {
      await chrome.scripting.executeScript({ target: { tabId: tabId }, files: ["content/content.js"] });
      return true;
    } catch (e) {
      return false;
    }
  }

  async function sendContent(message) {
    if (!state.tab) throw new Error("No active tab.");
    if (!isWebPage(state.tab.url)) {
      throw new Error("This page cannot be read by the extension (not a normal web page).");
    }
    var ok = await injectContent(state.tab.id);
    if (!ok) throw new Error("This page cannot be accessed by the extension.");
    try {
      var res = await chrome.tabs.sendMessage(state.tab.id, message);
      if (chrome.runtime.lastError) throw new Error(chrome.runtime.lastError.message);
      return res;
    } catch (e) {
      throw new Error("Could not talk to the page. Reload it and try again.");
    }
  }

  // ---------------------------------------------------------------- settings

  async function loadSettingsView() {
    var s = await API.getSettings();
    $("s-origin").value = s.origin || API.DEFAULT_ORIGIN;
    $("s-token").value = s.token || "";
  }

  async function saveSettings() {
    var origin = $("s-origin").value.trim();
    var token = $("s-token").value.trim();
    var finalOrigin = origin || API.DEFAULT_ORIGIN;
    try {
      await API.saveSettings({ origin: finalOrigin, token: token });
      toast("Settings saved.");
      checkConnection();
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function testConnection() {
    var origin = $("s-origin").value.trim() || API.DEFAULT_ORIGIN;
    var token = $("s-token").value.trim();
    try {
      await API.saveSettings({ origin: origin, token: token });
      var result = await checkConnection(true);
      toast(result.ok ? "Connected to " + result.label + "." : result.error, !result.ok);
    } catch (e) {
      setStatus("bad");
      toast(e.message, true);
    }
  }

  async function checkConnection(force) {
    var btn = $("btn-test");
    try {
      var settings = await API.getSettings();
      if (!settings.origin || !API.isLoopbackOrigin(settings.origin)) {
        setStatus("bad");
        return { ok: false, error: "Set a local API URL first." };
      }
      var res = await API.health();
      var data = res.data || {};
      setStatus("ok");
      return {
        ok: true,
        label: data.version ? "JobAppliesTracker " + data.version : "JobAppliesTracker",
        authenticated: data.authenticated !== false,
      };
    } catch (e) {
      setStatus("bad");
      return { ok: false, error: e.message };
    }
  }

  // ---------------------------------------------------------------- capture

  async function loadCaptureView() {
    var info = $("capture-tab-info");
    if (!state.tab) return;
    if (!isWebPage(state.tab.url)) {
      info.textContent = "Open a job posting page to capture it.";
      $("btn-capture").disabled = true;
    } else {
      info.textContent = "Page: " + (state.tab.url || "");
      $("btn-capture").disabled = false;
    }
  }

  async function ensurePlatforms() {
    if (state.platforms.length) return;
    try {
      var res = await API.listPlatforms();
      state.platforms = res.data || [];
    } catch (e) {
      state.platforms = [];
    }
    renderPlatforms();
  }

  function renderPlatforms() {
    var sel = $("f-platform");
    sel.innerHTML = "";
    var platforms = state.platforms;
    var direct = platforms.find(function (p) {
      return p && p.name && p.name.toLowerCase() === "direct";
    });
    var ordered = platforms.slice();
    if (direct) {
      ordered = [direct].concat(platforms.filter(function (p) {
        return p.id !== direct.id;
      }));
    }
    ordered.forEach(function (p) {
      var opt = document.createElement("option");
      opt.value = String(p.id);
      opt.textContent = p.name;
      sel.appendChild(opt);
    });
    if (!ordered.length) {
      var opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "Add a platform in JAT";
      sel.appendChild(opt);
    }
  }

  function pickPlatformId(name) {
    if (!name) return null;
    var target = name.trim().toLowerCase();
    var match = state.platforms.find(function (p) {
      return p && p.name && p.name.trim().toLowerCase() === target;
    });
    if (match) return match.id;
    var direct = state.platforms.find(function (p) {
      return p && p.name && p.name.toLowerCase() === "direct";
    });
    if (direct) return direct.id;
    return state.platforms.length ? state.platforms[0].id : null;
  }

  async function handleCapture() {
    var btn = $("btn-capture");
    setBusy(btn, true, "Reading…");
    try {
      await ensurePlatforms();
      var result = await sendContent({ type: "capture" });
      if (!result || result.error) throw new Error((result && result.error) || "Nothing was extracted.");
      state.capture = result;
      fillCaptureForm(result);
      renderDuplicates(result);
      $("capture-start").classList.add("hidden");
      $("capture-form").classList.remove("hidden");
      $("match-box").classList.remove("hidden");
      $("match-box").querySelector("#btn-match").disabled = false;
      clearMatchResult();
      if (result.warnings && result.warnings.length) {
        toast(result.warnings[0], true);
      }
    } catch (e) {
      toast(e.message, true);
    } finally {
      setBusy(btn, false);
    }
  }

  function fillCaptureForm(r) {
    $("f-title").value = r.job_title || "";
    $("f-company").value = r.company || "";
    $("f-location").value = r.location || "";
    $("f-workmode").value = r.work_mode || "";
    $("f-contract").value = r.contract_type || "";
    $("f-seniority").value = r.seniority || "";
    $("f-salary").value = r.salary != null && r.salary !== "" ? String(r.salary) : "";
    $("f-currency").value = r.salary_currency || "";
    $("f-payperiod").value = r.pay_period || "";
    $("f-status").value = "saved";
    $("f-date").value = today();
    $("f-description").value = r.description || "";
    var platformId = pickPlatformId(r.platform_name);
    if (platformId != null) $("f-platform").value = String(platformId);
  }

  async function renderDuplicates(r) {
    var box = $("dup-box");
    box.classList.add("hidden");
    var criteria = {};
    if (r.url) criteria.url = r.url;
    if (r.company) criteria.company = r.company;
    if (r.job_title) criteria.job_title = r.job_title;
    if (!criteria.url && !(criteria.company && criteria.job_title)) return;
    try {
      var res = await API.checkDuplicates(criteria);
      var dups = res.data || [];
      if (!dups.length) return;
      box.innerHTML = "";
      var h = document.createElement("h3");
      h.textContent = "Possible duplicate" + (dups.length > 1 ? "s" : "");
      box.appendChild(h);
      var ul = document.createElement("ul");
      dups.forEach(function (d) {
        var li = document.createElement("li");
        li.textContent = "#" + d.application_id + " " + d.job_title + (d.company ? " · " + d.company : "");
        ul.appendChild(li);
      });
      box.appendChild(ul);
      var label = document.createElement("label");
      var cb = document.createElement("input");
      cb.type = "checkbox";
      cb.id = "dup-confirm";
      label.appendChild(cb);
      label.appendChild(document.createTextNode(" I reviewed these and want to save anyway"));
      box.appendChild(label);
      box.classList.remove("hidden");
    } catch (e) {
      // duplicates are advisory; never block saving on this
    }
  }

  function clearMatchResult() {
    var box = $("match-box");
    var existing = box.querySelector(".match__result");
    if (existing) existing.remove();
    var btn = box.querySelector("#btn-match");
    btn.dataset.label = "Check profile fit";
    btn.textContent = "Check profile fit";
    btn.disabled = false;
  }

  async function handleMatch() {
    var btn = $("btn-match");
    var r = state.capture;
    if (!r) return;
    setBusy(btn, true, "Checking…");
    clearMatchResult();
    try {
      var res = await API.match({
        url: r.url,
        job_title: $("f-title").value,
        company: $("f-company").value,
        description: $("f-description").value,
      });
      renderMatchResult(res.data || {});
    } catch (e) {
      toast(e.message, true);
    } finally {
      setBusy(btn, false);
    }
  }

  function renderMatchResult(data) {
    var box = $("match-box");
    var existing = box.querySelector(".match__result");
    if (existing) existing.remove();
    var btn = $("btn-match");
    btn.dataset.label = "Refresh fit";
    btn.textContent = "Refresh fit";
    btn.disabled = false;

    var wrap = document.createElement("div");
    wrap.className = "match__result";
    var overall = Number.isFinite(Number(data.score))
      ? Math.max(0, Math.min(100, Math.round(Number(data.score))))
      : null;
    var head = document.createElement("div");
    head.className = "match__overall";
    if (overall == null) {
      head.textContent = "Compatibility unavailable";
    } else {
      var strong = document.createElement("strong");
      strong.textContent = overall + "%";
      head.appendChild(strong);
      head.appendChild(document.createTextNode(" profile fit"));
    }
    wrap.appendChild(head);

    var coverage = Number.isFinite(Number(data.coverage))
      ? Math.max(0, Math.min(100, Math.round(Number(data.coverage))))
      : overall;
    if (coverage != null) {
      var row = document.createElement("div");
      row.className = "match__dim";
      var label = document.createElement("span");
      label.textContent = "Requirement coverage";
      var bar = document.createElement("div");
      bar.className = "bar";
      bar.setAttribute("role", "img");
      bar.setAttribute("aria-label", coverage + "% coverage");
      var fill = document.createElement("i");
      fill.style.width = coverage + "%";
      bar.appendChild(fill);
      var num = document.createElement("span");
      num.className = "num";
      num.textContent = coverage + "%";
      row.appendChild(label);
      row.appendChild(bar);
      row.appendChild(num);
      wrap.appendChild(row);
    }

    var source = document.createElement("p");
    source.className = "match__source";
    source.textContent = data.source === "resume" ? "Based on the selected resume" : "Based on your profile";
    wrap.appendChild(source);

    if (data.summary) {
      var summary = document.createElement("p");
      summary.className = "match__summary";
      summary.textContent = data.summary;
      wrap.appendChild(summary);
    }
    [
      { title: "Matched requirements", values: data.matched || [], kind: "matched" },
      { title: "Missing evidence", values: data.missing || [], kind: "missing" },
    ].forEach(function (group) {
      if (!Array.isArray(group.values) || !group.values.length) return;
      var section = document.createElement("section");
      section.className = "match__terms match__terms--" + group.kind;
      var title = document.createElement("h3");
      title.textContent = group.title;
      section.appendChild(title);
      var ul = document.createElement("ul");
      group.values.forEach(function (value) {
        var li = document.createElement("li");
        li.textContent = String(value);
        ul.appendChild(li);
      });
      section.appendChild(ul);
      wrap.appendChild(section);
    });

    box.insertBefore(wrap, box.querySelector("#btn-match"));
  }

  async function handleSave() {
    var title = $("f-title").value.trim();
    var platformId = $("f-platform").value;
    if (!title) {
      toast("Job title is required.", true);
      return;
    }
    if (platformId === "" || platformId == null) {
      toast("Choose a platform (add one in JobAppliesTracker if empty).", true);
      return;
    }
    var salary = $("f-salary").value.trim();
    var currency = $("f-currency").value.trim().toUpperCase();
    var payPeriod = $("f-payperiod").value;
    if (salary && (!currency || !payPeriod)) {
      toast("Salary needs a currency and a pay period.", true);
      return;
    }
    var dupBox = $("dup-box");
    var dupVisible = !dupBox.classList.contains("hidden");
    var confirmed = $("dup-confirm") ? $("dup-confirm").checked : false;
    if (dupVisible && !confirmed) {
      toast("Review the possible duplicates and confirm first.", true);
      return;
    }

    var payload = {
      platform_id: Number(platformId),
      job_title: title,
      company: $("f-company").value.trim() || undefined,
      work_mode: $("f-workmode").value || undefined,
      contract_type: $("f-contract").value.trim() || undefined,
      seniority: $("f-seniority").value.trim() || undefined,
      application_url: (state.capture && state.capture.url) || state.tab.url,
      job_description: $("f-description").value.trim() || undefined,
      current_stage: "application",
      status: $("f-status").value || "saved",
      applied_at: $("f-date").value || today(),
    };
    if (salary) {
      payload.salary = salary;
      payload.salary_currency = currency;
      payload.pay_period = payPeriod;
    }

    var btn = $("btn-save");
    setBusy(btn, true, "Saving…");
    try {
      var res = await API.createApplication(payload);
      var app = res.data;
      var company = app.company || $("f-company").value.trim() || "";
      state.savedApp = {
        url: app.application_url || state.tab.url,
        id: app.id,
        job_title: app.job_title,
        company: company,
        status: app.status,
        resume_id: app.resume_id,
      };
      persistLastApp(state.savedApp);
      toast("Job saved.");
      state.enterApplyFromCapture = true;
      switchView("apply");
    } catch (e) {
      toast(e.message, true);
    } finally {
      setBusy(btn, false);
    }
  }

  // ---------------------------------------------------------------- apply

  function persistLastApp(app) {
    chrome.storage.local.set({ lastApp: app });
  }

  async function loadStoredAppForTab() {
    var storage = await chrome.storage.local.get({ lastApp: null });
    var last = storage.lastApp;
    if (last && state.tab && isWebPage(state.tab.url)) {
      if (normalizeUrl(last.url) === normalizeUrl(state.tab.url)) {
        // Refresh status from the narrow duplicates endpoint. The extension
        // deliberately cannot read full application records.
        try {
          var current = await findAppByUrl();
          if (current) last = Object.assign({}, last, current, { resume_id: last.resume_id || null });
        } catch (e) {
          // keep the stored copy if the app isn't reachable yet
        }
        return last;
      }
    }
    return null;
  }

  async function findAppByUrl() {
    if (!state.tab || !isWebPage(state.tab.url)) return null;
    try {
      var res = await API.checkDuplicates({ url: state.tab.url });
      var dups = res.data || [];
      if (dups.length) {
        var d = dups[0];
        return { id: d.application_id, job_title: d.job_title, company: d.company || "", status: d.status, resume_id: null, url: state.tab.url };
      }
    } catch (e) {}
    return null;
  }

  async function loadApplyView() {
    var app = state.savedApp;
    if (!app) app = await loadStoredAppForTab();
    if (!app) app = await findAppByUrl();

    if (!app) {
      $("apply-empty").classList.remove("hidden");
      $("apply-card").classList.add("hidden");
      return;
    }
    state.savedApp = app;
    $("apply-empty").classList.add("hidden");
    $("apply-card").classList.remove("hidden");
    $("a-title").textContent = app.job_title || "Untitled application";
    $("a-company").textContent = app.company ? app.company : "Unknown company";
    var pill = $("a-status");
    pill.textContent = app.status || "saved";
    pill.classList.toggle("active", app.status === "active" || app.status === "in_progress");
    $("btn-attach").disabled = !app.resume_id;

    $("mark-confirm").classList.add("hidden");
    $("btn-mark").classList.remove("hidden");

    await loadResumes(app.resume_id);
  }

  async function loadResumes(selectedId) {
    try {
      var res = await API.listResumes();
      state.resumes = res.data || [];
    } catch (e) {
      state.resumes = [];
    }
    var sel = $("a-resume");
    sel.innerHTML = "";
    var none = document.createElement("option");
    none.value = "";
    none.textContent = "None linked";
    sel.appendChild(none);
    state.resumes.forEach(function (r) {
      var opt = document.createElement("option");
      opt.value = String(r.id);
      opt.textContent = r.name;
      sel.appendChild(opt);
    });
    if (selectedId != null) sel.value = String(selectedId);
  }

  async function handleLinkResume() {
    var app = state.savedApp;
    if (!app) return;
    var value = $("a-resume").value;
    var resumeId = value ? Number(value) : null;
    try {
      var res = await API.updateApplication(app.id, { resume_id: resumeId });
      state.savedApp.resume_id = res.data.resume_id;
      persistLastApp(state.savedApp);
      $("btn-attach").disabled = !state.savedApp.resume_id;
      toast(resumeId == null ? "Resume unlinked." : "Resume linked to this application.");
    } catch (e) {
      toast(e.message, true);
    }
  }

  function blobAsDataUrl(blob) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(reader.result); };
      reader.onerror = function () { reject(new Error("Could not prepare the resume for this page.")); };
      reader.readAsDataURL(blob);
    });
  }

  async function handleAttachResume() {
    var btn = $("btn-attach");
    var app = state.savedApp;
    if (!app || !app.resume_id) {
      toast("Link a saved resume first.", true);
      return;
    }
    if (!state.tab || !isWebPage(state.tab.url)) {
      toast("Open the application page before attaching a resume.", true);
      return;
    }
    setBusy(btn, true, "Attaching…");
    try {
      var linkedResume = state.resumes.find(function (item) { return Number(item.id) === Number(app.resume_id); });
      var resume = await API.downloadResume(app.resume_id, linkedResume && linkedResume.name);
      var dataUrl = await blobAsDataUrl(resume.blob);
      await injectContent(state.tab.id);
      var result = await sendContent({
        type: "attachResume",
        resume: { filename: resume.filename, mime: resume.mime, size: resume.size, dataUrl: dataUrl },
      });
      if (!result || !result.ok) throw new Error((result && result.error) || "Could not attach the resume.");
      toast("Resume attached. The page may upload it after selection; the form was not submitted.");
    } catch (e) {
      toast(e.message, true);
    } finally {
      setBusy(btn, false);
    }
  }

  function handleMarkApplied() {
    $("btn-mark").classList.add("hidden");
    $("mark-confirm").classList.remove("hidden");
  }

  function handleMarkCancel() {
    $("mark-confirm").classList.add("hidden");
    $("btn-mark").classList.remove("hidden");
  }

  async function handleMarkYes() {
    var app = state.savedApp;
    if (!app) return;
    var btn = $("btn-mark-yes");
    setBusy(btn, true, "Marking…");
    try {
      var res = await API.updateApplication(app.id, {
        status: "active",
        applied_at: today(),
      });
      state.savedApp.status = res.data.status;
      persistLastApp(state.savedApp);
      toast("Marked as applied.");
      $("mark-confirm").classList.add("hidden");
      $("btn-mark").classList.remove("hidden");
      loadApplyView();
    } catch (e) {
      toast(e.message, true);
      handleMarkCancel();
    } finally {
      setBusy(btn, false);
    }
  }

  async function loadProfile() {
    if (state.profile) return state.profile;
    var contacts = [];
    var summary = null;
    try {
      var pd = await API.listProfileData();
      contacts = (pd.data || []).map(function (e) {
        return { label: e.label, value: e.value, type: e.type };
      });
    } catch (e) {}
    try {
      var ab = await API.getAboutMe();
      summary = ab.data && ab.data.description;
    } catch (e) {}
    state.profile = { contacts: contacts, summary: summary };
    return state.profile;
  }

  async function handleFillForm() {
    var btn = $("btn-fill");
    setBusy(btn, true, "Preparing…");
    try {
      var profile = await loadProfile();
      await injectContent(state.tab.id);
      await sendContent({ type: "openPanel", profile: profile });
      toast("Panel opened on the page.");
      // close the popup so the user can reach the page
      setTimeout(function () {
        window.close();
      }, 250);
    } catch (e) {
      toast(e.message, true);
    } finally {
      setBusy(btn, false);
    }
  }

  // ---------------------------------------------------------------- wiring

  document.querySelectorAll(".tab").forEach(function (tab) {
    tab.addEventListener("click", function () {
      switchView(tab.getAttribute("data-view"));
    });
  });

  $("btn-capture").addEventListener("click", handleCapture);
  $("btn-back").addEventListener("click", function () {
    $("capture-start").classList.remove("hidden");
    $("capture-form").classList.add("hidden");
  });
  $("btn-save").addEventListener("click", handleSave);
  $("btn-match").addEventListener("click", handleMatch);

  $("a-resume").addEventListener("change", handleLinkResume);
  $("btn-fill").addEventListener("click", handleFillForm);
  $("btn-attach").addEventListener("click", handleAttachResume);
  $("btn-mark").addEventListener("click", handleMarkApplied);
  $("btn-mark-cancel").addEventListener("click", handleMarkCancel);
  $("btn-mark-yes").addEventListener("click", handleMarkYes);

  $("btn-save-settings").addEventListener("click", saveSettings);
  $("btn-test").addEventListener("click", testConnection);

  async function init() {
    var tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    state.tab = tabs[0] || null;
    loadCaptureView();
    checkConnection();
  }

  init();
})();
