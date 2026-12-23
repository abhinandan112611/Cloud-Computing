/* Shared helpers for every signed-in page.
   All user-entered text is inserted with textContent (never as HTML). */
"use strict";

/** Create an element. Children may be nodes or strings (strings become text). */
function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

/** Set text only when it changed (avoids flicker and keeps selections). */
function setText(el, text) {
  if (el && el.textContent !== text) el.textContent = text;
}

/** 135 -> "2 min 15 s" */
function fmtDuration(sec) {
  let s = Math.max(0, Math.round(sec));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60); s %= 60;
  if (m < 60) return s ? `${m} min ${s} s` : `${m} min`;
  const hrs = Math.floor(m / 60);
  return m % 60 ? `${hrs} h ${m % 60} min` : `${hrs} h`;
}

function dueText(secondsLeft) {
  return secondsLeft >= 0 ? `Due in ${fmtDuration(secondsLeft)}` : `Overdue by ${fmtDuration(-secondsLeft)}`;
}

const PRIORITY_WORDS = { 1: "Lowest", 2: "Low", 3: "Medium", 4: "High", 5: "Highest" };
function priorityText(p) { return `${p} – ${PRIORITY_WORDS[p]}`; }

function tag(key, text) { return h("span", { class: `tag t-${key}` }, text); }

function pct(x, digits = 0) { return `${(x * 100).toFixed(digits)}%`; }

/** fetch wrapper: JSON in/out, same-origin cookie, sends people to sign-in when the session has ended. */
async function api(path, { method = "GET", body, background = false } = {}) {
  const headers = { "Accept": "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (background) headers["X-Background"] = "1";
  let res;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body),
                              credentials: "same-origin", cache: "no-store" });
  } catch (e) {
    const err = new Error("Cannot reach the server."); err.offline = true; throw err;
  }
  if (res.status === 401) {
    const next = encodeURIComponent(location.pathname + location.search);
    location.href = `/login?expired=1&next=${next}`;
    throw new Error("Signed out.");
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* empty body */ }
  if (!res.ok) {
    let msg = "Something went wrong. Please try again.";
    if (data && typeof data.detail === "string") msg = data.detail;
    else if (data && typeof data.message === "string") msg = data.message;
    else if (res.status === 422) msg = "Some of the values were not accepted. Please check them.";
    const err = new Error(msg); err.status = res.status; err.data = data; throw err;
  }
  return data;
}

/** Ask for confirmation with an in-page dialog. Resolves true/false. */
function confirmAction({ title, text, confirmLabel, danger = true }) {
  return new Promise((resolve) => {
    const dlg = h("dialog", { class: "confirm", "aria-labelledby": "confirm-title" });
    const yes = h("button", { class: `btn ${danger ? "danger" : ""}`, type: "button" }, confirmLabel);
    const no = h("button", { class: "btn secondary", type: "button" }, "Go back");
    dlg.append(h("h2", { id: "confirm-title" }, title), h("p", {}, text), h("div", { class: "btn-row" }, yes, no));
    document.body.append(dlg);
    const done = (v) => { dlg.close(); dlg.remove(); resolve(v); };
    yes.addEventListener("click", () => done(true));
    no.addEventListener("click", () => done(false));
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); done(false); });
    dlg.showModal();
    no.focus();
  });
}

/** Header: username and log out. */
async function initHeader() {
  const who = document.getElementById("who");
  try {
    const me = await api("/api/auth/me");
    setText(who, me.username);
  } catch (e) { /* api() redirects when signed out */ }
  document.getElementById("logout").addEventListener("click", async () => {
    try { await api("/api/auth/logout", { method: "POST" }); } catch (e) { /* ignore */ }
    location.href = "/login?signedout=1";
  });
}

document.addEventListener("DOMContentLoaded", initHeader);
