"use strict";
const el = (id) => document.getElementById(id);
const add = (parent, tag, text, className) => {
  const child = document.createElement(tag);
  if (text !== undefined) child.textContent = text;
  if (className) child.className = className;
  parent.appendChild(child);
  return child;
};
let pending = null;
let live = false;
let busy = false;
let downloads = [];
function status(text, error = false) {
  el("status").setAttribute("role", error ? "alert" : "status");
  el("status").textContent = text;
}
async function api(path, body) {
  const options = body ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)} : {};
  const response = await fetch(path, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "The request could not be completed.");
  }
  return response.json();
}
function showForms() {
  const clarifying = pending && pending.status !== "planned";
  el("search").hidden = !live || !!pending;
  el("clarify").hidden = !live || !clarifying;
  el("plan-actions").hidden = !live || pending?.status !== "planned" || busy;
  const single = clarifying && pending.questions.length === 1;
  el("form-title").textContent = clarifying && live ? (single ? pending.questions[0] : "A few questions") : "Hiring request";
  const questions = el("questions");
  questions.replaceChildren();
  if (!clarifying) return;
  const context = pending.draft ? hiringRequest(pending.draft) : "";
  el("request-context").hidden = !context;
  el("request-summary").textContent = context;
  pending.questions.forEach((question, index) => {
    const field = add(questions, "div", undefined, "follow-up");
    const label = add(field, "label", question, single ? "sr-only" : undefined);
    const reply = add(field, "textarea");
    label.htmlFor = reply.id = "reply-" + index;
    reply.name = "reply";
    reply.rows = 2;
    reply.maxLength = 1200;
    reply.required = true;
    reply.placeholder = "Your answer";
    reply.value = pending.replies?.[index] || "";
  });
}
function persistPending() {
  try {
    if (pending) sessionStorage.setItem("scout-pending", JSON.stringify(pending));
    else sessionStorage.removeItem("scout-pending");
  } catch { /* The active form still works when browser storage is unavailable. */ }
}
function savePending(value) {
  pending = value;
  persistPending();
  showForms();
}
function hiringRequest(draft) {
  return [[draft.role, draft.location].filter(Boolean).join(", "), draft.criteria].filter(Boolean).join("\n");
}
function readDraft() {
  return {role: el("request").value.trim(), location: el("location").value.trim(),
          criteria: el("criteria").value.trim(), source: el("source").value};
}
function sourceHint() {
  el("scope").textContent = el("source").value === "nyc"
    ? "City government roles across New York City." : "Public job postings in the selected market.";
}
function linkFile(section, label, value, name, type) {
  const url = URL.createObjectURL(new Blob([value],{type}));
  downloads.push(url);
  const a = add(section,"a",label,"download");
  a.href = url; a.download = name;
}
function showPlan(parent, plan) {
  const s = plan.scope;
  const source = plan.source === "nyc" ? "NYC municipal jobs" : "Adzuna";
  add(parent, "p", s.role + " · " + s.location + " · " + source);
  const filters = [s.seniority, s.work_mode !== "any" && s.work_mode, s.currency].filter(Boolean);
  if (filters.length) add(parent, "p", filters.join(" · "));
  add(parent, "p", "The target is " + plan.target + " postings. Each later search runs only if more are needed.");
  const steps = add(parent, "ol");
  for (const attempt of plan.attempts) {
    add(steps, "li", attempt.query + " · " + attempt.from_date + " to " + plan.as_of + " (" + attempt.days + " days)");
  }
}
function showBrief(result) {
  const b = result.brief, r = b.recommendations, n = b.run_notes, panel = el("report");
  downloads.forEach(x => URL.revokeObjectURL(x)); downloads=[];
  panel.replaceChildren();
  panel.dataset.rendered = "brief";
  add(panel,"p",(result.thread ? "Live run" : "Saved run") + " · " + n.source + " · " + n.as_of,"meta");
  add(panel,"h2",n.resolved_scope.role + " · " + n.resolved_scope.location);
  add(panel,"p",b.summary);
  const metrics = add(panel,"div",undefined,"metrics");
  for (const [label,value] of [["Relevant ads",n.postings_analysed],["Pay disclosure",b.pay.disclosure_percent === null ? "—" : b.pay.disclosure_percent+"%"],["Comparable salaries",b.pay.ids.length]]) {
    const m = add(metrics,"div",undefined,"metric"); add(m,"small",label); add(m,"strong",value);
  }
  add(panel,"h3","Recommendations"); add(panel,"p",r.title);
  const money = new Intl.NumberFormat(undefined,{maximumFractionDigits:0});
  add(panel,"p",r.salary_band ? r.currency + " " + r.salary_band.map(x=>money.format(x)).join("–") + " (" + r.period + "). " + r.salary_basis : r.salary_basis);
  add(panel,"p","Lead skills · " + (r.lead_skills.join(", ") || "Insufficient evidence"));
  add(panel,"h3","Hiring outlook"); add(panel,"p",b.outlook.label+" · "+b.outlook.basis+". "+b.outlook.reason);
  add(panel,"h3","Findings and posting evidence");
  for (const insight of b.insights) {
    const row = add(panel,"details"); const head=add(row,"summary",insight.finding+" ");
    add(head,"span",insight.confidence+" · "+insight.supporting_count+"/"+insight.denominator,"tag");
    const list = add(row,"ul");
    for (const id of insight.evidence_ids) {
      const src = b.sources[id], li = add(list,"li");
      const url = new URL(src.url || location.href,location.href);
      if (["https:","http:"].includes(url.protocol) && src.url) {
        const a = add(li,"a",src.title+" · "+src.employer); a.href=url.href; a.target="_blank"; a.rel="noopener noreferrer";
      } else li.textContent = src.title+" · "+src.employer;
    }
    if (!insight.evidence_ids.length) add(row,"p","No supporting postings.");
  }
  const notes=add(panel,"details"); add(notes,"summary","Run notes and search history"); const notesList=add(notes,"ul");
  if (n.search_plan) {
    const original = document.createElement("div");
    notes.insertBefore(original, notesList);
    add(original, "h3", "Search plan");
    showPlan(original, n.search_plan);
  }
  n.exchanges.forEach(x=>add(notesList,"li",x.questions.join(" ")+" — "+x.answer));
  n.rounds.forEach(x=>add(notesList,"li",x.query+" · "+x.days+" days · "+x.added+" new relevant ads"));
  n.assumptions.forEach(x=>add(notesList,"li",x));
  const files=add(panel,"div",undefined,"actions");
  linkFile(files,"Download JSON",JSON.stringify(b,null,2),"brief.json","application/json");
  linkFile(files,"Download Markdown",result.markdown,"brief.md","text/markdown");
}
async function run(path, body, draft) {
  if (busy) return;
  busy = true;
  const controls = [el("submit"), el("resume"), el("reset")];
  controls.forEach(control => { control.disabled = true; });
  status("Preparing the search plan…");
  try {
    let result = pending?.status === "planned" ? pending : await api(path + "?preview_plan=true", body);
    if (result.status === "planned") {
      savePending({...result, draft});
      const panel = el("report");
      panel.replaceChildren();
      panel.dataset.rendered = "plan";
      add(panel, "h2", "Search plan");
      showPlan(panel, result.search_plan);
      status("Searching job postings…");
      result = await api("/api/runs/" + result.thread + "/execute", {});
    }
    if (result.status === "needs_input") {
      savePending({...result, draft, replies: []});
      status("");
      el("questions").querySelector("textarea")?.focus();
    } else if (result.status === "error") {
      savePending(null); status(result.message,true);
    } else {savePending(null); showBrief(result); status("Research complete.");}
  } catch(e) {status(e.message,true);}
  finally {
    busy = false;
    controls.forEach(control => { control.disabled = false; });
    el("plan-actions").hidden = pending?.status !== "planned";
  }
}
el("search").onsubmit = e => {
  e.preventDefault();
  const draft = readDraft();
  const request = hiringRequest(draft);
  if (!draft.role || request.length > 1200) {
    status(!draft.role ? "Enter a role to search for." : "Keep the whole hiring request within 1,200 characters.", true);
    el("request").focus();
    return;
  }
  run("/api/runs", {request, source: draft.source}, draft);
};
el("clarify").oninput = () => {
  if (!pending) return;
  pending.replies = Array.from(el("questions").querySelectorAll("textarea"), field => field.value);
  persistPending();
};
el("clarify").onsubmit = e => {
  e.preventDefault();
  if (!pending) return;
  const fields = Array.from(el("questions").querySelectorAll("textarea"));
  const blank = fields.find(field => !field.value.trim());
  const answer = fields.map(field => field.value.trim()).join("\n");
  if (blank || answer.length > 1200) {
    status(blank ? "Answer each question to continue." : "Keep the combined answers within 1,200 characters.", true);
    (blank || fields[fields.length - 1]).focus();
    return;
  }
  run("/api/runs/" + pending.thread + "/resume", {answer, interrupt_id:pending.interrupt_id}, pending.draft);
};
el("reset").onclick = () => { savePending(null); status(""); el("request").focus(); };
el("edit-plan").onclick = el("reset").onclick;
el("retry-plan").onclick = () => { if (pending?.status === "planned") run(null, null, pending.draft); };
el("source").onchange = sourceHint;
async function init(){
  try {
    const config=await api("/api/config");live=config.live;
    if (config.adzuna) {const opt=add(el("source"),"option","Adzuna");opt.value="adzuna";}
    try {pending=JSON.parse(sessionStorage.getItem("scout-pending"));} catch {pending=null;}
    if (pending && (!pending.thread || (pending.status === "planned"
       ? !pending.search_plan?.attempts?.length
       : !Array.isArray(pending.questions) || !pending.questions.length || !pending.interrupt_id))) pending = null;
    if (pending?.draft) {
      const d = pending.draft;
      el("request").value = d.role || "";
      el("location").value = d.location || "";
      el("criteria").value = d.criteria || "";
      el("criteria").closest("details").open = Boolean(d.criteria);
      if (Array.from(el("source").options).some(option => option.value === d.source)) el("source").value = d.source;
    }
    sourceHint();
    showForms();
    if (!live) status("This host displays saved real runs. Live searches need a configured model endpoint.");
    if (live && pending?.status === "planned") run(null, null, pending.draft);
    for (const name of config.samples) {
      const item=await api("/api/samples/"+name);
      const button=add(el("samples"),"button",item.brief.run_notes.resolved_scope.role + (name==="clear"?" · direct search":" · clarified search"),"sample");
      button.onclick=()=>showBrief(item);
      if (name === config.samples[0] && !pending && !busy && !el("report").dataset.rendered) showBrief(item);
    }
  } catch(e) {status(e.message,true);}
}
init();
