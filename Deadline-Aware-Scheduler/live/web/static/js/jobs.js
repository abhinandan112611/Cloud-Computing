/* Jobs table: searchable, refreshed every second without losing the search text. */
"use strict";
const $ = (id) => document.getElementById(id);
let jobs = [];
const rows = new Map();   // id -> {tr, sig}

function deadlineText(j) {
  if (j.finish_margin !== null) return j.finish_margin >= 0 ? `Met with ${fmtDuration(j.finish_margin)} to spare`
                                                             : `Missed by ${fmtDuration(-j.finish_margin)}`;
  if (j.tag === "cancelled") return "Cancelled";
  return dueText(j.time_left);
}

function metText(j) {
  if (j.deadline_met === true) return "Yes";
  if (j.deadline_met === false) return "No";
  if (j.tag === "cancelled") return "Cancelled";
  if (j.time_left < 0) return "No";
  return "Not yet";
}

function matches(j) {
  const q = $("q").value.trim().toLowerCase();
  if (q && !j.name.toLowerCase().includes(q)) return false;
  const f = $("status").value;
  if (f === "active") return ["waiting", "running", "set_aside", "late", "upcoming"].includes(j.tag);
  if (f === "done") return ["on_time", "missed", "cancelled"].includes(j.tag);
  if (f === "missed") return j.tag === "missed" || j.tag === "late" || (j.deadline_met === null && j.time_left < 0 && j.tag !== "cancelled");
  return true;
}

function render() {
  $("loading").hidden = true;
  $("empty").hidden = jobs.length > 0;
  $("table-wrap").hidden = jobs.length === 0;
  const shown = jobs.filter(matches);
  setText($("count"), jobs.length ? `Showing ${shown.length} of ${jobs.length} jobs.` : "");
  const body = $("rows");
  const wanted = shown.map((j) => {
    const cells = [j.name, j.tag_text, priorityText(j.priority), `${pct(j.progress)} done`, deadlineText(j), metText(j)];
    const sig = JSON.stringify([j.tag, ...cells]);
    let r = rows.get(j.id);
    if (!r) { r = { tr: h("tr", {}), sig: "" }; rows.set(j.id, r); }
    if (r.sig !== sig) {
      // data-label is used to show the column name when rows become cards on phones
      r.tr.replaceChildren(
        h("td", { "data-label": "Name" }, h("strong", {}, j.name)),
        h("td", { "data-label": "Status" }, tag(j.tag, j.tag_text)),
        h("td", { "data-label": "Priority" }, cells[2]), h("td", { "data-label": "Progress" }, cells[3]),
        h("td", { "data-label": "Deadline" }, cells[4]), h("td", { "data-label": "Deadline met?" }, cells[5]));
      r.sig = sig;
    }
    return r.tr;
  });
  if (shown.length === 0 && jobs.length) {
    body.replaceChildren(h("tr", {}, h("td", { colspan: "6" }, "No jobs match your search.")));
    return;
  }
  const cur = [...body.children];
  if (cur.length !== wanted.length || cur.some((tr, i) => tr !== wanted[i])) body.replaceChildren(...wanted);
}

async function poll() {
  try {
    jobs = await api("/api/jobs", { background: true });
    $("offline").hidden = true;
    render();
  } catch (e) {
    if (e.offline) $("offline").hidden = false;
  } finally {
    setTimeout(poll, 1000);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  $("q").addEventListener("input", render);
  $("status").addEventListener("change", render);
  poll();
});
