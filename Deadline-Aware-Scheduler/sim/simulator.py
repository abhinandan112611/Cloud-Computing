"""Discrete-event simulator built on SimPy.

Model
-----
* Jobs arrive at their arrival_time and join the `waiting` list.
* Each worker is a SimPy process that repeats:
      1. ask the scheduler for the best waiting job (shared Scheduler.order/pick),
      2. pay the switch cost if this is a different job from its previous one,
      3. run the job for one time slice (or to completion if the algorithm is
         non-preemptive, or if less work than a slice is left),
      4. put the job back in `waiting` if it is not finished.
* A job is removed from `waiting` while it runs, so no two workers can ever
  run the same job at the same time.

The simulator uses the job's ACTUAL runtime to decide when it finishes; the
scheduler only ever sees the ESTIMATED runtime.
"""
import copy
import simpy
from simpy.events import Event

from scheduler_core.job import WAITING, RUNNING, DONE
from scheduler_core.algorithms import Context
from scheduler_core.metrics import compute_metrics

EPS = 1e-9


class DecisionPoint(Event):
    """A zero-delay event with LOW priority.

    SimPy processes events at the same time in priority order. Arrivals and
    job releases use normal priority, so by giving scheduling decisions a
    lower priority every decision at time t sees ALL arrivals/releases at t.
    """
    LOW = 2

    def __init__(self, env):
        super().__init__(env)
        self._ok, self._value = True, None
        env.schedule(self, priority=self.LOW)


def simulate(jobs, scheduler, workers=1, time_slice=1.0, switch_cost=0.0, trace=False):
    """Run one simulation. Returns (metrics dict, finished jobs, trace list).

    The input jobs are copied, so the same workload can be reused for every
    algorithm.
    """
    jobs = [copy.copy(j) for j in jobs]
    for j in jobs:
        j.work_completed, j.status, j.last_run_time = 0.0, WAITING, None
        j.start_time = j.finish_time = j.worker = None

    env = simpy.Environment()
    pending = sorted(jobs, key=lambda j: (j.arrival_time, j.id))  # not arrived yet
    waiting = []          # arrived and ready to run
    state = {"done": 0, "busy": 0.0, "switches": 0, "wake": env.event()}
    log = []              # (start, end, worker, job_id) for every slice

    def notify_idle_workers():
        """Wake up workers that are idle because nothing was waiting."""
        if not state["wake"].triggered:
            state["wake"].succeed()
        state["wake"] = env.event()

    def arrivals():
        i = 0
        while i < len(pending):
            t = pending[i].arrival_time
            if t > env.now:
                yield env.timeout(t - env.now)
            # add every job arriving at this instant in one go
            while i < len(pending) and pending[i].arrival_time <= env.now + EPS:
                waiting.append(pending[i])
                i += 1
            notify_idle_workers()

    running = {}          # worker id -> (job, time its current run started)

    def context(wid, last_job):
        """What the scheduler may know at this decision (estimates only)."""
        busy_until = []
        for w, (j, started) in running.items():
            if w != wid:
                est_left = j.estimated_runtime - j.work_completed - (env.now - started)
                busy_until.append(env.now + max(est_left, scheduler.min_remaining))
        idle_others = workers - 1 - len(busy_until)
        current = last_job.id if last_job is not None and last_job.status != DONE else None
        return Context(free_workers=1 + max(0, idle_others), busy_until=busy_until,
                       switch_cost=switch_cost, current_job=current)

    def worker(wid):
        last_job = None
        while state["done"] < len(jobs):
            yield DecisionPoint(env)                    # let same-time events land first
            job = scheduler.pick(waiting, env.now, context(wid, last_job))  # <-- shared logic
            if job is None:
                yield state["wake"]                     # sleep until something arrives
                continue
            waiting.remove(job)
            job.status, job.worker = RUNNING, wid

            if last_job is not None and job is not last_job:
                state["switches"] += 1
                if switch_cost > 0:
                    yield env.timeout(switch_cost)      # overhead, no useful work done

            if job.start_time is None:
                job.start_time = env.now
            left = job.actual_runtime - job.work_completed
            run = left if not scheduler.preemptive else min(time_slice, left)
            start = env.now
            running[wid] = (job, start)
            yield env.timeout(run)
            del running[wid]

            job.work_completed += run
            state["busy"] += run
            job.last_run_time = env.now
            if trace:
                log.append((start, env.now, wid, job.id))

            if job.work_completed >= job.actual_runtime - EPS:
                job.status, job.finish_time, job.worker = DONE, env.now, None
                state["done"] += 1
            else:
                job.status, job.worker = WAITING, None
                waiting.append(job)
                notify_idle_workers()
            last_job = job

    env.process(arrivals())
    for w in range(workers):
        env.process(worker(f"w{w}"))
    env.run()

    assert state["done"] == len(jobs), "simulation ended with unfinished jobs"
    metrics = compute_metrics(jobs, workers, state["busy"], state["switches"])
    return metrics, jobs, log
