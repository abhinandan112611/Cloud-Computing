/* Dashboard: polls /api/dashboard about once a second and updates the page in place.
   - Existing elements are reused and only changed when their content changes (no flicker).
   - The selected job is remembered by id across refreshes.
   - Inputs the user is editing are never overwritten. */
"use strict";

const state = {
  data: null,
  selected: null,
  algos: [],
  dirty: { priority: false, algo: false },
  showAllUpcoming: false,
  showAllFinished: false,
  comparison: null,        // simulator results for the original demo jobs (/api/demo/comparison)
};
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- polling
async function poll() {
  try {
    state.data = await api("/api/dashboard", { background: true });
    $("offline").hidden = true;
    render();
  } catch (e) {
    if (e.offline) $("offline").hidden = false;
  } finally {
    setTimeout(poll, 1000);
  }
}

function refreshSoon() { api("/api/dashboard", { background: true }).then((d) => { state.data = d; render(); }).catch(() => {}); }

// ---------------------------------------------------------------- render
function render() {
  const d = state.data;
  $("loading").hidden = true;
  $("content").hidden = false;

  // keep the selected job; otherwise pick the first one in scheduler order
  const all = [...d.order.running, ...d.order.queue, ...d.order.upcoming, ...d.order.finished];
  if (!state.selected || !d.jobs[state.selected]) {
    state.selected = all[0] || null;
    state.dirty.priority = false;
  }
  renderStats(d);
  renderOrder(d);
  renderDetail(d);
  renderJobActions(d);
  renderAlgorithm(d);
  renderWorkers(d);
  renderTimeline(d);
  renderDemoCompare(d);
}

function renderStats(d) {
  const s = d.summary;
  setText($("s-waiting"), String(s.waiting));
  setText($("s-running"), String(s.running));
  setText($("s-completed"), String(s.completed));
  setText($("s-missed"), String(s.missed));
  setText($("s-workers"), `${s.workers_busy} of ${s.workers_total}`);
  $("s-missed-box").classList.toggle("alert", s.missed > 0);
}

// ---------------------------------------------------------------- left: scheduler order
const tickets = new Map();   // job id -> {li, btn, name, pos, meta, sig}
let sections = null;

function makeSections() {
  const root = $("order");
  const mk = (title, emptyText) => {
    const count = h("span", { class: "count" });
    const head = h("h3", {}, title, count);
    const none = h("p", { class: "none" }, emptyText);
    const ul = h("ul", {});
    const more = h("button", { class: "more-toggle", type: "button", hidden: true });
    root.append(head, none, ul, more);
    return { head, count, none, ul, more };
  };
  sections = {
    running: mk("Running now", "Nothing is running."),
    queue: mk("Next in line", "No jobs are waiting."),
    upcoming: mk("Arriving later", "No more jobs are due to arrive."),
    finished: mk("Finished", "No jobs have finished yet."),
  };
  sections.upcoming.more.addEventListener("click", () => { state.showAllUpcoming = !state.showAllUpcoming; render(); });
  sections.finished.more.addEventListener("click", () => { state.showAllFinished = !state.showAllFinished; render(); });
}

function ticketFor(id) {
  let t = tickets.get(id);
  if (!t) {
    const pos = h("span", { class: "pos" });
    const name = h("span", {});
    const meta = h("span", { class: "m" });
    const btn = h("button", { class: "ticket", type: "button", onclick: () => select(id) },
      h("span", { class: "n" }, pos, name), meta);
    t = { li: h("li", {}, btn), btn, pos, name, meta, sig: "" };
    tickets.set(id, t);
  }
  return t;
}

function ticketMeta(job, section) {
  if (section === "running") return `${job.worker} · ${pct(job.progress)} done`;
  if (section === "queue") return dueText(job.time_left);
  if (section === "upcoming") return `Arrives in ${fmtDuration(job.arrives_in)}`;
  return `Finished ${fmtDuration(job.finished_ago || 0)} ago`;
}

function renderOrder(d) {
  if (!sections) makeSections();
  const keep = new Set();
  for (const key of ["running", "queue", "upcoming", "finished"]) {
    const sec = sections[key];
    let ids = d.order[key];
    const limit = key === "upcoming" ? (state.showAllUpcoming ? ids.length : 5)
                : key === "finished" ? (state.showAllFinished ? ids.length : 5) : ids.length;
    const hiddenCount = ids.length - limit;
    // always show the selected job even if it is past the limit
    ids = ids.filter((id, i) => i < limit || id === state.selected);
    setText(sec.count, d.order[key].length ? String(d.order[key].length) : "");
    sec.none.hidden = d.order[key].length > 0;
    sec.more.hidden = !(key === "upcoming" || key === "finished") || (hiddenCount <= 0 && !(key === "upcoming" ? state.showAllUpcoming : state.showAllFinished));
    setText(sec.more, hiddenCount > 0 ? `Show ${hiddenCount} more` : "Show fewer");

    const wanted = ids.map((id) => {
      const job = d.jobs[id];
      const t = ticketFor(id);
      keep.add(id);
      setText(t.pos, key === "queue" ? `${job.position}.` : "");
      t.pos.hidden = key !== "queue";
      setText(t.name, job.name);
      const metaText = ticketMeta(job, key);
      const sig = `${job.tag}|${job.tag_text}|${metaText}|P${job.priority}`;
      if (t.sig !== sig) {
        t.meta.replaceChildren(tag(job.tag, job.tag_text), h("span", {}, metaText),
          h("span", {}, `Priority ${job.priority}`));
        t.sig = sig;
      }
      t.btn.setAttribute("aria-current", id === state.selected ? "true" : "false");
      return t.li;
    });
    // only move nodes when the order actually changed (keeps keyboard focus)
    const current = [...sec.ul.children];
    if (current.length !== wanted.length || current.some((li, i) => li !== wanted[i])) {
      wanted.forEach((li) => sec.ul.append(li));
      [...sec.ul.children].forEach((li) => { if (!wanted.includes(li)) li.remove(); });
    }
  }
  for (const [id, t] of tickets) if (!keep.has(id)) { t.li.remove(); tickets.delete(id); }
}

function select(id) {
  if (state.selected !== id) { state.selected = id; state.dirty.priority = false; setText($("ja-msg"), ""); }
  render();
}

// ---------------------------------------------------------------- middle: selected job
let detailSig = "";

function renderDetail(d) {
  const box = $("detail");
  if (d.summary.total === 0) {
    if (detailSig === "empty") return;
    detailSig = "empty";
    box.replaceChildren(h("div", { class: "empty" },
      h("h2", {}, "No jobs yet"),
      h("p", {}, "Load the demo workload to watch the scheduler at work, or submit your own job."),
      h("button", { class: "btn", type: "button", onclick: loadDemo }, "Load demo workload"),
      h("a", { class: "btn secondary", href: "/submit" }, "Submit a job")));
    return;
  }
  const job = d.jobs[state.selected];
  if (!job) { detailSig = ""; box.replaceChildren(h("p", {}, "Select a job on the left to see its details.")); return; }

  let timeRow;
  if (job.finish_margin !== null) {
    timeRow = job.finish_margin >= 0 ? `Finished ${fmtDuration(job.finish_margin)} before its deadline`
                                     : `Finished ${fmtDuration(-job.finish_margin)} after its deadline`;
  } else if (job.tag === "cancelled") {
    timeRow = "Cancelled";
  } else {
    timeRow = dueText(job.time_left);
  }
  const workLeft = job.finish_margin !== null || job.tag === "cancelled" ? "None"
    : `About ${fmtDuration(job.work_remaining_estimate)} (estimated)`;
  const where = job.tag === "running" ? `Running on ${job.worker}`
    : job.position ? `Number ${job.position} in line`
    : job.tag === "upcoming" ? `Arrives in ${fmtDuration(job.arrives_in)}` : "Not in the queue";

  const sig = JSON.stringify([job.id, job.name, job.tag, job.tag_text, Math.round(job.progress * 100), timeRow,
                              workLeft, job.priority, where, job.reason]);
  if (sig === detailSig) return;
  detailSig = sig;

  const row = (label, ...value) => h("div", {}, h("dt", {}, label), h("dd", {}, ...value));
  box.replaceChildren(
    h("h2", {}, job.name),
    h("div", { class: "tagline" }, tag(job.tag, job.tag_text), h("span", {}, where)),
    h("dl", { class: "fields" },
      row("Status", job.tag_text),
      row("Progress", h("div", { class: "progress", role: "img", "aria-label": `${pct(job.progress)} done` },
                        h("span", { style: `width:${Math.round(job.progress * 100)}%` })),
          `${pct(job.progress)} done`),
      row("Time left", timeRow),
      row("Work remaining", workLeft),
      row("Priority", priorityText(job.priority))),
    h("div", { class: "why" }, h("h3", {}, "Why is this job here?"), h("p", {}, job.reason || "No decision yet.")));
}

// ---------------------------------------------------------------- right: actions
function renderJobActions(d) {
  const job = d.jobs[state.selected];
  const sel = $("ja-priority");
  if (!job) {
    setText($("ja-name"), "No job selected.");
    $("ja-controls").hidden = true;
    return;
  }
  $("ja-controls").hidden = false;
  setText($("ja-name"), job.can_change ? job.name : `${job.name} has finished, so it cannot be changed.`);
  sel.disabled = $("ja-apply").disabled = $("ja-cancel").disabled = !job.can_change;
  if (!state.dirty.priority && document.activeElement !== sel) sel.value = String(job.priority);
}

function renderAlgorithm(d) {
  const sel = $("algo");
  if (!state.dirty.algo && document.activeElement !== sel && sel.options.length) sel.value = d.algorithm.id;
  const chosen = state.algos.find((a) => a.id === sel.value);
  setText($("algo-desc"), chosen ? chosen.description : "");
  setText($("intro"), `See which batch jobs run next, and why. Now using ${d.algorithm.label}; it re-decides every ${fmtDuration(d.time_slice)}.`);
  for (const [id, val] of [["slice", d.time_slice], ["alpha", d.alpha]]) {
    const inp = $(id);
    if (document.activeElement !== inp && !inp.dataset.dirty) inp.value = String(val);
  }
}

function message(id, text, isError = false) {
  const el = $(id);
  el.classList.toggle("error", isError);
  setText(el, text);
}

async function changePriority() {
  const job = state.data && state.data.jobs[state.selected];
  if (!job) return;
  const p = Number($("ja-priority").value);
  try {
    await api(`/api/jobs/${encodeURIComponent(job.id)}/priority`, { method: "PATCH", body: { priority: p } });
    state.dirty.priority = false;
    message("ja-msg", `Priority of ${job.name} is now ${priorityText(p)}. The scheduler uses it at its next decision.`);
    refreshSoon();
  } catch (e) { message("ja-msg", e.message, true); }
}

async function cancelJob() {
  const job = state.data && state.data.jobs[state.selected];
  if (!job) return;
  const ok = await confirmAction({ title: `Cancel ${job.name}?`, confirmLabel: "Cancel job",
    text: "The job stops and will not run again. This cannot be undone." });
  if (!ok) return;
  try {
    await api(`/api/jobs/${encodeURIComponent(job.id)}/cancel`, { method: "POST" });
    message("ja-msg", `${job.name} was cancelled.`);
    refreshSoon();
  } catch (e) { message("ja-msg", e.message, true); }
}

async function applyAlgorithm() {
  const id = $("algo").value;
  try {
    await api("/api/config", { method: "PUT", body: { algorithm: id } });
    state.dirty.algo = false;
    const a = state.algos.find((x) => x.id === id);
    message("algo-msg", `Now using ${a ? a.label : id}.`);
    refreshSoon();
  } catch (e) { message("algo-msg", e.message, true); }
}

async function applySettings() {
  const slice = Number($("slice").value), alpha = Number($("alpha").value);
  if (!(slice >= 0.5 && slice <= 30)) { message("algo-msg", "Enter a time slice between 0.5 and 30 seconds.", true); return; }
  if (!(alpha >= 0 && alpha <= 1)) { message("algo-msg", "Enter an urgency weight between 0 and 1.", true); return; }
  try {
    await api("/api/config", { method: "PUT", body: { time_slice: slice, alpha } });
    delete $("slice").dataset.dirty; delete $("alpha").dataset.dirty;
    message("algo-msg", `Settings saved: time slice ${fmtDuration(slice)}, urgency weight ${alpha}.`);
    refreshSoon();
  } catch (e) { message("algo-msg", e.message, true); }
}

async function loadDemo() {
  if (state.data && state.data.summary.total > 0) {
    const ok = await confirmAction({ title: "Replace the current jobs?", confirmLabel: "Load demo workload",
      text: "Loading the demo removes all current jobs and starts again with 30 example jobs.", danger: false });
    if (!ok) return;
  }
  try {
    const res = await api("/api/demo/load", { method: "POST", body: {} });
    state.selected = null;
    state.dirty.algo = false;
    delete $("slice").dataset.dirty;
    const a = state.algos.find((x) => x.id === res.algorithm);
    message("demo-msg", `Loaded ${res.loaded} jobs. They arrive over the next ${fmtDuration(res.last_arrival_in)}. ` +
                        `Now using ${a ? a.label : "the demo algorithm"} with a ${fmtDuration(res.time_slice)} time slice.`);
    loadComparison();
    refreshSoon();
  } catch (e) { message("demo-msg", e.message, true); }
}

async function resetDemo() {
  const ok = await confirmAction({ title: "Reset the demo?", confirmLabel: "Reset demo",
    text: "All jobs and the timeline are deleted and the clock restarts. User accounts are kept." });
  if (!ok) return;
  try {
    const res = await api("/api/demo/reset", { method: "POST" });
    state.selected = null;
    message("demo-msg", `Demo reset. ${res.deleted_jobs} jobs removed.`);
    loadComparison();
    refreshSoon();
  } catch (e) { message("demo-msg", e.message, true); }
}

// ---------------------------------------------------------------- workers and timeline
const WORKER_STATUS = {
  busy: ["running", "Running a job"], assigned: ["waiting", "Starting a job"],
  idle: ["waiting", "Idle"], dead: ["dead", "Not responding"],
};
const workerPanels = new Map();

function renderWorkers(d) {
  const root = $("workers");
  for (const w of d.workers) {
    let p = workerPanels.get(w.id);
    if (!p) {
      p = { el: h("div", { class: "panel worker" }), sig: "" };
      workerPanels.set(w.id, p);
      root.append(p.el);
    }
    const [key, words] = WORKER_STATUS[w.status] || ["waiting", w.status];
    const job = w.job;
    const sig = JSON.stringify([w.name, key, words, job && job.id, job && job.name, job && Math.round(job.progress * 100), Math.round(w.busy_time)]);
    if (sig === p.sig) continue;
    p.sig = sig;
    p.el.replaceChildren(
      h("h3", {}, w.name, tag(key, words)),
      job ? h("p", {}, "Working on ",
              h("a", { href: "#", onclick: (e) => { e.preventDefault(); select(job.id); } }, job.name),
              ` · ${pct(job.progress)} done`)
          : h("p", { class: "muted" }, w.status === "dead" ? "Its job was returned to the queue." : "Waiting for the scheduler to give it a job."),
      h("p", { class: "muted" }, `Busy for ${fmtDuration(w.busy_time)} in total`));
  }
}

function renderTimeline(d) {
  const tl = d.timeline;
  const start = tl.now - tl.window;
  const rows = d.workers.map((w) => {
    const track = h("div", { class: "tl-track" });
    for (const s of tl.segments.filter((x) => x.worker === w.name)) {
      const a = Math.max(s.start, start), b = Math.min(s.end, tl.now);
      if (b <= a) continue;
      const left = ((a - start) / tl.window) * 100, width = ((b - a) / tl.window) * 100;
      const label = `${s.name} on ${w.name}, ${fmtDuration(tl.now - s.start)} ago to ${s.now ? "now" : fmtDuration(tl.now - s.end) + " ago"}`;
      track.append(h("div", { class: `tl-seg${s.job === state.selected ? " sel" : ""}`, title: label,
        style: `left:${left}%;width:${width}%`, onclick: () => select(s.job) }, width > 6 ? s.name : ""));
    }
    return h("div", { class: "tl-row" }, h("span", { class: "who" }, w.name), track);
  });
  if (!tl.segments.length) {
    $("tl-rows").replaceChildren(h("p", { class: "muted" }, "Nothing has run yet."));
  } else {
    $("tl-rows").replaceChildren(...rows);
  }
}

// ---------------------------------------------------------------- same jobs, every algorithm
const pct1 = (x) => `${(x * 100).toFixed(1)}%`;

async function loadComparison() {
  try {
    state.comparison = await api("/api/demo/comparison");
    setText($("dc-error"), "");
  } catch (e) {
    if (!state.comparison) setText($("dc-error"), "The simulator results could not be loaded. They will be tried again when the demo is loaded.");
  }
  if (state.data) renderDemoCompare(state.data);
}

let compareSig = "", liveSig = "";

function renderDemoCompare(d) {
  const c = state.comparison;
  if (c && compareSig !== JSON.stringify(c)) {
    compareSig = JSON.stringify(c);
    $("dc-loading").hidden = true;
    $("dc-table").hidden = false;
    setText($("dc-settings"), `${c.jobs} jobs, ${c.workers} workers, ${fmtDuration(c.time_slice)} time slice, ` +
      `no switching cost. Best first: fewest missed deadlines, then the lowest priority-weighted misses.`);
    $("dc-rows").replaceChildren(...c.rows.map((row) => h("tr", { class: row.ours ? "ours" : "" },
      h("td", { class: "num", "data-label": "Rank" }, `${row.rank}.`),
      h("td", { "data-label": "Algorithm" }, row.label),
      h("td", { class: "num", "data-label": "Missed deadlines" }, `${row.missed} of ${row.jobs}`),
      h("td", { class: "num", "data-label": "Priority-weighted misses" }, pct1(row.weighted_miss_rate)))));
  }
  renderDemoLive(d.demo, c);
}

function renderDemoLive(live, c) {
  const ours = c && c.rows.find((row) => row.ours);
  const sig = JSON.stringify([live, ours && ours.label]);
  if (sig === liveSig) return;
  liveSig = sig;
  const box = $("dc-live");
  const title = h("h3", {}, "This live run");
  if (!live) {
    box.replaceChildren(title, h("p", {}, "Load the demo workload to run these same jobs on the three live workers."));
    return;
  }
  const changedAlgo = live.changes.includes("the algorithm was changed");
  const algo = changedAlgo ? "the algorithms you chose" : (ours ? ours.label : "the demo algorithm");
  const parts = [title];
  if (live.finished) {
    parts.push(h("p", { class: "dc-figure" }, `${live.missed} of ${live.jobs} missed`),
      h("p", {}, `Live run with ${algo}, finished. Priority-weighted misses: ` +
        `${live.weighted_miss_rate === null ? "none finished" : pct1(live.weighted_miss_rate)}.`));
  } else {
    parts.push(h("p", { class: "dc-figure" }, `${live.missed} missed so far`),
      h("p", {}, `Live run with ${algo}: ${live.completed} of ${live.jobs} jobs finished.`));
  }
  if (ours && !live.changes.length) {
    parts.push(h("p", { class: "muted" }, `The simulator result for ${ours.label} is ${ours.missed} of ${ours.jobs}. ` +
      "Live timing can differ slightly (real CPU work, a scheduler that checks every 0.1 s), so the two are shown separately."));
  }
  if (live.changes.length) {
    parts.push(h("p", { class: "muted" }, `During this run ${joinWords(live.changes)}, so it no longer matches the simulator's jobs and settings.`));
  }
  if (live.cancelled) parts.push(h("p", { class: "muted" }, `${live.cancelled} cancelled ${live.cancelled === 1 ? "job is" : "jobs are"} not counted.`));
  if (live.finished) {
    if (!live.missed_jobs.length) {
      parts.push(h("p", {}, "Every job met its deadline."));
    } else {
      parts.push(h("h4", {}, "Jobs that missed their deadline"),
        h("table", { class: "cards dc-missed" },
          h("thead", {}, h("tr", {}, h("th", {}, "Job"), h("th", {}, "Priority"), h("th", { class: "num" }, "Late by"))),
          h("tbody", {}, ...live.missed_jobs.map((m) => h("tr", {},
            h("td", { "data-label": "Job" }, h("a", { href: "#", onclick: (e) => { e.preventDefault(); select(m.id); } }, m.name)),
            h("td", { "data-label": "Priority" }, priorityText(m.priority)),
            h("td", { class: "num", "data-label": "Late by" }, lateText(m.late_by)))))));
    }
  }
  box.replaceChildren(...parts);
}

function lateText(sec) { return sec < 1 ? "under 1 s" : fmtDuration(sec); }

function joinWords(list) {
  return list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`;
}

// ---------------------------------------------------------------- start
async function init() {
  try {
    state.algos = await api("/api/algorithms");
    $("algo").replaceChildren(...state.algos.map((a) => h("option", { value: a.id }, a.label)));
  } catch (e) { /* shown by the poll banner */ }
  $("ja-priority").addEventListener("change", () => { state.dirty.priority = true; });
  $("algo").addEventListener("change", () => { state.dirty.algo = true; render(); });
  for (const id of ["slice", "alpha"]) $(id).addEventListener("input", () => { $(id).dataset.dirty = "1"; });
  $("ja-apply").addEventListener("click", changePriority);
  $("ja-cancel").addEventListener("click", cancelJob);
  $("algo-apply").addEventListener("click", applyAlgorithm);
  $("settings-apply").addEventListener("click", applySettings);
  $("demo-load").addEventListener("click", loadDemo);
  $("demo-reset").addEventListener("click", resetDemo);
  loadComparison();
  poll();
}
document.addEventListener("DOMContentLoaded", init);
