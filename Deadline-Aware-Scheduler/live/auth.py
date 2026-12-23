"""Accounts, sign-in protection and sessions.

* Users live in SQLite (DB_PATH, on a Docker volume) with bcrypt-hashed passwords.
  Resetting the demo only touches Redis, so it never deletes users.
* Sign-in protection is per USERNAME (not per IP address, because behind Docker
  every visitor can appear to come from the same IP):
    - after 2 failures each further attempt must wait 1 s, 2 s, 4 s ... (progressive delay)
    - after 3 failures an image CAPTCHA is required
    - after 5 failures the account is locked for LOCKOUT_SECONDS (default 120 s)
  Checks happen in that order BEFORE the password is looked at.
* Sessions: a random token in an HttpOnly, SameSite=Strict cookie. Only an
  HMAC of the token is stored. A session ends after SESSION_IDLE_MINUTES
  (default 30) without user activity, or on log out.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

import bcrypt
from captcha.image import ImageCaptcha
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

COOKIE = "ds_session"
CAPTCHA_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O or 1/I/L


def clock():
    """Current time in seconds (tests replace this to move time forward)."""
    return time.time()


def generate_captcha_text():
    """Random CAPTCHA text (tests replace this to know the answer)."""
    return "".join(secrets.choice(CAPTCHA_ALPHABET) for _ in range(5))


class Settings:
    def __init__(self):
        self.secret = os.environ.get("SECRET_KEY", "")
        if len(self.secret) < 32:
            raise RuntimeError("SECRET_KEY is missing or too short. Run: python scripts/make_env.py")
        self.db_path = os.environ.get("DB_PATH", "/data/app.db")
        self.lockout_seconds = int(os.environ.get("LOCKOUT_SECONDS", "120"))
        self.lockout_after = int(os.environ.get("LOCKOUT_AFTER_FAILURES", "5"))
        self.captcha_after = int(os.environ.get("CAPTCHA_AFTER_FAILURES", "3"))
        self.delay_after = int(os.environ.get("DELAY_AFTER_FAILURES", "2"))
        self.session_idle = int(os.environ.get("SESSION_IDLE_MINUTES", "30")) * 60
        self.cookie_secure = os.environ.get("COOKIE_SECURE", "0") == "1"   # 1 when served over HTTPS
        self.captcha_ttl = 300


class AuthError(Exception):
    """Returned to the browser as {code, message, retry_after_seconds, captcha_required, fields}."""

    def __init__(self, status, code, message, retry_after=None, captcha_required=False, fields=None):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.retry_after, self.captcha_required, self.fields = retry_after, captcha_required, fields or {}

    def response(self):
        body = {"code": self.code, "message": self.message, "retry_after_seconds": self.retry_after,
                "captcha_required": self.captcha_required, "fields": self.fields}
        headers = {"Retry-After": str(self.retry_after)} if self.retry_after else None
        return JSONResponse(body, status_code=self.status, headers=headers)


class AuthStore:
    def __init__(self, settings=None):
        self.s = settings or Settings()
        os.makedirs(os.path.dirname(os.path.abspath(self.s.db_path)), exist_ok=True)
        self._lock = threading.Lock()
        self._captcha_image = ImageCaptcha(width=220, height=80)
        # a real bcrypt hash used when the username does not exist, so the reply takes as long
        self._dummy_hash = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt())
        with self.db() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY, email TEXT NOT NULL,
                    password_hash BLOB NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS login_state (
                    username TEXT PRIMARY KEY, failures INTEGER NOT NULL,
                    last_failure REAL NOT NULL, locked_until REAL NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, username TEXT NOT NULL,
                    created REAL NOT NULL, last_seen REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS captchas (
                    id TEXT PRIMARY KEY, answer_hash TEXT NOT NULL,
                    expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
            """)

    @contextmanager
    def db(self):
        with self._lock:
            con = sqlite3.connect(self.s.db_path)
            try:
                yield con
                con.commit()
            finally:
                con.close()

    def _hmac(self, text):
        return hmac.new(self.s.secret.encode(), text.encode(), hashlib.sha256).hexdigest()

    # ------------------------------------------------------------------ registration
    def register(self, username, email, password):
        username = (username or "").strip().lower()
        email = (email or "").strip()
        fields = {}
        if not re.fullmatch(r"[a-z0-9._-]{3,30}", username):
            fields["username"] = "Use 3 to 30 characters: letters, numbers, dots, dashes or underscores."
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 254:
            fields["email"] = "Enter an email address like name@example.com."
        if len(password or "") < 8:
            fields["password"] = "Use at least 8 characters."
        elif len(password.encode()) > 72:
            fields["password"] = "Use at most 72 characters."
        if fields:
            raise AuthError(422, "VALIDATION", "Please correct the highlighted fields.", fields=fields)
        pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt())
        try:
            with self.db() as con:
                con.execute("INSERT INTO users VALUES (?, ?, ?, ?)", (username, email, pw_hash, clock()))
        except sqlite3.IntegrityError:
            raise AuthError(409, "USERNAME_TAKEN", "That username is already taken.",
                            fields={"username": "That username is already taken. Choose another."})
        return username

    # ------------------------------------------------------------------ CAPTCHA
    def new_captcha(self):
        text = generate_captcha_text()
        cid = secrets.token_urlsafe(16)
        now = clock()
        with self.db() as con:
            con.execute("DELETE FROM captchas WHERE expires < ?", (now - 3600,))
            con.execute("INSERT INTO captchas (id, answer_hash, expires) VALUES (?, ?, ?)",
                        (cid, self._hmac(f"{cid}:{text.lower()}"), now + self.s.captcha_ttl))
        png = self._captcha_image.generate(text).getvalue()
        return {"captcha_id": cid, "image": "data:image/png;base64," + base64.b64encode(png).decode(),
                "expires_in_seconds": self.s.captcha_ttl}

    def check_captcha(self, cid, answer):
        """Single use: any attempt, right or wrong, uses the challenge up."""
        if not cid or not answer:
            return False
        with self.db() as con:
            row = con.execute("SELECT answer_hash, expires, used FROM captchas WHERE id = ?", (cid,)).fetchone()
            if row is None or row[2]:
                return False
            con.execute("UPDATE captchas SET used = 1 WHERE id = ?", (cid,))
        if row[1] < clock():
            return False
        return hmac.compare_digest(row[0], self._hmac(f"{cid}:{answer.strip().lower()}"))

    # ------------------------------------------------------------------ sign-in protection
    def _state(self, username):
        """(failures, last_failure, locked_until). An expired lock starts a fresh count."""
        with self.db() as con:
            row = con.execute("SELECT failures, last_failure, locked_until FROM login_state WHERE username = ?",
                              (username,)).fetchone()
            if row and row[2] and row[2] <= clock():
                con.execute("DELETE FROM login_state WHERE username = ?", (username,))
                row = None
        return row or (0, 0.0, 0.0)

    def delay_for(self, failures):
        """Wait needed after N failures: 0, 0, 1, 2, 4, 8 ... seconds (at most 30)."""
        if failures < self.s.delay_after:
            return 0
        return min(2 ** (failures - self.s.delay_after), 30)

    def _wait_left(self, failures, last_failure):
        left = last_failure + self.delay_for(failures) - clock()
        return max(1, int(left + 0.999)) if left > 0 else None

    def login(self, username, password, captcha_id=None, captcha_answer=None):
        """Return the normalised username, or raise AuthError."""
        username = (username or "").strip().lower()
        if not username or not password:
            raise AuthError(422, "VALIDATION", "Enter your username and password.")
        failures, last_failure, locked_until = self._state(username)
        now = clock()
        # 1. lockout: the password is not even checked
        if locked_until > now:
            raise AuthError(423, "ACCOUNT_LOCKED",
                            "Too many failed attempts. This account is locked for a short time.",
                            retry_after=max(1, int(locked_until - now + 0.999)))
        captcha_needed = failures >= self.s.captcha_after
        # 2. progressive delay
        wait = self._wait_left(failures, last_failure)
        if wait:
            raise AuthError(429, "TOO_SOON", "Please wait before trying again.",
                            retry_after=wait, captcha_required=captcha_needed)
        # 3. CAPTCHA
        if captcha_needed:
            if not captcha_id or not captcha_answer:
                raise AuthError(400, "CAPTCHA_REQUIRED", "Type the characters shown in the picture.",
                                captcha_required=True)
            if not self.check_captcha(captcha_id, captcha_answer):
                raise AuthError(400, "CAPTCHA_INVALID",
                                "The characters did not match the picture. Try the new picture.",
                                captcha_required=True)
        # 4. password
        with self.db() as con:
            row = con.execute("SELECT password_hash FROM users WHERE username = ?", (username,)).fetchone()
        stored = row[0] if row else self._dummy_hash
        ok = bcrypt.checkpw(password.encode()[:72], stored) and row is not None
        if ok:
            with self.db() as con:
                con.execute("DELETE FROM login_state WHERE username = ?", (username,))
            return username
        failures += 1
        locked = now + self.s.lockout_seconds if failures >= self.s.lockout_after else 0.0
        with self.db() as con:
            con.execute("INSERT OR REPLACE INTO login_state VALUES (?, ?, ?, ?)",
                        (username, failures, now, locked))
        if locked:
            raise AuthError(423, "ACCOUNT_LOCKED",
                            "Too many failed attempts. This account is locked for a short time.",
                            retry_after=self.s.lockout_seconds)
        raise AuthError(401, "INVALID_CREDENTIALS", "The username or password is not correct.",
                        retry_after=self._wait_left(failures, now),
                        captcha_required=failures >= self.s.captcha_after)

    # ------------------------------------------------------------------ sessions
    def create_session(self, username):
        token = secrets.token_urlsafe(32)
        now = clock()
        with self.db() as con:
            con.execute("DELETE FROM sessions WHERE last_seen < ?", (now - self.s.session_idle,))
            con.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)", (self._hmac(token), username, now, now))
        return token

    def session_user(self, token, touch=True):
        """Username for a valid session, else None. `touch` counts the request as activity."""
        if not token:
            return None
        th = self._hmac(token)
        now = clock()
        with self.db() as con:
            row = con.execute("SELECT username, last_seen FROM sessions WHERE token_hash = ?", (th,)).fetchone()
            if row is None:
                return None
            if now - row[1] > self.s.session_idle:
                con.execute("DELETE FROM sessions WHERE token_hash = ?", (th,))
                return None
            if touch:
                con.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (now, th))
        return row[0]

    def end_session(self, token):
        if token:
            with self.db() as con:
                con.execute("DELETE FROM sessions WHERE token_hash = ?", (self._hmac(token),))

    def set_cookie(self, response, token):
        response.set_cookie(COOKIE, token, max_age=self.s.session_idle, httponly=True,
                            samesite="strict", secure=self.s.cookie_secure, path="/")


# ---------------------------------------------------------------------- HTTP routes
class LoginIn(BaseModel):
    username: str = ""
    password: str = ""
    captcha_id: str | None = None
    captcha_answer: str | None = None


class RegisterIn(BaseModel):
    username: str = ""
    email: str = ""
    password: str = ""


def make_router(store: AuthStore) -> APIRouter:
    router = APIRouter(prefix="/api/auth", tags=["auth"])

    @router.post("/register", status_code=201)
    def register(body: RegisterIn):
        try:
            return {"username": store.register(body.username, body.email, body.password)}
        except AuthError as e:
            return e.response()

    @router.get("/captcha")
    def captcha():
        return store.new_captcha()

    @router.post("/login")
    def login(body: LoginIn):
        try:
            user = store.login(body.username, body.password, body.captcha_id, body.captcha_answer)
        except AuthError as e:
            return e.response()
        response = JSONResponse({"username": user})
        store.set_cookie(response, store.create_session(user))
        return response

    @router.post("/logout")
    def logout(request: Request):
        store.end_session(request.cookies.get(COOKIE))
        response = JSONResponse({"signed_out": True})
        response.delete_cookie(COOKIE, path="/")
        return response

    @router.get("/me")
    def me(request: Request):
        return {"username": request.state.user}

    return router
