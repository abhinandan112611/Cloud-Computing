"""A worker container.

It waits for the scheduler to hand it a job, then does real CPU work in small
steps (STEP = 0.1 s of SHA-256 hashing). After every step it saves progress
to Redis, so if it dies the job can resume on another worker from the last
saved point. At the end of a time slice it gives the job back to the scheduler
(unless the current algorithm is non-preemptive, e.g. FCFS or SJF).

Every write to the job goes through a Lua script that first checks this
worker still owns the job, so a worker that was declared dead can never add
progress to a job that has moved to another worker.
"""
import hashlib
import json
import os
import socket
import time

from scheduler_core import ALGORITHMS
from live.common import (connect, ensure_config, get_config, now, job_key, STEP,
                         PROGRESS_LUA, OWNER_UPDATE_LUA)

WORKER_ID = os.environ.get("WORKER_ID") or socket.gethostname()


def burn_cpu(seconds):
    """Real CPU work: hash a buffer repeatedly for `seconds`."""
    buf = os.urandom(1024)
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        buf = hashlib.sha256(buf).digest() * 32


class Worker:
    def __init__(self):
        self.r = connect()
        ensure_config(self.r)
        self.key = f"worker:{WORKER_ID}"
        self.progress = self.r.register_script(PROGRESS_LUA)
        self.owner_update = self.r.register_script(OWNER_UPDATE_LUA)
        self.last_job = None

    def heartbeat(self):
        self.r.hset(self.key, "heartbeat", repr(time.time()))

    def register(self):
        self.r.sadd("workers", WORKER_ID)
        self.r.hset(self.key, mapping={"status": "idle", "job_id": "", "heartbeat": repr(time.time())})
        self.r.hsetnx(self.key, "busy_time", "0")
        self.r.hsetnx(self.key, "switches", "0")
        print(f"worker {WORKER_ID} ready", flush=True)

    def update_job(self, job_id, **fields):
        args = [WORKER_ID]
        for k, v in fields.items():
            args += [k, str(v)]
        return self.owner_update(keys=[job_key(job_id)], args=args)

    def record_timeline(self, job_id, start, end):
        """Remember which job ran on which worker, for the dashboard timeline."""
        if end - start > 0.05:
            self.r.rpush("timeline", json.dumps({"worker": WORKER_ID, "job": job_id,
                                                 "start": round(start, 2), "end": round(end, 2)}))
            self.r.ltrim("timeline", -600, -1)

    def run_slice(self, job_id):
        """Run one slice, then record it on the timeline."""
        start = now(self.r)
        self.r.hset(self.key, "slice_start", round(start, 2))
        result = self._run_slice(job_id)
        self.r.hset(self.key, "slice_start", "")
        if result != "not-mine":
            self.record_timeline(job_id, start, now(self.r))
        # remember the job for the scheduler's "keep the running job" tie-break
        self.r.hset(self.key, "last_job", job_id if result == "slice-end" else "")
        return result

    def _run_slice(self, job_id):
        """Run one time slice of a job (or until it finishes / is cancelled / taken away)."""
        r = self.r
        job = r.hgetall(job_key(job_id))
        if job.get("worker") != WORKER_ID or job.get("status") != "running":
            return "not-mine"
        if self.last_job is not None and self.last_job != job_id:
            r.hincrby(self.key, "switches", 1)
        self.last_job = job_id
        r.hset(self.key, mapping={"status": "busy", "job_id": job_id})
        if not job.get("start_time"):
            self.update_job(job_id, start_time=round(now(r), 3))

        actual = float(job["actual_runtime"])
        done = float(job["work_completed"])
        slice_start = time.time()
        while True:
            step = min(STEP, actual - done)
            t0 = time.perf_counter()
            burn_cpu(step)
            worked = time.perf_counter() - t0
            new_total = self.progress(keys=[job_key(job_id)], args=[WORKER_ID, repr(worked)])
            self.heartbeat()
            if new_total is None:                # cancelled, reset or given to another worker
                return "lost"
            r.hincrbyfloat(self.key, "busy_time", worked)
            done = float(new_total)
            t = round(now(r), 3)
            if done >= actual - 1e-6:
                self.update_job(job_id, status="done", finish_time=t, last_run_time=t, worker="")
                return "done"
            cfg = get_config(r)
            preemptive = ALGORITHMS[cfg["algorithm"]].preemptive
            if preemptive and time.time() - slice_start >= cfg["time_slice"] - 1e-6:
                self.update_job(job_id, status="waiting", last_run_time=t, worker="")
                return "slice-end"

    def loop(self):
        self.register()
        while True:
            self.heartbeat()
            item = self.r.blpop(f"assign:{WORKER_ID}", timeout=1)
            if item is None:
                # If we were declared dead (e.g. container paused) but are back, rejoin.
                if self.r.hget(self.key, "status") == "dead":
                    self.r.hset(self.key, mapping={"status": "idle", "job_id": ""})
                continue
            result = self.run_slice(item[1])
            self.r.hset(self.key, mapping={"status": "idle", "job_id": ""})
            print(f"{item[1]}: {result}", flush=True)


if __name__ == "__main__":
    Worker().loop()
