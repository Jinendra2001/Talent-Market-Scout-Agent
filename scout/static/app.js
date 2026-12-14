import {add, renderBrief, renderPlan, releaseDownloads} from "./brief.js?v=roles1";

const el = id => document.getElementById(id);
const samples = new Map();
let config = null;
let loading = false;
let loadingSamples = true;
let busy = false;
let pending = null;
let latest = null;
let rendered = null;
let questionId = "";
let planThread = "";

function stored(key) {
  try { return JSON.parse(sessionStorage.getItem("scout-" + key)); }
  catch { return null; }
}

function store(key, value) {
  try {
    if (value) sessionStorage.setItem("scout-" + key, JSON.stringify(value));
    else sessionStorage.removeItem("scout-" + key);
  } catch { /* The active tab can still use its in-memory result. */ }
}

function status(message, error = false) {
  const box = el("status");
  box.setAttribute("role", error ? "alert" : "status");
  box.toggleAttribute("data-busy", busy && !error);
  box.textContent = message;
}

async function api(path, body) {
  const options = body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {};
  const response = await fetch(path, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "The request could not be completed. Please try again.");
  }
  return response.json();
}

function readDraft() {
  return {role: el("request").value.trim(), location: el("location").value.trim(),
          criteria: el("criteria").value.trim(), source: el("source").value};
}

function restoreDraft(draft) {
  if (!draft) return;
  el("request").value = draft.role || "";
  el("location").value = draft.location || "";
  el("criteria").value = draft.criteria || "";
  el("criteria-disclosure").open = Boolean(draft.criteria);
  if (Array.from(el("source").options).some(option => option.value === draft.source)) el("source").value = draft.source;
}

function hiringRequest(draft) {
  return [[draft.role, draft.location].filter(Boolean).join(", "), draft.criteria].filter(Boolean).join("\n");
}

function sourceHint() {
  const municipal = el("source").value === "nyc";
  const location = el("location").value.trim();
  const elsewhere = location && !/\b(nyc|new york|bronx|brooklyn|manhattan|queens|staten island)\b/i.test(location);
  el("scope").textContent = municipal
    ? (elsewhere ? "This source covers New York City government jobs only." : "External job postings from New York City agencies.")
    : "Public job postings in the selected market.";
  el("switch-source").hidden = !(config?.adzuna && municipal && elsewhere);
}

function renderQuestions() {
  const holder = el("questions");
  holder.replaceChildren();
  const original = pending.draft && hiringRequest(pending.draft);
  el("request-context").hidden = !original;
  el("request-summary").textContent = original || "";
  if (pending.role_choices?.length) {
    const group = add(holder, "fieldset", undefined, "role-options");
    add(group, "legend", "Select one or more roles.");
    const selected = pending.selectedRoles ?? pending.role_choices.slice(0, 1);
    for (const title of pending.role_choices) {
      const label = add(group, "label");
      const input = add(label, "input");
      input.type = "checkbox";
      input.value = title;
      input.checked = selected.includes(title);
      add(label, "span", title);
    }
    const all = add(group, "button", "Select all roles", "inline-action");
    all.type = "button";
    all.onclick = () => {
      for (const input of group.querySelectorAll("input")) input.checked = true;
      el("clarify").oninput();
    };
    return;
  }
  pending.questions.forEach((question, index) => {
    const field = add(holder, "div", undefined, "follow-up");
    const label = add(field, "label", question, pending.questions.length === 1 ? "visually-hidden" : "");
    const input = add(field, "textarea");
    label.htmlFor = input.id = "reply-" + index;
    input.name = "reply";
    input.rows = 2;
    input.required = true;
    input.maxLength = 1200;
    input.value = pending.replies?.[index] || "";
  });
}

function renderRequest() {
  const live = config?.live;
  const planned = live && pending?.status === "planned";
  const clarifying = live && pending && !planned;
  const offline = config && !live;
  const panel = el("research");
  el("desk").toggleAttribute("data-focused", Boolean(clarifying || planned));
  el("search").hidden = !live || Boolean(pending);
  el("clarify").hidden = !clarifying;
  el("plan-view").hidden = !planned;
  el("plan-actions").hidden = !planned || busy;
  el("offline-link").hidden = !offline;
  el("request-fields").disabled = busy;
  el("answer-fields").disabled = busy;
  const intro = el("intro");
  intro.hidden = Boolean(clarifying || planned);
  intro.textContent = offline ? "Live searches are unavailable on this host. Open a completed brief to inspect its findings and sources."
    : "See who’s hiring, what jobs pay and which skills employers ask for.";
  const heading = el("form-title");
  if (clarifying) {
    panel.dataset.stage = "clarify";
    heading.textContent = pending.questions.length === 1 ? pending.questions[0] : "A few questions about the role";
    if (questionId !== pending.interrupt_id) renderQuestions();
  } else if (planned) {
    panel.dataset.stage = "plan";
    heading.textContent = "Search plan";
    if (planThread !== pending.thread) {
      el("plan-view").replaceChildren();
      renderPlan(el("plan-view"), pending.search_plan);
    }
  } else {
    panel.dataset.stage = "request";
    heading.textContent = offline ? "Explore saved research" : "Research a hiring market";
  }
  questionId = clarifying ? pending.interrupt_id : "";
  planThread = planned ? pending.thread : "";
}

function savePending(next) {
  pending = next;
  store("pending", next);
  renderRequest();
}

function libraryRow(parent, result, href, kind) {
  const notes = result.brief.run_notes;
  const link = add(parent, "a", undefined, "sample-row");
  link.href = href;
  add(link, "strong", notes.resolved_scope.role);
  const count = notes.postings_analysed + (notes.postings_analysed === 1 ? " posting" : " postings");
  add(link, "span", notes.resolved_scope.location, "sample-place");
  add(link, "span", count, "sample-count");
  add(link, "span", kind, "sample-kind");
  add(link, "span", "→", "sample-arrow").setAttribute("aria-hidden", "true");
}

function renderLibrary() {
  const list = el("samples");
  list.replaceChildren();
  if (latest) libraryRow(list, latest, "#latest", "Your last run");
  for (const [name, result] of samples) {
    const clarified = result.brief.run_notes.exchanges.length > 0;
    libraryRow(list, result, "#sample/" + name, clarified ? "Clarified search" : "Direct search");
  }
  if (!list.children.length) {
    add(list, "p", loadingSamples ? "Loading saved briefs…" : "No saved briefs are available.", "field-hint");
  }
}

function route(focus = false) {
  const hash = window.location.hash;
  const sample = hash.startsWith("#sample/");
  const reader = hash === "#latest" || sample;
  el("desk").hidden = reader;
  el("desk").toggleAttribute("data-library", hash === "#library");
  el("reader").hidden = !reader;
  const inLibrary = hash === "#library" || sample;
  for (const [id, active] of [["desk-link", !inLibrary], ["library-link", inLibrary]]) {
    if (active) el(id).setAttribute("aria-current", "page");
    else el(id).removeAttribute("aria-current");
  }
  if (reader) {
    const result = sample ? samples.get(hash.slice(8)) : latest;
    if (result && rendered !== result) {
      rendered = result;
      renderBrief(el("report"), result);
      document.title = result.brief.run_notes.resolved_scope.role + " · Talent Market Scout";
    } else if (!result) {
      releaseDownloads();
      rendered = null;
      el("report").replaceChildren();
      add(el("report"), "p", sample && loadingSamples ? "Opening saved brief…" : "This brief is unavailable. Return to the research desk to choose a brief or start a search.", "reader-meta");
      document.title = "Market brief · Talent Market Scout";
    }
    if (focus) {
      window.scrollTo(0, 0);
      el("brief-title")?.focus({preventScroll: true});
    }
    return;
  }
  if (rendered) {
    releaseDownloads();
    el("report").replaceChildren();
    rendered = null;
  }
  document.title = "Research desk · Talent Market Scout";
  if (focus) {
    const target = hash === "#library" ? el("library-title") : el("form-title");
    target.focus({preventScroll: true});
    if (hash === "#library") el("library").scrollIntoView({block: "start"});
    else window.scrollTo(0, 0);
  }
}

async function loadSamples() {
  loadingSamples = true;
  el("retry-samples").hidden = true;
  el("sample-status").textContent = "";
  const missing = config.samples.filter(name => !samples.has(name));
  const results = await Promise.allSettled(missing.map(name => api("/api/samples/" + name)));
  results.forEach((result, index) => {
    if (result.status === "fulfilled") samples.set(missing[index], result.value);
  });
  loadingSamples = false;
  renderLibrary();
  route();
  if (results.some(result => result.status === "rejected")) {
    el("sample-status").textContent = "Some saved briefs could not be loaded.";
    el("retry-samples").hidden = false;
  }
}

async function run(path, body, draft) {
  if (busy || !config?.live) return;
  busy = true;
  renderRequest();
  status(pending?.status === "planned" ? "Searching postings and preparing your brief…" : "Checking your request and preparing a search plan…");
  try {
    let result = pending?.status === "planned" ? pending : await api(path + "?preview_plan=true", body);
    if (result.status === "planned") {
      savePending({...result, draft});
      status("Searching postings and preparing your brief…");
      result = await api("/api/runs/" + result.thread + "/execute", {});
    }
    if (result.status === "needs_input") {
      savePending({...result, draft, replies: []});
      status("");
    } else if (result.status === "error") {
      savePending(null);
      status(result.message, true);
    } else if (result.status === "complete") {
      savePending(null);
      latest = result;
      store("latest", latest);
      renderLibrary();
      status("Research complete. Your brief is in Saved briefs.");
      if (!el("desk").hidden && location.hash !== "#library") location.hash = "latest";
    }
  } catch (error) {
    status(error.message, true);
  } finally {
    busy = false;
    el("status").removeAttribute("data-busy");
    renderRequest();
    if (!el("desk").hidden && pending && pending.status !== "planned" && !el("clarify").hidden) {
      el("questions").querySelector("textarea, input")?.focus();
    }
  }
}

function editRequest() {
  restoreDraft(pending?.draft);
  savePending(null);
  sourceHint();
  status("");
  el("request").focus();
}

el("search").oninput = () => { store("draft", readDraft()); sourceHint(); };
el("source").onchange = () => { store("draft", readDraft()); sourceHint(); };
el("switch-source").onclick = () => {
  el("source").value = "adzuna";
  el("source").onchange();
  el("source").focus();
};
el("search").onsubmit = event => {
  event.preventDefault();
  const draft = readDraft();
  const request = hiringRequest(draft);
  if (!draft.role || request.length > 1200) {
    status(!draft.role ? "Enter a role to search for." : "Keep the whole hiring request within 1,200 characters.", true);
    el("request").focus();
    return;
  }
  if (location.hash === "#library") history.replaceState(null, "", "#research");
  route();
  store("draft", draft);
  run("/api/runs", {request, source: draft.source}, draft);
};
el("clarify").oninput = () => {
  if (!pending) return;
  if (pending.role_choices?.length) {
    pending.selectedRoles = Array.from(el("questions").querySelectorAll("input:checked"), input => input.value);
  } else {
    pending.replies = Array.from(el("questions").querySelectorAll("textarea"), input => input.value);
  }
  store("pending", pending);
};
el("clarify").onsubmit = event => {
  event.preventDefault();
  if (!pending) return;
  const picking = Boolean(pending.role_choices?.length);
  const fields = Array.from(el("questions").querySelectorAll(picking ? "input:checked" : "textarea"));
  if (picking && !fields.length) {
    status("Choose at least one role to continue.", true);
    el("questions").querySelector("input").focus();
    return;
  }
  const blank = fields.find(input => !input.value.trim());
  const answer = fields.map(input => input.value.trim()).join("\n");
  if (blank || answer.length > 1200) {
    status(blank ? "Answer each question to continue." : "Keep the combined answers within 1,200 characters.", true);
    (blank || fields[fields.length - 1]).focus();
    return;
  }
  if (location.hash === "#library") history.replaceState(null, "", "#research");
  route();
  run("/api/runs/" + pending.thread + "/resume", {answer, interrupt_id: pending.interrupt_id}, pending.draft);
};
el("reset").onclick = editRequest;
el("edit-plan").onclick = editRequest;
el("retry-plan").onclick = () => { if (pending?.status === "planned") run(null, null, pending.draft); };
el("retry-samples").onclick = loadSamples;
el("retry-load").onclick = init;
window.addEventListener("hashchange", () => route(true));
document.querySelector(".skip-link").onclick = event => {
  event.preventDefault();
  el("main").focus();
};

async function init() {
  if (loading) return;
  loading = true;
  el("retry-load").hidden = true;
  try {
    config = await api("/api/config");
    if (config.adzuna) {
      const option = add(el("source"), "option", "Adzuna");
      option.value = "adzuna";
    }
    const saved = stored("pending");
    if (saved?.thread && (saved.status === "planned" ? saved.search_plan?.attempts?.length : saved.interrupt_id && saved.questions?.length)) pending = saved;
    const lastRun = stored("latest");
    if (lastRun?.brief?.run_notes && lastRun.markdown) latest = lastRun;
    restoreDraft(pending?.draft || stored("draft"));
    sourceHint();
    renderRequest();
    status("");
    renderLibrary();
    route();
    if (config.live && pending?.status === "planned") run(null, null, pending.draft);
    await loadSamples();
  } catch (error) {
    status(error.message, true);
    el("retry-load").hidden = false;
    el("sample-status").textContent = "The research desk could not connect to the service.";
  } finally {
    loading = false;
  }
}
init();
