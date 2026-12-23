/* Register: username, email and a password of at least 8 characters.
   The server checks everything again; this page shows the messages next to each field. */
"use strict";
const $ = (id) => document.getElementById(id);
const FIELDS = ["username", "email", "password"];

function showFieldErrors(errors) {
  for (const f of FIELDS) {
    const msg = errors[f] || "";
    $(`e-${f}`).textContent = msg;
    $(`w-${f}`).classList.toggle("invalid", !!msg);
    $(`f-${f}`).classList.toggle("has-error", !!msg);
    $(f).setAttribute("aria-invalid", msg ? "true" : "false");
  }
  const first = FIELDS.find((f) => errors[f]);
  if (first) $(first).focus();
}

function validate(v) {
  const e = {};
  if (!/^[A-Za-z0-9._-]{3,30}$/.test(v.username)) e.username = "Use 3 to 30 characters: letters, numbers, dots, dashes or underscores.";
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email)) e.email = "Enter an email address like name@example.com.";
  if (v.password.length < 8) e.password = "Use at least 8 characters.";
  return e;
}

function serverDown(down) { $("down").hidden = !down; $("card").hidden = down; }

async function register(ev) {
  ev.preventDefault();
  const v = { username: $("username").value.trim(), email: $("email").value.trim(), password: $("password").value };
  const err = $("error");
  err.hidden = true;
  const errors = validate(v);
  showFieldErrors(errors);
  if (Object.keys(errors).length) return;
  const btn = $("submit");
  btn.disabled = true; btn.textContent = "Creating account…";
  try {
    const res = await fetch("/api/auth/register", { method: "POST", headers: { "Content-Type": "application/json" },
                                                    body: JSON.stringify(v) });
    let data = {};
    try { data = await res.json(); } catch (x) { /* no body */ }
    if (res.ok) {
      location.href = `/login?registered=${encodeURIComponent(data.username)}`;
      return;
    }
    if (res.status >= 500) { serverDown(true); return; }
    if (data.fields && Object.keys(data.fields).length) showFieldErrors(data.fields);
    else { err.hidden = false; err.textContent = data.message || "The account could not be created. Please try again."; }
  } catch (e) {
    serverDown(true);
  } finally {
    btn.disabled = false; btn.textContent = "Create account";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  $("form").addEventListener("submit", register);
  $("toggle").addEventListener("click", () => {
    const pw = $("password"), show = pw.type === "password";
    pw.type = show ? "text" : "password";
    $("toggle").textContent = show ? "Hide" : "Show";
    $("toggle").setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
  $("retry").addEventListener("click", async () => {
    try { const r = await fetch("/api/health", { cache: "no-store" }); serverDown(!r.ok); } catch (e) { serverDown(true); }
  });
  $("username").focus();
});
