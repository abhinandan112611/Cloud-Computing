"""FastAPI backend for the live system: the JSON API (/api/...) and the web interface.

* Open http://localhost:8000 - the sign-in page, or the dashboard when signed in.
* Every route needs a signed-in session (checked here on the server) except the
  sign-in / register pages and calls, the CAPTCHA, health and static files.
* The API never schedules anything itself: it reads/writes Redis. Queue order and
  the plain-English reasons come from the SAME shared algorithm code the scheduler uses.
* Developer documentation: /docs (signed-in only; not linked from the interface).
"""
import dataclasses
import json
import os
import time
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from scheduler_core import ALGORITHMS, make_scheduler, compute_metrics
from scheduler_core.algorithms import SET_ASIDE, LATE, Context
from scheduler_core.job import Job, WAITING, RUNNING, DONE, CANCELLED
from live import auth, demo as demo_mod
from live.common import (connect, ensure_config, get_config, now, save_job, load_jobs, load_job,
                         job_key, build_context, HEARTBEAT_TIMEOUT)

WEB = Path(__file__).resolve().parent / "web"
RESULTS = Path(os.environ.get("RESULTS_DIR", Path(__file__).resolve().parent.parent / "results"))

app = FastAPI(
    title="Deadline Scheduler API",
    version="2.0",
    description="Live cloud batch-job scheduler (PDRR v2 and baselines). All endpoints except "
                "auth, CAPTCHA and health need a signed-in session cookie. Times are seconds since "
                "the demo started.",
)
r = connect()
store = auth.AuthStore()
app.include_router(auth.make_router(store))
app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")

PUBLIC_PATHS = {"/login", "/register", "/api/auth/login", "/api/auth/register",
                "/api/auth/captcha", "/api/health"}


@app.middleware("http")
async def require_sign_in(request: Request, call_next):
    """Server-side login check for everything that is not public."""
    path = request.url.path
    if path in PUBLIC_PATHS or path.startswith("/static/"):
        return await call_next(request)
    token = request.cookies.get(auth.COOKIE)
    # Automatic refreshes (header X-Background: 1) do not count as user activity,
    # so an open dashboard still signs out after 30 idle minutes.
    active = request.headers.get("X-Background") != "1"
    user = store.session_user(token, touch=active)
    if user is None:
        if path.startswith("/api/") or path in ("/openapi.json", "/docs", "/redoc"):
            if path.startswith("/api/"):
                return JSONResponse({"code": "NOT_SIGNED_IN", "message": "Please sign in."}, status_code=401)
            return RedirectResponse("/login", status_code=303)
        target = "/login" if path == "/" else f"/login?next={quote(path)}"
        return RedirectResponse(target, status_code=303)
    request.state.user = user
    response = await call_next(request)
    if active:
        store.set_cookie(response, token)    # slide the cookie expiry along with the session
    return response


# ------------------------------------------------------------------ pages
def page(name):
    return FileResponse(WEB / f"{name}.html", headers={"Cache-Control": "no-store"})


@app.get("/", include_in_schema=False)
def dashboard_page():
    return page("dashboard")


@app.get("/submit", include_in_schema=False)
def submit_page():
    return page("submit")


@app.get("/jobs", include_in_schema=False)
def jobs_page():
    return page("jobs")


@app.get("/compare", include_in_schema=False)
def compare_page():
    return page("compare")


@app.get("/login", include_in_schema=False)
def login_page(request: Request):
    if store.session_user(request.cookies.get(auth.COOKIE), touch=False):
        return RedirectResponse("/", status_code=303)
    return page("login")


@app.get("/register", include_in_schema=False)
def register_page(request: Request):
    if store.session_user(request.cookies.get(auth.COOKIE), touch=False):
        return RedirectResponse("/", status_code=303)
    return page("register")


# ------------------------------------------------------------------ request models
class JobIn(BaseModel):
    name: str = Field("job", min_length=1, max_length=60)
    estimated_runtime: float = Field(..., gt=0, le=600, description="seconds of work the user expects")
    actual_runtime: Optional[float] = Field(None, gt=0, le=600,
                                            description="true work in seconds (defaults to the estimate); "
                                                        "hidden from the scheduler")
    priority: int = Field(3, ge=1, le=5, description="1..5, 5 = most important")
    deadline_in: float = Field(..., gt=0, le=86400, description="deadline, seconds after arrival")
    arrival_delay: float = Field(0, ge=0, le=600, description="arrive this many seconds from now")


class PriorityIn(BaseModel):
    priority: int = Field(..., ge=1, le=5)


class ConfigIn(BaseModel):
    algorithm: Optional[str] = Field(None, description=f"one of {list(ALGORITHMS)}")
    alpha: Optional[float] = Field(None, ge=0, le=1)
    time_slice: Optional[float] = Field(None, ge=0.5, le=30)


class DemoIn(BaseModel):
    seed: int = demo_mod.DEMO["seed"]
    n_jobs: int = Field(demo_mod.DEMO["n_jobs"], ge=1, le=100)
    time_scale: float = Field(demo_mod.DEMO["time_scale"], gt=0, le=10,
                              description="multiplies runtimes, arrival gaps and deadlines "
                                          "(2.0 gives a ~3 minute demo)")


# ------------------------------------------------------------------ helpers
ARRIVAL_TOLERANCE = 0.01   # arrival times are rounded to the millisecond
PRIORITY_WORDS = {1: "Lowest", 2: "Low", 3: "Medium", 4: "High", 5: "Highest"}
_plain = make_scheduler("edf")   # only used for its is_late() rule when labelling jobs


def fmt_dur(seconds):
    """2 min 15 s style."""
    s = int(round(abs(seconds)))
    if s < 60:
        return f"{s} s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m} min {s} s" if s else f"{m} min"
    h, m = divmod(m, 60)
    return f"{h} h {m} min" if m else f"{h} h"


def worker_name(wid):
    """worker-2 -> Worker 2"""
    return wid.replace("worker-", "Worker ") if wid else None


def get_or_404(job_id: str) -> Job:
    j = load_job(r, job_id)
    if j is None:
        raise HTTPException(404, "That job no longer exists.")
    return j


def tag_for(j: Job, t: float, group: Optional[str] = None):
    """Status tag shown in the interface: (key, words)."""
    if j.status == RUNNING:
        return "running", "Running"
    if j.status == DONE:
        return ("on_time", "Completed on time") if j.finish_time <= j.deadline + 1e-6 else ("missed", "Missed deadline")
    if j.status == CANCELLED:
        return "cancelled", "Cancelled"
    if j.arrival_time > t + ARRIVAL_TOLERANCE:
        return "upcoming", "Not arrived yet"
    if group == SET_ASIDE:
        return "set_aside", "Set aside"
    if group == LATE or _plain.is_late(j, t):
        return "late", "Late"
    return "waiting", "Waiting"


def other_reason(j: Job, t: float, preemptive: bool, algo_label: str):
    """Plain sentence for jobs that are not in the waiting queue."""
    if j.status == RUNNING:
        why = j.reason or ""
        why = why[len("Runs next because "):] if why.startswith("Runs next because ") else why
        text = f"Running on {worker_name(j.worker) or 'a worker'}."
        if why:
            text += f" It was chosen because {why}"
        if not preemptive:
            text += f" {algo_label} never pauses a job once it has started."
        return text
    if j.status == DONE:
        margin = j.deadline - j.finish_time
        if margin >= -1e-6:
            return f"Finished {fmt_dur(margin)} before its deadline."
        return f"Finished {fmt_dur(margin)} after its deadline."
    if j.status == CANCELLED:
        return "Cancelled by a user, so it will not run again."
    if j.arrival_time > t + ARRIVAL_TOLERANCE:
        return f"Arrives in {fmt_dur(j.arrival_time - t)}. Jobs are only scheduled after they arrive."
    return ""


def job_card(j: Job, t: float, decision=None, preemptive=True, algo_label=""):
    """Everything the interface needs about one job (numbers in seconds)."""
    key, words = tag_for(j, t, decision.group if decision else None)
    est_left = max(j.estimated_runtime - j.work_completed, 0.0)
    progress = min(1.0, j.work_completed / j.actual_runtime) if j.actual_runtime else 0.0
    met = None if j.status != DONE else j.finish_time <= j.deadline + 1e-6
    return {
        "id": j.id, "name": j.name, "tag": key, "tag_text": words,
        "priority": j.priority, "priority_text": PRIORITY_WORDS[j.priority],
        "position": decision.rank + 1 if decision else None,
        "reason": decision.reason if decision else other_reason(j, t, preemptive, algo_label),
        "arrived": j.arrival_time <= t + ARRIVAL_TOLERANCE,
        "arrives_in": round(j.arrival_time - t, 2),
        "time_left": round(j.deadline - t, 2),
        "estimated_runtime": j.estimated_runtime,
        "work_done": round(j.work_completed, 2),
        "work_remaining_estimate": round(est_left, 2),
        "progress": round(progress, 3),
        "worker": worker_name(j.worker) if j.status == RUNNING else None,
        "finished_ago": round(t - j.finish_time, 2) if j.finish_time is not None else None,
        "finish_margin": round(j.deadline - j.finish_time, 2) if j.finish_time is not None else None,
        "deadline_met": met,
        "can_change": j.status in (WAITING, RUNNING),
    }


def current_decisions(cfg, jobs, t):
    """The scheduler's current order for waiting jobs, with reasons (same code as the scheduler)."""
    sched = make_scheduler(cfg["algorithm"], alpha=cfg["alpha"])
    waiting = [j for j in jobs if j.status == WAITING and j.arrival_time <= t]
    idle = sum(1 for w in worker_list() if w["status"] == "idle")
    hidden = [Job.from_dict(j.to_dict(), hide_actual=True) for j in jobs]   # decide without actual runtime
    by_id = {j.id: j for j in hidden}
    ctx = build_context(sched, hidden, t, idle)
    if idle == 0 and ctx.busy_until:
        running = [by_id[j.id] for j in jobs if j.status == RUNNING]
        if sched.preemptive and running:
            # Every worker is busy, but each running job goes back into the queue at the end
            # of its time slice and competes again. So explain the next round of decisions
            # over waiting AND running jobs with every worker choosing, then show only the
            # waiting jobs, renumbered. (Same scheduling code; only the inputs differ.)
            n_workers = max(1, sum(1 for w in worker_list() if w["status"] != "dead"))
            ctx = Context(free_workers=n_workers, busy_until=[], switch_cost=0.0, current_job=None)
            waiting_ids = {j.id for j in waiting}
            full = sched.explain([by_id[j.id] for j in waiting] + running, t, ctx)
            kept = [d for d in full if d.job.id in waiting_ids]
            return sched, [dataclasses.replace(d, rank=k) for k, d in enumerate(kept)]
        # Non-preemptive: running jobs keep their workers, so show the decision made when
        # the next worker becomes free (the soonest-finishing busy worker chooses).
        ctx.busy_until = sorted(ctx.busy_until)[1:]
    return sched, sched.explain([by_id[j.id] for j in waiting], t, ctx)


def worker_list():
    out = []
    for wid in sorted(r.smembers("workers")):
        w = r.hgetall(f"worker:{wid}")
        age = time.time() - float(w.get("heartbeat", 0))
        alive = age < HEARTBEAT_TIMEOUT
        out.append({"id": wid, "name": worker_name(wid),
                    "status": w.get("status") if alive else "dead",
                    "job_id": (w.get("job_id") or None) if alive else None,
                    "seconds_since_heartbeat": round(age, 2),
                    "busy_time": round(float(w.get("busy_time", 0)), 2),
                    "switches": int(w.get("switches", 0)),
                    "slice_start": float(w["slice_start"]) if w.get("slice_start") else None})
    return out


def metrics_for(jobs, t, workers):
    busy = sum(w["busy_time"] for w in workers)
    return compute_metrics([j for j in jobs if j.status == DONE], max(len(workers), 1), busy,
                           sum(w["switches"] for w in workers), start_time=0.0, end_time=max(t, 1e-9))


# ------------------------------------------------------------------ system
@app.get("/api/health", tags=["system"])
def health():
    try:
        redis_ok = bool(r.ping())
    except Exception:
        redis_ok = False
    return {"ok": True, "redis": redis_ok}


@app.get("/api/workers", tags=["system"])
def workers():
    return worker_list()


# ------------------------------------------------------------------ jobs
@app.post("/api/jobs", status_code=201, tags=["jobs"])
def submit_job(body: JobIn):
    """Submit a job. It arrives now (or after `arrival_delay` seconds)."""
    t = now(r)
    arrival = round(t + body.arrival_delay, 3)
    job_id = f"J{r.incr('job_seq'):04d}"
    job = Job(id=job_id, name=body.name.strip() or "Job", arrival_time=arrival,
              estimated_runtime=body.estimated_runtime,
              actual_runtime=body.actual_runtime or body.estimated_runtime,
              priority=body.priority, deadline=round(arrival + body.deadline_in, 3))
    save_job(r, job)
    note_demo_change("extra jobs were submitted")
    return job_card(job, t)


@app.get("/api/jobs", tags=["jobs"])
def list_jobs(status: Optional[str] = None):
    """All jobs (newest first), each with its status tag and plain-English reason."""
    cfg = get_config(r)
    t = now(r, cfg)
    jobs = load_jobs(r)
    sched, decisions = current_decisions(cfg, jobs, t)
    dec = {d.job.id: d for d in decisions}
    cards = [job_card(j, t, dec.get(j.id), sched.preemptive, sched.label) for j in reversed(jobs)]
    return [c for c in cards if status is None or c["tag"] == status]


@app.get("/api/jobs/{job_id}", tags=["jobs"])
def get_job(job_id: str):
    cfg = get_config(r)
    t = now(r, cfg)
    j = get_or_404(job_id)
    sched, decisions = current_decisions(cfg, load_jobs(r), t)
    dec = {d.job.id: d for d in decisions}
    return job_card(j, t, dec.get(j.id), sched.preemptive, sched.label)


@app.patch("/api/jobs/{job_id}/priority", tags=["jobs"])
def change_priority(job_id: str, body: PriorityIn):
    """Change a job's priority. The scheduler uses it at its next decision (within ~0.1 s)."""
    j = get_or_404(job_id)
    if j.status in (DONE, CANCELLED):
        raise HTTPException(409, "This job has already finished, so its priority cannot change.")
    if body.priority != j.priority:
        r.hset(job_key(job_id), "priority", body.priority)
        note_demo_change("priorities were changed")
    return get_job(job_id)


@app.post("/api/jobs/{job_id}/cancel", tags=["jobs"])
def cancel_job(job_id: str):
    """Cancel a waiting or running job (a running job stops within one work step)."""
    j = get_or_404(job_id)
    if j.status in (DONE, CANCELLED):
        raise HTTPException(409, "This job has already finished, so it cannot be cancelled.")
    r.hset(job_key(job_id), mapping={"status": CANCELLED, "worker": ""})
    note_demo_change("jobs were cancelled")
    return get_job(job_id)


# ------------------------------------------------------------------ scheduler views
@app.get("/api/queue", tags=["scheduler"])
def queue():
    """Waiting jobs in the order the current algorithm would run them, with reasons and PDRR v1 scores."""
    cfg = get_config(r)
    t = now(r, cfg)
    jobs = load_jobs(r)
    sched, decisions = current_decisions(cfg, jobs, t)
    v1 = make_scheduler("pdrr", alpha=cfg["alpha"])
    order = []
    for d in decisions:
        j = d.job
        tl = j.deadline - t
        order.append({"position": d.rank + 1, "id": j.id, "name": j.name, "priority": j.priority,
                      "group": d.group, "reason": d.reason, "time_left": round(tl, 3),
                      "remaining_estimate": round(v1.remaining(j), 3), "late": v1.is_late(j, t),
                      "urgency": round(v1.urgency(j, t), 4) if tl > 0 else None,
                      "pdrr_v1_score": v1.score(j, t)})
    running = [{"id": j.id, "name": j.name, "worker": j.worker, "priority": j.priority,
                "work_completed": round(j.work_completed, 2)} for j in jobs if j.status == RUNNING]
    return {"now": round(t, 3), "algorithm": cfg["algorithm"], "alpha": cfg["alpha"],
            "time_slice": cfg["time_slice"], "queue": order, "running": running,
            "not_yet_arrived": sum(1 for j in jobs if j.status == WAITING and j.arrival_time > t)}


@app.get("/api/metrics", tags=["scheduler"])
def metrics():
    """Same metrics as the simulator, computed over finished jobs."""
    cfg = get_config(r)
    t = now(r, cfg)
    jobs = load_jobs(r)
    counts = {s: sum(1 for j in jobs if j.status == s) for s in (WAITING, RUNNING, DONE, CANCELLED)}
    counts["not_yet_arrived"] = sum(1 for j in jobs if j.status == WAITING and j.arrival_time > t)
    return {"now": round(t, 3), "algorithm": cfg["algorithm"], "counts": counts,
            "all_finished": counts[WAITING] == 0 and counts[RUNNING] == 0 and len(jobs) > 0,
            "metrics": metrics_for(jobs, t, worker_list())}


@app.get("/api/dashboard", tags=["scheduler"])
def dashboard():
    """Everything the dashboard shows, in one call (polled about once a second)."""
    cfg = get_config(r)
    t = now(r, cfg)
    jobs = load_jobs(r)
    ws = worker_list()
    sched, decisions = current_decisions(cfg, jobs, t)
    dec = {d.job.id: d for d in decisions}
    cards = {j.id: job_card(j, t, dec.get(j.id), sched.preemptive, sched.label) for j in jobs}
    by_id = {j.id: j for j in jobs}

    running = sorted((j for j in jobs if j.status == RUNNING), key=lambda j: j.worker or "")
    upcoming = sorted((j for j in jobs if j.status == WAITING and j.arrival_time > t),
                      key=lambda j: j.arrival_time)
    finished = sorted((j for j in jobs if j.status in (DONE, CANCELLED)),
                      key=lambda j: -(j.finish_time or j.arrival_time))

    missed = sum(1 for j in jobs if (j.status == DONE and j.finish_time > j.deadline + 1e-6)
                 or (j.status in (WAITING, RUNNING) and t > j.deadline))
    busy = sum(1 for w in ws if w["status"] in ("busy", "assigned"))

    # timeline: last 3 minutes of slices, plus the slices running right now
    window = 180.0
    segments = []
    for raw in r.lrange("timeline", -400, -1):
        e = json.loads(raw)
        if e["end"] >= t - window and e["job"] in by_id:
            segments.append({"worker": worker_name(e["worker"]), "job": e["job"],
                             "name": by_id[e["job"]].name, "start": e["start"], "end": e["end"]})
    for w in ws:
        if w["status"] == "busy" and w["job_id"] in by_id and w["slice_start"] is not None:
            segments.append({"worker": w["name"], "job": w["job_id"], "name": by_id[w["job_id"]].name,
                             "start": w["slice_start"], "end": round(t, 2), "now": True})

    alg = ALGORITHMS[cfg["algorithm"]]
    return {
        "now": round(t, 2),
        "algorithm": {"id": alg.name, "label": alg.label, "description": alg.description,
                      "preemptive": alg.preemptive},
        "alpha": cfg["alpha"], "time_slice": cfg["time_slice"],
        "summary": {"waiting": sum(1 for j in jobs if j.status == WAITING and j.arrival_time <= t),
                    "running": len(running), "completed": sum(1 for j in jobs if j.status == DONE),
                    "missed": missed, "workers_busy": busy,
                    "workers_total": sum(1 for w in ws if w["status"] != "dead"),
                    "arriving_later": len(upcoming), "total": len(jobs)},
        "order": {"running": [j.id for j in running], "queue": [d.job.id for d in decisions],
                  "upcoming": [j.id for j in upcoming], "finished": [j.id for j in finished]},
        "jobs": cards,
        "workers": [{"id": w["id"], "name": w["name"], "status": w["status"],
                     "job": cards.get(w["job_id"]) if w["job_id"] else None,
                     "busy_time": w["busy_time"]} for w in ws],
        "timeline": {"window": window, "now": round(t, 2), "segments": segments},
        "demo": demo_live(jobs, t),
    }


@app.get("/api/algorithms", tags=["config"])
def algorithms():
    order = ["pdrr2", "edf_late", "edf", "pdrr", "prr", "rr", "sjf", "fcfs"]
    return [{"id": n, "label": ALGORITHMS[n].label, "description": ALGORITHMS[n].description,
             "preemptive": ALGORITHMS[n].preemptive} for n in order]


@app.get("/api/config", tags=["config"])
def get_cfg():
    cfg = get_config(r)
    return {k: cfg[k] for k in ("algorithm", "alpha", "time_slice")}


@app.put("/api/config", tags=["config"])
def set_cfg(body: ConfigIn):
    """Switch algorithm and/or change alpha and the time slice (applies at the next decision)."""
    if body.algorithm is not None and body.algorithm not in ALGORITHMS:
        raise HTTPException(422, "Unknown algorithm.")
    before = get_config(r)
    for k, v in body.model_dump(exclude_none=True).items():
        r.hset("cfg", k, v)
    if body.algorithm is not None and body.algorithm != before["algorithm"]:
        note_demo_change("the algorithm was changed")
    if body.time_slice is not None and float(body.time_slice) != before["time_slice"]:
        note_demo_change("the time slice was changed")
    return get_cfg()


# ------------------------------------------------------------------ demo
# Redis: demo (hash: seed, n_jobs, time_scale of the loaded demo), demo:ids (set of its job ids),
# demo:changes (set of plain-word changes a user made during the run, e.g. a priority change).
DEMO_KEYS = ("demo", "demo:ids", "demo:changes")


def note_demo_change(words):
    """Remember that the live demo no longer matches the original demo jobs."""
    if r.exists("demo"):
        r.sadd("demo:changes", words)


def demo_settings():
    """seed, n_jobs, time_scale of the loaded demo (or of the default demo if none is loaded)."""
    d = r.hgetall("demo")
    if not d:
        return dict(seed=demo_mod.DEMO["seed"], n_jobs=demo_mod.DEMO["n_jobs"],
                    time_scale=demo_mod.DEMO["time_scale"])
    return dict(seed=int(d["seed"]), n_jobs=int(d["n_jobs"]), time_scale=float(d["time_scale"]))


def demo_live(jobs, t):
    """The live run of the demo for the dashboard (None when no demo is loaded)."""
    ids = r.smembers("demo:ids")
    if not ids:
        return None
    out = demo_mod.live_summary([j for j in jobs if j.id in ids], t)
    out["changes"] = sorted(r.smembers("demo:changes"))
    return out


@app.post("/api/demo/reset", tags=["demo"])
def reset_demo():
    """Delete all jobs, zero the worker counters and restart the demo clock.
    Algorithm settings and user accounts are kept."""
    ids = r.zrange("jobs", 0, -1)
    pipe = r.pipeline()
    for i in ids:
        pipe.delete(job_key(i))
    pipe.delete("jobs", "job_seq", "timeline", *DEMO_KEYS)
    for wid in r.smembers("workers"):
        pipe.delete(f"assign:{wid}")
        pipe.hset(f"worker:{wid}", mapping={"busy_time": 0, "switches": 0, "last_job": ""})
    pipe.hset("cfg", "epoch", repr(time.time()))
    pipe.execute()
    return {"reset": True, "deleted_jobs": len(ids)}


@app.post("/api/demo/load", tags=["demo"])
def load_demo(body: DemoIn = DemoIn()):
    """Reset, then load the seeded demo workload: an overloaded system (load 1.5 on 3 workers,
    tight deadlines, exact estimates). Selects PDRR v2 with a 2 second time slice.
    Uses the simulator's workload generator; jobs arrive over roughly the first 100 s."""
    reset_demo()
    r.hset("cfg", mapping={"algorithm": demo_mod.DEMO_ALGORITHM, "time_slice": demo_mod.DEMO_TIME_SLICE})
    t = now(r)
    jobs = demo_mod.demo_jobs(body.seed, body.n_jobs, body.time_scale)
    ids = []
    for j in jobs:
        j.arrival_time = round(t + j.arrival_time, 3)
        j.deadline = round(t + j.deadline, 3)
        j.id = f"J{r.incr('job_seq'):04d}"
        ids.append(j.id)
        save_job(r, j)
    r.hset("demo", mapping={"seed": body.seed, "n_jobs": body.n_jobs, "time_scale": body.time_scale})
    r.sadd("demo:ids", *ids)
    return {"loaded": len(jobs), "total_work_seconds": round(sum(j.actual_runtime for j in jobs), 1),
            "last_arrival_in": round(max(j.arrival_time for j in jobs) - t, 1),
            "algorithm": demo_mod.DEMO_ALGORITHM, "time_slice": demo_mod.DEMO_TIME_SLICE}


@app.get("/api/demo/comparison", tags=["demo"])
def demo_comparison():
    """Every algorithm on the original demo jobs, run in the real simulator
    (3 workers, 2 s time slice, no switching cost), best first."""
    return demo_mod.comparison(**demo_settings())


# ------------------------------------------------------------------ simulator results
@app.get("/api/results", tags=["results"])
def results():
    """Final simulator results (written by `python -m sim.experiments`)."""
    f = RESULTS / "web_results.json"
    if not f.exists():
        return {"available": False}
    return {"available": True, **json.loads(f.read_text())}
