/* Sign-in page: clear errors, increasing waits, CAPTCHA after repeated failures,
   lockout countdown and a "Server not available" screen. All checks are enforced
   by the server; this page only explains them. */
"use strict";
const $ = (id) => document.getElementById(id);
let captchaId = null;
let waitUntil = 0;          // ms timestamp; the button is disabled until then
let waitKind = null;        // "locked" or "delay"
let waitUser = "";          // the username the wait belongs to
let timer = null;

function fmtDuration(sec) {
  let s = Math.max(0, Math.ceil(sec));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60); s %= 60;
  return s ? `${m} min ${s} s` : `${m} min`;
}

function showError(text) { const e = $("error"); e.hidden = !text; e.textContent = text || ""; }

function setInvalid(on) {
  for (const id of ["w-username", "w-password"]) $(id).classList.toggle("invalid", on);
}

function tick() {
  const left = (waitUntil - Date.now()) / 1000;
  const btn = $("submit");
  if (left <= 0) {
    clearInterval(timer); timer = null; waitUntil = 0;
    $("wait").hidden = true;
    if (waitKind === "locked") showError("");
    waitKind = null;
    btn.disabled = false; btn.textContent = "Sign in";
    return;
  }
  btn.disabled = true;
  btn.textContent = `Wait ${fmtDuration(left)}`;
  if (waitKind === "locked") {
    showError(`Too many failed attempts. This account is locked. Try again in ${fmtDuration(left)}.`);
  } else {
    $("wait").hidden = false;
    $("wait").textContent = `Please wait ${fmtDuration(left)} before trying again.`;
  }
}

function startWait(seconds, kind) {
  waitUser = $("username").value.trim().toLowerCase();
  waitUntil = Date.now() + seconds * 1000;
  waitKind = kind;
  if (!timer) timer = setInterval(tick, 250);
  tick();
}

function clearWait() {
  if (timer) clearInterval(timer);
  timer = null; waitUntil = 0; waitKind = null;
  $("wait").hidden = true;
  $("submit").disabled = false; $("submit").textContent = "Sign in";
}

async function loadCaptcha() {
  $("captcha").hidden = false;
  $("captcha-answer").value = "";
  $("captcha-new").disabled = true;
  try {
    const res = await fetch("/api/auth/captcha", { cache: "no-store" });
    const data = await res.json();
    captchaId = data.captcha_id;
    $("captcha-img").src = data.image;   // a data: URL created by the server
  } catch (e) {
    showError("Could not load the picture. Select \"Get a new picture\" to try again.");
  } finally {
    $("captcha-new").disabled = false;
  }
}

function serverDown(down) {
  $("down").hidden = !down;
  $("card").hidden = down;
  if (down) $("retry").focus();
}

async function checkServer() {
  $("retry").disabled = true; $("retry").textContent = "Checking…";
  try {
    const res = await fetch("/api/health", { cache: "no-store" });
    serverDown(!res.ok);
  } catch (e) {
    serverDown(true);
  } finally {
    $("retry").disabled = false; $("retry").textContent = "Try again";
  }
}

function safeNext() {
  const next = new URLSearchParams(location.search).get("next") || "/";
  return next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

async function signIn(e) {
  e.preventDefault();
  if (waitUntil > Date.now()) return;
  const username = $("username").value.trim();
  const password = $("password").value;
  showError(""); setInvalid(false);
  if (!username || !password) {
    showError("Enter your username and password.");
    setInvalid(true);
    (username ? $("password") : $("username")).focus();
    return;
  }
  const body = { username, password };
  if (!$("captcha").hidden) {
    if (!$("captcha-answer").value.trim()) { showError("Type the characters shown in the picture."); $("captcha-answer").focus(); return; }
    body.captcha_id = captchaId;
    body.captcha_answer = $("captcha-answer").value.trim();
  }
  const btn = $("submit");
  btn.disabled = true; btn.textContent = "Signing in…";
  let res, data = {};
  try {
    res = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
                                          body: JSON.stringify(body), credentials: "same-origin" });
    try { data = await res.json(); } catch (x) { /* no body */ }
  } catch (err) {
    btn.disabled = false; btn.textContent = "Sign in";
    serverDown(true);
    return;
  }
  btn.disabled = false; btn.textContent = "Sign in";
  if (res.ok) { location.href = safeNext(); return; }
  if (res.status >= 500) { serverDown(true); return; }

  switch (data.code) {
    case "ACCOUNT_LOCKED":
      startWait(data.retry_after_seconds || 60, "locked");
      break;
    case "TOO_SOON":
      startWait(data.retry_after_seconds || 1, "delay");
      break;
    case "INVALID_CREDENTIALS":
      showError("The username or password is not correct. Check them and try again.");
      setInvalid(true);
      if (data.retry_after_seconds) startWait(data.retry_after_seconds, "delay");
      break;
    case "CAPTCHA_REQUIRED":
    case "CAPTCHA_INVALID":
      showError(data.message);
      break;
    default:
      showError(data.message || "Signing in did not work. Please try again.");
  }
  // every CAPTCHA can only be used once: get a fresh one whenever it is needed
  if (data.captcha_required) await loadCaptcha();
  else { $("captcha").hidden = true; captchaId = null; }
}

document.addEventListener("DOMContentLoaded", () => {
  const q = new URLSearchParams(location.search);
  const info = $("info");
  if (q.get("expired")) { info.hidden = false; info.textContent = "Your session has ended. Please sign in again."; }
  if (q.get("signedout")) { info.hidden = false; info.textContent = "You have signed out."; }
  if (q.get("registered")) {
    info.hidden = false; info.textContent = "Your account was created. You can now sign in.";
    $("username").value = q.get("registered");
  }
  $("form").addEventListener("submit", signIn);
  $("toggle").addEventListener("click", () => {
    const pw = $("password"), show = pw.type === "password";
    pw.type = show ? "text" : "password";
    $("toggle").textContent = show ? "Hide" : "Show";
    $("toggle").setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
  // the delay and lockout belong to a username: typing another one clears them
  $("username").addEventListener("input", () => {
    if (waitUntil && $("username").value.trim().toLowerCase() !== waitUser) { clearWait(); showError(""); }
  });
  $("captcha-new").addEventListener("click", loadCaptcha);
  $("retry").addEventListener("click", checkServer);
  checkServer();
  (q.get("registered") ? $("password") : $("username")).focus();
});
