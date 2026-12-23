/* Compare algorithms: draws the final simulator results as simple bars and tables.
   Every number shown comes from results/web_results.json; nothing is made up here. */
"use strict";
const $ = (id) => document.getElementById(id);
const LOADS = [["light", "Light"], ["heavy", "Heavy"], ["overloaded", "Overloaded"]];
const DLS = [["tight", "Tight"], ["loose", "Loose"]];
const LOAD_WORDS = { light: "light demand", heavy: "heavy demand", overloaded: "overloaded demand" };
let R = null;
const sel = { load: "heavy", deadlines: "tight" };

const p1 = (x) => `${(x * 100).toFixed(1)}%`;
const label = (id) => (R.algorithms.find((a) => a.id === id) || { label: id }).label;
/** one decimal, no "-0.0", proper minus sign */
const num = (x) => { const t = x.toFixed(1); return t === "-0.0" ? "0.0" : t.replace("-", "−"); };

function segmented(rootId, options, key) {
  const root = $(rootId);
  root.replaceChildren(...options.map(([value, text]) => h("button", {
    type: "button", "aria-pressed": String(sel[key] === value),
    onclick: () => { sel[key] = value; segmented(rootId, options, key); draw(); } }, text)));
}

function rowsFor() {
  return R.algorithms.map((a) => R.main.find((r) => r.algorithm === a.id && r.load === sel.load && r.deadlines === sel.deadlines))
                     .filter(Boolean);
}

function bars(listId, rows, metric) {
  const max = Math.max(...rows.map((r) => r[metric]), 0.0001);
  $(listId).replaceChildren(...rows.map((r) => h("li", { class: r.algorithm === "pdrr2" ? "ours" : "" },
    h("span", { class: "bl" }, label(r.algorithm)),
    h("span", { class: "track", "aria-hidden": "true" }, h("span", { class: "fill", style: `display:block;width:${(r[metric] / max) * 100}%` })),
    h("span", { class: "bv" }, `${p1(r[metric])} ± ${(r[metric + "_ci95"] * 100).toFixed(1)}`))));
}

function note(rows, metric, what) {
  const sorted = [...rows].sort((a, b) => a[metric] - b[metric]);
  const ours = rows.find((r) => r.algorithm === "pdrr2");
  const best = sorted[0];
  const setting = `With ${LOAD_WORDS[sel.load]} and ${sel.deadlines} deadlines`;
  if (!ours) return "";
  if (best.algorithm !== "pdrr2" && p1(best[metric]) === p1(ours[metric])) {
    return `${setting}, PDRR v2 and ${label(best.algorithm)} are tied for the lowest ${what}, both at ${p1(ours[metric])}.`;
  }
  if (best.algorithm === "pdrr2") {
    const second = sorted[1];
    if (p1(second[metric]) === p1(ours[metric])) {
      return `${setting}, PDRR v2 and ${label(second.algorithm)} are tied for the lowest ${what}, both at ${p1(ours[metric])}.`;
    }
    return `${setting}, PDRR v2 has the lowest ${what}: ${p1(ours[metric])}, against ${p1(second[metric])} for ${label(second.algorithm)}.`;
  }
  return `${setting}, ${label(best.algorithm)} has the lowest ${what} (${p1(best[metric])}); PDRR v2 has ${p1(ours[metric])}.`;
}

/** Plain words for a paired difference (v2 minus EDF + late handling). */
function pairedWords(diff, ci) {
  if (Math.abs(diff) < 1e-12 && Math.abs(ci) < 1e-12) {
    return ["Identical results", "(both missed exactly the same on every workload)", "tie"];
  }
  const lo = (diff - ci) * 100, hi = (diff + ci) * 100, d = Math.abs(diff * 100).toFixed(1);
  const range = `(95% range ${num(lo)} to ${num(hi)} points)`;
  if (hi < 0) return [`v2 better by ${d} points`, range, "better"];
  if (lo > 0) return [`v2 worse by ${d} points`, range, "worse"];
  return ["No clear difference", range, "tie"];
}

function draw() {
  const rows = rowsFor();
  bars("chart-wmr", rows, "weighted_miss_rate");
  bars("chart-mr", rows, "miss_rate");
  setText($("note-wmr"), note(rows, "weighted_miss_rate", "priority-weighted miss rate"));
  setText($("note-mr"), note(rows, "miss_rate", "miss rate"));
  const pc = (r, m) => `${p1(r[m])} ± ${(r[m + "_ci95"] * 100).toFixed(1)}`;
  $("table").replaceChildren(...rows.map((r) => h("tr", { class: r.algorithm === "pdrr2" ? "ours" : "" },
    h("td", { "data-label": "Algorithm" }, label(r.algorithm)),
    h("td", { class: "num", "data-label": "Missed, weighted" }, pc(r, "weighted_miss_rate")),
    h("td", { class: "num", "data-label": "Missed" }, pc(r, "miss_rate")),
    h("td", { class: "num", "data-label": "Average lateness" }, `${r.avg_tardiness.toFixed(1)} s`),
    h("td", { class: "num", "data-label": "Average wait" }, `${r.avg_waiting.toFixed(1)} s`),
    h("td", { class: "num", "data-label": "Average time to finish" }, `${r.avg_turnaround.toFixed(1)} s`),
    h("td", { class: "num", "data-label": "Workers busy" }, p1(r.utilisation)),
    h("td", { class: "num", "data-label": "Job switches" }, Math.round(r.switches).toLocaleString()))));
}

function drawStatic() {
  // paired comparison, every load x deadline setting
  const paired = R.paired.filter((p) => p.experiment === "main" && p.baseline === "edf_late");
  let better = 0, worse = 0, tie = 0;
  $("paired").replaceChildren(...paired.map((p) => {
    const w = pairedWords(p.weighted_miss_rate_diff, p.weighted_miss_rate_diff_ci95);
    const m = pairedWords(p.miss_rate_diff, p.miss_rate_diff_ci95);
    if (w[2] === "better") better++; else if (w[2] === "worse") worse++; else tie++;
    const name = `${LOAD_WORDS[p.load][0].toUpperCase()}${LOAD_WORDS[p.load].slice(1)}, ${p.deadlines} deadlines`;
    return h("tr", {}, h("td", { "data-label": "Setting" }, name),
      h("td", { "data-label": "Missed, weighted" }, h("span", {}, h("strong", {}, w[0]), " ", h("span", { class: "muted" }, w[1]))),
      h("td", { "data-label": "Missed" }, h("span", {}, h("strong", {}, m[0]), " ", h("span", { class: "muted" }, m[1]))));
  }));
  setText($("note-paired"), `On the main measure, PDRR v2 is clearly better in ${better} of ${paired.length} settings, ` +
    `clearly worse in ${worse}, and shows no clear difference in ${tie}. "Points" are percentage points; ` +
    `a difference is only called clear when the whole 95% range is on one side of zero.`);

  // sensitivity tables
  const sens = (rows, key, headId, bodyId, fmtKey) => {
    const keys = [...new Set(rows.map((r) => r[key]))].sort((a, b) => a - b);
    $(headId).replaceChildren(h("tr", {}, h("th", { scope: "col" }, "Algorithm"),
      ...keys.map((k) => h("th", { class: "num", scope: "col" }, fmtKey(k)))));
    $(bodyId).replaceChildren(...R.algorithms.map((a) => h("tr", { class: a.id === "pdrr2" ? "ours" : "" },
      h("td", {}, a.label),
      ...keys.map((k) => { const r = rows.find((x) => x.algorithm === a.id && x[key] === k);
                           return h("td", { class: "num" }, r ? p1(r.weighted_miss_rate) : "–"); }))));
  };
  sens(R.time_slice, "time_slice", "ts-head", "ts-body", (k) => `${k} s`);
  sens(R.estimate_error, "estimate_error", "err-head", "err-body", (k) => (k === 0 ? "Exact" : `± ${Math.round(k * 100)}%`));
  const ts = (s, a) => R.time_slice.find((r) => r.time_slice === s && r.algorithm === a);
  const er = (e, a) => R.estimate_error.find((r) => r.estimate_error === e && r.algorithm === a);
  const smin = Math.min(...R.time_slice.map((r) => r.time_slice)), smax = Math.max(...R.time_slice.map((r) => r.time_slice));
  setText($("note-ts"), `PDRR v2 misses ${p1(ts(smin, "pdrr2").weighted_miss_rate)} with ${smin} s slices and ` +
    `${p1(ts(smax, "pdrr2").weighted_miss_rate)} with ${smax} s slices. FCFS and SJF never pause jobs, so the slice does not affect them.`);
  const emax = Math.max(...R.estimate_error.map((r) => r.estimate_error));
  setText($("note-err"), `When estimates are off by up to ${Math.round(emax * 100)}%, PDRR v2 misses ` +
    `${p1(er(emax, "pdrr2").weighted_miss_rate)} instead of ${p1(er(0, "pdrr2").weighted_miss_rate)}. ` +
    `Algorithms that ignore estimates (FCFS, Round Robin, Priority RR, EDF) do not change.`);
}

async function init() {
  try {
    const res = await api("/api/results");
    $("loading").hidden = true;
    if (!res.available) { $("missing").hidden = false; return; }
    R = res;
    const s = R.settings;
    setText($("basis"), `Based on ${R.seeds.count} simulated workloads per setting (seeds ${R.seeds.first} to ${R.seeds.last}), ` +
      `each with ${s.n_jobs} jobs on ${s.workers} workers, a ${s.time_slice} s time slice and a ${s.switch_cost} s cost for switching jobs. ` +
      `Times are in simulated seconds. Generated ${new Date(R.generated).toLocaleString()}.`);
    segmented("seg-load", LOADS, "load");
    segmented("seg-dl", DLS, "deadlines");
    $("content").hidden = false;
    draw();
    drawStatic();
  } catch (e) {
    $("loading").hidden = true;
    $("error").hidden = false;
    setText($("error"), e.offline ? "Cannot reach the server. Please reload the page to try again." : e.message);
  }
}
document.addEventListener("DOMContentLoaded", init);
