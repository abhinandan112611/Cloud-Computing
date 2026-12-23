"""Redis helpers shared by the API, the scheduler service and the workers.

Redis layout
------------
cfg                 hash   algorithm, alpha, time_slice, epoch (wall-clock start of the demo)
jobs                zset   job ids, scored by arrival time
job:<id>            hash   all Job fields (see scheduler_core/job.py)
job_seq             int    counter used to make job ids
workers             set    worker ids that have registered
worker:<id>         hash   status (idle/assigned/busy/dead), job_id, heartbeat, busy_time, switches
assign:<id>         list   job ids the scheduler has handed to this worker

"now" in the live system = seconds since the demo epoch, so the same Job
times (arrival, deadline, last_run_time) work exactly as in the simulator.
"""
import os
import time

import redis

from scheduler_core.job import Job, RUNNING
from scheduler_core.algorithms import Context

DEFAULT_CONFIG = {"algorithm": "pdrr2", "alpha": "0.7", "time_slice": "2.0"}
HEARTBEAT_TIMEOUT = 3.0   # seconds without a heartbeat before a worker counts as dead
STEP = 0.1                # seconds of CPU work between progress saves


def connect():
    return redis.Redis(host=os.environ.get("REDIS_HOST", "localhost"),
                       port=int(os.environ.get("REDIS_PORT", "6379")), decode_responses=True)


def ensure_config(r):
    """Create default config + epoch the first time any service starts."""
    for k, v in DEFAULT_CONFIG.items():
        r.hsetnx("cfg", k, v)
    r.hsetnx("cfg", "epoch", repr(time.time()))


def get_config(r):
    c = r.hgetall("cfg")
    return {"algorithm": c.get("algorithm", DEFAULT_CONFIG["algorithm"]),
            "alpha": float(c.get("alpha", DEFAULT_CONFIG["alpha"])),
            "time_slice": float(c.get("time_slice", DEFAULT_CONFIG["time_slice"])),
            "epoch": float(c.get("epoch", time.time()))}


def now(r, cfg=None):
    """Current time in demo seconds."""
    cfg = cfg or get_config(r)
    return time.time() - cfg["epoch"]


def build_context(sched, jobs, t, free_workers, current_job=None):
    """The decision context for the live system (used by the scheduler AND by the
    API's queue view, so both explain exactly the same decision).
    Busy workers are expected to become free when their job's ESTIMATED remaining
    work is done. Switching cost is taken as 0 (it is tiny in the live system)."""
    busy_until = [t + sched.remaining(j) for j in jobs if j.status == RUNNING]
    return Context(free_workers=max(1, free_workers), busy_until=busy_until,
                   switch_cost=0.0, current_job=current_job)


def job_key(job_id):
    return f"job:{job_id}"


def save_job(r, job):
    """Store a Job as a Redis hash (None is stored as an empty string)."""
    data = {k: ("" if v is None else str(v)) for k, v in job.to_dict().items()}
    pipe = r.pipeline()
    pipe.hset(job_key(job.id), mapping=data)
    pipe.zadd("jobs", {job.id: job.arrival_time})
    pipe.execute()


def load_jobs(r, hide_actual=False):
    """Read every job. hide_actual=True is used by the scheduler."""
    ids = r.zrange("jobs", 0, -1)
    pipe = r.pipeline()
    for i in ids:
        pipe.hgetall(job_key(i))
    return [Job.from_dict(d, hide_actual=hide_actual) for d in pipe.execute() if d]


def load_job(r, job_id, hide_actual=False):
    d = r.hgetall(job_key(job_id))
    return Job.from_dict(d, hide_actual=hide_actual) if d else None


# --- Atomic Lua scripts: a job is only changed by the worker that owns it ----------

# Assign a job only if it is still waiting (so we never assign a cancelled or
# already-running job). KEYS[1]=job key, ARGV[1]=worker id
ASSIGN_LUA = """
if redis.call('HGET', KEYS[1], 'status') == 'waiting' then
  redis.call('HSET', KEYS[1], 'status', 'running', 'worker', ARGV[1])
  return 1
end
return 0
"""

# Add progress only if this worker still owns the running job.
# KEYS[1]=job key, ARGV[1]=worker id, ARGV[2]=amount. Returns new total or nil.
PROGRESS_LUA = """
if redis.call('HGET', KEYS[1], 'worker') == ARGV[1]
   and redis.call('HGET', KEYS[1], 'status') == 'running' then
  return redis.call('HINCRBYFLOAT', KEYS[1], 'work_completed', ARGV[2])
end
return false
"""

# Update fields only if this worker still owns the running job.
# KEYS[1]=job key, ARGV[1]=worker id, ARGV[2..]=field, value, field, value ...
OWNER_UPDATE_LUA = """
if redis.call('HGET', KEYS[1], 'worker') == ARGV[1]
   and redis.call('HGET', KEYS[1], 'status') == 'running' then
  for i = 2, #ARGV, 2 do redis.call('HSET', KEYS[1], ARGV[i], ARGV[i+1]) end
  return 1
end
return 0
"""

# Put a job back in the queue if it is still running on the given (dead) worker.
REQUEUE_LUA = """
if redis.call('HGET', KEYS[1], 'worker') == ARGV[1]
   and redis.call('HGET', KEYS[1], 'status') == 'running' then
  redis.call('HSET', KEYS[1], 'status', 'waiting', 'worker', '')
  return 1
end
return 0
"""
