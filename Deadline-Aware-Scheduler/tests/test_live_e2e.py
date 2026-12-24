"""End-to-end test of the running Docker system (skipped if it is not up).

    docker compose up -d --build
    .venv\\Scripts\\python -m pytest tests/test_live_e2e.py -v

It registers a throwaway account, signs in, and drives the real API.
"""
import http.cookiejar
import json
import secrets
import time
import urllib.error
import urllib.request

import pytest

BASE = "http://127.0.0.1:8000"


class Session:
    """Tiny HTTP client that keeps the session cookie."""

    def __init__(self):
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with self.opener.open(req, timeout=10) as resp:
            return json.loads(resp.read())


def api_up():
    try:
        return Session().call("GET", "/api/health")["redis"]
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not api_up(), reason="live system not running on localhost:8000")


@pytest.fixture(scope="module")
def s():
    sess = Session()
    user, pw = f"e2e_{secrets.token_hex(4)}", secrets.token_urlsafe(12)
    sess.call("POST", "/api/auth/register", {"username": user, "email": f"{user}@example.com", "password": pw})
    sess.call("POST", "/api/auth/login", {"username": user, "password": pw})
    return sess


def test_not_signed_in_is_refused():
    with pytest.raises(urllib.error.HTTPError) as e:
        Session().call("GET", "/api/jobs")
    assert e.value.code == 401


def test_submit_change_priority_and_all_finish(s):
    s.call("POST", "/api/demo/reset")
    s.call("PUT", "/api/config", {"algorithm": "pdrr2", "alpha": 0.7, "time_slice": 1.0})

    # 3 workers, 7 jobs -> jobs must queue, be time-sliced and resumed on other workers
    specs = [(3, 2, 20), (4, 1, 30), (2, 4, 15), (5, 3, 25), (3, 1, 40), (2, 5, 12), (4, 2, 30)]
    ids = []
    for i, (rt, prio, dl) in enumerate(specs):
        j = s.call("POST", "/api/jobs", {"name": f"e2e-{i}", "estimated_runtime": rt, "priority": prio,
                                         "deadline_in": dl})
        assert j["tag"] in ("waiting", "late", "set_aside") and j["priority"] == prio
        ids.append(j["id"])

    # change the priority of a low-priority job; it must be visible at the next decision
    target = ids[4]
    assert s.call("PATCH", f"/api/jobs/{target}/priority", {"priority": 5})["priority"] == 5
    time.sleep(0.3)  # > one scheduler loop
    d = s.call("GET", "/api/dashboard")
    assert d["jobs"][target]["priority"] == 5
    assert d["jobs"][target]["reason"]                       # every job has a plain-English reason

    # cancelling works and a cancelled job is not run any further
    extra = s.call("POST", "/api/jobs", {"name": "to-cancel", "estimated_runtime": 30, "priority": 1,
                                         "deadline_in": 100})["id"]
    assert s.call("POST", f"/api/jobs/{extra}/cancel")["tag"] == "cancelled"

    deadline = time.time() + 120
    while time.time() < deadline:
        m = s.call("GET", "/api/metrics")
        if m["all_finished"]:
            break
        time.sleep(1)
    assert m["all_finished"], m

    jobs = {j["id"]: j for j in s.call("GET", "/api/jobs")}
    for jid in ids:
        assert jobs[jid]["tag"] in ("on_time", "missed")
        assert jobs[jid]["progress"] == 1.0
    assert jobs[extra]["tag"] == "cancelled"
    assert jobs[target]["priority"] == 5
    assert m["metrics"]["jobs_finished"] == len(ids)

    ws = s.call("GET", "/api/workers")
    assert len([w for w in ws if w["status"] != "dead"]) == 3
    assert sum(1 for w in ws if w["busy_time"] > 0) >= 2        # work was spread over workers
    assert s.call("GET", "/api/dashboard")["timeline"]["segments"]


def wait_for(s, cond, timeout=8.0):
    """Poll the dashboard until cond(dashboard) is true; return the last dashboard."""
    end = time.time() + timeout
    while True:
        d = s.call("GET", "/api/dashboard")
        if cond(d) or time.time() > end:
            return d
        time.sleep(0.2)


def test_priority_change_reorders_queue(s):
    """Four 18 s jobs due in 30 s on three workers: only three can finish on time, so the one with
    the least priority for its work is set aside. Swapping priorities swaps who is set aside."""
    s.call("POST", "/api/demo/reset")
    s.call("PUT", "/api/config", {"algorithm": "pdrr2", "time_slice": 2.0})
    ids = {}
    for name, prio in [("X", 5), ("Y", 5), ("A", 5), ("B", 1)]:
        ids[name] = s.call("POST", "/api/jobs", {"name": name, "estimated_runtime": 18, "priority": prio,
                                                 "deadline_in": 30})["id"]
    a, b = ids["A"], ids["B"]
    d = wait_for(s, lambda d: a in d["order"]["running"] and b in d["order"]["queue"])
    assert a in d["order"]["running"] and b in d["order"]["queue"], d["order"]
    assert d["jobs"][b]["tag"] == "set_aside" and "lower priority" in d["jobs"][b]["reason"]

    s.call("PATCH", f"/api/jobs/{b}/priority", {"priority": 5})
    s.call("PATCH", f"/api/jobs/{a}/priority", {"priority": 1})
    # B takes over at the next time slice; A is set aside and the reason says why
    d = wait_for(s, lambda d: b in d["order"]["running"] and a in d["order"]["queue"]
                 and d["jobs"][a]["tag"] == "set_aside")
    assert b in d["order"]["running"] and a in d["order"]["queue"], d["order"]
    assert d["jobs"][a]["tag"] == "set_aside"
    assert "lower priority" in d["jobs"][a]["reason"]
    s.call("POST", "/api/demo/reset")


def test_bad_requests_rejected(s):
    for method, path, body, code in [("PUT", "/api/config", {"algorithm": "nope"}, 422),
                                     ("GET", "/api/jobs/DOES-NOT-EXIST", None, 404),
                                     ("POST", "/api/jobs", {"estimated_runtime": 3, "priority": 9, "deadline_in": 10}, 422)]:
        with pytest.raises(urllib.error.HTTPError) as e:
            s.call(method, path, body)
        assert e.value.code == code


def test_demo_load_selects_settings_and_panel_data(s):
    """Loading the demo on the running system: 30 jobs, PDRR v2, 2 s slice, and the
    comparison comes from the simulator inside the API container."""
    s.call("POST", "/api/demo/reset")
    s.call("PUT", "/api/config", {"algorithm": "fcfs", "time_slice": 1.0})
    res = s.call("POST", "/api/demo/load", {})
    assert res["loaded"] == 30
    cfg = s.call("GET", "/api/config")
    assert cfg["algorithm"] == "pdrr2" and cfg["time_slice"] == 2.0
    c = s.call("GET", "/api/demo/comparison")
    assert len(c["rows"]) == 8 and c["workers"] == 3 and c["time_slice"] == 2.0 and c["switch_cost"] == 0.0
    from live import demo                                       # same result as a local simulator run
    assert c["rows"] == demo.comparison()["rows"]
    d = s.call("GET", "/api/dashboard")["demo"]
    assert d["jobs"] == 30 and not d["finished"] and d["changes"] == []
    s.call("POST", "/api/demo/reset")
    assert s.call("GET", "/api/dashboard")["demo"] is None
