"""The Job record shared by the simulator and the live system."""
from dataclasses import dataclass, asdict, fields
from typing import Optional

# Possible values of Job.status
WAITING = "waiting"      # arrived, not finished, not currently on a worker
RUNNING = "running"      # currently on a worker
DONE = "done"            # all actual work completed
CANCELLED = "cancelled"  # cancelled by the user (live system only)


@dataclass
class Job:
    id: str
    name: str
    arrival_time: float          # when the job enters the system
    estimated_runtime: float     # what the user told us - the ONLY runtime the scheduler sees
    actual_runtime: Optional[float]  # true amount of work; hidden from the scheduler
    priority: int                # 1..5, 5 = most important
    deadline: float              # absolute time by which the job should finish
    work_completed: float = 0.0  # units of work done so far
    status: str = WAITING
    last_run_time: Optional[float] = None  # time the job last stopped running (None = never run)
    # Book-keeping used for metrics / the live system (not used for scheduling decisions)
    start_time: Optional[float] = None
    finish_time: Optional[float] = None
    worker: Optional[str] = None
    reason: Optional[str] = None   # live system: plain-English reason it was last chosen to run

    # ---- conversion helpers (Redis stores everything as strings) ----
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict, hide_actual: bool = False) -> "Job":
        """Build a Job from a dict of (possibly string) values.

        hide_actual=True drops the actual runtime, which is what the live
        scheduler uses so that it physically cannot look at it.
        """
        floats = {"arrival_time", "estimated_runtime", "actual_runtime", "deadline",
                  "work_completed", "last_run_time", "start_time", "finish_time"}
        kwargs = {}
        for f in fields(cls):
            v = d.get(f.name)
            if v in (None, "", "None"):
                v = None
            elif f.name in floats:
                v = float(v)
            elif f.name == "priority":
                v = int(v)
            kwargs[f.name] = v
        if kwargs["work_completed"] is None:
            kwargs["work_completed"] = 0.0
        if kwargs["status"] is None:
            kwargs["status"] = WAITING
        if hide_actual:
            kwargs["actual_runtime"] = None
        return cls(**kwargs)
