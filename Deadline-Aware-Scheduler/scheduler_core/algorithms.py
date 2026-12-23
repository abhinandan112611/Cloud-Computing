"""The scheduling algorithms, all behind ONE interface.

Every algorithm answers a single question:
    "Given the jobs that are waiting right now, in what order should they run?"

    order(waiting_jobs, now, ctx) -> list of jobs, best first
    explain(waiting_jobs, now, ctx) -> the same order, each with a group and a
                                       plain-English reason (used by the web interface)

`ctx` (a Context) describes the rest of the system at the moment of the
decision: how many workers are free, when busy workers are expected to become
free, the switching cost and which job the deciding worker has just run.
Only PDRR v2 uses it; the other algorithms ignore it.

The simulator and the live scheduler both call order() and give the first
job to a free worker, the next job to the next free worker, and so on.
Because a running job is never in the waiting list, a job can never be
handed to two workers at once.

IMPORTANT: no algorithm reads job.actual_runtime. They only use
job.estimated_runtime (a unit test checks this).
"""
import heapq
import math
from dataclasses import dataclass, field
from typing import Optional

ROUND = 9  # round floats before comparing so tiny float errors do not break ties

# Groups a waiting job can be in (shown as status tags in the interface)
QUEUED = "waiting"       # normal waiting job
SET_ASIDE = "set_aside"  # PDRR v2: does not fit in the deadline plan
LATE = "late"            # can no longer meet its deadline


@dataclass
class Context:
    """What the scheduler knows about the system when it makes a decision."""
    free_workers: int = 1            # workers free right now (including the one asking)
    busy_until: list = field(default_factory=list)  # estimated time each busy worker becomes free
    switch_cost: float = 0.0         # time lost whenever a worker starts a different job
    current_job: Optional[str] = None  # job the deciding worker just ran (if unfinished)


@dataclass
class Decision:
    job: object
    rank: int        # 0 = next to run
    group: str       # QUEUED / SET_ASIDE / LATE
    reason: str      # one plain sentence


def least_recently_run(job):
    """Tie-break value: smaller = ran longer ago. Jobs that never ran come first."""
    return -math.inf if job.last_run_time is None else job.last_run_time


def rr_position(job):
    """Position in a round-robin queue: a job joins the back of the queue when it
    arrives, and again each time it stops running."""
    return job.arrival_time if job.last_run_time is None else job.last_run_time


def n_jobs(k):
    return "1 job" if k == 1 else f"{k} jobs"


def has(k):
    return "has" if k == 1 else "have"


class Scheduler:
    """Base class. Subclasses set `name`, `preemptive` and implement sort_key()."""
    name = "base"
    label = "Base"
    description = ""
    preemptive = True    # False = once started, a job keeps its worker until it finishes
    handles_late = False  # True = late jobs are set aside until nothing else is waiting

    def __init__(self, alpha=0.7, max_priority=5, min_remaining=0.1):
        self.alpha = alpha                  # only used by PDRR v1
        self.max_priority = max_priority    # priority is divided by this (5 normally)
        self.min_remaining = min_remaining  # floor for "remaining" if a job overruns its estimate

    # ---- helpers shared by deadline-aware algorithms ----
    def remaining(self, job):
        """Estimated work still to do (never below a small positive minimum)."""
        return max(job.estimated_runtime - job.work_completed, self.min_remaining)

    def time_left(self, job, now):
        return job.deadline - now

    def is_late(self, job, now):
        """A job is late if its deadline has passed or it can no longer make it
        (judged from the ESTIMATED remaining work)."""
        tl = round(self.time_left(job, now), ROUND)
        return tl <= 0 or round(self.remaining(job), ROUND) > tl

    # ---- the interface ----
    def sort_key(self, job, now):
        raise NotImplementedError

    def score(self, job, now):
        """Optional number shown for debugging (PDRR v1 score etc.)."""
        return None

    def order(self, jobs, now, ctx=None):
        """Return the waiting jobs sorted best-first."""
        return sorted(jobs, key=lambda j: self.sort_key(j, now))

    def pick(self, jobs, now, ctx=None):
        ordered = self.order(jobs, now, ctx)
        return ordered[0] if ordered else None

    # ---- explanations for the interface ----
    def group(self, job, now):
        return LATE if self.handles_late and self.is_late(job, now) else QUEUED

    def why_first(self, job):
        """Clause completing 'Runs next because ...'."""
        raise NotImplementedError

    def why_waiting(self, k):
        """Clause completing 'Waiting because ...' when k jobs are ahead."""
        raise NotImplementedError

    def reason(self, job, rank, group):
        if group == LATE:
            if rank == 0:
                return ("Runs next because no other job is waiting, "
                        "even though it can no longer finish on time.")
            return ("Late: it can no longer finish on time, "
                    "so it only runs when no other job is waiting.")
        if rank == 0:
            return f"Runs next because {self.why_first(job)}."
        return f"Waiting because {self.why_waiting(rank)}."

    def explain(self, jobs, now, ctx=None):
        ordered = self.order(jobs, now, ctx)
        out = []
        for rank, j in enumerate(ordered):
            g = self.group(j, now)
            out.append(Decision(j, rank, g, self.reason(j, rank, g)))
        return out


class FCFS(Scheduler):
    """First come, first served: by arrival time, run to completion."""
    name, label, preemptive = "fcfs", "FCFS", False
    description = "First come, first served. Jobs run in arrival order and are never paused."

    def sort_key(self, job, now):
        return (job.arrival_time, job.id)

    def why_first(self, job):
        return "it arrived before every other waiting job"

    def why_waiting(self, k):
        return f"{n_jobs(k)} arrived before it"


class SJF(Scheduler):
    """Shortest (estimated) job first, run to completion."""
    name, label, preemptive = "sjf", "SJF", False
    description = "Shortest job first. The job with the smallest estimated runtime runs next and is never paused."

    def sort_key(self, job, now):
        return (job.estimated_runtime, job.arrival_time, job.id)

    def why_first(self, job):
        return "it has the shortest estimated runtime of the waiting jobs"

    def why_waiting(self, k):
        return f"{n_jobs(k)} {has(k)} a shorter estimated runtime"


class RoundRobin(Scheduler):
    """Every job gets one time slice in turn."""
    name, label = "rr", "Round Robin"
    description = "Every job gets one time slice in turn."

    def sort_key(self, job, now):
        return (rr_position(job), job.arrival_time, job.id)

    def why_first(self, job):
        return "it has waited longest for its turn"

    def why_waiting(self, k):
        return f"{n_jobs(k)} {'is' if k == 1 else 'are'} ahead of it in the rotation"


class PriorityRoundRobin(Scheduler):
    """Highest priority level first; round robin among jobs of the same level."""
    name, label = "prr", "Priority RR"
    description = "Highest priority first; jobs with the same priority take turns."

    def sort_key(self, job, now):
        return (-job.priority, rr_position(job), job.arrival_time, job.id)

    def score(self, job, now):
        return job.priority

    def why_first(self, job):
        return "it has the highest priority of the waiting jobs and has waited longest at that priority"

    def why_waiting(self, k):
        return f"{n_jobs(k)} {has(k)} higher priority or {'is' if k == 1 else 'are'} ahead of it at the same priority"


class EDF(Scheduler):
    """Earliest deadline first, re-checked every time slice."""
    name, label = "edf", "EDF"
    description = "Earliest deadline first, re-checked every time slice."

    def sort_key(self, job, now):
        return (job.deadline, least_recently_run(job), job.arrival_time, job.id)

    def score(self, job, now):
        return round(self.time_left(job, now), 3)

    def why_first(self, job):
        return "it has the earliest deadline"

    def why_waiting(self, k):
        return f"{n_jobs(k)} {has(k)} an earlier deadline"


class EDFLate(EDF):
    """EXTRA COMPARISON (not one of the six required algorithms):
    EDF, but jobs that are already late are set aside exactly as PDRR does it.
    Comparing this with PDRR shows whether PDRR's gains come from its score
    or only from setting late jobs aside."""
    name, label = "edf_late", "EDF + late handling"
    description = "Earliest deadline first, but jobs that can no longer finish on time wait until nothing else is waiting."
    handles_late = True

    def sort_key(self, job, now):
        if self.is_late(job, now):
            return (1, least_recently_run(job), 0, job.arrival_time, job.id)
        return (0, job.deadline, least_recently_run(job), job.arrival_time, job.id)

    def why_first(self, job):
        return "it has the earliest deadline and can still finish on time"


class PDRR(Scheduler):
    """Priority-Deadline Round Robin, VERSION 1 (kept unchanged for comparison).

        time_left = deadline - now
        remaining = estimated runtime - work completed   (at least min_remaining)
        late      = time_left <= 0  or  remaining > time_left
        urgency   = remaining / time_left
        score     = alpha * urgency + (1 - alpha) * (priority / max_priority)

    Run the highest-scoring job that is not late (ties: least recently run).
    Late jobs run only when nothing else is waiting (least recently run first).
    """
    name, label = "pdrr", "PDRR v1"
    description = "Our first version: a score mixing urgency and priority (alpha). Late jobs wait."
    handles_late = True

    def urgency(self, job, now):
        return self.remaining(job) / self.time_left(job, now)

    def score(self, job, now):
        if self.is_late(job, now):
            return None   # late jobs have no score; they wait at the back
        s = self.alpha * self.urgency(job, now) + (1 - self.alpha) * (job.priority / self.max_priority)
        return round(s, ROUND)

    def sort_key(self, job, now):
        if self.is_late(job, now):
            # group 1 = late jobs, served least-recently-run first
            return (1, least_recently_run(job), 0, job.arrival_time, job.id)
        # group 0 = normal jobs, highest score first (so negate it)
        return (0, -self.score(job, now), least_recently_run(job), job.arrival_time, job.id)

    def why_first(self, job):
        return "it has the highest score, which combines how urgent it is with its priority"

    def why_waiting(self, k):
        return f"{n_jobs(k)} {has(k)} a higher score (more urgent or more important)"


class PDRR2(Scheduler):
    """Priority-Deadline Round Robin, VERSION 2 (our final algorithm).

    At every decision (every time slice):
      1. Jobs that can no longer meet their deadline go in the LATE group (same rule as v1).
      2. The rest are sorted by earliest deadline. Ties: the job the deciding
         worker is already running, then least recently run.
      3. Walk through them in that order, building a planned schedule across
         all workers from ESTIMATED remaining runtimes. The plan starts each
         worker when it becomes free (now for free workers, the estimated end of
         the current job for busy ones) and adds the switching cost.
      4. If a job would miss its deadline in the plan, remove the planned job
         (this one included) with the lowest priority / estimated remaining
         runtime, i.e. the least important work per second. Re-check and carry on.
      5. Order = planned jobs (deadline order), then set-aside jobs (highest
         priority first), then late jobs (least recently run first).
      6. Nothing is remembered between decisions, so set-aside jobs are
         reconsidered every time.
    """
    name, label = "pdrr2", "PDRR v2 (ours)"
    description = ("Our final version: plans by earliest deadline; when not every job can finish "
                   "on time, the least important work per second is set aside. Late jobs wait.")
    handles_late = True

    def density(self, job):
        """Priority per second of remaining work: the value of finishing this job."""
        return job.priority / self.remaining(job)

    def plan_finishes(self, planned, now, ctx):
        """List-schedule `planned` in order on the workers. Returns True if every
        job finishes by its deadline in the plan."""
        free = [now] * max(1, ctx.free_workers) + [max(t, now) for t in ctx.busy_until]
        heapq.heapify(free)
        for j in planned:
            start = heapq.heappop(free)
            cost = 0.0 if j.id == ctx.current_job else ctx.switch_cost
            finish = start + cost + self.remaining(j)
            if round(finish, ROUND) > round(j.deadline, ROUND):
                return False
            heapq.heappush(free, finish)
        return True

    def plan(self, jobs, now, ctx=None):
        """Return (planned, set_aside, late) lists."""
        ctx = ctx or Context()
        late = [j for j in jobs if self.is_late(j, now)]
        late_ids = {j.id for j in late}
        candidates = sorted((j for j in jobs if j.id not in late_ids),
                            key=lambda j: (j.deadline, 0 if j.id == ctx.current_job else 1,
                                           least_recently_run(j), j.arrival_time, j.id))
        planned, set_aside = [], []
        for job in candidates:
            planned.append(job)
            while not self.plan_finishes(planned, now, ctx):
                # least important work per second gives way (ties: later deadline, then id)
                victim = min(planned, key=lambda j: (self.density(j), -j.deadline, j.id))
                planned = [j for j in planned if j is not victim]  # by identity, not ==
                set_aside.append(victim)
        set_aside.sort(key=lambda j: (-j.priority, least_recently_run(j), j.arrival_time, j.id))
        late.sort(key=lambda j: (least_recently_run(j), j.arrival_time, j.id))
        return planned, set_aside, late

    def order(self, jobs, now, ctx=None):
        planned, set_aside, late = self.plan(jobs, now, ctx)
        return planned + set_aside + late

    def explain(self, jobs, now, ctx=None):
        planned, set_aside, late = self.plan(jobs, now, ctx)
        out = []
        for j in planned:
            k = len(out)
            if k == 0:
                r = "Runs next because it has the earliest deadline and can still finish on time."
            else:
                r = (f"Waiting because {n_jobs(k)} ahead of it {has(k)} an earlier deadline; "
                     f"the plan says it can still finish on time.")
            out.append(Decision(j, k, QUEUED, r))
        for j in set_aside:
            k = len(out)
            base = ("there is not enough time for every job and this one has lower "
                    "priority for the work it needs")
            r = (f"Runs next because no planned job is waiting. It was set aside because {base}."
                 if k == 0 else f"Set aside because {base}.")
            out.append(Decision(j, k, SET_ASIDE, r))
        for j in late:
            k = len(out)
            out.append(Decision(j, k, LATE, self.reason(j, k, LATE)))
        return out


# Registry: name -> class. The six required algorithms, the extra comparison and both PDRR versions.
ALGORITHMS = {cls.name: cls for cls in (FCFS, SJF, RoundRobin, PriorityRoundRobin, EDF,
                                        PDRR, PDRR2, EDFLate)}


def make_scheduler(name, **kwargs):
    """Create an algorithm by name, e.g. make_scheduler('pdrr', alpha=0.5)."""
    if name not in ALGORITHMS:
        raise ValueError(f"unknown algorithm {name!r}; choose from {list(ALGORITHMS)}")
    return ALGORITHMS[name](**kwargs)
