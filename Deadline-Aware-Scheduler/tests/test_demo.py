"""Demo workload settings and the "Same jobs, every algorithm" panel (no Docker needed).

The API functions are called directly with a small in-memory stand-in for Redis.
The comparison is checked against an independent run of the real simulator.
"""
import copy
from pathlib import Path

import pytest

import live.api as api_module
from live import demo
from scheduler_core import ALGORITHMS, make_scheduler
from scheduler_core.job import DONE, WAITING, RUNNING, CANCELLED, Job
from sim.simulator import simulate
from sim.workload import generate_workload

WEB = Path(__file__).resolve().parent.parent / "live" / "web"


class FakeRedis:
    """Just enough of redis-py for the demo endpoints (hashes, sets, sorted sets, counters)."""

    def __init__(self):
        self.d = {}

    def pipeline(self):
        return FakePipeline(self)

    def delete(self, *keys):
        for k in keys:
            self.d.pop(k, None)

    def exists(self, key):
        return int(key in self.d)

    def hset(self, key, field=None, value=None, mapping=None):
        h = self.d.setdefault(key, {})
        if field is not None:
            h[field] = str(value)
        for k, v in (mapping or {}).items():
            h[k] = str(v)

    def hsetnx(self, key, field, value):
        self.d.setdefault(key, {}).setdefault(field, str(value))

    def hgetall(self, key):
        return dict(self.d.get(key, {}))

    def hget(self, key, field):
        return self.d.get(key, {}).get(field)

    def incr(self, key):
        self.d[key] = int(self.d.get(key, 0)) + 1
        return self.d[key]

    def zadd(self, key, mapping):
        self.d.setdefault(key, {}).update(mapping)

    def zrange(self, key, start, end):
        z = self.d.get(key, {})
        return [k for k, _ in sorted(z.items(), key=lambda kv: (kv[1], kv[0]))]

    def sadd(self, key, *values):
        self.d.setdefault(key, set()).update(str(v) for v in values)

    def smembers(self, key):
        return set(self.d.get(key, set()))


class FakePipeline:
    """Queues commands and runs them on execute(), returning their results like redis-py."""

    def __init__(self, target):
        self.target, self.calls = target, []

    def __getattr__(self, name):
        def queue(*args, **kwargs):
            self.calls.append((getattr(self.target, name), args, kwargs))
            return self
        return queue

    def execute(self):
        out = [fn(*a, **kw) for fn, a, kw in self.calls]
        self.calls = []
        return out


@pytest.fixture
def fake(monkeypatch):
    f = FakeRedis()
    f.hset("cfg", mapping={"algorithm": "edf", "alpha": "0.7", "time_slice": "1.0", "epoch": "0"})
    monkeypatch.setattr(api_module, "r", f)
    return f


def stored_jobs(f):
    return api_module.load_jobs(f)


# ---------------------------------------------------------------- demo settings
def test_demo_uses_the_existing_generator_with_the_chosen_settings():
    assert demo.DEMO == {"seed": 231, "n_jobs": 30, "workers": 3, "load": 1.5, "deadlines": "tight",
                         "estimate_error": 0.0, "time_scale": 2.0}
    assert demo.DEMO_ALGORITHM == "pdrr2" and demo.DEMO_TIME_SLICE == 2.0 and demo.DEMO_SWITCH_COST == 0.0
    raw = generate_workload(231, n_jobs=30, workers=3, load=1.5, deadlines="tight", estimate_error=0.0)
    jobs = demo.demo_jobs()
    assert len(jobs) == 30
    for a, b in zip(raw, jobs):
        assert b.arrival_time == round(2.0 * a.arrival_time, 3)
        assert b.deadline == round(2.0 * a.deadline, 3)
        assert b.actual_runtime == round(2.0 * a.actual_runtime, 2)
        assert b.estimated_runtime == b.actual_runtime            # estimate_error 0: exact estimates
        assert b.priority == a.priority
    assert demo.demo_jobs()[5].name == jobs[5].name                # names are seeded too


def test_api_defaults_are_the_demo_settings():
    body = api_module.DemoIn()
    assert (body.seed, body.n_jobs, body.time_scale) == (231, 30, 2.0)


def test_loading_the_demo_selects_pdrr_v2_and_a_2_second_slice(fake):
    res = api_module.load_demo(api_module.DemoIn())
    cfg = api_module.get_config(fake)
    assert cfg["algorithm"] == "pdrr2" and cfg["time_slice"] == 2.0
    assert res["loaded"] == 30 and res["algorithm"] == "pdrr2" and res["time_slice"] == 2.0
    jobs = stored_jobs(fake)
    assert len(jobs) == 30 and fake.smembers("demo:ids") == {j.id for j in jobs}
    # the stored jobs are the demo jobs shifted to the load time
    t0 = min(j.arrival_time for j in jobs)
    for live_job, original in zip(sorted(jobs, key=lambda j: j.id), demo.demo_jobs()):
        assert live_job.actual_runtime == original.actual_runtime
        assert live_job.deadline - t0 == pytest.approx(original.deadline, abs=2e-3)
        assert live_job.priority == original.priority and live_job.name == original.name
    assert not fake.smembers("demo:changes")


def test_reset_forgets_the_demo(fake):
    api_module.load_demo(api_module.DemoIn())
    api_module.reset_demo()
    assert not fake.exists("demo") and not fake.smembers("demo:ids")
    assert api_module.demo_live([], 0.0) is None


def test_changes_during_a_run_are_recorded(fake):
    api_module.load_demo(api_module.DemoIn())
    api_module.set_cfg(api_module.ConfigIn(algorithm="pdrr2", time_slice=2.0))   # same values: not a change
    assert not fake.smembers("demo:changes")
    api_module.set_cfg(api_module.ConfigIn(algorithm="edf"))
    assert fake.smembers("demo:changes") == {"the algorithm was changed"}


# ---------------------------------------------------------------- comparison panel
def independent_run(seed=231, n_jobs=30):
    """Run the simulator directly, without live/demo.py's comparison code."""
    base = generate_workload(seed, n_jobs=n_jobs, workers=3, load=1.5, deadlines="tight", estimate_error=0.0)
    for j in base:
        j.arrival_time = round(2 * j.arrival_time, 3); j.deadline = round(2 * j.deadline, 3)
        j.estimated_runtime = round(2 * j.estimated_runtime, 2); j.actual_runtime = round(2 * j.actual_runtime, 2)
    out = {}
    for name in ALGORITHMS:
        m, done, _ = simulate(copy.deepcopy(base), make_scheduler(name, alpha=0.7), workers=3,
                              time_slice=2.0, switch_cost=0.0)
        out[name] = (sum(1 for j in done if j.finish_time > j.deadline + 1e-6), m["weighted_miss_rate"])
    return out


def test_comparison_is_the_real_simulator_for_all_eight_algorithms():
    c = demo.comparison()
    assert (c["workers"], c["time_slice"], c["switch_cost"], c["jobs"]) == (3, 2.0, 0.0, 30)
    assert {row["id"] for row in c["rows"]} == set(ALGORITHMS) and len(c["rows"]) == 8
    expected = independent_run()
    for row in c["rows"]:
        assert (row["missed"], row["weighted_miss_rate"]) == pytest.approx(expected[row["id"]])
        assert row["jobs"] == 30 and row["label"] == ALGORITHMS[row["id"]].label


def test_comparison_is_best_first_and_highlights_only_pdrr_v2():
    rows = demo.comparison()["rows"]
    keys = [(r["missed"], r["weighted_miss_rate"]) for r in rows]
    assert keys == sorted(keys)
    assert [r["rank"] for r in rows] == list(range(1, 9))
    assert [r["id"] for r in rows if r["ours"]] == ["pdrr2"]


def test_comparison_follows_the_jobs_not_fixed_numbers():
    """Different demo jobs give different results: nothing is hard-coded."""
    other = demo.comparison(seed=232)
    assert [(r["id"], r["missed"]) for r in other["rows"]] != [(r["id"], r["missed"]) for r in demo.comparison()["rows"]]
    expected = independent_run(seed=232)
    for row in other["rows"]:
        assert row["missed"] == expected[row["id"]][0]


def test_known_simulator_results_for_the_demo_jobs():
    """Regression check: the results reported in the README for seed 231."""
    got = {r["id"]: (r["missed"], round(100 * r["weighted_miss_rate"], 1)) for r in demo.comparison()["rows"]}
    assert got == {"pdrr2": (5, 11.6), "edf_late": (6, 23.2), "sjf": (14, 45.3), "edf": (14, 49.5),
                   "prr": (16, 37.9), "pdrr": (16, 42.1), "fcfs": (18, 58.9), "rr": (24, 77.9)}


def test_comparison_endpoint_uses_the_loaded_demo(fake):
    api_module.load_demo(api_module.DemoIn(seed=232))
    assert api_module.demo_comparison()["seed"] == 232
    api_module.reset_demo()
    assert api_module.demo_comparison()["seed"] == 231          # nothing loaded: the default demo


# ---------------------------------------------------------------- live summary
def job(i, status, prio, deadline, finish=None):
    j = Job(id=f"J{i}", name=f"Job {i}", arrival_time=0, estimated_runtime=5, actual_runtime=5,
            priority=prio, deadline=deadline)
    j.status, j.finish_time = status, finish
    return j


def test_live_summary_while_running_and_when_finished():
    running = [job(1, DONE, 5, 10, finish=12.5), job(2, RUNNING, 1, 8), job(3, WAITING, 3, 50)]
    s = demo.live_summary(running, t=20)
    assert not s["finished"] and s["missed"] == 2 and s["missed_jobs"] == [] and s["weighted_miss_rate"] is None

    done = [job(1, DONE, 5, 10, finish=12.5), job(2, DONE, 1, 8, finish=30), job(3, DONE, 3, 50, finish=40),
            job(4, CANCELLED, 2, 9)]
    s = demo.live_summary(done, t=60)
    assert s["finished"] and s["missed"] == 2 and s["cancelled"] == 1
    assert s["weighted_miss_rate"] == pytest.approx((5 + 1) / (5 + 1 + 3))
    # missed jobs, most late first, with priority and how late
    assert [(m["name"], m["priority"], m["priority_text"], m["late_by"]) for m in s["missed_jobs"]] == \
        [("Job 2", 1, "Lowest", 22.0), ("Job 1", 5, "Highest", 2.5)]


# ---------------------------------------------------------------- the page
def test_dashboard_page_has_the_panel_and_note():
    html = (WEB / "dashboard.html").read_text(encoding="utf-8")
    assert "Same jobs, every algorithm" in html
    assert "Simulator results for the original demo jobs" in html
    text = " ".join(html.split())
    assert ("This demo was chosen to show an overloaded system. See <a href=\"/compare\">Compare algorithms</a> "
            "for average results over 30 workloads.") in text
    js = (WEB / "static" / "js" / "dashboard.js").read_text(encoding="utf-8")
    assert "/api/demo/comparison" in js
    # no result is written into the page or script
    for figure in ("11.6", "23.2", "77.9"):
        assert figure not in html and figure not in js
