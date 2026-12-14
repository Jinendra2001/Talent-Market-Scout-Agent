export function add(parent, tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  parent.append(node);
  return node;
}

export function displayDate(value) {
  if (!value) return "Date unavailable";
  const date = new Date(value + "T12:00:00Z");
  if (Number.isNaN(date.valueOf())) return value;
  return date.toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric", timeZone: "UTC"});
}

const numbers = new Intl.NumberFormat("en-US", {maximumFractionDigits: 0});
let downloadUrls = [];

export function releaseDownloads() {
  for (const url of downloadUrls) URL.revokeObjectURL(url);
  downloadUrls = [];
}

function download(parent, label, name, content, type) {
  const url = URL.createObjectURL(new Blob([content], {type}));
  downloadUrls.push(url);
  const link = add(parent, "a", label, "file-link");
  link.href = url;
  link.download = name;
  link.setAttribute("aria-label", "Download " + label);
}

function sourceLabel(value) {
  if (value === "nyc" || value.startsWith("NYC Open Data")) return "NYC Open Data";
  if (value === "adzuna" || value.startsWith("Adzuna")) return "Adzuna";
  return value;
}

function context(parent, text) {
  return add(parent, "p", text, "reader-meta");
}

export function renderPlan(parent, plan) {
  const scope = plan.scope;
  const facts = [scope.role, scope.location, sourceLabel(plan.source)].filter(Boolean);
  context(parent, facts.join(" · "));
  const filters = [scope.seniority, scope.work_mode !== "any" && scope.work_mode, scope.currency].filter(Boolean);
  if (filters.length) context(parent, filters.join(" · "));
  const multi = scope.role_groups?.length > 1;
  const strategy = multi ? "Each selected role gets a search. Any remaining attempt runs only if more postings are needed." : "Later searches run only if more are needed.";
  add(parent, "p", "The target is " + plan.target + " postings. " + strategy, "plan-target");
  const attempts = add(parent, "ol", undefined, "plan-list");
  for (const attempt of plan.attempts) {
    const step = add(attempts, "li");
    add(step, "strong", attempt.query);
    add(step, "span", displayDate(attempt.from_date) + " – " + displayDate(plan.as_of) + " · " + attempt.days + " days");
  }
}

function metric(parent, title, value, detail) {
  const item = add(parent, "div");
  add(item, "dt", title);
  add(item, "dd", value);
  add(item, "dd", detail, "metric-detail");
}

function fact(list, name, text) {
  const item = add(list, "div");
  add(item, "dt", name);
  const value = add(item, "dd", text);
  return value;
}

function marketAnalysis(panel, brief) {
  const notes = brief.run_notes;
  const n = notes.postings_analysed;
  const section = add(panel, "section", undefined, "market-analysis");
  add(section, "h3", "What this market tells you");
  if (!n) {
    add(section, "p", "The searches found no matching postings. Try a broader role or nearby location before setting a salary or skill requirement.", "coverage-note");
    return;
  }
  const readingByName = Object.fromEntries((brief.analysis || []).map(r => [r.dimension, r]));
  const skills = brief.demand.skills || {};
  if (!brief.demand.skills) {
    for (const [id, ad] of Object.entries(brief.sources)) {
      for (const skill of new Set(ad.skills || [])) (skills[skill] ||= []).push(id);
    }
  }
  const common = Object.entries(skills).sort((a, b) => b[1].length - a[1].length).slice(0, 5);
  const facts = {
    Demand: (brief.demand.recent_ids || []).length + " of " + n + " jobs were posted in the past seven days, across " + Object.keys(brief.demand.organisations).length + " hiring organisations.",
    Compensation: brief.pay.disclosed_ids.length + " of " + n + " postings disclose pay. " + brief.recommendations.salary_basis,
    Skills: common.length ? "These skills appear in the collected posting text. Counts show distinct ads mentioning each skill." : "The available descriptions provide too little skill evidence to recommend requirements."
  };
  for (const name of ["Demand", "Compensation", "Skills"]) {
    const block = add(section, "div", undefined, "analysis-block");
    add(block, "h4", name);
    const reading = readingByName[name];
    add(block, "p", reading?.explanation || facts[name]);
    if (name === "Skills" && common.length) {
      const list = add(block, "ul", undefined, "skill-counts");
      for (const [skill, ids] of common) {
        const row = add(list, "li");
        add(row, "span", skill);
        add(row, "strong", ids.length + " of " + n + " ads");
      }
    }
    if (reading?.action) {
      const action = add(block, "p", undefined, "suggested-action");
      add(action, "strong", "For your hiring brief. ");
      add(action, "span", reading.action);
    }
    if (reading?.evidence_ids?.length) {
      const detail = add(block, "details", undefined, "reading-sources");
      add(detail, "summary", "See supporting jobs (" + reading.evidence_ids.length + ")");
      postingList(detail, reading.evidence_ids, brief.sources);
    }
  }
  const limits = add(section, "details", undefined, "coverage");
  add(limits, "summary", "How to read this evidence");
  const list = add(limits, "ul");
  for (const note of notes.assumptions) add(list, "li", note);
  add(list, "li", "Skills are extracted from posting text with AI and counted once per ad. Pay figures are calculated from compatible advertised ranges.");
  if (notes.analysis_method) add(list, "li", notes.analysis_method + ".");
  if (n < notes.target) add(section, "p", "Small sample · " + n + " of the target " + notes.target + " postings. Use these findings directionally.", "coverage-note");
}

function overview(panel, brief) {
  marketAnalysis(panel, brief);
  const rec = brief.recommendations;
  const columns = add(panel, "div", undefined, "reader-columns");
  const hiring = add(columns, "section");
  add(hiring, "h3", "Hiring recommendations");
  const list = add(hiring, "dl", undefined, "recommendations");
  const groups = brief.pay.by_role;
  fact(list, groups ? "Selected roles" : "Suggested title", rec.title);
  const pay = rec.salary_band
    ? rec.currency + " " + rec.salary_band.map(n => numbers.format(n)).join("–") + " · " + rec.period
    : "Insufficient comparable pay";
  if (groups) {
    const salary = fact(list, "Pay by role");
    for (const [title, group] of Object.entries(groups)) {
      const item = add(salary, "p", title + " · " + group.posting_ids.length + " postings", "role-pay");
      const unit = [group.currency, group.period].filter(Boolean).join(" · ");
      const median = group.median == null ? "Median unavailable" : "Median " + numbers.format(group.median) + " · " + unit;
      add(item, "small", median + " · " + group.ids.length + " comparable ads");
      if (group.band) add(item, "small", "Suggested band " + group.currency + " " + group.band.map(n => numbers.format(n)).join("–") + " · " + group.period);
    }
    add(salary, "small", rec.salary_basis);
  } else {
    const salary = fact(list, "Suggested salary band", pay);
    add(salary, "small", rec.salary_basis);
  }
  const skills = fact(list, groups ? "Skills seen across roles" : "Skills to lead with");
  if (rec.lead_skills.length) {
    const items = add(skills, "ul", undefined, "skills");
    for (const skill of rec.lead_skills) add(items, "li", skill);
  } else {
    skills.textContent = "Insufficient skill evidence.";
  }

  const market = add(columns, "section");
  const isNyc = brief.run_notes.source.startsWith("NYC Open Data");
  add(market, "h3", isNyc ? "Top hiring agencies" : "Top hiring employers");
  const employers = Object.entries(brief.demand.organisations || {})
    .sort((a, b) => b[1].length - a[1].length).slice(0, 5);
  if (employers.length) {
    const chart = add(market, "ol", undefined, "employers");
    const total = brief.run_notes.postings_analysed;
    for (const [employer, ids] of employers) {
      const row = add(chart, "li");
      add(row, "span", employer, "employer-name");
      add(row, "strong", ids.length + (ids.length === 1 ? " ad" : " ads"));
      const track = add(row, "div", undefined, "bar-track");
      track.setAttribute("aria-hidden", "true");
      const bar = add(track, "span");
      bar.style.width = Math.min(100, 100 * ids.length / total) + "%";
    }
    add(market, "p", "Bar lengths show the share of all " + total + " matching postings.", "reader-meta");
  } else {
    context(market, "The matching postings supplied no employer names.");
  }
  const outlook = add(market, "div", undefined, "outlook");
  add(outlook, "h4", "Hiring outlook");
  add(outlook, "strong", brief.outlook.label);
  context(outlook, brief.outlook.basis);
  add(outlook, "p", brief.outlook.reason);
  if (brief.outlook.basis === "planning assumption") context(outlook, "Treat this as provisional. The sample cannot establish candidate availability.");
  evidence(panel, brief);

}

function postingList(parent, ids, sources) {
  if (!ids.length) {
    context(parent, "No postings support this finding.");
    return;
  }
  const list = add(parent, "ul", undefined, "posting-list");
  for (const id of ids) {
    const source = sources[id];
    if (!source) continue;
    const item = add(list, "li");
    if (/^https?:\/\//i.test(source.url || "")) {
      const link = add(item, "a", source.title);
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    } else {
      add(item, "strong", source.title);
    }
    add(item, "small", [source.employer, source.location, source.date && displayDate(source.date)].filter(Boolean).join(" · "));
    const salary = !source.predicted && source.low != null && source.high != null
      ? source.currency + " " + numbers.format(source.low) + "–" + numbers.format(source.high) + " · " + (source.period || "period unspecified")
      : "Advertised pay unavailable";
    add(item, "small", salary);
    if (source.skills?.length) add(item, "small", "Skills in this posting · " + source.skills.join(", "));

  }
}

function evidence(panel, brief) {
  add(panel, "h3", "Findings and supporting jobs", "findings-title");
  add(panel, "p", "Open a finding to see the postings behind it.", "reader-meta");
  for (const finding of brief.insights) {
    const detail = add(panel, "details", undefined, "evidence-row");
    const summary = add(detail, "summary");
    add(summary, "span", finding.finding, "finding");
    add(summary, "span", finding.confidence + " confidence · " + finding.supporting_count + "/" + finding.denominator, "evidence-meta");
    detail.addEventListener("toggle", function reveal() {
      if (detail.open) {
        postingList(detail, finding.evidence_ids, brief.sources);
        detail.removeEventListener("toggle", reveal);
      }
    });
  }
}

function historyPanel(panel, notes) {
  add(panel, "h3", "Search history");
  if (notes.exchanges.length) {
    add(panel, "h4", "Clarification");
    for (const exchange of notes.exchanges) {
      const pair = add(panel, "div", undefined, "exchange");
      for (const q of exchange.questions) add(pair, "strong", q);
      add(pair, "p", exchange.answer);
    }
  }
  if (notes.search_plan) {
    add(panel, "h4", "Original search plan");
    renderPlan(panel, notes.search_plan);
  }
  add(panel, "h4", "Searches completed");
  const rounds = add(panel, "table", undefined, "rounds-table");
  const head = add(add(rounds, "thead"), "tr");
  for (const col of ["Search title", "Window", "New ads"]) add(head, "th", col).scope = "col";
  const body = add(rounds, "tbody");
  for (const round of notes.rounds) {
    const row = add(body, "tr");
    add(row, "th", round.query).scope = "row";
    add(row, "td", round.days + " days");
    add(row, "td", round.added);
  }
  if (notes.assumptions.length) {
    add(panel, "h4", "Coverage and assumptions");
    const list = add(panel, "ul", undefined, "assumptions");
    for (const assumption of notes.assumptions) add(list, "li", assumption);
  }
}

function sections(parent, brief) {
  const tabs = add(parent, "div", undefined, "report-tabs");
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", "Brief sections");
  const entries = [
    ["overview", "Overview", overview],
    ["evidence", "Job postings", (panel, data) => {
      add(panel, "h3", "Jobs included in this brief");
      postingList(panel, Object.keys(data.sources), data.sources);
    }],
    ["history", "Search history", (panel, data) => historyPanel(panel, data.run_notes)]
  ];
  const buttons = [];
  const panels = [];
  function select(index, focus = false) {
    if (!panels[index].hasChildNodes()) entries[index][2](panels[index], brief);
    buttons.forEach((button, i) => {
      button.setAttribute("aria-selected", String(i === index));
      button.tabIndex = i === index ? 0 : -1;
      panels[i].hidden = i !== index;
    });
    if (focus) buttons[index].focus();
  }
  for (const [key, title] of entries) {
    const index = buttons.length;
    const button = add(tabs, "button", title);
    button.type = "button";
    button.id = "tab-" + key;
    button.setAttribute("role", "tab");
    button.setAttribute("aria-controls", "panel-" + key);
    if (key === "evidence") add(button, "span", Object.keys(brief.sources).length, "tab-count");
    button.onclick = () => select(index);
    button.onkeydown = (event) => {
      const destinations = {ArrowLeft: (index + entries.length - 1) % entries.length,
                            ArrowRight: (index + 1) % entries.length, Home: 0, End: entries.length - 1};
      if (Object.hasOwn(destinations, event.key)) {
        event.preventDefault();
        select(destinations[event.key], true);
      }
    };
    const panel = add(parent, "section", undefined, "report-section");
    panel.id = "panel-" + key;
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", button.id);
    panel.tabIndex = 0;
    buttons.push(button);
    panels.push(panel);
  }
  select(0);
}

export function renderBrief(panel, result) {
  const brief = result.brief;
  const notes = brief.run_notes;
  const pay = brief.pay;
  releaseDownloads();
  panel.replaceChildren();
  panel.dataset.rendered = "brief";
  const header = add(panel, "div", undefined, "report-heading");
  const identity = add(header, "div");
  add(identity, "p", result.thread ? "Completed research" : "Saved brief", "report-kind");
  const title = add(identity, "h1", notes.resolved_scope.role, "brief-title");
  title.id = "brief-title";
  title.tabIndex = -1;
  context(identity, [notes.resolved_scope.location, sourceLabel(notes.source), displayDate(notes.as_of)].join(" · "));
  const files = add(header, "div", undefined, "brief-files");
  add(files, "span", "Download", "reader-meta");
  download(files, "Markdown", "brief.md", result.markdown, "text/markdown");
  download(files, "JSON", "brief.json", JSON.stringify(brief, null, 2), "application/json");
  add(panel, "p", brief.summary, "brief-summary");
  const stats = add(panel, "dl", undefined, "reader-metrics");
  metric(stats, "Matching postings", numbers.format(notes.postings_analysed), "Distinct ads reviewed");
  const median = pay.median == null ? "Unavailable" : numbers.format(pay.median);
  const unit = [pay.currency, pay.period].filter(Boolean).join(" · ");
  if (pay.by_role) {
    metric(stats, "Selected roles", Object.keys(pay.by_role).length, "Pay shown separately in Overview");
  } else {
    metric(stats, "Median advertised pay", median, (unit ? unit + " · " : "") + pay.ids.length + " comparable " + (pay.ids.length === 1 ? "ad" : "ads"));
  }
  metric(stats, "Pay disclosure", pay.disclosure_percent == null ? "Unavailable" : pay.disclosure_percent + "%", pay.disclosed_ids.length + " of " + notes.postings_analysed + " postings");
  sections(panel, brief);
}
