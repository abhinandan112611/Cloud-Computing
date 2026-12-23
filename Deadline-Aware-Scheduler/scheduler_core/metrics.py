"""Metrics shared by the simulator and the live system."""


def compute_metrics(jobs, workers, busy_time, switches, start_time=None, end_time=None):
    """Compute the comparison metrics for a set of FINISHED jobs.

    jobs       finished Job objects (finish_time set)
    workers    number of workers
    busy_time  total time workers spent doing useful work (switch overhead excluded)
    switches   number of times a worker switched to a different job
    """
    done = [j for j in jobs if j.finish_time is not None]
    n = len(done)
    if n == 0:
        return {"jobs_finished": 0}
    if start_time is None:
        start_time = min(j.arrival_time for j in done)
    if end_time is None:
        end_time = max(j.finish_time for j in done)

    missed = [j for j in done if j.finish_time > j.deadline + 1e-9]
    turnaround = [j.finish_time - j.arrival_time for j in done]
    # waiting = time in the system NOT spent executing (includes switch overhead)
    waiting = [j.finish_time - j.arrival_time - j.work_completed for j in done]
    tardiness = [max(0.0, j.finish_time - j.deadline) for j in done]
    span = max(end_time - start_time, 1e-9)

    return {
        "jobs_finished": n,
        "miss_rate": len(missed) / n,
        "weighted_miss_rate": sum(j.priority for j in missed) / sum(j.priority for j in done),
        "avg_tardiness": sum(tardiness) / n,
        "avg_waiting": sum(waiting) / n,
        "avg_turnaround": sum(turnaround) / n,
        "utilisation": busy_time / (workers * span),
        "switches": switches,
    }
