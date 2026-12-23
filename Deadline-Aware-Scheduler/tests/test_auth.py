"""Sign-in, registration, protection and session tests (no Docker needed).

Uses FastAPI's TestClient against the real app with a temporary SQLite file
and a fake clock, so delays, lockouts and session expiry are tested instantly.
"""
import itertools

import pytest
from fastapi.testclient import TestClient

from live import auth
import live.api as api_module

_names = itertools.count()


@pytest.fixture
def clock(monkeypatch):
    t = {"now": 1_000_000.0}
    monkeypatch.setattr(auth, "clock", lambda: t["now"])
    return t


@pytest.fixture
def client(clock):
    return TestClient(api_module.app)


def new_user(client, password="correct-horse"):
    name = f"user{next(_names)}_{int(clock_value(client))}"
    r = client.post("/api/auth/register", json={"username": name, "email": f"{name}@example.com",
                                                "password": password})
    assert r.status_code == 201, r.text
    return name


def clock_value(_client):
    return auth.clock()


def login(client, user, password, **extra):
    return client.post("/api/auth/login", json={"username": user, "password": password, **extra})


# ---------------------------------------------------------------- registration
def test_register_then_sign_in_sets_secure_cookie(client):
    user = new_user(client)
    r = login(client, user, "correct-horse")
    assert r.status_code == 200 and r.json()["username"] == user
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "max-age=1800" in cookie
    assert client.get("/api/auth/me").json()["username"] == user


def test_register_validation_and_duplicates(client):
    r = client.post("/api/auth/register", json={"username": "ab", "email": "nope", "password": "short"})
    assert r.status_code == 422
    assert set(r.json()["fields"]) == {"username", "email", "password"}
    user = new_user(client)
    r = client.post("/api/auth/register", json={"username": user.upper(), "email": "x@example.com",
                                                "password": "another-password"})
    assert r.status_code == 409 and r.json()["code"] == "USERNAME_TAKEN"


def test_password_is_stored_hashed_with_bcrypt(client):
    user = new_user(client)
    with api_module.store.db() as con:
        stored = con.execute("SELECT password_hash FROM users WHERE username = ?", (user,)).fetchone()[0]
    assert stored.startswith(b"$2b$") and b"correct-horse" not in stored


# ---------------------------------------------------------------- wrong password and delays
def test_wrong_password_and_unknown_user_look_the_same(client):
    user = new_user(client)
    a = login(client, user, "wrong-password")
    b = login(client, "nobody-has-this-name", "wrong-password")
    assert a.status_code == b.status_code == 401
    assert a.json()["message"] == b.json()["message"]
    assert a.json()["captcha_required"] is False


def test_increasing_delay_after_repeated_failures(client, clock):
    user = new_user(client)
    assert login(client, user, "bad").json()["retry_after_seconds"] is None    # 1st failure: no wait
    r = login(client, user, "bad")                                              # 2nd failure: wait 1 s
    assert r.json()["retry_after_seconds"] == 1
    r = login(client, user, "correct-horse")                                    # too soon, even if right
    assert r.status_code == 429 and r.json()["code"] == "TOO_SOON"
    clock["now"] += 1.1
    assert login(client, user, "correct-horse").status_code == 200


# ---------------------------------------------------------------- CAPTCHA
def test_captcha_after_three_failures(client, clock, monkeypatch):
    user = new_user(client)
    for _ in range(3):
        r = login(client, user, "bad")
        clock["now"] += 10
    assert r.json()["captcha_required"] is True
    r = login(client, user, "correct-horse")
    assert r.status_code == 400 and r.json()["code"] == "CAPTCHA_REQUIRED"

    monkeypatch.setattr(auth, "generate_captcha_text", lambda: "ABCDE")
    c = client.get("/api/auth/captcha").json()
    assert c["image"].startswith("data:image/png;base64,")
    r = login(client, user, "correct-horse", captcha_id=c["captcha_id"], captcha_answer="WRONG")
    assert r.json()["code"] == "CAPTCHA_INVALID"
    # the same challenge cannot be reused, even with the right answer
    r = login(client, user, "correct-horse", captcha_id=c["captcha_id"], captcha_answer="abcde")
    assert r.json()["code"] == "CAPTCHA_INVALID"
    c = client.get("/api/auth/captcha").json()
    r = login(client, user, "correct-horse", captcha_id=c["captcha_id"], captcha_answer="abcde")
    assert r.status_code == 200


# ---------------------------------------------------------------- lockout
def fail_until_locked(client, clock, monkeypatch, user):
    monkeypatch.setattr(auth, "generate_captcha_text", lambda: "ABCDE")
    for i in range(5):
        extra = {}
        if i >= 3:
            extra = {"captcha_id": client.get("/api/auth/captcha").json()["captcha_id"], "captcha_answer": "abcde"}
        r = login(client, user, "bad", **extra)
        clock["now"] += 10
    return r


def test_lockout_after_five_failures_and_it_expires(client, clock, monkeypatch):
    user = new_user(client)
    r = fail_until_locked(client, clock, monkeypatch, user)
    assert r.status_code == 423 and r.json()["code"] == "ACCOUNT_LOCKED"
    assert r.json()["retry_after_seconds"] == 120 and r.headers["retry-after"] == "120"
    r = login(client, user, "correct-horse")                       # right password, still locked
    assert r.status_code == 423 and 0 < r.json()["retry_after_seconds"] <= 120
    clock["now"] += 121
    assert login(client, user, "correct-horse").status_code == 200   # lock over, fresh start


def test_lockout_is_per_username_not_per_client(client, clock, monkeypatch):
    locked, other = new_user(client), new_user(client)
    fail_until_locked(client, clock, monkeypatch, locked)
    assert login(client, other, "correct-horse").status_code == 200


# ---------------------------------------------------------------- sessions
def test_logout_ends_session_on_server(client):
    user = new_user(client)
    login(client, user, "correct-horse")
    token = client.cookies.get(auth.COOKIE)
    assert client.post("/api/auth/logout").status_code == 200
    client.cookies.set(auth.COOKIE, token)            # replaying the old cookie must not work
    assert client.get("/api/auth/me").status_code == 401


def test_session_expires_after_30_idle_minutes(client, clock):
    user = new_user(client)
    login(client, user, "correct-horse")
    clock["now"] += 20 * 60
    assert client.get("/api/auth/me").status_code == 200                 # activity at 20 min
    clock["now"] += 20 * 60
    assert client.get("/api/auth/me").status_code == 200                 # 20 min after that: fine
    clock["now"] += 20 * 60
    assert client.get("/api/auth/me", headers={"X-Background": "1"}).status_code == 200
    clock["now"] += 11 * 60                                              # automatic refresh did not count
    assert client.get("/api/auth/me").status_code == 401


# ---------------------------------------------------------------- blocked access
@pytest.mark.parametrize("path", ["/api/jobs", "/api/dashboard", "/api/config", "/api/results",
                                  "/api/workers", "/api/auth/me"])
def test_api_needs_sign_in(client, path):
    r = client.get(path)
    assert r.status_code == 401 and r.json()["code"] == "NOT_SIGNED_IN"


def test_changes_need_sign_in(client):
    assert client.post("/api/demo/reset").status_code == 401
    assert client.put("/api/config", json={"algorithm": "fcfs"}).status_code == 401
    assert client.post("/api/jobs", json={"estimated_runtime": 3, "deadline_in": 9}).status_code == 401


@pytest.mark.parametrize("path", ["/", "/submit", "/jobs", "/compare", "/docs", "/openapi.json"])
def test_pages_redirect_to_sign_in(client, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


@pytest.mark.parametrize("path", ["/login", "/register", "/api/auth/captcha", "/static/css/tokens.css",
                                  "/static/fonts/OFL.txt"])
def test_public_paths(client, path):
    assert client.get(path).status_code == 200


def test_signed_in_user_is_sent_from_login_to_dashboard(client):
    user = new_user(client)
    login(client, user, "correct-horse")
    r = client.get("/login", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert client.get("/").status_code == 200
