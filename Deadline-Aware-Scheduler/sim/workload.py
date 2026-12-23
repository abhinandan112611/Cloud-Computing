"""Seeded random workload generator.

The same (seed, settings) always produce exactly the same jobs, and every
algorithm is run on that same list, so comparisons are fair.
"""
import random

from scheduler_core.job import Job

LOADS = {"light": 0.5, "heavy": 0.9, "overloaded": 1.2}          # offered load per worker
DEADLINES = {"tight": (1.2, 2.5), "loose": (2.5, 6.0)}            # slack factor range
RUNTIME_RANGE = (1.0, 15.0)                                       # actual runtime, uniform


def generate_workload(seed, n_jobs=150, workers=4, load="heavy", deadlines="tight",
                      estimate_error=0.0):
    """Create a list of Jobs.

    * actual runtime   ~ Uniform(1, 15)
    * arrivals         Poisson process; rate chosen so that demand / capacity = load
    * priority         uniform 1..5
    * deadline         arrival + actual runtime * slack, slack ~ Uniform(range)
    * estimate         actual * (1 + U(-e, +e)) where e = estimate_error (0, 0.1, 0.25, 0.5)

    The estimation error uses its OWN random stream, so changing the error
    level changes only the estimates - the jobs themselves stay identical.
    """
    rho = LOADS[load] if isinstance(load, str) else float(load)
    lo, hi = DEADLINES[deadlines]
    rng = random.Random(seed)
    est_rng = random.Random(seed * 7919 + 1)

    mean_runtime = sum(RUNTIME_RANGE) / 2
    arrival_rate = rho * workers / mean_runtime   # jobs per time unit

    jobs, t = [], 0.0
    for i in range(n_jobs):
        actual = round(rng.uniform(*RUNTIME_RANGE), 2)
        priority = rng.randint(1, 5)
        slack = rng.uniform(lo, hi)
        deadline = round(t + actual * slack, 2)
        noise = est_rng.uniform(-1, 1)            # always drawn, so streams stay aligned
        estimate = round(max(0.1, actual * (1 + estimate_error * noise)), 2)
        jobs.append(Job(id=f"j{i:03d}", name=f"job-{i}", arrival_time=round(t, 2),
                        estimated_runtime=estimate, actual_runtime=actual,
                        priority=priority, deadline=deadline))
        t += rng.expovariate(arrival_rate)
    return jobs
