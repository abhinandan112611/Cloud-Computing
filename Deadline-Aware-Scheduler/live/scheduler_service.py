"""The single scheduler process of the live system.

Every 0.1 s it:
  1. marks workers with no recent heartbeat as dead and returns their job to the queue;
  2. reads all jobs from Redis (WITHOUT the actual runtime);
  3. asks the shared algorithm (scheduler_core) to order the waiting jobs;
  4. gives each free worker the next best job.

Because jobs and priorities are re-read on every loop, a priority change
takes effect at the very next scheduling decision.
"""
import time

from scheduler_core import make_scheduler
from scheduler_core.job import WAITING, RUNNING
from live.common import (connect, ensure_config, get_config, now, load_jobs, job_key,
                         build_context, HEARTBEAT_TIMEOUT, ASSIGN_LUA, REQUEUE_LUA)

LOOP_DELAY = 0.1


def check_workers(r, requeue):
    """Return the ids of workers that are alive and idle. Handle dead workers."""
    free = []
    for wid in sorted(r.smembers("workers")):
        w = r.hgetall(f"worker:{wid}")
        alive = time.time() - float(w.get("heartbeat", 0)) < HEARTBEAT_TIMEOUT
        if not alive:
            if w.get("status") != "dead":
                job_id = w.get("job_id")
                if job_id and requeue(keys=[job_key(job_id)], args=[wid]):
                    print(f"worker {wid} stopped responding: job {job_id} returned to queue", flush=True)
                r.delete(f"assign:{wid}")
                r.hset(f"worker:{wid}", mapping={"status": "dead", "job_id": ""})
            continue
        if w.get("status") == "idle":
            free.append(wid)
    return free


def main():
    r = connect()
    ensure_config(r)
    assign = r.register_script(ASSIGN_LUA)
    requeue = r.register_script(REQUEUE_LUA)
    print("scheduler started", flush=True)
    while True:
        cfg = get_config(r)
        free = check_workers(r, requeue)
        if free:
            t = now(r, cfg)
            sched = make_scheduler(cfg["algorithm"], alpha=cfg["alpha"])
            jobs = load_jobs(r, hide_actual=True)          # the scheduler never sees actual runtime
            waiting = [j for j in jobs if j.status == WAITING and j.arrival_time <= t]
            # Free workers choose one after another. After each choice the decision is
            # re-made for the next worker, with the chosen job now counted as running.
            for i, wid in enumerate(free):
                if not waiting:
                    break
                current = r.hget(f"worker:{wid}", "last_job") or None   # "keep the running job" tie-break
                ctx = build_context(sched, jobs, t, len(free) - i, current)
                d = sched.explain(waiting, t, ctx)[0]                    # <-- shared scheduling logic
                waiting = [j for j in waiting if j is not d.job]
                if assign(keys=[job_key(d.job.id)], args=[wid]):        # atomic: only if still waiting
                    d.job.status = RUNNING
                    r.hset(job_key(d.job.id), "reason", d.reason)       # why it was chosen (shown in the UI)
                    r.hset(f"worker:{wid}", mapping={"status": "assigned", "job_id": d.job.id})
                    r.rpush(f"assign:{wid}", d.job.id)
        time.sleep(LOOP_DELAY)


if __name__ == "__main__":
    main()
