/* Submit a job: clear validation, a warning when the deadline is shorter than the runtime. */
"use strict";
const $ = (id) => document.getElementById(id);

function values() {
  return {
    name: $("name").value.trim(),
    runtime: Number($("runtime").value) * Number($("runtime-unit").value),
    runtimeRaw: $("runtime").value.trim(),
    deadline: Number($("deadline").value) * Number($("deadline-unit").value),
    deadlineRaw: $("deadline").value.trim(),
    priority: Number(document.querySelector("input[name=priority]:checked").value),
  };
}

function validate(v) {
  const errors = {};
  if (!v.name) errors.name = "Enter a job name.";
  else if (v.name.length > 60) errors.name = "Use 60 characters or fewer.";
  if (!v.runtimeRaw) errors.runtime = "Enter the estimated runtime.";
  else if (!(v.runtime >= 1)) errors.runtime = "The runtime must be at least 1 second.";
  else if (v.runtime > 600) errors.runtime = "The runtime must be 10 minutes or less.";
  if (!v.deadlineRaw) errors.deadline = "Enter how long from now the job must be finished.";
  else if (!(v.deadline >= 1)) errors.deadline = "The deadline must be at least 1 second from now.";
  else if (v.deadline > 86400) errors.deadline = "The deadline must be within 24 hours.";
  return errors;
}

function showErrors(errors) {
  for (const f of ["name", "runtime", "deadline"]) {
    const msg = errors[f] || "";
    setText($(`e-${f}`), msg);
    $(`f-${f}`).classList.toggle("has-error", !!msg);
    $(f).setAttribute("aria-invalid", msg ? "true" : "false");
  }
  const list = Object.values(errors);
  const box = $("errors");
  box.hidden = list.length === 0;
  if (list.length) {
    box.replaceChildren(h("p", { style: "margin:0 0 6px" }, "There is a problem"),
      h("ul", { style: "margin:0;padding-left:20px;font-weight:400" }, ...list.map((m) => h("li", {}, m))));
    box.focus();
  }
}

function updateWarning() {
  const v = values();
  const warn = $("warn");
  if (v.runtime >= 1 && v.deadline >= 1 && v.deadline < v.runtime) {
    warn.hidden = false;
    warn.replaceChildren(h("strong", {}, "This deadline is shorter than the runtime."),
      ` The job needs about ${fmtDuration(v.runtime)} of work but is due in ${fmtDuration(v.deadline)}, so it will miss its deadline. You can still submit it.`);
  } else {
    warn.hidden = true;
  }
}

async function submit(e) {
  e.preventDefault();
  const v = values();
  const errors = validate(v);
  showErrors(errors);
  if (Object.keys(errors).length) return;
  $("submit").disabled = true;
  try {
    const job = await api("/api/jobs", { method: "POST",
      body: { name: v.name, estimated_runtime: v.runtime, priority: v.priority, deadline_in: v.deadline } });
    const done = $("done");
    done.hidden = false;
    done.replaceChildren(h("strong", {}, `${job.name} was submitted. `),
      `It is due in ${fmtDuration(v.deadline)}. `, h("a", { href: "/" }, "See it on the dashboard"), " or submit another job.");
    $("form").reset();
    updateWarning();
    $("name").focus();
  } catch (err) {
    showErrors({});
    const box = $("errors");
    box.hidden = false;
    box.replaceChildren(h("p", { style: "margin:0" },
      err.offline ? "Cannot reach the server. Your job was not submitted. Please try again." : err.message));
    box.focus();
  } finally {
    $("submit").disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  $("form").addEventListener("submit", submit);
  for (const id of ["runtime", "runtime-unit", "deadline", "deadline-unit"]) $(id).addEventListener("input", updateWarning);
});
