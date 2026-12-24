"""The demo workload and its "Same jobs, every algorithm" comparison.

The demo is chosen to show an OVERLOADED system (load 1.5 on 3 workers, tight
deadlines), where the choice of algorithm matters most. It is built with the
simulator's own workload generator, unchanged; this module only fixes its inputs.

* demo_jobs()      the exact demo jobs, with times relative to the moment they are loaded
* comparison()     runs the real simulator (sim/simulator.py) for every algorithm on those jobs
* live_summary()   how the live run of the demo is going, and which jobs missed

Nothing here hard-codes a result: every number comes from running the simulator.
"""
import copy
import random
from functools import lru_cache

from scheduler_core import ALGORITHMS, make_scheduler
from scheduler_core.job import WAITING, RUNNING, DONE, CANCELLED
from sim.workload import generate_workload

# Inputs to the existing generator (sim/workload.py). Times are multiplied by
# time_scale so that one demo lasts a few minutes on the live system.
DEMO = {"seed": 231, "n_jobs": 30, "workers": 3, "load": 1.5, "deadlines": "tight",
        "estimate_error": 0.0, "time_scale": 2.0}
# Settings applied when the demo is loaded (and used for the simulator comparison).
DEMO_ALGORITHM = "pdrr2"
DEMO_TIME_SLICE = 2.0
DEMO_SWITCH_COST = 0.0
DEMO_ALPHA = 0.7             # PDRR v1's urgency weight, the same as the live default

KINDS = ["Nightly backup", "Sales report", "Video encode", "Image resize", "Data export",
         "Log cleanup", "Search index rebuild", "Invoice run", "Thumbnail batch", "Database vacuum",
         "Email digest", "Price update"]
PRIORITY_WORDS = {1: "Lowest", 2: "Low", 3: "Medium", 4: "High", 5: "Highest"}
EPS = 1e-6                   # the same "on time" tolerance the API uses


def demo_jobs(seed=DEMO["seed"], n_jobs=DEMO["n_jobs"], time_scale=DEMO["time_scale"]):
    """The demo jobs, arrival of the first job at time 0. Same inputs -> same jobs."""
    jobs = generate_workload(seed, n_jobs=n_jobs, workers=DEMO["workers"], load=DEMO["load"],
                             deadlines=DEMO["deadlines"], estimate_error=DEMO["estimate_error"])
    names = random.Random(seed)
    k = time_scale
    for i, j in enumerate(jobs):
        j.arrival_time = round(k * j.arrival_time, 3)
        j.deadline = round(k * j.deadline, 3)
        j.estimated_runtime = round(k * j.estimated_runtime, 2)
        j.actual_runtime = round(k * j.actual_runtime, 2)
        j.name = f"{names.choice(KINDS)} {i + 1}"
    return jobs


def _missed(j):
    return j.finish_time is not None and j.finish_time > j.deadline + EPS


@lru_cache(maxsize=8)
def _comparison(seed, n_jobs, time_scale):
    from sim.simulator import simulate      # SimPy is only needed here
    jobs = demo_jobs(seed, n_jobs, time_scale)
    rows = []
    for name, cls in ALGORITHMS.items():
        _metrics, done, _ = simulate(copy.deepcopy(jobs), make_scheduler(name, alpha=DEMO_ALPHA),
                                     workers=DEMO["workers"], time_slice=DEMO_TIME_SLICE,
                                     switch_cost=DEMO_SWITCH_COST)
        missed = [j for j in done if _missed(j)]
        total_priority = sum(j.priority for j in done)
        rows.append({"id": name, "label": cls.label, "ours": name == DEMO_ALGORITHM,
                     "missed": len(missed), "jobs": len(done),
                     "weighted_miss_rate": sum(j.priority for j in missed) / total_priority})
    # best first: fewest missed deadlines, then the lowest priority-weighted misses
    rows.sort(key=lambda x: (x["missed"], x["weighted_miss_rate"], x["label"]))
    for rank, row in enumerate(rows, 1):
        row["rank"] = rank
    return rows


def comparison(seed=DEMO["seed"], n_jobs=DEMO["n_jobs"], time_scale=DEMO["time_scale"]):
    """Simulator results for every algorithm on the demo jobs, best first (a fresh copy)."""
    return {"seed": seed, "jobs": n_jobs, "workers": DEMO["workers"], "load": DEMO["load"],
            "deadlines": DEMO["deadlines"], "time_slice": DEMO_TIME_SLICE,
            "switch_cost": DEMO_SWITCH_COST, "ours": DEMO_ALGORITHM,
            "rows": [dict(r) for r in _comparison(seed, n_jobs, time_scale)]}


def live_summary(jobs, t):
    """How the live demo is going. `jobs` are the demo's jobs as stored in Redis."""
    finished = all(j.status in (DONE, CANCELLED) for j in jobs) and len(jobs) > 0
    done = [j for j in jobs if j.status == DONE]
    missed_done = [j for j in done if _missed(j)]
    overdue = [j for j in jobs if j.status in (WAITING, RUNNING) and t > j.deadline]
    total_priority = sum(j.priority for j in done)
    out = {
        "jobs": len(jobs), "finished": finished, "completed": len(done),
        "cancelled": sum(1 for j in jobs if j.status == CANCELLED),
        "missed": len(missed_done) + len(overdue),
        "weighted_miss_rate": (sum(j.priority for j in missed_done) / total_priority) if finished and done else None,
        "missed_jobs": [],
    }
    if finished:
        for j in sorted(missed_done, key=lambda j: (-(j.finish_time - j.deadline), j.id)):
            out["missed_jobs"].append({"id": j.id, "name": j.name, "priority": j.priority,
                                       "priority_text": PRIORITY_WORDS[j.priority],
                                       "late_by": round(j.finish_time - j.deadline, 2)})
    return out
