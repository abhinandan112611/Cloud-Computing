"""Unit tests for the shared scheduling algorithms and the simulator."""
import pytest

from scheduler_core.job import Job
from scheduler_core.algorithms import make_scheduler, ALGORITHMS, PDRR, EDF, EDFLate
from sim.simulator import simulate
from sim.workload import generate_workload


def job(id, arrival=0, runtime=1, priority=1, deadline=100, estimate=None):
    return Job(id=id, name=id, arrival_time=arrival,
               estimated_runtime=runtime if estimate is None else estimate,
               actual_runtime=runtime, priority=priority, deadline=deadline)


def run_order(trace):
    return [jid for (_s, _e, _w, jid) in sorted(trace)]


def finish_times(done):
    return {j.id: j.finish_time for j in done}


# ---------------------------------------------------------------- PDRR example
def test_pdrr_worked_example():
    """The example from the project brief (max priority 3 for this test only)."""
    jobs = [job("A", priority=3, runtime=2, deadline=10),
            job("B", priority=1, runtime=4, deadline=5),
            job("C", priority=2, runtime=3, deadline=8)]
    sched = PDRR(alpha=0.7, max_priority=3)
    _m, done, trace = simulate(jobs, sched, workers=1, time_slice=1, switch_cost=0, trace=True)
    assert "".join(run_order(trace)) == "BBBCBCACA"
    assert finish_times(done) == {"B": 5, "C": 8, "A": 9}


def test_pdrr_score_formula():
    s = PDRR(alpha=0.7)
    j = job("x", runtime=4, priority=5, deadline=8)        # urgency 4/8 = 0.5
    assert s.score(j, 0) == pytest.approx(0.7 * 0.5 + 0.3 * 1.0)
    j.work_completed = 2                                    # remaining 2, time_left 6
    assert s.score(j, 2) == pytest.approx(0.7 * (2 / 6) + 0.3 * 1.0)


def test_pdrr_alpha_extremes():
    """alpha=1 -> pure urgency, alpha=0 -> pure priority."""
    urgent_low = job("u", runtime=5, priority=1, deadline=6)
    relaxed_high = job("r", runtime=1, priority=5, deadline=50)
    assert PDRR(alpha=1.0).pick([urgent_low, relaxed_high], 0).id == "u"
    assert PDRR(alpha=0.0).pick([urgent_low, relaxed_high], 0).id == "r"


def test_pdrr_overrun_keeps_positive_remaining():
    """A job that has done more work than estimated still gets a small positive remaining."""
    s = PDRR(min_remaining=0.1)
    j = job("x", runtime=10, estimate=2, deadline=20)
    j.work_completed = 5
    assert s.remaining(j) == 0.1
    assert s.score(j, 5) > 0


# ---------------------------------------------------------------- late jobs
def test_late_definition():
    s = PDRR()
    assert s.is_late(job("a", runtime=3, deadline=5), now=5)          # deadline reached
    assert s.is_late(job("b", runtime=3, deadline=5), now=3)          # 3 left > 2 time left
    assert not s.is_late(job("c", runtime=2, deadline=5), now=3)      # exactly fits -> not late


@pytest.mark.parametrize("algo", ["pdrr", "edf_late"])
def test_late_jobs_run_only_when_nothing_else_waits(algo):
    s = make_scheduler(algo)
    late = job("late", runtime=10, priority=5, deadline=3)     # cannot make it
    ok = job("ok", runtime=1, priority=1, deadline=50)
    assert s.pick([late, ok], 0).id == "ok"
    assert s.pick([late], 0).id == "late"                      # alone -> it still runs


def test_late_jobs_least_recently_run_first():
    s = PDRR()
    a = job("a", runtime=10, deadline=1); a.last_run_time = 4
    b = job("b", runtime=10, deadline=1); b.last_run_time = 2
    c = job("c", runtime=10, deadline=1)                       # never ran -> first
    assert [j.id for j in s.order([a, b, c], 5)] == ["c", "b", "a"]


def test_late_jobs_still_finish_in_simulation():
    jobs = [job("late", runtime=5, deadline=2), job("ok", runtime=2, deadline=10)]
    m, done, _ = simulate(jobs, PDRR(), workers=1, time_slice=1)
    assert all(j.finish_time is not None for j in done)
    assert m["miss_rate"] == 0.5


def test_plain_edf_does_not_set_late_jobs_aside():
    late = job("late", runtime=10, deadline=3)
    ok = job("ok", runtime=1, deadline=50)
    assert EDF().pick([late, ok], 0).id == "late"
    assert EDFLate().pick([late, ok], 0).id == "ok"


# ---------------------------------------------------------------- tie breaking
def test_pdrr_tie_break_least_recently_run():
    s = PDRR()
    a = job("a", runtime=2, priority=3, deadline=10); a.last_run_time = 3
    b = job("b", runtime=2, priority=3, deadline=10); b.last_run_time = 1
    assert s.score(a, 4) == s.score(b, 4)
    assert s.pick([a, b], 4).id == "b"


def test_edf_tie_break_least_recently_run():
    a = job("a", deadline=10); a.last_run_time = 5
    b = job("b", deadline=10); b.last_run_time = 2
    assert EDF().pick([a, b], 6).id == "b"


# ---------------------------------------------------------------- each algorithm
def test_fcfs_order_and_non_preemptive():
    jobs = [job("a", arrival=0, runtime=3), job("b", arrival=1, runtime=1)]
    _m, done, trace = simulate(jobs, make_scheduler("fcfs"), time_slice=1, trace=True)
    assert run_order(trace) == ["a", "b"]                  # 'a' runs as one 3-unit block
    assert finish_times(done) == {"a": 3, "b": 4}


def test_sjf_uses_estimate_not_actual():
    # 'long' is actually short but estimated long; SJF must trust the estimate.
    jobs = [job("long", runtime=1, estimate=9), job("short", runtime=5, estimate=2)]
    _m, _done, trace = simulate(jobs, make_scheduler("sjf"), trace=True)
    assert run_order(trace) == ["short", "long"]


def test_round_robin_alternates():
    jobs = [job("a", runtime=2), job("b", runtime=2)]
    _m, done, trace = simulate(jobs, make_scheduler("rr"), time_slice=1, trace=True)
    assert run_order(trace) == ["a", "b", "a", "b"]
    assert finish_times(done) == {"a": 3, "b": 4}


def test_priority_rr_levels_then_round_robin():
    jobs = [job("lo", runtime=1, priority=1), job("h1", runtime=2, priority=5),
            job("h2", runtime=2, priority=5)]
    _m, _d, trace = simulate(jobs, make_scheduler("prr"), time_slice=1, trace=True)
    assert run_order(trace) == ["h1", "h2", "h1", "h2", "lo"]


def test_edf_preempts_on_new_earlier_deadline():
    jobs = [job("a", arrival=0, runtime=4, deadline=20), job("b", arrival=1, runtime=1, deadline=3)]
    _m, done, trace = simulate(jobs, make_scheduler("edf"), time_slice=1, trace=True)
    assert run_order(trace) == ["a", "b", "a", "a", "a"]
    assert finish_times(done)["b"] == 2


@pytest.mark.parametrize("algo", list(ALGORITHMS))
def test_every_algorithm_completes_all_jobs(algo):
    jobs = generate_workload(seed=1, n_jobs=40, workers=3, load="overloaded")
    m, done, trace = simulate(jobs, make_scheduler(algo), workers=3, time_slice=1,
                              switch_cost=0.1, trace=True)
    assert m["jobs_finished"] == 40
    for j, orig in zip(sorted(done, key=lambda x: x.id), sorted(jobs, key=lambda x: x.id)):
        assert j.work_completed == pytest.approx(orig.actual_runtime)
        assert j.finish_time >= j.arrival_time + j.actual_runtime - 1e-9
    assert_no_job_on_two_workers(trace)


def assert_no_job_on_two_workers(trace):
    by_job = {}
    for s, e, w, jid in trace:
        by_job.setdefault(jid, []).append((s, e))
    for slices in by_job.values():
        slices.sort()
        for (s1, e1), (s2, e2) in zip(slices, slices[1:]):
            assert s2 >= e1 - 1e-9, "job ran on two workers at the same time"


def test_multiple_workers_each_get_next_best_job():
    jobs = [job("a", runtime=2, deadline=3), job("b", runtime=2, deadline=4),
            job("c", runtime=2, deadline=30)]
    _m, done, trace = simulate(jobs, make_scheduler("edf"), workers=2, time_slice=1, trace=True)
    first = {w: jid for s, e, w, jid in trace if s == 0}
    assert sorted(first.values()) == ["a", "b"]
    assert finish_times(done)["c"] == 4


def test_switch_cost_is_charged():
    jobs = [job("a", runtime=2), job("b", runtime=2)]
    m, done, _ = simulate(jobs, make_scheduler("rr"), time_slice=1, switch_cost=0.5)
    assert m["switches"] == 3                   # a->b->a->b
    assert finish_times(done) == {"a": 4.0, "b": 5.5}


def test_same_seed_same_workload_and_error_only_changes_estimates():
    a = generate_workload(seed=5, n_jobs=30)
    b = generate_workload(seed=5, n_jobs=30)
    assert [j.to_dict() for j in a] == [j.to_dict() for j in b]
    c = generate_workload(seed=5, n_jobs=30, estimate_error=0.5)
    assert [(j.arrival_time, j.actual_runtime, j.deadline, j.priority) for j in a] == \
           [(j.arrival_time, j.actual_runtime, j.deadline, j.priority) for j in c]
    assert any(x.estimated_runtime != y.estimated_runtime for x, y in zip(a, c))


# ---------------------------------------------------------------- hidden actual runtime
class HiddenJob(Job):
    """A Job whose actual runtime raises if anyone except the simulator reads it."""
    @property
    def actual_runtime(self):
        raise AssertionError("scheduler read the actual runtime!")

    @actual_runtime.setter
    def actual_runtime(self, value):
        self._actual = value


@pytest.mark.parametrize("algo", list(ALGORITHMS))
def test_schedulers_never_read_actual_runtime(algo):
    jobs = [HiddenJob(id=f"j{i}", name="x", arrival_time=0, estimated_runtime=i + 1,
                      actual_runtime=5, priority=i % 5 + 1, deadline=3 + i) for i in range(5)]
    s = make_scheduler(algo)
    s.order(jobs, 1.0)
    [s.score(j, 1.0) for j in jobs]


# ---------------------------------------------------------------- priority change
def test_priority_change_takes_effect_at_next_decision():
    s = PDRR(alpha=0.3)
    a = job("a", runtime=3, priority=5, deadline=20)
    b = job("b", runtime=3, priority=1, deadline=20)
    assert s.pick([a, b], 0).id == "a"
    b.priority = 5
    a.priority = 1
    assert s.pick([a, b], 0).id == "b"


# ================================================================ PDRR v2
from scheduler_core.algorithms import PDRR2, Context, QUEUED, SET_ASIDE, LATE
from scheduler_core.freeze import FROZEN_V2_SHA256, v2_fingerprint


def test_v2_all_feasible_matches_edf_order():
    jobs = [job("a", runtime=2, deadline=30), job("b", runtime=3, deadline=10),
            job("c", runtime=1, deadline=20), job("d", runtime=4, deadline=40, priority=5)]
    v2 = PDRR2()
    assert [j.id for j in v2.order(jobs, 0)] == [j.id for j in EDF().order(jobs, 0)] == ["b", "c", "a", "d"]
    assert all(d.group == QUEUED for d in v2.explain(jobs, 0))


def test_v2_all_feasible_matches_edf_in_simulation():
    """Light load, loose deadlines: nothing is ever set aside, so the run equals EDF's."""
    jobs = generate_workload(seed=3, n_jobs=30, workers=2, load="light", deadlines="loose")
    m2, d2, t2 = simulate(jobs, PDRR2(), workers=2, time_slice=1, trace=True)
    me, de, te = simulate(jobs, EDF(), workers=2, time_slice=1, trace=True)
    assert m2["miss_rate"] == me["miss_rate"] == 0
    assert finish_times(d2) == finish_times(de)


def test_v2_overload_low_priority_job_gives_way():
    low = job("low", runtime=3, priority=1, deadline=4)     # earlier deadline, but less important
    high = job("high", runtime=3, priority=5, deadline=5)
    assert EDF().pick([low, high], 0).id == "low"
    planned, aside, late = PDRR2().plan([low, high], 0)
    assert [j.id for j in planned] == ["high"] and [j.id for j in aside] == ["low"] and not late
    reasons = {d.job.id: d for d in PDRR2().explain([low, high], 0)}
    assert reasons["low"].group == SET_ASIDE
    assert reasons["high"].reason.startswith("Runs next because it has the earliest deadline")
    assert "lower priority for the work it needs" in reasons["low"].reason


def test_v2_victim_is_lowest_priority_per_remaining_work():
    # b has higher priority than c but needs far more work: 2/8 < 1/1 -> b gives way
    a = job("a", runtime=2, priority=5, deadline=3)
    b = job("b", runtime=8, priority=2, deadline=10)
    c = job("c", runtime=1, priority=1, deadline=10.5)    # a, b, c would end at 11 > 10.5
    planned, aside, _ = PDRR2().plan([a, b, c], 0)
    assert [j.id for j in planned] == ["a", "c"] and [j.id for j in aside] == ["b"]


def test_v2_set_aside_runs_only_when_no_planned_job_waits_highest_priority_first():
    p = job("p", runtime=2, priority=5, deadline=3)
    s1 = job("s1", runtime=3, priority=2, deadline=4)       # would end at 5 after p
    s2 = job("s2", runtime=3, priority=4, deadline=4.5)     # would end at 5 after p
    assert [j.id for j in PDRR2().order([s1, s2, p], 0)] == ["p", "s2", "s1"]
    assert PDRR2().pick([s1], 0).id == "s1"                  # alone it is planned and runs


def test_v2_late_jobs_last():
    late = job("late", runtime=10, priority=5, deadline=3)
    aside = job("aside", runtime=3, priority=1, deadline=4)
    keep = job("keep", runtime=3, priority=5, deadline=5)
    order = PDRR2().explain([late, aside, keep], 0)
    assert [(d.job.id, d.group) for d in order] == [("keep", QUEUED), ("aside", SET_ASIDE), ("late", LATE)]
    assert PDRR2().pick([late], 0).id == "late"


def test_v2_uses_several_workers_in_plan():
    a = job("a", runtime=5, priority=1, deadline=6)
    b = job("b", runtime=5, priority=5, deadline=6)
    assert len(PDRR2().plan([a, b], 0, Context(free_workers=1))[1]) == 1
    assert len(PDRR2().plan([a, b], 0, Context(free_workers=2))[1]) == 0
    # second worker busy until t=10 -> only one job fits again
    planned, aside, _ = PDRR2().plan([a, b], 0, Context(free_workers=1, busy_until=[10]))
    assert [j.id for j in planned] == ["b"] and [j.id for j in aside] == ["a"]
    # ... but busy until t=1 is fine
    assert not PDRR2().plan([a, b], 0, Context(free_workers=1, busy_until=[1]))[1]


def test_v2_switch_cost_and_keep_running_tie_break():
    a = job("a", runtime=5, deadline=5.05)
    assert PDRR2().plan([a], 0, Context(switch_cost=0.1))[1] == [a]          # switch would make it miss
    assert PDRR2().plan([a], 0, Context(switch_cost=0.1, current_job="a"))[0] == [a]  # no switch needed
    x = job("x", runtime=1, deadline=10); x.last_run_time = 5
    y = job("y", runtime=1, deadline=10)                                      # never ran
    assert PDRR2().pick([x, y], 6).id == "y"
    assert PDRR2().pick([x, y], 6, Context(current_job="x")).id == "x"


def test_v2_live_priority_change_flips_decision():
    a = job("a", runtime=3, priority=5, deadline=4)
    b = job("b", runtime=3, priority=1, deadline=5)
    assert PDRR2().pick([a, b], 0).id == "a"
    a.priority, b.priority = 1, 5
    assert PDRR2().pick([a, b], 0).id == "b"


def test_v2_multi_worker_simulation_never_double_runs():
    jobs = generate_workload(seed=11, n_jobs=60, workers=4, load="overloaded")
    m, done, trace = simulate(jobs, PDRR2(), workers=4, time_slice=1, switch_cost=0.1, trace=True)
    assert m["jobs_finished"] == 60
    assert_no_job_on_two_workers(trace)


@pytest.mark.parametrize("algo", list(ALGORITHMS))
def test_every_algorithm_explains_in_plain_words(algo):
    jobs = [job("a", runtime=2, priority=2, deadline=10), job("b", runtime=9, priority=4, deadline=3),
            job("c", runtime=1, priority=5, deadline=20)]
    for d in make_scheduler(algo).explain(jobs, 0, Context(free_workers=1)):
        assert d.reason.endswith(".") and len(d.reason) > 20
        assert "_" not in d.reason and "{" not in d.reason


def test_v2_code_is_frozen():
    assert v2_fingerprint() == FROZEN_V2_SHA256, "PDRR v2 changed after it was frozen"
