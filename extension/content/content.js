// JobAppliesTracker content script.
// Injected on demand into the active job page. Responsibilities:
//   1. capture  — extract job details from JSON-LD + DOM + the user's selection
//   2. scan     — find safe, fillable form fields (never passwords/sensitive data)
//   3. panel    — a small floating panel to pick profile values and fill fields
//      one-by-one or all at once, plus explicitly attach a CV file to the page.

"use strict";

(function () {
  if (window.__jatLoaded) return;
  window.__jatLoaded = true;

  // ---------------------------------------------------------------- helpers

  function lower(s) {
    return s == null ? "" : String(s).toLowerCase();
  }

  function cleanWhitespace(s) {
    if (s == null) return "";
    return String(s).replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
  }

  function stripTags(html) {
    if (html == null) return "";
    return cleanWhitespace(decodeEntities(String(html).replace(/<[^>]*>/g, " ")));
  }

  function decodeEntities(s) {
    var named = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };
    return String(s == null ? "" : s).replace(/&(#x[0-9a-f]+|#[0-9]+|amp|lt|gt|quot|apos|nbsp);/gi, function (entity, value) {
      var lowerValue = value.toLowerCase();
      if (named[lowerValue] != null) return named[lowerValue];
      var codePoint = lowerValue.indexOf("#x") === 0
        ? parseInt(lowerValue.slice(2), 16)
        : parseInt(lowerValue.slice(1), 10);
      if (!Number.isFinite(codePoint) || codePoint < 0 || codePoint > 0x10ffff || (codePoint >= 0xd800 && codePoint <= 0xdfff)) return entity;
      return String.fromCodePoint(codePoint);
    });
  }

  function clone(obj) {
    return obj == null ? obj : JSON.parse(JSON.stringify(obj));
  }

  // ---------------------------------------------------------------- capture

  function typeOf(node) {
    var t = node && node["@type"];
    if (!t) return "";
    var arr = Array.isArray(t) ? t : [t];
    return arr
      .map(function (x) {
        return lower(x);
      })
      .join(" ");
  }

  function parseJsonLdJob() {
    var scripts = document.querySelectorAll('script[type="application/ld+json"]');
    for (var i = 0; i < scripts.length; i++) {
      var text = scripts[i].textContent;
      if (!text) continue;
      var data;
      try {
        data = JSON.parse(text);
      } catch (e) {
        continue;
      }
      var roots = Array.isArray(data) ? data : [data];
      for (var r = 0; r < roots.length; r++) {
        var root = roots[r];
        if (!root) continue;
        var nodes = [];
        if (root["@graph"]) nodes = Array.isArray(root["@graph"]) ? root["@graph"] : [root["@graph"]];
        else nodes = [root];
        for (var n = 0; n < nodes.length; n++) {
          var node = nodes[n];
          if (typeOf(node).indexOf("jobposting") >= 0) return node;
        }
      }
    }
    return null;
  }

  function orgName(value) {
    if (value == null) return null;
    if (typeof value === "string") return cleanWhitespace(value) || null;
    if (value.name) return cleanWhitespace(value.name) || null;
    return null;
  }

  function locationString(jobLocation) {
    if (jobLocation == null) return null;
    if (typeof jobLocation === "string") return cleanWhitespace(jobLocation) || null;
    if (Array.isArray(jobLocation)) jobLocation = jobLocation[0];
    if (!jobLocation || typeof jobLocation !== "object") return null;
    if (jobLocation.name) return cleanWhitespace(jobLocation.name) || null;
    var a = jobLocation.address;
    if (a && typeof a === "object") {
      var parts = [];
      if (a.addressLocality) parts.push(a.addressLocality);
      if (a.addressRegion) parts.push(a.addressRegion);
      if (a.addressCountry && typeof a.addressCountry === "string") parts.push(a.addressCountry);
      else if (a.addressCountry && a.addressCountry.name) parts.push(a.addressCountry.name);
      if (parts.length) return parts.join(", ");
    }
    return null;
  }

  function humanizeEmploymentType(value) {
    var v = lower(value);
    var map = {
      full_time: "Full-time",
      fulltime: "Full-time",
      "full-time": "Full-time",
      part_time: "Part-time",
      parttime: "Part-time",
      "part-time": "Part-time",
      contractor: "Contract",
      contract: "Contract",
      temporary: "Temporary",
      temp: "Temporary",
      internship: "Internship",
      intern: "Internship",
      volunteer: "Volunteer",
    };
    return map[v] || null;
  }

  function workModeFromNode(node) {
    // jobLocationType may be a single string or an array.
    var raw = node.jobLocationType;
    var types = (raw == null ? [] : Array.isArray(raw) ? raw : [raw]).map(lower);
    var remote = types.indexOf("telecommute") >= 0;
    var onsite = types.some(function (t) {
      return /onsite|on-site|office/.test(t);
    });
    if (remote && onsite) return "hybrid";
    if (remote) return "remote";
    if (onsite) return "onsite";
    if (node.workRemote != null) {
      if (node.workRemote === true || lower(node.workRemote) === "true") return "remote";
      if (node.workRemote === false || lower(node.workRemote) === "false") return "onsite";
    }
    if (typeof node.workRemote === "string") {
      var w = lower(node.workRemote);
      if (w.indexOf("hybrid") >= 0) return "hybrid";
      if (w.indexOf("remote") >= 0) return "remote";
      if (w.indexOf("onsite") >= 0 || w.indexOf("on-site") >= 0) return "onsite";
    }
    return null;
  }

  function salaryFromNode(node) {
    var s = node.baseSalary || node.base_salary;
    if (!s || typeof s !== "object") return null;
    var currency = s.currency || "USD";
    var value = s.value;
    if (value == null) value = s.minValue;
    if (value == null) return null;
    if (value && typeof value === "object") value = value.value != null ? value.value : value.minValue;
    var num = typeof value === "number" ? value : parseFloat(String(value).replace(/[^0-9.\-]/g, ""));
    if (isNaN(num)) return null;
    var period = null;
    var per = lower(s.value && s.value.unitText ? s.value.unitText : s.unitText);
    if (per) {
      if (per.indexOf("hour") >= 0) period = "hourly";
      else if (per.indexOf("month") >= 0) period = "monthly";
      else if (per.indexOf("year") >= 0 || per.indexOf("annual") >= 0) period = "annual";
    }
    return {
      salary: Number(num.toFixed(2)),
      currency: cleanWhitespace(currency).toUpperCase() || "USD",
      payPeriod: period,
    };
  }

  function metaContent(selector) {
    var el = document.querySelector(selector);
    return el ? cleanWhitespace(el.getAttribute("content")) || null : null;
  }

  // A coarse mapping of host -> known job platform name. The popup resolves the
  // name to a platform id via /api/job-platforms/.
  function detectPlatformName() {
    var host = location.hostname.toLowerCase().replace(/^www\./, "");
    var map = {
      "linkedin.com": "LinkedIn",
      "indeed.com": "Indeed",
      "glassdoor.com": "Glassdoor",
      "wellfound.com": "Wellfound",
      "angel.co": "Wellfound",
      "greenhouse.io": "Greenhouse",
      "lever.co": "Lever",
      "workable.com": "Workable",
      "bamboohr.com": "BambooHR",
      "smartrecruiters.com": "SmartRecruiters",
      "workday.com": "Workday",
      "myworkdayjobs.com": "Workday",
      "ashbyhq.com": "Ashby",
      "jobs.ashbyhq.com": "Ashby",
      "ziprecruiter.com": "ZipRecruiter",
      "gupy.io": "Gupy",
      "catho.com.br": "Catho",
      "vagas.com.br": "Vagas",
      "infojobs.com.br": "InfoJobs",
      "remote.com": "Remote",
    };
    return map[host] || null;
  }

  function extract() {
    var node = parseJsonLdJob();
    var selection = cleanWhitespace(window.getSelection ? window.getSelection().toString() : "");

    var result = {
      job_title: null,
      company: null,
      location: null,
      work_mode: null,
      contract_type: null,
      seniority: null,
      salary: null,
      salary_currency: null,
      pay_period: null,
      description: null,
      platform_name: detectPlatformName(),
      source: "dom",
      url: location.href,
    };

    if (node) {
      result.source = "json-ld";
      result.job_title = cleanWhitespace(node.title || node.name) || null;
      result.company = orgName(node.hiringOrganization) || orgName(node.hiring_organization);
      result.location = locationString(node.jobLocation || node.job_location);
      result.work_mode = workModeFromNode(node);
      var et = node.employmentType;
      result.contract_type = humanizeEmploymentType(Array.isArray(et) ? et[0] : et);
      var sa = salaryFromNode(node);
      if (sa) {
        result.salary = sa.salary;
        result.salary_currency = sa.currency;
        result.pay_period = sa.payPeriod;
      }
      result.description = stripTags(node.description) || null;
      if (node.experienceRequirements && typeof node.experienceRequirements === "string") {
        result.seniority = cleanWhitespace(node.experienceRequirements) || null;
      }
    }

    // DOM fallbacks for anything still missing.
    if (!result.job_title) {
      var h1 = document.querySelector("h1");
      result.job_title = h1 ? cleanWhitespace(h1.textContent) : null;
    }
    if (!result.job_title) result.job_title = metaContent('meta[property="og:title"]');
    if (!result.company) result.company = metaContent('meta[property="og:site_name"]');
    if (!result.description) {
      result.description =
        metaContent('meta[property="og:description"]') || metaContent('meta[name="description"]');
    }

    // The user's current selection, when present, is treated as their chosen
    // description (e.g. they highlighted the real job text).
    if (selection && selection.length >= 40 && !looksLikeAddress(selection)) {
      result.description = selection;
    }

    result.job_title = cleanWhitespace(result.job_title) || null;
    result.company = cleanWhitespace(result.company) || null;
    result.location = cleanWhitespace(result.location) || null;
    result.description = result.description ? cleanWhitespace(result.description) : null;

    if (!result.job_title && !result.company && !result.description) {
      result.warnings = [
        "No structured job data was found on this page. Fill the fields manually or select the job text first.",
      ];
    } else {
      result.warnings = [];
    }

    return result;
  }

  function looksLikeAddress(s) {
    return /^\s*(https?:\/\/|www\.)/i.test(s) || s.length > 5000;
  }

  // ------------------------------------------------------- form field scan

  var SENSITIVE = /password|passwd|pwd|credit|cc\.?num|ccv|cvv|cvc|card|ssn|social.?security|secret|token|otp|one.?time|captcha|account|bank|routing|iban|govern|passport|driver|licen[cs]e|username|user.?id|login|pin/i;

  function labelText(el) {
    var parts = [];
    ["aria-label", "data-label", "placeholder", "id", "name", "title"].forEach(function (attr) {
      var v = el.getAttribute && el.getAttribute(attr);
      if (v && !/^\d+$/.test(v)) parts.push(v);
    });
    if (el.labels && el.labels.length) {
      for (var i = 0; i < el.labels.length; i++) {
        var t = el.labels[i].textContent;
        if (t) parts.push(t);
      }
    }
    return cleanWhitespace(parts.join(" "));
  }

  function inferKind(el) {
    var ac = lower(el.getAttribute && el.getAttribute("autocomplete"));
    if (ac) {
      if (/cc-|username|new-password|current-password|one-time-code/.test(ac)) return "sensitive";
      if (ac === "name" || /given-name|family-name|additional-name|full-name/.test(ac)) return "name";
      if (ac === "email") return "email";
      if (ac === "tel" || ac === "tel-national" || ac === "tel-local") return "phone";
      if (ac === "url") return "website";
      if (/street-address|address-line|address-level|country|postal-code/.test(ac)) return "location";
      if (ac === "organization" || ac === "organization-title" || ac === "job-title") return "other";
    }

    var type = lower(el.type || el.getAttribute("type"));
    if (type === "email") return "email";
    if (type === "tel") return "phone";
    if (type === "url") return "website";

    var label = labelText(el).toLowerCase();
    if (!label) return "other";
    if (SENSITIVE.test(label)) return "sensitive";

    if (/linkedin/.test(label)) return "linkedin";
    if (/github/.test(label)) return "github";
    if (/(full|first|last|given|family)[\s\-_]*name|\bname\b|\bnome\b/.test(label)) return "name";
    if (/e[\- ]?mail|email/.test(label)) return "email";
    if (/phone|mobile|telephone|telefone|celular|whatsapp/.test(label)) return "phone";
    if (/website|portfolio|\bsite\b|\burl\b|home.?page|site.?web/.test(label)) return "website";
    if (/headline/.test(label)) return "headline";
    if (/location|city|town|address|postal|zip|country|state|region|localiza|cidade/.test(label)) return "location";
    if (
      el.tagName === "TEXTAREA" &&
      /summary|about|cover|message|additional|bio|note|objective|introduction|profile/.test(label)
    )
      return "summary";

    return "other";
  }

  function isFillable(el) {
    if (!el || typeof el.tagName !== "string") return false;
    var tag = el.tagName;
    if (tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT") return false;
    if (el.disabled || el.readOnly) return false;
    var type = lower(el.getAttribute && el.getAttribute("type"));
    if (type === "hidden" || type === "submit" || type === "button" || type === "image" || type === "reset" || type === "file")
      return false;
    var style = window.getComputedStyle(el);
    if (!style || style.display === "none" || style.visibility === "hidden") return false;
    return true;
  }

  function scanFields() {
    var fields = [];
    var els = document.querySelectorAll("input, textarea, select");
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      if (!isFillable(el)) continue;
      var kind = inferKind(el);
      if (kind !== "name" && kind !== "email" && kind !== "phone" && kind !== "location" &&
          kind !== "website" && kind !== "linkedin" && kind !== "github" &&
          kind !== "headline" && kind !== "summary") {
        continue;
      }
      fields.push({
        key: i, // index in live collection — captured at scan time for exact targeting
        kind: kind,
        label: labelText(el) || el.name || kind,
        tag: el.tagName,
        placeholder: cleanWhitespace(el.getAttribute && el.getAttribute("placeholder")),
      });
    }
    // Re-key by a stable numeric id we can re-resolve later.
    fields.forEach(function (f) {
      var el = els[f.key];
      if (el) el.setAttribute("data-jat-key", String(f.key));
    });
    return fields;
  }

  function elementForKey(key) {
    var byAttr = document.querySelector('[data-jat-key="' + key + '"]');
    if (byAttr) return byAttr;
    var els = document.querySelectorAll("input, textarea, select");
    return els[key] || null;
  }

  function setNativeValue(el, value) {
    var proto;
    if (el.tagName === "SELECT") proto = HTMLSelectElement.prototype;
    else if (el.tagName === "TEXTAREA") proto = HTMLTextAreaElement.prototype;
    else proto = HTMLInputElement.prototype;
    var desc = Object.getOwnPropertyDescriptor(proto, "value");
    if (desc && desc.set) desc.set.call(el, value);
    else el.value = value;
  }

  function setSelectValue(el, value) {
    var target = cleanWhitespace(value).toLowerCase();
    var options = el.options;
    var best = -1;
    for (var i = 0; i < options.length; i++) {
      var text = cleanWhitespace(options[i].textContent).toLowerCase();
      var val = lower(options[i].value);
      if (text === target || val === target) { best = i; break; }
      if (best === -1 && text && (text.indexOf(target) >= 0 || target.indexOf(text) >= 0)) best = i;
    }
    if (best >= 0) {
      el.selectedIndex = best;
      return true;
    }
    return false;
  }

  function applyValue(el, value) {
    if (el.tagName === "SELECT") {
      if (!setSelectValue(el, value)) return false;
    } else {
      setNativeValue(el, value == null ? "" : String(value));
    }
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    // React-friendly: also poke the value tracker if present.
    try {
      var tracker = el._valueTracker;
      if (tracker) tracker.setValue("");
    } catch (e) {}
    return true;
  }

  // ------------------------------------------------------- profile values

  function findContact(contacts, matcher) {
    for (var i = 0; i < contacts.length; i++) {
      if (matcher(contacts[i].label, contacts[i].value, contacts[i].type)) return contacts[i].value;
    }
    return null;
  }

  function resolveProfile(profile) {
    var contacts = (profile && profile.contacts) || [];
    var out = {
      name: findContact(contacts, function (label, value, type) {
        return /(full|first|last|given|family)?[\s\-_]*name|\bnome\b/.test(label.toLowerCase());
      }),
      email: findContact(contacts, function (label, value, type) {
        return /e[\- ]?mail|email/.test(label.toLowerCase()) || lower(type) === "email";
      }),
      phone: findContact(contacts, function (label, value, type) {
        return /phone|mobile|telefone|celular/.test(label.toLowerCase());
      }),
      linkedin: findContact(contacts, function (label, value, type) {
        return /linkedin/.test(label.toLowerCase());
      }),
      github: findContact(contacts, function (label, value, type) {
        return /github/.test(label.toLowerCase());
      }),
      website: findContact(contacts, function (label, value, type) {
        return /portfolio|website|site|url/.test(label.toLowerCase());
      }),
      headline: findContact(contacts, function (label, value, type) {
        return /headline|title/.test(label.toLowerCase());
      }),
      location: findContact(contacts, function (label, value, type) {
        return /location|city|address/.test(label.toLowerCase());
      }),
      summary: (profile && profile.summary) || null,
      custom: contacts,
    };
    return out;
  }

  function bestValueFor(kind, resolved) {
    switch (kind) {
      case "name": return resolved.name;
      case "email": return resolved.email;
      case "phone": return resolved.phone;
      case "linkedin": return resolved.linkedin;
      case "github": return resolved.github;
      case "website": return resolved.website || resolved.linkedin;
      case "headline": return resolved.headline;
      case "location": return resolved.location;
      case "summary": return resolved.summary;
      default: return null;
    }
  }

  // ------------------------------------------------------- file attach

  function findResumeFileInput() {
    var inputs = Array.prototype.slice.call(document.querySelectorAll('input[type="file"]'));
    var scored = inputs
      .map(function (el) {
        var label = labelText(el).toLowerCase();
        var hint = [label, el.accept || "", (el.id || "") + " " + (el.name || "")].join(" ").toLowerCase();
        var score = 0;
        if (/resume|cv|curric|currícul|vita/.test(hint)) score += 2;
        if (label) score += 1;
        return { el: el, score: score };
      })
      .filter(function (x) {
        return isVisible(x.el);
      })
      .sort(function (a, b) {
        return b.score - a.score;
      });
    return scored.length ? scored[0].el : null;
  }

  function isVisible(el) {
    if (!el) return false;
    var style = window.getComputedStyle(el);
    if (!style || style.display === "none" || style.visibility === "hidden") return false;
    return true;
  }

  function attachFile(file) {
    var input = findResumeFileInput();
    if (!input) return { ok: false, error: "No file upload field for a resume/CV was found on this page." };
    try {
      var dt = new DataTransfer();
      dt.items.add(file);
      input.files = dt.files;
      input.dispatchEvent(new Event("change", { bubbles: true }));
      input.dispatchEvent(new Event("input", { bubbles: true }));
      return { ok: true, name: file.name, size: file.size };
    } catch (e) {
      return { ok: false, error: "Could not attach the file: " + (e && e.message ? e.message : e) };
    }
  }

  function attachLinkedResume(resume) {
    if (!resume || typeof resume.dataUrl !== "string" || resume.size > 10 * 1024 * 1024) {
      return { ok: false, error: "The selected resume is missing or larger than 10 MB." };
    }
    var data = /^data:([^;,]+)?;base64,([A-Za-z0-9+/=]+)$/.exec(resume.dataUrl);
    if (!data) return { ok: false, error: "The resume download could not be read safely." };
    var filename = String(resume.filename || "resume.pdf").split(/[\\/]/).pop().replace(/[\u0000-\u001f]/g, "").slice(0, 150);
    var extension = /\.([a-z0-9]{1,8})$/i.exec(filename);
    if (!extension || !/^(pdf|doc|docx|odt|txt|rtf)$/i.test(extension[1])) {
      return { ok: false, error: "This resume file type cannot be attached from the extension." };
    }
    try {
      var binary = atob(data[2]);
      if (!binary.length || binary.length > 10 * 1024 * 1024) {
        return { ok: false, error: "The selected resume is empty or larger than 10 MB." };
      }
      var bytes = new Uint8Array(binary.length);
      for (var i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
      var file = new File([bytes], filename, { type: data[1] || resume.mime || "application/octet-stream" });
      return attachFile(file);
    } catch (_error) {
      return { ok: false, error: "This browser could not prepare the resume file." };
    }
  }

  // ------------------------------------------------------- floating panel

  var PANEL = null;
  var PANEL_STATE = { profile: null, resolved: null, fields: [], applied: {} };

  var CSS = [
    ":host{all:initial}",
    ".jat{position:fixed;top:16px;right:16px;z-index:2147483647;width:340px;max-width:calc(100vw - 24px);max-height:min(78vh,640px);display:flex;flex-direction:column;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-size:13px;line-height:1.45;color:#1f2937;background:#ffffff;border:1px solid #e5e7eb;border-radius:14px;box-shadow:0 12px 40px rgba(15,23,42,.22);overflow:hidden}",
    ".jat *{box-sizing:border-box}",
    ".jat__head{display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid #eef2f6;background:#f8fafc}",
    ".jat__dot{width:10px;height:10px;border-radius:50%;background:#14b8a6;flex:none}",
    ".jat__title{flex:1;font-weight:650;font-size:13.5px;color:#0f172a}",
    ".jat__close{border:none;background:transparent;cursor:pointer;font-size:18px;line-height:1;color:#94a3b8;padding:2px 6px;border-radius:6px}",
    ".jat__close:hover{color:#0f172a;background:#e2e8f0}",
    ".jat__body{padding:12px 14px;overflow:auto;display:flex;flex-direction:column;gap:10px}",
    ".jat__hint{font-size:12px;color:#64748b;margin:0}",
    ".jat__row{padding:9px 10px;border:1px solid #eef2f6;border-radius:10px;background:#fff;display:flex;flex-direction:column;gap:7px}",
    ".jat__lbl{font-weight:600;font-size:12px;color:#334155;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
    ".jat__lbl small{font-weight:400;color:#94a3b8;margin-left:6px}",
    ".jat__ctrls{display:flex;gap:6px;align-items:center}",
    ".jat__select{flex:1;min-width:0;font:inherit;font-size:12.5px;color:#0f172a;border:1px solid #d8dee6;border-radius:8px;padding:6px 8px;background:#fff}",
    ".jat__btn{font:inherit;font-size:12.5px;font-weight:600;border:none;cursor:pointer;border-radius:8px;padding:6px 10px;color:#fff;background:#0f766e;white-space:nowrap}",
    ".jat__btn:hover{background:#115e59}",
    ".jat__btn--ghost{background:#f1f5f9;color:#334155}",
    ".jat__btn--ghost:hover{background:#e2e8f0}",
    ".jat__fillall{width:100%;padding:9px;font-size:13px}",
    ".jat__attach{display:flex;gap:6px;align-items:center}",
    ".jat__status{font-size:12px;color:#0f766e;min-height:16px}",
    ".jat__status--err{color:#b91c1c}",
    ".jat__empty{font-size:12.5px;color:#94a3b8;text-align:center;padding:14px 4px}",
    "@media (prefers-color-scheme: dark){.jat{color:#e2e8f0;background:#0b1220;border-color:#1e293b;box-shadow:0 12px 40px rgba(0,0,0,.5)}.jat__head{background:#111a2b;border-color:#1e293b}.jat__title{color:#f1f5f9}.jat__hint{color:#94a3b8}.jat__row{border-color:#1e293b;background:#111a2b}.jat__lbl{color:#cbd5e1}.jat__lbl small{color:#64748b}.jat__select{color:#e2e8f0;border-color:#334155;background:#0b1220}.jat__btn{background:#14b8a6;color:#06251f}.jat__btn:hover{background:#2dd4bf}.jat__btn--ghost{background:#1e293b;color:#cbd5e1}.jat__btn--ghost:hover{background:#334155}.jat__status{color:#5eead4}.jat__status--err{color:#fca5a5}}",
  ].join("\n");

  function humanKind(kind) {
    return { name: "Name", email: "Email", phone: "Phone", linkedin: "LinkedIn", github: "GitHub", website: "Website", headline: "Headline", summary: "Summary", location: "Location" }[kind] || kind;
  }

  function optionValues(kind, resolved) {
    var best = bestValueFor(kind, resolved);
    var values = [];
    if (best) values.push(best);
    // Add other candidate values from the profile.
    var candidates = [resolved.name, resolved.email, resolved.phone, resolved.linkedin, resolved.github, resolved.website, resolved.headline, resolved.location, resolved.summary];
    var seen = {};
    if (best) seen[best] = true;
    candidates.forEach(function (v) {
      if (v && !seen[v]) { seen[v] = true; values.push(v); }
    });
    return values;
  }

  function setStatus(msg, isErr) {
    var el = PANEL && PANEL.shadowRoot && PANEL.shadowRoot.querySelector(".jat__status");
    if (!el) return;
    el.textContent = msg || "";
    el.classList.toggle("jat__status--err", !!isErr);
  }

  function refreshPanel() {
    if (!PANEL) return;
    var body = PANEL.shadowRoot.querySelector(".jat__body");
    var html = "";
    if (!PANEL_STATE.fields.length) {
      html = '<div class="jat__empty">No safe, fillable fields were detected on this page.</div>';
    } else {
      html = '<p class="jat__hint">Pick a value for each field, then fill it. Password and sensitive fields are never touched.</p>';
      PANEL_STATE.fields.forEach(function (f, idx) {
        var options = optionValues(f.kind, PANEL_STATE.resolved);
        var best = bestValueFor(f.kind, PANEL_STATE.resolved);
        var opts = '<option value="">— leave empty —</option>';
        options.forEach(function (v) {
          var selected = v === PANEL_STATE.applied[f.key] || (PANEL_STATE.applied[f.key] == null && v === best) ? " selected" : "";
          opts += '<option value="' + escapeAttr(v) + '"' + selected + ">" + escapeHtml(truncate(v, 60)) + "</option>";
        });
        html +=
          '<div class="jat__row" data-idx="' + idx + '">' +
          '<div class="jat__lbl">' + escapeHtml(truncate(f.label, 42)) + '<small>' + humanKind(f.kind) + "</small></div>" +
          '<div class="jat__ctrls"><select class="jat__select">' + opts + "</select>" +
          '<button class="jat__btn jat__fill" data-idx="' + idx + '">Fill</button></div></div>';
      });
      html += '<button class="jat__btn jat__fillall">Fill all selected fields</button>';
    }
    html +=
      '<div class="jat__attach"><button class="jat__btn jat__btn--ghost jat__attachbtn">Attach CV…</button>' +
      '<input class="jat__file" type="file" accept=".pdf,.doc,.docx,.odt,.txt,.rtf,.png,.jpg,.jpeg" hidden></div>';
    html += '<div class="jat__status" role="status"></div>';
    body.innerHTML = html;

    // wire events
    var root = PANEL.shadowRoot;
    root.querySelectorAll(".jat__fill").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var idx = Number(btn.getAttribute("data-idx"));
        var row = body.querySelector('.jat__row[data-idx="' + idx + '"]');
        var select = row.querySelector(".jat__select");
        var f = PANEL_STATE.fields[idx];
        var el = elementForKey(f.key);
        if (!el) { setStatus("Field was removed from the page.", true); return; }
        if (!select.value) { setStatus("Choose a value first.", true); return; }
        if (applyValue(el, select.value)) {
          PANEL_STATE.applied[f.key] = select.value;
          setStatus("Filled " + truncate(f.label, 30) + ".");
        } else {
          setStatus("Could not fill " + truncate(f.label, 30) + ".", true);
        }
      });
    });
    var fillAll = root.querySelector(".jat__fillall");
    if (fillAll) {
      fillAll.addEventListener("click", function () {
        var count = 0;
        body.querySelectorAll(".jat__row").forEach(function (row) {
          var idx = Number(row.getAttribute("data-idx"));
          var select = row.querySelector(".jat__select");
          var f = PANEL_STATE.fields[idx];
          if (!select.value) return;
          var el = elementForKey(f.key);
          if (el && applyValue(el, select.value)) { PANEL_STATE.applied[f.key] = select.value; count++; }
        });
        setStatus(count ? "Filled " + count + " field" + (count > 1 ? "s" : "") + "." : "Choose values first.", count === 0);
      });
    }
    var fileInput = root.querySelector(".jat__file");
    var attachBtn = root.querySelector(".jat__attachbtn");
    attachBtn.addEventListener("click", function () {
      fileInput.click();
    });
    fileInput.addEventListener("change", function () {
      var file = fileInput.files && fileInput.files[0];
      if (!file) return;
      var res = attachFile(file);
      setStatus(res.ok ? "Attached " + res.name + "." : res.error, !res.ok);
      fileInput.value = "";
    });
  }

  function openPanel(profile) {
    PANEL_STATE.profile = profile || {};
    PANEL_STATE.resolved = resolveProfile(PANEL_STATE.profile);
    PANEL_STATE.applied = {};
    PANEL_STATE.fields = scanFields();

    if (!PANEL) {
      var host = document.createElement("div");
      host.style.all = "initial";
      var shadow = host.attachShadow({ mode: "open" });
      var style = document.createElement("style");
      style.textContent = CSS;
      var box = document.createElement("div");
      box.className = "jat";
      box.innerHTML =
        '<div class="jat__head"><span class="jat__dot"></span>' +
        '<span class="jat__title">JobAppliesTracker</span>' +
        '<button class="jat__close" aria-label="Close" title="Close">&times;</button></div>' +
        '<div class="jat__body"></div>';
      shadow.appendChild(style);
      shadow.appendChild(box);
      PANEL = host;
      document.documentElement.appendChild(host);
      shadow.querySelector(".jat__close").addEventListener("click", function () {
        PANEL.remove();
        PANEL = null;
      });
    }
    // (re)render body contents
    refreshPanel();
    _scrollPanelIntoView();
    return { fields: clone(PANEL_STATE.fields) };
  }

  function _scrollPanelIntoView() {
    if (PANEL && PANEL.scrollIntoView && typeof PANEL.scrollIntoView === "function") {
      try { PANEL.scrollIntoView({ block: "nearest" }); } catch (e) {}
    }
  }

  function escapeHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function escapeAttr(s) {
    return escapeHtml(s);
  }
  function truncate(s, n) {
    s = String(s == null ? "" : s);
    return s.length > n ? s.slice(0, n - 1) + "\u2026" : s;
  }

  // ------------------------------------------------------- message bridge

  chrome.runtime.onMessage.addListener(function (message, sender, sendResponse) {
    if (!message || !message.type) return false;
    if (!sender || sender.id !== chrome.runtime.id) return false;
    try {
      switch (message.type) {
        case "ping":
          sendResponse({ ok: true });
          return false;
        case "capture":
          sendResponse(extract());
          return false;
        case "scan":
          sendResponse({ fields: scanFields() });
          return false;
        case "openPanel":
          sendResponse(openPanel(message.profile));
          return false;
        case "attachResume":
          sendResponse(attachLinkedResume(message.resume));
          return false;
        default:
          return false;
      }
    } catch (e) {
      sendResponse({ error: String(e && e.message ? e.message : e) });
      return false;
    }
  });
})();
